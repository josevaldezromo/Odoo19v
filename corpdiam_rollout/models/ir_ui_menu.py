# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import models


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    def _visible_menu_ids(self, debug=False):
        # El padre se guarda en caché por grupos; esto va por empresa activa y persona, así que se filtra encima.
        visible = super()._visible_menu_ids(debug)
        hidden = self.env['corpdiam.feature']._hidden_menu_ids(self.env.user, self.env.company)
        hidden = set(hidden or ()) | self.env.user._home_hidden_menu_ids()
        return frozenset(visible) - hidden if hidden else visible
