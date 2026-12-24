# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    folio_min_description_length = fields.Integer(related='company_id.folio_min_description_length', readonly=False)
    folio_board_delivered_days = fields.Integer(related='company_id.folio_board_delivered_days', readonly=False)
    folio_marks_enabled = fields.Boolean(related='company_id.folio_marks_enabled', readonly=False)
    folio_board_buttons_enabled = fields.Boolean(related='company_id.folio_board_buttons_enabled', readonly=False)
    folio_board_label = fields.Char(related='company_id.folio_board_label', readonly=False)
    folio_catalog_curated = fields.Boolean(related='company_id.folio_catalog_curated', readonly=False)
