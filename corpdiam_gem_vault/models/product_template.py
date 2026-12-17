from odoo import fields, models

GEM_MASTER_KIND_SELECTION = [
    ("diamond_nat", "Diamante Natural"),
    ("diamond_lab", "Diamante Lab-Grown"),
    ("gem", "Gema Preciosa"),
    ("jewelry", "Joyería Pieza Única"),
    ("melee", "Melee (Quilates)"),
]


class ProductTemplate(models.Model):
    _inherit = "product.template"

    is_gem_vault_master = fields.Boolean(
        string="Producto Maestro Catálogo Gemas (Vault)",
        default=False,
        index=True,
        help="Marca este producto maestro como contenedor de gemas/piezas únicas gestionadas por número de serie/lote con valuación individual.",
    )
    gem_master_kind = fields.Selection(
        GEM_MASTER_KIND_SELECTION,
        string="Familia Vault",
        index=True,
    )
