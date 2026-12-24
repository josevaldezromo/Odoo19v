# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_quote_enabled = fields.Boolean(related='company_id.workshop_quote_enabled', readonly=False)
    workshop_buffer_days = fields.Integer(related='company_id.workshop_buffer_days', readonly=False)
    workshop_buffer_skip_sunday = fields.Boolean(related='company_id.workshop_buffer_skip_sunday', readonly=False)
    workshop_express_line_days = fields.Integer(related='company_id.workshop_express_line_days', readonly=False)
    workshop_express_design_days = fields.Integer(related='company_id.workshop_express_design_days', readonly=False)
    workshop_line_direct_no_photos = fields.Boolean(related='company_id.workshop_line_direct_no_photos',
                                                    readonly=False)
    workshop_service_folio_enabled = fields.Boolean(related='company_id.workshop_service_folio_enabled',
                                                    readonly=False)
    workshop_material_review_enabled = fields.Boolean(related='company_id.workshop_material_review_enabled',
                                                      readonly=False)
    workshop_sibling_folio_enabled = fields.Boolean(related='company_id.workshop_sibling_folio_enabled',
                                                    readonly=False)
    workshop_quote_number_enabled = fields.Boolean(related='company_id.workshop_quote_number_enabled',
                                                   readonly=False)
    workshop_quote_prefix = fields.Char(related='company_id.workshop_quote_prefix', readonly=False)
    workshop_quote_next_number = fields.Integer(related='company_id.workshop_quote_next_number', readonly=False)
