# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_calendar_enabled = fields.Boolean(related='company_id.workshop_calendar_enabled', readonly=False)
    workshop_cap_fabrication = fields.Integer(related='company_id.workshop_cap_fabrication', readonly=False)
    workshop_cap_saturated = fields.Integer(related='company_id.workshop_cap_saturated', readonly=False)
    workshop_cap_service = fields.Integer(related='company_id.workshop_cap_service', readonly=False)
    workshop_lead_days_enabled = fields.Boolean(related='company_id.workshop_lead_days_enabled', readonly=False)
