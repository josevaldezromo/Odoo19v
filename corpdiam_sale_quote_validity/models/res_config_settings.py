# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    quote_validity_hours = fields.Integer(related='company_id.quote_validity_hours', readonly=False)
    quote_validity_legend = fields.Text(related='company_id.quote_validity_legend', readonly=False)
