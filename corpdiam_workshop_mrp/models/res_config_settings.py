# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_stations_enabled = fields.Boolean(related='company_id.workshop_stations_enabled', readonly=False)
    workshop_weight_photo_required = fields.Boolean(related='company_id.workshop_weight_photo_required',
                                                    readonly=False)
    workshop_render_reminder = fields.Boolean(related='company_id.workshop_render_reminder', readonly=False)
