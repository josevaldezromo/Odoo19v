# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    crm_mkt_enabled = fields.Boolean(
        string='Marketing en CRM', default=True,
        help='Budget, clasificación, canal, tipo, pieza de interés y estado del lead en el CRM de esta empresa.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    crm_mkt_enabled = fields.Boolean(related='company_id.crm_mkt_enabled', readonly=False)
