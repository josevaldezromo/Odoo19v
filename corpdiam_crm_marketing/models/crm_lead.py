# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models

MANAGER = 'corpdiam_crm_marketing.group_crm_mkt_manager'


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    mkt_enabled = fields.Boolean(compute='_compute_mkt_enabled')
    mkt_company_color = fields.Integer(compute='_compute_mkt_enabled')
    mkt_budget = fields.Monetary(string='Budget', currency_field='company_currency', tracking=True,
                                 help='Lo que el cliente dice que trae para gastar.')
    mkt_tier_id = fields.Many2one('crm.mkt.tier', string='Clasificación', compute='_compute_mkt_tier_id',
                                  store=True, index=True, tracking=True,
                                  help='Sale sola del budget, según los rangos de CRM > Configuración.')
    mkt_tier_color = fields.Integer(related='mkt_tier_id.color')
    mkt_lead_type_id = fields.Many2one('crm.mkt.option', string='Tipo de lead', tracking=True,
                                       domain=[('kind', '=', 'lead_type')], ondelete='restrict')
    mkt_channel_id = fields.Many2one('crm.mkt.option', string='Canal', tracking=True,
                                     domain=[('kind', '=', 'channel')], ondelete='restrict')
    mkt_piece_id = fields.Many2one('crm.mkt.option', string='Pieza de interés', tracking=True,
                                   domain=[('kind', '=', 'piece')], ondelete='restrict')
    mkt_status_id = fields.Many2one('crm.mkt.option', string='Estado del lead', tracking=True,
                                    domain=[('kind', '=', 'status')], ondelete='restrict')
    mkt_ticket = fields.Monetary(string='Ticket de venta', currency_field='company_currency',
                                 compute='_compute_mkt_ticket', store=True, groups=MANAGER,
                                 help='Total de las ventas confirmadas del lead (lo que vendió la asesora, con IVA).')
    mkt_sale_count = fields.Integer(string='Ventas', compute='_compute_mkt_ticket', store=True, groups=MANAGER)

    def _compute_mkt_enabled(self):
        enabled = self.env.company.crm_mkt_enabled
        for lead in self:
            lead.mkt_enabled = enabled
            # Un color fijo por empresa, para distinguir Bornmine de Didiamant de un vistazo.
            lead.mkt_company_color = (lead.company_id.id % 11) + 1 if lead.company_id else 0

    @api.depends('mkt_budget', 'company_id')
    def _compute_mkt_tier_id(self):
        Tier = self.env['crm.mkt.tier'].sudo()
        for lead in self:
            lead.mkt_tier_id = Tier._tier_for(lead.mkt_budget, lead.company_id or self.env.company)

    @api.depends('order_ids.state', 'order_ids.amount_total', 'order_ids.currency_id', 'company_currency')
    def _compute_mkt_ticket(self):
        for lead in self:
            orders = lead.sudo().order_ids.filtered(lambda o: o.state == 'sale')  # las de cualquier asesora
            currency = lead.company_currency or self.env.company.currency_id
            lead.mkt_ticket = sum(
                o.currency_id._convert(o.amount_total, currency, o.company_id, o.date_order or fields.Date.today())
                for o in orders)
            lead.mkt_sale_count = len(orders)
