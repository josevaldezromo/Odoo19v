# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    desk_enabled = fields.Boolean(related='company_id.desk_enabled', readonly=False)
    desk_release_percent = fields.Float(related='company_id.desk_release_percent', readonly=False)
    desk_finance_gate_sync = fields.Boolean(related='company_id.desk_finance_gate_sync', readonly=False)
    desk_purchase_user_id = fields.Many2one(related='company_id.desk_purchase_user_id', readonly=False)
    desk_purchase_partner_id = fields.Many2one(related='company_id.desk_purchase_partner_id', readonly=False)
