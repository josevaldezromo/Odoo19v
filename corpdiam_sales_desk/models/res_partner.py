# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.fields import Domain

from .phone import looks_like_phone, phone_digits
from .sale_order import desk_schedule_activity


class ResPartner(models.Model):
    _inherit = 'res.partner'

    desk_phone_digits = fields.Char(
        string='Teléfono (solo dígitos)', compute='_compute_desk_phone_digits', store=True, index='trigram',
        help='El teléfono sin +52, espacios ni guiones: así se encuentra la clienta escriba como escriba el número.')
    desk_channel_id = fields.Many2one('crm.mkt.option', string='Canal', domain=[('kind', '=', 'channel')],
                                      tracking=True)
    desk_piece_id = fields.Many2one('crm.mkt.option', string='Pieza de interés', domain=[('kind', '=', 'piece')],
                                    tracking=True)
    desk_referred_by_id = fields.Many2one('res.partner', string='Referido por', tracking=True)
    desk_instagram = fields.Char(string='Instagram', help='Usuario de Instagram, sin @.')
    desk_identifier = fields.Char(string='Identificador', help='El identificador que traía en HubSpot.')
    desk_hubspot_id = fields.Char(string='ID de HubSpot', copy=False, index=True,
                                  help='Para que la importación de HubSpot no duplique clientes al volver a correrla.')
    desk_sale_count = fields.Integer(string='Ventas', compute='_compute_desk_sales')
    desk_sale_total = fields.Monetary(string='Total vendido', compute='_compute_desk_sales',
                                      currency_field='desk_currency_id')
    desk_currency_id = fields.Many2one('res.currency', compute='_compute_desk_sales')
    desk_last_sale_date = fields.Datetime(string='Última venta', compute='_compute_desk_sales')
    desk_is_manager = fields.Boolean(compute='_compute_desk_is_manager')
    desk_payment_ids = fields.One2many('sales.desk.payment', 'partner_id', string='Sus pagos')
    desk_payment_count = fields.Integer(string='Pagos', compute='_compute_desk_payment_count')
    desk_sale_ids = fields.One2many('sale.order', 'partner_id', string='Sus ventas',
                                    domain=[('state', '!=', 'cancel')])

    @api.depends('phone')
    def _compute_desk_phone_digits(self):
        for partner in self:
            partner.desk_phone_digits = phone_digits(partner.phone) or False

    @api.model
    def _search_display_name(self, operator, value):
        """También por teléfono, con o sin +52, espacios o guiones (en cualquier buscador de contactos)."""
        domain = super()._search_display_name(operator, value)
        if operator in ('ilike', 'like', '=ilike', '=like', '=') and isinstance(value, str) and looks_like_phone(value):
            domain = Domain.OR([domain, [('desk_phone_digits', 'ilike', phone_digits(value))]])
        return domain

    def _compute_desk_sales(self):
        Order = self.env['sale.order']
        groups = {partner: (count, total, last) for partner, count, total, last in Order._read_group(
            [('partner_id', 'in', self.ids), ('state', '=', 'sale')], ['partner_id'],
            ['__count', 'amount_total:sum', 'date_order:max'])}
        for partner in self:
            count, total, last = groups.get(partner, (0, 0.0, False))
            partner.desk_sale_count = count
            partner.desk_sale_total = total
            partner.desk_last_sale_date = last
            partner.desk_currency_id = self.env.company.currency_id

    def _compute_desk_payment_count(self):
        for partner in self:
            partner.desk_payment_count = len(partner.desk_payment_ids)

    def action_desk_schedule_activity(self):
        return desk_schedule_activity(self)

    def action_desk_sales(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.sale_order_action_desk')
        action.update(name=_('Ventas de %s', self.name), domain=[('partner_id', '=', self.id)],
                      context={'default_partner_id': self.id, 'search_default_group_month': 1})
        return action

    def action_desk_new_sale(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.action_desk_quick_sale')
        action['context'] = {'default_partner_id': self.id}
        return action

    @api.model
    def _desk_clients_domain(self):
        """Cada vendedora ve sus clientes; la asistente, los de sus vendedoras; la gerente comercial, todos."""
        scope = self.env['res.users']._desk_seller_scope()
        if scope is None:
            # Gerente: los clientes de las vendedoras de sus empresas (y los sin vendedora que compraron ahí).
            return ['|', ('user_id', 'in', self.env['res.users']._desk_company_users().ids),
                    '&', ('user_id', '=', False), ('sale_order_ids.company_id', 'in', self.env.companies.ids)]
        return [('user_id', 'in', scope.ids)]

    @api.depends_context('uid')
    def _compute_desk_is_manager(self):
        manager = self.env['res.users']._desk_seller_scope() is None
        for partner in self:
            partner.desk_is_manager = manager

    @api.model
    def action_desk_my_clients(self):
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.res_partner_action_desk_clients')
        action['domain'] = self._desk_clients_domain()
        return action

    # La pantalla «Clientes» (acción normal, para que tenga vista previa lateral y se pueda recargar) se filtra aquí,
    # según quién la abre: el filtro no depende del enlace ni de la URL.
    @api.model
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        if self.env.context.get('desk_clients_scope'):
            domain = Domain.AND([domain or [], self._desk_clients_domain()])
        return super().web_search_read(domain, specification, offset=offset, limit=limit, order=order,
                                       count_limit=count_limit)

    @api.model
    def web_read_group(self, domain, groupby, *args, **kwargs):
        if self.env.context.get('desk_clients_scope'):
            domain = Domain.AND([domain or [], self._desk_clients_domain()])
        return super().web_read_group(domain, groupby, *args, **kwargs)
