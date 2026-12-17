# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import models

# Del Catálogo, piden número de serie y corte para entrar al sobre (melees y joyas no).
KINDS_WITH_CUT = ('diamond_nat', 'diamond_lab', 'gem')


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _workshop_needs_serial_cut(self):
        self.ensure_one()
        template = self.sudo().product_tmpl_id
        if template.is_gem_vault_master and self.env.company.workshop_vault_enabled:
            return template.gem_master_kind in KINDS_WITH_CUT
        return super()._workshop_needs_serial_cut()
