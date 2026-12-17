# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import models


class FolioMaterialBalance(models.Model):
    _inherit = 'folio.material.balance'

    def _stone_label(self, short=False):
        self.ensure_one()
        if self.lot_id and self.company_id.workshop_vault_enabled:
            label = self.env['stock.lot'].sudo().browse(self.lot_id)._workshop_vault_label(short=short)
            if label:
                return label
        return super()._stone_label(short=short)
