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

    def test_home_apps_keep_the_chosen_order(self):
        """22-dic (Dra.): las apps van en el orden en que se eligen, no en el de Odoo."""
        Menu = self.env['ir.ui.menu']
        roots = Menu.search([('parent_id', '=', False)], order='sequence desc, id desc', limit=4)
        if len(roots) < 4:
            self.skipTest('pocas apps')
        a, b, c, d = roots
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Orden inicio', 'login': 'orden_inicio_prueba',
            'group_ids': [(6, 0, [self.env.ref('base.group_system').id])],
            'home_app_ids': [(6, 0, [a.id, c.id, b.id])]})
        self.assertEqual(user._home_ordered_apps().ids, [a.id, c.id, b.id])
        user.write({'home_app_ids': [(4, d.id), (3, c.id)]})
        self.assertEqual(user._home_ordered_apps().ids, [a.id, b.id, d.id])
        self.assertEqual(user.home_app_order_text, ' → '.join((a | b | d).mapped('name')))
        settings = self.env['res.users.settings']._find_or_create_for_user(user)
        if 'homemenu_config' in settings._fields:
            ids = self.env['ir.model.data'].search([('model', '=', 'ir.ui.menu'), ('res_id', 'in', (a | b | d).ids)])
            if len(ids) == 3:
                expected = [x for x in (a | b | d).get_external_id().values()]
                self.assertEqual(json.loads(settings.homemenu_config), expected)
