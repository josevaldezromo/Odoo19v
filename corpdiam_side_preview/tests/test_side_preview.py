# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestSidePreview(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Vista previa', 'login': 'vista_previa_u',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])]})
        cls.action = cls.env['ir.actions.act_window'].create({'name': 'Contactos prueba', 'res_model': 'res.partner'})

    def test_per_person_and_chosen_screens(self):
        self.assertTrue(self.user.side_preview, 'las personas nuevas la traen encendida')
        # La persona la apaga y la vuelve a encender en sus preferencias (campo que puede escribir ella misma).
        self.user.with_user(self.user).write({'side_preview': False})
        self.assertFalse(self.user.with_user(self.user)._side_preview_session_info()['enabled'])
        self.user.with_user(self.user).write({'side_preview': True})
        settings = self.env['res.config.settings'].create({'side_preview_action_ids': [(6, 0, self.action.ids)]})
        settings.execute()
        info = self.user.with_user(self.user)._side_preview_session_info()
        self.assertTrue(info['enabled'])
        self.assertIn(self.user.company_id.id, info['company_ids'])
        self.assertEqual(info['action_ids'], self.action.ids)
        self.assertEqual(self.env['res.config.settings'].create({}).side_preview_action_ids, self.action)
        # Apagada en la empresa: nadie la ve, aunque la tenga encendida.
        self.user.company_id.side_preview_enabled = False
        info = self.user.with_user(self.user)._side_preview_session_info()
        self.assertFalse(info['enabled'])
        self.assertNotIn(self.user.company_id.id, info['company_ids'], 'el navegador ve la empresa apagada')
        self.assertTrue(info['user_on'])

    def test_all_screens_with_exceptions_and_everyone(self):
        other = self.env['ir.actions.act_window'].create({'name': 'Otra prueba', 'res_model': 'res.partner'})
        settings = self.env['res.config.settings'].create({
            'side_preview_all': True, 'side_preview_excluded_action_ids': [(6, 0, other.ids)]})
        settings.execute()
        info = self.user.with_user(self.user)._side_preview_session_info()
        self.assertTrue(info['all'])
        self.assertEqual(info['excluded_ids'], other.ids)
        self.assertEqual(self.env['res.config.settings'].create({}).side_preview_excluded_action_ids, other)
        # «Encender a todas»: las personas internas que la tenían apagada.
        self.user.side_preview = False
        self.env['res.config.settings'].create({}).action_side_preview_everyone()
        self.assertTrue(self.user.side_preview)

    def test_deleted_screens_are_ignored(self):
        self.env['ir.config_parameter']._side_preview_set_actions(self.action)
        self.action.unlink()
        self.assertEqual(self.env['ir.config_parameter']._side_preview_action_ids(), [])

    def test_views_load(self):
        self.env['res.users'].with_user(self.user).get_views([(self.env.ref('base.view_users_form_simple_modif').id, 'form')])
        self.env['res.config.settings'].get_views([(False, 'form')])
