# Desarrollado por Carolina Ruiz (Corpdiam).
"""Cotizador de Taller para clientes externos (mayoristas como Lorenza que piden por WhatsApp). Taller elige al
cliente y la pieza con el mismo «+ Fabricación» de las vendedoras; por dentro es una venta de la empresa Taller a ese
cliente, así que la hoja de precio, el número de cotización, el PDF, WhatsApp y el histórico son los de siempre. No
pide fotos ni descripción mínima (Taller captura lo que le mandan) y el precio de Taller es el precio al cliente."""
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

EXTERNAL_CONTEXT = 'workshop_external_quote'


def workshop_company(env):
    return env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    entry_type = fields.Selection(selection_add=[('external', 'Cliente externo')],
                                  ondelete={'external': 'set default'})
    client_partner_id = fields.Many2one(related='sale_order_id.partner_id', string='Cliente')

    def _required_photos(self):
        if self.entry_type == 'external':
            return 0
        return super()._required_photos()

    def action_send_price(self):
        """Cliente externo: el precio de Taller es el precio al cliente; no hay vendedora a quien avisar."""
        external = self.filtered(lambda r: r.entry_type == 'external')
        if not external:
            return super().action_send_price()
        if not self._is_pricer():
            raise UserError(_('Solo Taller envía precios.'))
        for request in external:
            if request.state not in ('requested', 'quoted'):
                raise UserError(_('La cotización %s no está esperando precio.', request.display_name))
            if request.workshop_price <= 0:
                raise UserError(_('Captura el precio de %s.', request.display_name))
            order = request.sale_order_id.sudo()
            if order.state not in ('draft', 'sent'):
                raise UserError(_('La venta %s ya no está abierta.', order.name))
            line_vals = {'workshop_cost': request.workshop_price, 'price_unit': request.workshop_price}
            if 'purchase_price' in request.sale_line_id._fields:
                line_vals['purchase_price'] = request.workshop_price
            request.sale_line_id.sudo().write(line_vals)
            request.write({'state': 'quoted', 'quoted_date': fields.Datetime.now(),
                           'quoted_by': self.env.user.id})
            order.write({'price_start_date': fields.Datetime.now(),
                         'price_override_by': False, 'price_override_date': False})
            order.message_post(body=Markup('%s<br/>%s') % (
                _('Taller cotizó %(piece)s a %(client)s en %(price)s (%(request)s).',
                  piece=request.product_tmpl_id.sudo().name, client=order.partner_id.name,
                  price=request._format_price(), request=request.display_name),
                request.sudo()._price_notice_extra() or ''), author_id=self.env.user.partner_id.id)
        rest = self - external
        return super(WorkshopQuoteRequest, rest).action_send_price() if rest else True

    def action_external_confirm(self):
        """El cliente aceptó: Taller confirma su venta y la pieza sigue el flujo normal (folio, «Autorizar entrada y
        poner fechas», estaciones, entrega y cierre de costo), sin revisión de material: lo maneja Taller directo."""
        self.ensure_one()
        if self.entry_type != 'external':
            raise UserError(_('Esto es solo para cotizaciones a clientes externos.'))
        if not self._can_authorize_entry():
            raise UserError(_('Solo Taller confirma la venta a un cliente externo.'))
        if self.state != 'quoted':
            raise UserError(_('Primero guarda el precio de %s.', self.display_name))
        order = self.sale_order_id.sudo()
        if order.state not in ('draft', 'sent'):
            raise UserError(_('La venta %s ya no está abierta.', order.name))
        # Sin «skip_price_validity»: si el precio ya venció, se recotiza como siempre.
        order.with_company(order.company_id).with_context(
            allowed_company_ids=order.company_id.ids).action_confirm()
        return True

    def _on_sale_confirmed(self):
        """Cliente externo: no hay material de una empresa que revisar; la pieza pasa directo a «Autorizar entrada»."""
        external = self.filtered(lambda r: r.entry_type == 'external')
        rest = self - external
        if rest:
            super(WorkshopQuoteRequest, rest)._on_sale_confirmed()
        if not external:
            return
        external.sudo().write({'state': 'won'})
        external._create_folios()
        for request in external:
            body = _('%(client)s aceptó %(piece)s (venta %(order)s, folio %(folio)s) en %(price)s. Falta «Autorizar '
                     'entrada y poner fechas» (en el folio). Taller la maneja directo: sin revisión de material.',
                     client=request.sudo().client_partner_id.name, piece=request.product_tmpl_id.sudo().name,
                     order=request.sale_order_name, folio=request.folio_id.code, price=request._format_price())
            request._post_notice(body, request._entry_partners())
            request.folio_id.sudo().message_post(body=_(
                '%(client)s aceptó %(piece)s (venta %(order)s). Falta «Autorizar entrada y poner fechas».',
                client=request.sudo().client_partner_id.name, piece=request.product_tmpl_id.sudo().name,
                order=request.sale_order_name))
            request.sale_order_id.sudo().message_post(body=body, author_id=self.env.user.partner_id.id)

    def _workshop_close_body_no_order(self, folio, price):
        self.ensure_one()
        if self.entry_type != 'external':
            return super()._workshop_close_body_no_order(folio, price)
        return _('Taller cerró el costo real de %(piece)s (folio %(folio)s): %(price)s. Se le vendió a %(client)s '
                 'en %(sold)s (venta %(order)s); el cobro es directo de Taller en esa venta.',
                 piece=self.product_tmpl_id.sudo().name, folio=folio.code, price=price,
                 client=self.sudo().client_partner_id.name, sold=self._format_price(), order=self.sale_order_name)

    def _sheet_client_name(self):
        """Para quién es la cotización en el PDF: el cliente externo o la empresa que vende."""
        self.ensure_one()
        if self.entry_type == 'external':
            return self.sudo().sale_order_id.partner_id.name
        return False


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    entry_type = fields.Selection(selection_add=[('external', 'Cliente externo')],
                                  ondelete={'external': 'set null'})

    def _get_capture_missing(self):
        """Cliente externo: Taller captura lo que le mandan; sin mínimo de descripción (las fotos ya no se piden)."""
        missing = super()._get_capture_missing()
        if (self.entry_type == 'external' and missing
                and len((self.description or '').strip()) < self.company_id.sudo().folio_min_description_length):
            missing = missing[1:]   # la descripción siempre es el primer renglón de la lista
        return missing


class WorkshopFabricationWizard(models.TransientModel):
    _inherit = 'workshop.fabrication.wizard'

    def _required_photos(self):
        if self.env.context.get(EXTERNAL_CONTEXT):
            return 0
        return super()._required_photos()

    @api.depends('kind', 'company_id')
    def _compute_description_min(self):
        super()._compute_description_min()
        if self.env.context.get(EXTERNAL_CONTEXT):
            self.description_min = 0

    @api.depends('notes', 'photo_ids', 'kind', 'company_id', 'entry_type', 'piece_type', 'engraving_needed',
                 'engraving_text', 'engraving_font_id', 'engraving_file_ids', 'engraving_reference_ids')
    def _compute_capture_status(self):
        super()._compute_capture_status()
        if not self.env.context.get(EXTERNAL_CONTEXT):
            return
        for wizard in self.filtered(lambda w: w.kind == 'fabrication'):
            # Cliente externo: sin mínimo de descripción ni fotos; solo el grabado, si lo lleva, debe ir completo.
            engraving_ok = not wizard.engraving_needed or bool(
                (wizard.engraving_text or '').strip() and wizard.engraving_font_id and wizard.engraving_file_ids
                and wizard.engraving_reference_ids)
            wizard.capture_ok = engraving_ok
            wizard.capture_status = (_('Lista: queda en «Cotizaciones» para que Taller ponga el precio.')
                                     if engraving_ok else _('Faltan datos del grabado.'))

    def action_add(self):
        if not self.env.context.get(EXTERNAL_CONTEXT):
            return super().action_add()
        before = self.order_id.workshop_request_ids
        super().action_add()
        request = (self.order_id.workshop_request_ids - before)[:1]
        if not request:
            raise UserError(_('No se pudo crear la cotización.'))
        request.sudo().write({'entry_type': 'external', 'state': 'requested',
                              'requested_date': fields.Datetime.now()})
        request._assign_quote_number()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'workshop.quote.request',
            'res_id': request.id,
            'view_mode': 'form',
            'views': [(self.env.ref('corpdiam_workshop_quote.workshop_quote_request_view_form').id, 'form')],
            'target': 'current',
        }


class WorkshopExternalQuote(models.TransientModel):
    _name = 'workshop.external.quote'
    _description = 'Cotizar a un cliente externo'

    partner_id = fields.Many2one('res.partner', string='Cliente', required=True,
                                 help='El cliente externo (por ejemplo, un mayorista). Si no existe, escribe su '
                                      'nombre y elige «Crear».')

    def action_next(self):
        """Abre «+ Fabricación» sobre una venta nueva de Taller al cliente."""
        self.ensure_one()
        if not self.env['workshop.quote.request']._is_pricer():
            raise UserError(_('El cotizador de clientes externos es de Taller.'))
        taller = workshop_company(self.env)
        if not taller:
            raise UserError(_('No hay una empresa marcada como Taller.'))
        if not taller.workshop_external_quote_enabled:
            raise UserError(_('El cotizador para clientes externos está apagado (Ajustes > Taller).'))
        order = self.env['sale.order'].sudo().with_company(taller).create({
            'partner_id': self.partner_id.id,
            'company_id': taller.id,
            'user_id': self.env.uid,
            'origin': _('Cotizador de Taller'),
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Cotizar a %s', self.partner_id.name),
            'res_model': 'workshop.fabrication.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': order.id, 'default_kind': 'fabrication', EXTERNAL_CONTEXT: True,
                        'allowed_company_ids': [taller.id] + [c for c in self.env.companies.ids if c != taller.id]},
        }
