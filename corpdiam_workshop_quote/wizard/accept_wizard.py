# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.workshop_rules import skip_sunday


class WorkshopAcceptWizard(models.TransientModel):
    """Producción autoriza la entrada de una pieza vendida (venta confirmada y sobre liberado):
    elige taller de trabajo y fechas y, si el sobre ya está en ese taller, queda recibida ahí en
    el mismo paso (sin traslado aparte). Se crea la venta de Taller (y, por la regla entre empresas,
    la compra de la empresa que vendió); el folio pasa a la etapa de espera de taller (por ejemplo
    «Producción») y la vendedora recibe el aviso."""
    _name = 'workshop.accept.wizard'
    _description = 'Autorizar pieza en Taller'

    request_id = fields.Many2one('workshop.quote.request', required=True, ondelete='cascade')
    folio_id = fields.Many2one(related='request_id.folio_id')
    sale_order_name = fields.Char(related='request_id.sale_order_name')
    product_tmpl_id = fields.Many2one(related='request_id.product_tmpl_id')
    entry_type = fields.Selection(related='request_id.entry_type')
    is_express = fields.Boolean(related='request_id.is_express')
    workshop_id = fields.Many2one('folio.workshop', string='Taller de trabajo', required=True)
    client_date = fields.Date(related='request_id.commitment_date', string='El cliente la pide para')
    commitment_date = fields.Date(string='Fecha compromiso (Taller)', required=True,
                                  help='La fecha que Taller promete a Ventas.')
    planned_date_start = fields.Date(string='Empieza', required=True,
                                     default=lambda self: fields.Date.context_today(self))
    planned_date_end = fields.Date(string='Meta interna (termina)', required=True,
                                   help='Compromiso menos los días de colchón de la empresa; se puede mover.')
    buffer_days = fields.Integer(compute='_compute_buffer_days')
    is_18k = fields.Boolean(compute='_compute_is_18k')
    is_late_for_client = fields.Boolean(compute='_compute_is_late_for_client')
    note = fields.Text(string='Nota para la vendedora')
    received_here = fields.Boolean(
        string='El sobre ya está en este taller', compute='_compute_received_here', store=True, readonly=False,
        help='Marcado: la pieza queda recibida en el taller al autorizar (sin traslado aparte). Se propone '
             'marcado en los talleres sin traslado (Mississippi); en Reforma, solo si el sobre ya llegó.')
    needs_transport = fields.Boolean(related='workshop_id.needs_transport')

    @api.depends('workshop_id')
    def _compute_received_here(self):
        for wizard in self:
            wizard.received_here = bool(wizard.workshop_id) and not wizard.workshop_id.needs_transport

    def _compute_is_18k(self):
        for wizard in self:
            folio = wizard.request_id.folio_id.sudo()
            wizard.is_18k = bool(folio) and folio._is_18k()

    def _compute_buffer_days(self):
        for wizard in self:
            wizard.buffer_days = wizard.request_id.company_id.sudo().workshop_buffer_days

    @api.depends('commitment_date', 'client_date')
    def _compute_is_late_for_client(self):
        for wizard in self:
            wizard.is_late_for_client = bool(wizard.client_date and wizard.commitment_date
                                             and wizard.commitment_date > wizard.client_date)

    def _internal_target(self, commitment):
        """Meta interna: compromiso − colchón (si cae en domingo, el sábado), sin quedar antes de hoy
        ni de «Empieza»."""
        company = self.request_id.sudo().company_id
        target = skip_sunday(commitment - timedelta(days=company.workshop_buffer_days), company)
        start = fields.Date.to_date(self.planned_date_start) or fields.Date.context_today(self)
        return min(start, commitment) if target < start else target

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        request = self.env['workshop.quote.request'].browse(values.get('request_id'))
        if request.commitment_date:
            values.setdefault('commitment_date', request.commitment_date)
        if 'workshop_id' in fields_list and not values.get('workshop_id'):
            # Propuesta: 18k → el taller de 18k (Reforma); si no, según línea o diseño. Se puede cambiar.
            folio = request.folio_id.sudo()
            suggested = self.env['folio.workshop']._suggest(
                request.sudo().piece_type, bool(folio) and folio._is_18k())
            if suggested:
                values['workshop_id'] = suggested.id
        return values

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('commitment_date') and not vals.get('planned_date_end'):
                draft = self.new({key: vals.get(key) for key in ('request_id', 'planned_date_start', 'workshop_id')
                                  if vals.get(key)})
                vals['planned_date_end'] = draft._internal_target(fields.Date.to_date(vals['commitment_date']))
        return super().create(vals_list)

    @api.onchange('commitment_date')
    def _onchange_commitment_date(self):
        # Cada cambio de la fecha compromiso recalcula la meta interna (después se puede mover a mano).
        if self.commitment_date:
            self.planned_date_end = self._internal_target(self.commitment_date)

    def action_accept(self):
        self.ensure_one()
        request = self.request_id
        if not request._can_authorize_entry():
            raise UserError(_('Solo Taller autoriza la entrada de las piezas.'))
        if request.state != 'won':
            raise UserError(_('La pieza %s ya no está esperando a Taller.', request.name))
        if self.planned_date_end < self.planned_date_start:
            raise UserError(_('La meta interna es anterior a «Empieza».'))
        if self.planned_date_end > self.commitment_date:
            raise UserError(_('La meta interna no puede quedar después de la fecha compromiso.'))
        if not request.folio_id:
            request._create_folios()
        folio = request.folio_id.sudo()
        late_for_client, client_date = self.is_late_for_client, self.client_date
        values = {
            'workshop_id': self.workshop_id.id,
            'commitment_date': self.commitment_date,
            'planned_date_start': self.planned_date_start,
            'planned_date_end': self.planned_date_end,
        }
        queue = self.env['folio.stage'].search([('is_queue', '=', True)], limit=1)
        if queue and folio.stage_id.sequence < queue.sequence:
            missing = folio._get_capture_missing()
            if missing:
                raise UserError(_('Al folio %(code)s le falta:\n%(missing)s',
                                  code=folio.code, missing='\n'.join('• ' + m for m in missing)))
            values['stage_id'] = queue.id
        received = self.received_here and not folio.transit_transfer_id
        if received:
            values.update(custody_workshop_id=self.workshop_id.id)
        folio.write(values)
        workshop_order = request._create_workshop_order()
        request.sudo().write({'state': 'accepted', 'accepted_date': fields.Datetime.now(),
                              'accepted_by': self.env.user.id, 'commitment_date': self.commitment_date})
        request._start_final_cost()
        dates = _('Taller %(workshop)s, del %(start)s al %(end)s. Fecha compromiso: %(commit)s.',
                  workshop=self.workshop_id.display_name,
                  start=self._fmt(self.planned_date_start), end=self._fmt(self.planned_date_end),
                  commit=self._fmt(self.commitment_date))
        if received:
            folio.message_post(body=_('Recibido en %(workshop)s por %(user)s al autorizar la entrada.',
                                      workshop=self.workshop_id.display_name, user=self.env.user.name))
        elif folio.needs_transfer:
            folio.message_post(body=_('Falta llevar el sobre a %s: Folios > Taller > Traslados.',
                                      self.workshop_id.display_name))
        if late_for_client:
            dates = '%s %s' % (dates, _('OJO: el cliente la pidió para el %s; Taller la entrega después.',
                                        self._fmt(client_date)))
        if workshop_order:
            dates = '%s %s' % (dates, _('Cotización de Taller: %s (se confirma al cerrar el costo).', workshop_order.name))
        folio.message_post(body=_('Taller autorizó la entrada. %s', dates), author_id=self.env.user.partner_id.id)
        message = _('Taller autorizó %(piece)s (folio %(folio)s). %(dates)s',
                    piece=request.product_tmpl_id.sudo().name, folio=folio.code, dates=dates)
        if self.note:
            message = '%s\n%s' % (message, self.note)
        request._post_notice(message, request._seller_partners())
        request.sale_order_id.sudo().message_post(body=message, author_id=self.env.user.partner_id.id)
        return {'type': 'ir.actions.act_window_close'}

    def _fmt(self, date):
        return fields.Date.to_date(date).strftime('%d/%m/%Y') if date else '—'
