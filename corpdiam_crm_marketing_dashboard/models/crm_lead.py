# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models

from .mkt_option import ORIGINS

MANAGER = 'corpdiam_crm_marketing.group_crm_mkt_manager'


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    mkt_entry_date = fields.Date(
        string='Fecha de entrada', compute='_compute_mkt_entry_date', store=True, readonly=False, index=True,
        help='Cuándo llegó el contacto. Sale de la fecha de creación; se corrige en los importados de HubSpot.')
    mkt_plaza_id = fields.Many2one('crm.mkt.option', string='Plaza', tracking=True, ondelete='restrict',
                                   domain=[('kind', '=', 'plaza')], help='Ciudad o estado del cliente.')
    mkt_hubspot_id = fields.Char(string='ID de HubSpot', index='btree_not_null', copy=False)
    mkt_origin = fields.Selection(
        ORIGINS + [('unknown', 'Sin clasificar')], string='Origen', compute='_compute_mkt_dashboard_fields',
        store=True, index=True,
        help='Del tipo de lead; si no hay, del canal (IG pautado → Pautado); si tampoco, sin clasificar.')
    mkt_won = fields.Boolean(string='Marcado cerrado', compute='_compute_mkt_dashboard_fields', store=True,
                             help='El estado del lead cuenta como cierre (Cerrado, Ganado…).')
    mkt_lost = fields.Boolean(string='Marcado perdido', compute='_compute_mkt_dashboard_fields', store=True)
    mkt_sale_amount = fields.Monetary(
        string='Monto reportado', currency_field='company_currency', groups=MANAGER, tracking=True,
        help='Venta que no está en Odoo (p. ej. capturada en HubSpot o en LEADS CDMX). Si el lead tiene '
             'ventas confirmadas en Odoo, se usa ese ticket.')
    mkt_amount = fields.Monetary(
        string='Monto conciliado', currency_field='company_currency', groups=MANAGER,
        compute='_compute_mkt_amount', store=True,
        help='Ticket de las ventas confirmadas en Odoo; si no hay, el monto reportado.')

    @api.depends('create_date')
    def _compute_mkt_entry_date(self):
        for lead in self:
            if not lead.mkt_entry_date:
                lead.mkt_entry_date = (lead.create_date or fields.Datetime.now()).date()

    @api.depends('mkt_lead_type_id.mkt_origin', 'mkt_channel_id.mkt_origin', 'mkt_status_id.mkt_bucket')
    def _compute_mkt_dashboard_fields(self):
        for lead in self:
            lead.mkt_origin = lead.mkt_lead_type_id.mkt_origin or lead.mkt_channel_id.mkt_origin or 'unknown'
            bucket = lead.mkt_status_id.mkt_bucket
            lead.mkt_won = bucket == 'won'
            lead.mkt_lost = bucket == 'lost'

    @api.depends('mkt_ticket', 'mkt_sale_amount')
    def _compute_mkt_amount(self):
        for lead in self:
            lead.mkt_amount = lead.mkt_ticket or lead.mkt_sale_amount
