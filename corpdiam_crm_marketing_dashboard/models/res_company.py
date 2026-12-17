# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    crm_mkt_dashboard_enabled = fields.Boolean(
        string='Tablero de Marketing y ventas', default=True,
        help='La empresa aparece en el tablero de Marketing (CRM > Marketing > Tablero).')
    crm_mkt_qualified_budget = fields.Monetary(
        string='Budget para contar como calificado', default=35000.0, currency_field='currency_id',
        help='Los contactos con este budget o más cuentan como calificados, salvo que el mes tenga la '
             'cifra del resumen capturada.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    crm_mkt_dashboard_enabled = fields.Boolean(related='company_id.crm_mkt_dashboard_enabled', readonly=False)
    crm_mkt_qualified_budget = fields.Monetary(related='company_id.crm_mkt_qualified_budget', readonly=False)
