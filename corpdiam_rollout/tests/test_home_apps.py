# Desarrollado por Carolina Ruiz (Corpdiam).
import json

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestHomeApps(TransactionCase):

    def test_home_apps_per_person(self):
        Menu = self.env['ir.ui.menu']
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Taller inicio', 'login': 'taller_inicio_prueba',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])]})
        other = user.copy({'login': 'otra_inicio_prueba', 'name': 'Otra inicio'})
        discuss = self.env.ref('mail.menu_root_discuss', raise_if_not_found=False)
        if not discuss:
            self.skipTest('sin Conversaciones')
        before = Menu.with_user(user)._visible_menu_ids()
        roots = Menu.browse(list(before)).filtered(lambda m: not m.parent_id)
        self.assertIn(discuss, roots)
        user.home_app_ids = discuss
        after = Menu.with_user(user)._visible_menu_ids()
        self.assertEqual(Menu.browse(list(after)).filtered(lambda m: not m.parent_id), discuss,
                         'solo ve la app elegida')
        self.assertEqual(Menu.with_user(other)._visible_menu_ids(), before, 'a las demás no les cambia nada')
        settings = self.env['res.users.settings']._find_or_create_for_user(user)
        if 'homemenu_config' in settings._fields:
            self.assertEqual(json.loads(settings.homemenu_config), ['mail.menu_root_discuss'])
        user.home_hide_others = False
        self.assertEqual(Menu.with_user(user)._visible_menu_ids(), before, 'sin esconder: ve todas')
