# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_costing_enabled = fields.Boolean(related='company_id.workshop_costing_enabled', readonly=False)
