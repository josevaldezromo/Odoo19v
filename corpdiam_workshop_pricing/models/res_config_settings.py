# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_price_sheet_enabled = fields.Boolean(related='company_id.workshop_price_sheet_enabled', readonly=False)
    workshop_gold_price = fields.Float(related='company_id.workshop_gold_price', readonly=False)
    workshop_gold_price_date = fields.Date(related='company_id.workshop_gold_price_date', readonly=False)
    workshop_quote_delivery_time = fields.Char(related='company_id.workshop_quote_delivery_time', readonly=False)
    workshop_quote_policy = fields.Text(related='company_id.workshop_quote_policy', readonly=False)
    workshop_quote_validity = fields.Text(related='company_id.workshop_quote_validity', readonly=False)
    workshop_history_print_enabled = fields.Boolean(related='company_id.workshop_history_print_enabled', readonly=False)
    workshop_external_quote_enabled = fields.Boolean(related='company_id.workshop_external_quote_enabled',
                                                     readonly=False)
