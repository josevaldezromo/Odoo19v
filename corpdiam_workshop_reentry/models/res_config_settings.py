# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_reentry_enabled = fields.Boolean(related='company_id.workshop_reentry_enabled', readonly=False)
