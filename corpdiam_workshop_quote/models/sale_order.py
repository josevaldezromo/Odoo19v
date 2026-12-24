# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

OPEN_STATES = ('draft', 'sent')
WAITING_STATES = ('draft', 'requested')


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    workshop_request_ids = fields.One2many('workshop.quote.request', 'sale_order_id', string='Solicitudes a Taller')
    workshop_request_count = fields.Integer(compute='_compute_workshop_requests')
    workshop_draft_count = fields.Integer(compute='_compute_workshop_requests')
    workshop_direct_count = fields.Integer(compute='_compute_workshop_requests')
    workshop_waiting_count = fields.Integer(compute='_compute_workshop_requests')
    workshop_incomplete_count = fields.Integer(compute='_compute_workshop_incomplete')
    workshop_folio_ids = fields.Many2many('folio.folio', compute='_compute_workshop_requests',
                                          string='Folios')
    workshop_folio_count = fields.Integer(compute='_compute_workshop_requests')
    workshop_unpriced_count = fields.Integer(compute='_compute_workshop_unpriced', compute_sudo=True)
    workshop_quoted_count = fields.Integer(compute='_compute_workshop_unpriced', compute_sudo=True)
    workshop_below_cost = fields.Boolean(compute='_compute_workshop_unpriced', compute_sudo=True)
    workshop_source_request_ids = fields.One2many('workshop.quote.request', 'workshop_order_id',
                                                  string='Pieza de Taller')
    workshop_quote_enabled = fields.Boolean(related='company_id.workshop_quote_enabled')

    @api.depends('workshop_request_ids.state', 'workshop_request_ids.entry_type')
    def _compute_workshop_requests(self):
        for order in self:
            requests = order.workshop_request_ids.filtered(lambda r: r.state != 'cancel')
            order.workshop_request_count = len(requests)
            order.workshop_draft_count = len(requests.filtered(lambda r: r.state == 'draft' and r.entry_type == 'quote'))
            order.workshop_direct_count = len(requests.filtered(lambda r: r.state == 'draft' and r.entry_type == 'direct'))
            order.workshop_waiting_count = len(requests.filtered(lambda r: r.state == 'requested'))
            order.workshop_folio_ids = requests.sudo().folio_id
            order.workshop_folio_count = len(order.workshop_folio_ids)

    @api.depends('workshop_request_ids.state', 'workshop_request_ids.notes', 'workshop_request_ids.photo_ids')
    def _compute_workshop_incomplete(self):
        for order in self:
            order.workshop_incomplete_count = len(order._workshop_incomplete())

    def _workshop_incomplete(self):
        return self.workshop_request_ids.filtered(lambda r: r.state == 'draft' and r._get_capture_missing())

    @api.depends('order_line.price_unit', 'order_line.workshop_cost', 'workshop_request_ids.state')
    def _compute_workshop_unpriced(self):
        for order in self:
            lines = order.order_line.filtered(lambda l: l.workshop_cost and not l.display_type)
            order.workshop_quoted_count = len(lines)
            order.workshop_unpriced_count = len(lines.filtered(lambda l: l.price_unit <= 0))
            order.workshop_below_cost = any(0 < l.price_unit < l.workshop_cost for l in lines)

    # ------------------------------------------------------------------ vigencia
    # «Precio vigente hasta…» solo cuando Taller ya puso el precio de todas las piezas.
    @api.depends_context('uid')
    @api.depends('state', 'price_valid_until', 'price_override_by', 'order_line.price_unit',
                 'workshop_request_ids.state')
    def _compute_price_expired(self):
        return super()._compute_price_expired()

    def _price_validity_applies(self):
        if self.workshop_request_ids.filtered(lambda r: r.state in WAITING_STATES and r.entry_type == 'quote'):
            return False
        return super()._price_validity_applies()

    def _domain_validity_applies(self):
        return super()._domain_validity_applies() & ~Domain(
            'workshop_request_ids', 'any', [('state', 'in', WAITING_STATES), ('entry_type', '=', 'quote')])

    # ------------------------------------------------------------------ botones
    def _open_fabrication_wizard(self, kind):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Nueva fabricación') if kind == 'fabrication' else _('Nuevo servicio'),
            'res_model': 'workshop.fabrication.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id, 'default_kind': kind},
        }

    def _check_workshop_quote_enabled(self):
        for order in self:
            if not order.company_id.workshop_quote_enabled:
                raise UserError(_('%s no cotiza fabricaciones con Taller desde aquí (Ajustes > Taller).',
                                  order.company_id.name))

    def action_add_fabrication(self):
        self._check_workshop_quote_enabled()
        return self._open_fabrication_wizard('fabrication')

    def action_add_service(self):
        self._check_workshop_quote_enabled()
        return self._open_fabrication_wizard('service')

    def action_request_workshop_quote(self):
        self._check_workshop_quote_enabled()
        # Si a alguna pieza le falta descripción o fotos, en lugar de un error se abre la ventana
        # para completarla ahí mismo.
        incomplete = self._workshop_incomplete()
        if incomplete:
            return incomplete[0].action_open_capture()
        drafts = self.workshop_request_ids.filtered(lambda r: r.state == 'draft')
        if not drafts.filtered(lambda r: r.entry_type == 'quote'):
            return True   # ya se mandaron solas al agregarlas
        return drafts.action_send_to_workshop()

    def action_open_client_price(self):
        """Ventana para poner el precio al cliente de las piezas que Taller ya cotizó."""
        self.ensure_one()
        if not self.workshop_quoted_count:
            raise UserError(_('Taller todavía no envía el precio de ninguna pieza.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Precio para mi cliente · %s', self.name),
            'res_model': 'workshop.client.price.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id},
        }

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        """El botón «SdC Taller» (Studio, compra a Taller por Compras) se oculta donde la empresa cotiza
        con «Solicitar cotización a Taller» (Ajustes > Taller). Si no existe, no pasa nada."""
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'form' and arch.xpath("//field[@name='workshop_quote_enabled']"):
            for node in arch.xpath("//header//button[@type='action'][@string='SdC Taller']"):
                node.set('invisible', 'workshop_quote_enabled')
        return arch, view

    def action_open_workshop_capture(self):
        self.ensure_one()
        request = self._workshop_incomplete()[:1] or self.workshop_request_ids.filtered(
            lambda r: r.state == 'draft')[:1]
        if not request:
            raise UserError(_('No hay piezas por completar en esta cotización.'))
        return request.action_open_capture()

    def action_view_workshop_folios(self):
        """La vendedora ve el folio de su pieza, solo para consulta."""
        self.ensure_one()
        folios = self.workshop_folio_ids
        view = self.env.ref('corpdiam_workshop_quote.folio_folio_view_form_readonly')
        action = {'type': 'ir.actions.act_window', 'res_model': 'folio.folio', 'name': _('Folios'),
                  'context': {'create': False}}
        if len(folios) == 1:
            action.update(view_mode='form', res_id=folios.id, views=[(view.id, 'form')])
        else:
            action.update(view_mode='list,form', domain=[('id', 'in', folios.ids)],
                          views=[(False, 'list'), (view.id, 'form')])
        return action

    def action_view_workshop_requests(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'corpdiam_workshop_quote.workshop_quote_request_action_seller')
        action['domain'] = [('sale_order_id', '=', self.id)]
        action['context'] = {}
        if len(self.workshop_request_ids) == 1:
            action.update(view_mode='form', res_id=self.workshop_request_ids.id,
                          views=[(False, 'form')])
        return action

    # ------------------------------------------------------------------ candado y venta
    def _confirmation_error_message(self):
        error = super()._confirmation_error_message()
        if error:
            return error
        direct = self.workshop_request_ids.filtered(lambda r: r.state == 'draft' and r.entry_type == 'direct')
        incomplete = direct.filtered(lambda r: r._get_capture_missing())
        if incomplete:
            return _(
                'Venta directa: a %(pieces)s le falta la descripción para Taller o las fotos.\n\n'
                'Pulsa «Completar descripción y fotos» arriba en la cotización.',
                pieces=', '.join(incomplete.mapped('name')))
        no_price = direct.sale_line_id.filtered(lambda l: l.price_unit <= 0)
        if no_price:
            return _('Venta directa: pon el precio de venta al cliente de %(pieces)s.',
                     pieces=', '.join(no_price.mapped(lambda l: l.product_id.display_name)))
        pending = self.workshop_request_ids.filtered(
            lambda r: r.state == 'requested' or (r.state == 'draft' and r.entry_type == 'quote'))
        if pending:
            return _(
                'Taller todavía no cotiza: %(pieces)s.\n\n'
                'Primero pide el precio con «Solicitar cotización a Taller» y espera a que Taller lo envíe.',
                pieces=', '.join(pending.mapped('name')))
        unpriced = self.sudo().order_line.filtered(lambda l: l.workshop_cost and not l.display_type and l.price_unit <= 0)
        if unpriced:
            return _(
                'Falta el precio para el cliente de: %(pieces)s.\n\n'
                'Taller ya puso su precio (lo que Taller le cobra a la empresa, columna «Precio de Taller»); '
                'pulsa «Poner precio para mi cliente» arriba en la cotización.',
                pieces=', '.join(unpriced.mapped(lambda l: l.product_id.display_name)))
        return False

    def action_confirm(self):
        res = super().action_confirm()
        won = self.filtered(lambda o: o.state == 'sale').workshop_request_ids.filtered(
            lambda r: r.state == 'quoted' or (r.state == 'draft' and r.entry_type == 'direct'))
        if won:
            won._on_sale_confirmed()
        self.filtered(lambda o: o.state == 'sale')._create_service_folios()
        return res

    def _create_service_folios(self):
        """«+ Servicio»: al confirmar la venta, cada servicio tiene su folio (tipo Servicio, sin fecha: la
        pone Taller en el calendario). Solo en empresas que venden (con prefijo), no en la de Taller."""
        Folio = self.env['folio.folio'].sudo()
        for order in self.sudo():
            company = order.company_id
            if not (company.folio_prefix and company.workshop_quote_enabled and company.workshop_service_folio_enabled) \
                    or company.is_workshop_company or order.workshop_source_request_ids:
                continue
            # Un servicio con solicitud a Taller (la reentrada de una pieza) ya va en el folio de esa pieza.
            with_request = order.workshop_request_ids.sale_line_id
            for line in order.order_line.filtered(
                    lambda l: l.product_id.product_tmpl_id.workshop_kind == 'service' and not l.workshop_service_folio_id
                    and l not in with_request):
                folio = Folio.create({
                    'company_id': company.id,
                    'description': line.name,
                    'work_kind': 'service',
                    'service_line_id': line.id,
                })
                line.workshop_service_folio_id = folio
                folio._workshop_refresh_spec_tags()
                body = _('Servicio vendido en %(order)s: folio %(folio)s. Taller le pone fecha en el calendario.',
                         order=order.name, folio=folio.code)
                folio.message_post(body=body)
                order.message_post(body=body)

    # ------------------------------------------------------------------ venta de Taller
    def _workshop_env(self):
        self.ensure_one()
        return self.sudo().with_company(self.company_id).with_context(
            allowed_company_ids=self.company_id.ids, skip_price_validity=True)

    def _workshop_needs_approval(self):
        """Respeta «Solicitar autorización» (sale_confirm_approval) si está instalado."""
        self.ensure_one()
        return bool('approval_state' in self._fields and self._requires_approval()
                    and self.approval_state != 'approved')

    def write(self, vals):
        res = super().write(vals)
        if vals.get('approval_state') == 'approved':
            # El supervisor aprobó la venta de Taller de una pieza con costo cerrado: se confirma
            # sola (y la regla entre empresas crea la compra en la empresa que vendió).
            for order in self.filtered(lambda o: o.state in OPEN_STATES):
                requests = order.sudo().workshop_source_request_ids.filtered(lambda r: r.state == 'closed')
                if requests:
                    order._workshop_env().action_confirm()
                    order._workshop_env()._workshop_after_close_confirm()
                    requests._post_notice(
                        _('Se aprobó y confirmó la venta de Taller %(order)s; la compra queda en %(company)s '
                          'para Administración.', order=order.name, company=requests[0].sudo().company_id.name),
                        requests._workshop_partners() | requests._seller_partners())
        return res

    def _workshop_after_close_confirm(self):
        """Venta de Taller confirmada al cerrar el costo (la factura la agrega el costeo)."""
        return True

    def _action_cancel(self):
        res = super()._action_cancel()
        self.workshop_request_ids._workshop_cancel()
        return res


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    workshop_request_ids = fields.One2many('workshop.quote.request', 'sale_line_id')
    workshop_request_state = fields.Selection(
        related='workshop_request_ids.state', string='Taller')
    workshop_folio_code = fields.Char(string='Folio', compute='_compute_workshop_folio_code')
    workshop_cost = fields.Monetary(
        string='Precio de Taller', readonly=True, copy=False,
        help='Lo que Taller le cobra a la empresa por esta pieza (su oro, mano de obra y utilidad). '
             'Con él la vendedora pone el precio para el cliente.',
        groups='base.group_user,!corpdiam_workshop_quote.group_workshop_hide_costs')
    workshop_service_folio_id = fields.Many2one('folio.folio', string='Folio del servicio', readonly=True, copy=False,
                                                index='btree_not_null')
    workshop_no_project = fields.Boolean(copy=False, help='Venta de Taller creada al autorizar: sin proyecto ni tareas.')

    @api.depends('workshop_request_ids.folio_id.code', 'workshop_service_folio_id.code')
    def _compute_workshop_folio_code(self):
        for line in self:
            folio = line.workshop_request_ids.folio_id[:1] or line.workshop_service_folio_id
            line.workshop_folio_code = folio.sudo().code or False

    def action_open_workshop_capture(self):
        """Botón de la línea: descripción y fotos de esta pieza para Taller."""
        self.ensure_one()
        request = self.workshop_request_ids.filtered(lambda r: r.state == 'draft')[:1]
        if not request:
            raise UserError(_('Esta pieza ya se envió a Taller.'))
        return request.action_open_capture()

    def _timesheet_service_generation(self):
        # Solo existe con Ventas + Proyectos; el avance de estas piezas se sigue en el folio.
        return super(SaleOrderLine, self.filtered(lambda l: not l.workshop_no_project))._timesheet_service_generation()


class SaleOrderLineMargin(models.Model):
    """El costo de la línea (sale_margin) es el precio de Taller: tampoco lo ve quien no ve costos."""
    _inherit = 'sale.order.line'

    purchase_price = fields.Float(groups='base.group_user,!corpdiam_workshop_quote.group_workshop_hide_costs')
    margin = fields.Float(groups='base.group_user,!corpdiam_workshop_quote.group_workshop_hide_costs')
    margin_percent = fields.Float(groups='base.group_user,!corpdiam_workshop_quote.group_workshop_hide_costs')


class SaleOrderMargin(models.Model):
    _inherit = 'sale.order'

    margin = fields.Monetary(groups='base.group_user,!corpdiam_workshop_quote.group_workshop_hide_costs')
    margin_percent = fields.Float(groups='base.group_user,!corpdiam_workshop_quote.group_workshop_hide_costs')
