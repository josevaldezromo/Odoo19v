# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class WorkshopCostRule(models.Model):
    _inherit = 'workshop.cost.rule'

    applies_to = fields.Selection(
        [('all', 'Piezas nuevas y reentradas'), ('new', 'Solo piezas nuevas'), ('reentry', 'Solo reentradas')],
        string='Aplica a', required=True, default='all')

    def _applies(self, folio, request):
        if self.applies_to == 'new' and request.is_reentry:
            return False
        if self.applies_to == 'reentry' and not request.is_reentry:
            return False
        return super()._applies(folio, request)
