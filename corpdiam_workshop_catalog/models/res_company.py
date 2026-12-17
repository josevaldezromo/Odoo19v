# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_catalog_rules_enabled = fields.Boolean(
        string='Reglas de fabricación en «+ Fabricación»', default=True,
        help='La vendedora ve la revisión del catálogo de Taller mientras elige opciones: lo que bloquea no '
             'deja agregar la pieza; recomendaciones y notas viajan a la solicitud y al folio.')
