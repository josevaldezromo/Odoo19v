# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, models

# Menús principales de otros módulos del grupo (Vault, de Raymundo) que no traen ícono propio:
# se les pone uno del mismo estilo que Folios. Si su módulo trae el suyo, se respeta.
GROUP_MENU_ICONS = {
    'corpdiam_gem_vault.menu_corpdiam_gem_vault_root': 'corpdiam_folio,static/description/menus/catalogo.svg',
    'corpdiam_logistics.menu_corpdiam_logistics_root': 'corpdiam_folio,static/description/menus/logistica.svg',
}


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    def _corpdiam_set_group_menu_icons(self):
        for xmlid, icon in GROUP_MENU_ICONS.items():
            menu = self.env.ref(xmlid, raise_if_not_found=False)
            if menu and not menu.web_icon:
                menu.sudo().web_icon = icon
        return True
