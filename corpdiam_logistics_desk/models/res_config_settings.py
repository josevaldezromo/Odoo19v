# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    logistics_handoff_enabled = fields.Boolean(related='company_id.logistics_handoff_enabled', readonly=False)
    logistics_envelope_days = fields.Integer(related='company_id.logistics_envelope_days', readonly=False)
    logistics_commission_needs_envelope = fields.Boolean(related='company_id.logistics_commission_needs_envelope',
                                                         readonly=False)
    logistics_receipts_enabled = fields.Boolean(related='company_id.logistics_receipts_enabled', readonly=False)
    logistics_corpdiam_company_id = fields.Many2one(related='company_id.logistics_corpdiam_company_id',
                                                    readonly=False)
    logistics_melee_enabled = fields.Boolean(related='company_id.logistics_melee_enabled', readonly=False)
    logistics_restock_enabled = fields.Boolean(related='company_id.logistics_restock_enabled', readonly=False)
    logistics_top_n = fields.Integer(related='company_id.logistics_top_n', readonly=False)

    def set_values(self):
        super().set_values()
        # Al encenderlas se crean (una sola vez) las ubicaciones y operaciones que necesitan.
        company = self.company_id
        if company.logistics_receipts_enabled:
            company._logistics_receipts_setup()
        if company.logistics_melee_enabled:
            company._logistics_melee_setup()
