# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_catalog_rules_enabled = fields.Boolean(related='company_id.workshop_catalog_rules_enabled',
                                                    readonly=False)
