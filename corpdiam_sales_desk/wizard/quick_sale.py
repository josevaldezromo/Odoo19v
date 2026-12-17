# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from ..models.payment import METHODS
from ..models.phone import phone_digits
from ..models.sale_order import ORDER_TYPES, WORKSHOP_TYPES


def _partner_domain(self):
    scope = self.env['res.users']._desk_seller_scope()
    return [('is_company', '=', False)] if scope is None else [('user_id', 'in', scope.ids)]


def _seller_domain(self):
    scope = self.env['res.users']._desk_seller_scope()
    if scope is None:
        return [('id', 'in', self.env['res.users']._desk_company_users().ids)]
    return [('id', 'in', scope.ids)]


class SalesDeskQuickSale(models.TransientModel):
    """«Nueva venta»: una sola pantalla, de arriba abajo. Cliente → pieza → tipo de pedido → nota → pago → Guardar."""
    _name = 'sales.desk.quick.sale'
    _description = 'Nueva venta (rápida)'

    mode = fields.Selection([('sale', 'Vender'), ('quote', 'Cotizar')], string='¿Qué quieres hacer?', required=True,
                            default='sale')
    lead_id = fields.Many2one('crm.lead', string='Prospecto', help='El prospecto que pasó Marketing (si viene de ahí).')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    # 1. Cliente
    phone_search = fields.Char(string='Teléfono de la clienta', help='Con o sin +52, espacios o guiones.')
    partner_id = fields.Many2one('res.partner', string='Clienta', domain=_partner_domain)
    phone_hint = fields.Char(compute='_compute_phone_hint')
    new_name = fields.Char(string='Nombre completo')
    new_email = fields.Char(string='Correo')
    new_channel_id = fields.Many2one('crm.mkt.option', string='Canal', domain=[('kind', '=', 'channel')])
    new_instagram = fields.Char(string='Instagram')
    seller_id = fields.Many2one('res.users', string='Vendedora', required=True, domain=_seller_domain,
                                default=lambda self: self.env.user)
    # 2. Venta
    order_type = fields.Selection(ORDER_TYPES, string='Tipo de pedido', required=True, default='inventory')
    piece_id = fields.Many2one('crm.mkt.option', string='Pieza de interés', domain=[('kind', '=', 'piece')])
    folio_id = fields.Many2one('folio.folio', string='Número de folio', help='Si la pieza ya tiene folio (stock).')
    sale_type_id = fields.Many2one('crm.mkt.option', string='Tipo de venta', domain=[('kind', '=', 'sale_type')])
    line_ids = fields.One2many('sales.desk.quick.sale.line', 'wizard_id', string='Piezas')
    promise_days = fields.Integer(string='Días prometidos', help='Desde que se libera el pago.')
    note = fields.Text(string='Nota interna')
    # 3. Pago
    pay_amount = fields.Monetary(string='Pago recibido')
    pay_method = fields.Selection(METHODS, string='Forma de pago', default='transfer')
    pay_proof = fields.Binary(string='Comprobante (foto o PDF)')
    pay_proof_name = fields.Char()
    total = fields.Monetary(string='Total', compute='_compute_total')

    @api.depends('line_ids.subtotal')
    def _compute_total(self):
        for wizard in self:
            wizard.total = sum(wizard.line_ids.mapped('subtotal'))

    @api.depends('phone_search', 'partner_id')
    def _compute_phone_hint(self):
        for wizard in self:
            digits = phone_digits(wizard.phone_search)
            if wizard.partner_id or len(digits) < 10:
                wizard.phone_hint = False
                continue
            other = self.env['res.partner'].sudo().search([('desk_phone_digits', '=', digits)], limit=1)
            wizard.phone_hint = (_('Ese teléfono ya es de %(client)s (clienta de %(seller)s).', client=other.name,
                                   seller=other.user_id.name or _('nadie')) if other else
                                 _('Clienta nueva: escribe su nombre abajo.'))

    @api.onchange('lead_id')
    def _onchange_lead_id(self):
        lead = self.lead_id
        if not lead:
            return
        if lead.partner_id:
            self.partner_id = lead.partner_id
        self.phone_search = self.phone_search or lead.phone
        self.new_name = self.new_name or lead.contact_name or lead.partner_name or lead.name
        self.new_email = self.new_email or lead.email_from
        self.new_channel_id = self.new_channel_id or lead.mkt_channel_id
        self.piece_id = self.piece_id or lead.mkt_piece_id

    @api.onchange('phone_search')
    def _onchange_phone_search(self):
        digits = phone_digits(self.phone_search)
        if len(digits) >= 10:
            found = self.env['res.partner'].search(_partner_domain(self) + [('desk_phone_digits', '=', digits)], limit=1)
            if found:
                self.partner_id = found

    @api.onchange('partner_id')
    def _onchange_partner(self):
        if self.partner_id:
            if self.partner_id.desk_piece_id and not self.piece_id:
                self.piece_id = self.partner_id.desk_piece_id
            if self.partner_id.user_id and self.partner_id.user_id in self.env['res.users'].search(_seller_domain(self)):
                self.seller_id = self.partner_id.user_id

    def _get_partner(self):
        """La clienta elegida o una nueva (sin duplicar por teléfono ni correo)."""
        self.ensure_one()
        if self.partner_id:
            return self.partner_id
        digits = phone_digits(self.phone_search)
        if len(digits) >= 10:
            mine = self.env['res.partner'].search(_partner_domain(self) + [('desk_phone_digits', '=', digits)], limit=1)
            if mine:
                return mine
        if not (self.new_name or '').strip():
            raise UserError(_('Busca a la clienta por teléfono o escribe su nombre para darla de alta.'))
        if len(digits) < 10:
            raise UserError(_('Escribe el teléfono de la clienta (10 dígitos) para darla de alta.'))
        Partner = self.env['res.partner'].sudo()
        same = Partner.search([('desk_phone_digits', '=', digits)], limit=1)
        if not same and self.new_email:
            same = Partner.search([('email', '=ilike', self.new_email.strip())], limit=1)
        if same:
            if same.user_id and same.user_id != self.seller_id:
                raise UserError(_('%(client)s ya es clienta de %(seller)s. Pídele a la gerente comercial que la reasigne '
                                  'si te toca a ti.', client=same.name, seller=same.user_id.name))
            return same.with_env(self.env)
        return Partner.create({
            'name': self.new_name.strip(), 'phone': self.phone_search, 'email': (self.new_email or '').strip() or False,
            'desk_channel_id': self.new_channel_id.id, 'desk_piece_id': self.piece_id.id,
            'desk_instagram': (self.new_instagram or '').strip().lstrip('@') or False, 'user_id': self.seller_id.id,
            'company_id': False,
        }).with_env(self.env)

    @api.model
    def default_get(self, fields_list):
        # Aviso al abrir, no después de llenar todo.
        if not self.env.company.desk_enabled:
            raise UserError(_('«Mis ventas» está apagado para %s. Enciéndelo en Ajustes > Ventas > Mis ventas.',
                              self.env.company.name))
        if not self.env.user._corpdiam_feature_on('sales_desk'):
            raise UserError(_('«Mis ventas» está en piloto en %s y todavía no estás en él (Ajustes > Funciones Corpdiam).',
                              self.env.company.name))
        return super().default_get(fields_list)

    def action_save(self):
        self.ensure_one()
        company = self.company_id
        if not company.desk_enabled:
            raise UserError(_('«Mis ventas» está apagado para %s (Ajustes > Ventas > Mis ventas).', company.name))
        if self.seller_id not in self.env['res.users'].search(_seller_domain(self)):
            raise UserError(_('No puedes registrar ventas a nombre de %s.', self.seller_id.name))
        workshop = self.order_type in WORKSHOP_TYPES
        if not workshop and not self.line_ids:
            raise UserError(_('Agrega al menos una pieza.'))
        quote = self.mode == 'quote'
        if quote:
            self.pay_amount = 0
        if self.pay_amount and not self.pay_proof:
            raise UserError(_('Sube el comprobante del pago.'))
        partner = self._get_partner()
        order = self.env['sale.order'].with_company(company).sudo().create({
            'partner_id': partner.id, 'company_id': company.id, 'user_id': self.seller_id.id,
            'desk_order_type': self.order_type, 'desk_piece_id': self.piece_id.id, 'desk_folio_id': self.folio_id.id,
            'desk_sale_type_id': self.sale_type_id.id, 'desk_promise_days': self.promise_days,
            'order_line': [Command.create(line._order_line_vals()) for line in self.line_ids],
            'desk_direct_sale': not quote,
            **({'opportunity_id': self.lead_id.id} if self.lead_id and 'opportunity_id' in self.env['sale.order']._fields
               else {}),
        })
        if self.lead_id and not self.lead_id.partner_id:
            self.lead_id.sudo().partner_id = partner
        if self.note:
            order.message_post(body=Markup('%s<br/>%s') % (_('Nota de la venta:'), self.note),
                               subtype_xmlid='mail.mt_note')
        # Inventario, pedido y seguimiento quedan como venta; Fabricación y Servicio siguen su flujo de Taller.
        if not workshop and not quote:
            order.with_context(skip_price_validity=True).action_confirm()
        if self.pay_amount:
            self.env['sales.desk.payment'].create({
                'order_id': order.id, 'amount': self.pay_amount, 'method': self.pay_method,
                'proof': self.pay_proof, 'proof_name': self.pay_proof_name or _('comprobante')})
        order._desk_refresh_stage()
        order = order.with_env(self.env)
        if workshop:
            return order._open_fabrication_wizard('fabrication' if self.order_type == 'fabrication' else 'service')
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': order.id, 'view_mode': 'form',
                'views': [(self.env.ref('corpdiam_sales_desk.sale_order_view_form_desk').id, 'form')]}


class SalesDeskQuickSaleLine(models.TransientModel):
    _name = 'sales.desk.quick.sale.line'
    _description = 'Pieza de la nueva venta'

    wizard_id = fields.Many2one('sales.desk.quick.sale', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    product_id = fields.Many2one('product.product', string='Pieza', domain=[('sale_ok', '=', True)],
                                 help='Busca por nombre, folio o código.')
    name = fields.Char(string='Descripción')
    quantity = fields.Float(string='Cant.', default=1.0, digits='Product Unit')
    price_unit = fields.Monetary(string='Precio')
    subtotal = fields.Monetary(string='Subtotal', compute='_compute_subtotal')

    @api.depends('quantity', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.quantity * line.price_unit

    @api.onchange('product_id')
    def _onchange_product(self):
        if self.product_id:
            self.name = self.product_id.get_product_multiline_description_sale() or self.product_id.display_name
            self.price_unit = self.product_id.lst_price

    def _order_line_vals(self):
        self.ensure_one()
        if not self.product_id:
            raise UserError(_('Elige la pieza de cada renglón (búscala por nombre o folio).'))
        return {'product_id': self.product_id.id, 'name': self.name or self.product_id.display_name,
                'product_uom_qty': self.quantity or 1.0, 'price_unit': self.price_unit}
