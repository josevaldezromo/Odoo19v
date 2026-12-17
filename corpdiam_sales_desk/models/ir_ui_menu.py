# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, models

# Apps que la vendedora ya no usa: todo lo hace en «Mis ventas». Las ventas siguen siendo órdenes de venta normales;
# gerentes, Finanzas, Compras y Marketing siguen viendo estas apps.
HIDDEN_FOR_SELLERS = ('sale.sale_menu_root', 'crm.crm_menu_root')
SEES_STANDARD_APPS = ('sales_team.group_sale_salesman_all_leads', 'base.group_system',
                      'corpdiam_crm_marketing.group_crm_mkt_user')


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    def _desk_hide_standard_apps(self):
        user = self.env.user
        return (user._corpdiam_feature_on('sales_desk') and user.has_group('sales_team.group_sale_salesman')
                and not any(user.has_group(group) for group in SEES_STANDARD_APPS))

    def _visible_menu_ids(self, debug=False):
        visible = super()._visible_menu_ids(debug)
        if self._desk_hide_standard_apps():
            hidden = {self.env['ir.model.data']._xmlid_to_res_id(xmlid, raise_if_not_found=False)
                      for xmlid in HIDDEN_FOR_SELLERS}
            visible = frozenset(visible) - hidden
        return visible
