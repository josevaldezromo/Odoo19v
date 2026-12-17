# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class CrmMktOption(models.Model):
    """«Tipo de venta» es otra lista de Marketing (se agregan opciones sin programar)."""
    _inherit = 'crm.mkt.option'

    kind = fields.Selection(selection_add=[('sale_type', 'Tipo de venta')],
                            ondelete={'sale_type': 'cascade'})
