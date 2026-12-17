# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    workshop_kind = fields.Selection(
        [('fabrication', 'Fabricación'), ('service', 'Servicio')],
        string='Tipo para Taller',
        help='Fabricación: aparece en «+ Fabricación» de la cotización y pide precio a Taller.\n'
             'Servicio: aparece en «+ Servicio».\nVacío: no aparece en ninguno de los dos.')

    workshop_piece_type = fields.Selection(
        [('line', 'De línea (catálogo)'), ('design', 'Diseño / render')],
        string='Tipo de pieza para Taller',
        help='De línea: argollas, solitarios, churumbelas y moldes del catálogo (Mississippi). Vendida '
             'directo pasa solo con la descripción.\nDiseño / render: pieza a la medida (Reforma), '
             'siempre con 3 fotos distintas.')

    @api.model
    def _classify_workshop_piece_type(self):
        """Primera clasificación por nombre: «Molde … SKU» es de línea; «Render» o «Diseño» es
        diseño; las demás fabricaciones, de línea. Un administrador la corrige en cada producto."""
        products = self.with_context(active_test=False).search(
            [('workshop_kind', '=', 'fabrication'), ('workshop_piece_type', '=', False)])
        for product in products:
            name = (product.name or '').lower()
            design = 'molde' not in name and ('render' in name or 'diseño' in name or 'diseno' in name)
            product.workshop_piece_type = 'design' if design else 'line'

    @api.model
    def _classify_workshop_kind(self):
        """Primera clasificación por nombre; un administrador la ajusta en cada producto."""
        base = [('sale_ok', '=', True), ('workshop_kind', '=', False)]
        self.search(base + [('name', 'ilike', 'fabricaci')]).write({'workshop_kind': 'fabrication'})
        self.search(base + ['|', '|', ('name', '=ilike', 'servicio%'), ('name', 'ilike', 'reparaci'),
                            ('categ_id.name', '=ilike', 'servicios')]).write({'workshop_kind': 'service'})
