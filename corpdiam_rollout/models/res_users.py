# Desarrollado por Carolina Ruiz (Corpdiam).
import json

from odoo import api, fields, models

ALWAYS_FOR_ADMINS = 'base.menu_administration'


class ResUsers(models.Model):
    _inherit = 'res.users'

    home_app_ids = fields.Many2many(
        'ir.ui.menu', 'res_users_home_app_rel', 'user_id', 'menu_id', string='Apps en su inicio',
        domain=[('parent_id', '=', False)],
        help='Las apps que esta persona ve en su pantalla de inicio, primero y en este orden. Vacío: ve todas las '
             'que le dan sus permisos. Solo cambia su inicio; no quita permisos ni afecta a nadie más.')
    home_hide_others = fields.Boolean(
        string='Esconder las demás apps', default=True,
        help='Encendido: solo ve las apps elegidas. Apagado: las elegidas van primero y las demás después.')

    def _corpdiam_feature_on(self, code, company=None):
        """¿La función está encendida para esta persona en la empresa (la activa si no se da)?"""
        self.ensure_one()
        return self.env['corpdiam.feature']._is_on(code, company or self.env.company, self)

    def _home_hidden_menu_ids(self):
        """Apps que no eligió (y todo lo que cuelga de ellas), si su inicio está acotado."""
        self.ensure_one()
        user = self.sudo()
        if not (user.home_app_ids and user.home_hide_others):
            return frozenset()
        Menu = self.env['ir.ui.menu'].sudo()
        keep = user.home_app_ids
        if user.has_group('base.group_system'):
            keep |= self.env.ref(ALWAYS_FOR_ADMINS, raise_if_not_found=False) or Menu
        others = Menu.search([('parent_id', '=', False), ('id', 'not in', keep.ids)])
        return frozenset(Menu.search([('id', 'child_of', others.ids)]).ids) if others else frozenset()

    def _home_sync_order(self):
        """Las apps elegidas van primero en el inicio (la persona luego las puede arrastrar a su gusto)."""
        for user in self.filtered('home_app_ids'):
            xmlids = [xid for xid in user.home_app_ids.sorted(lambda m: (m.sequence, m.id)).get_external_id().values()
                      if xid]
            settings = self.env['res.users.settings'].sudo()._find_or_create_for_user(user)
            if 'homemenu_config' in settings._fields:
                settings.homemenu_config = json.dumps(xmlids)

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        users._home_sync_order()
        return users

    def write(self, vals):
        res = super().write(vals)
        if 'home_app_ids' in vals:
            self._home_sync_order()
        return res
