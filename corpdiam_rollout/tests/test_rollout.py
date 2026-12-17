# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestRollout(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Empresa piloto'})
        cls.other = cls.env['res.company'].create({'name': 'Otra empresa'})
        action = cls.env['ir.actions.client'].create({'name': 'Pantalla de prueba', 'tag': 'corpdiam_rollout_test'})
        cls.menu = cls.env['ir.ui.menu'].create({'name': 'Pantalla de prueba',
                                                 'action': 'ir.actions.client,%d' % action.id})
        cls.feature = cls.env['corpdiam.feature'].create({
            'name': 'Prueba', 'code': 'test_rollout', 'extra_menu_ids': [(6, 0, cls.menu.ids)]})

        def user(login):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': cls.company.id,
                'company_ids': [(6, 0, (cls.company | cls.other).ids)],
                'group_ids': [(6, 0, cls.env.ref('base.group_user').ids)]})
        cls.ana = user('ana_piloto')
        cls.bety = user('bety_piloto')

    def _visible(self, user, company=None):
        return self.env['ir.ui.menu'].with_user(user).with_company(company or self.company)._visible_menu_ids()

    def test_without_line_nothing_changes(self):
        self.assertIn(self.menu.id, self._visible(self.ana))
        self.assertTrue(self.ana._corpdiam_feature_on('test_rollout', self.company))
        self.assertTrue(self.ana._corpdiam_feature_on('codigo_que_no_existe', self.company))

    def test_modes(self):
        line = self.env['corpdiam.feature.company'].create({
            'feature_id': self.feature.id, 'company_id': self.company.id, 'mode': 'off'})
        self.assertNotIn(self.menu.id, self._visible(self.ana))
        self.assertIn(self.menu.id, self._visible(self.ana, self.other), 'la otra empresa sigue como hoy')
        self.assertFalse(self.ana._corpdiam_feature_on('test_rollout', self.company))
        line.write({'mode': 'pilot', 'user_ids': [(6, 0, self.ana.ids)]})
        self.assertIn(self.menu.id, self._visible(self.ana))
        self.assertNotIn(self.menu.id, self._visible(self.bety))
        self.assertTrue(self.ana._corpdiam_feature_on('test_rollout', self.company))
        self.assertFalse(self.bety._corpdiam_feature_on('test_rollout', self.company))
        line.mode = 'all'
        self.assertIn(self.menu.id, self._visible(self.bety))

    def test_company_only_feature_has_no_pilot(self):
        self.feature.allow_pilot = False
        with self.assertRaises(ValidationError):
            self.env['corpdiam.feature.company'].create({
                'feature_id': self.feature.id, 'company_id': self.company.id, 'mode': 'pilot'})

    def test_fill_companies_keeps_today(self):
        self.feature.action_fill_companies()
        lines = self.feature.line_ids
        self.assertIn(self.company, lines.company_id)
        self.assertEqual(set(lines.mapped('mode')), {'all'}, 'sin interruptor: encendida para todas, como hoy')
        self.assertIn(self.menu.id, self._visible(self.ana))

    def test_catalog_menus_resolve(self):
        for feature in self.env['corpdiam.feature'].search([]).filtered('module_installed'):
            if feature.menu_xmlids:
                self.assertTrue(feature._resolve_menus(), feature.code)
