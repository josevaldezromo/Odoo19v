# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestProductArea(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Empresa productos prueba'})
        cls.user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Persona productos', 'login': 'product_area_u',
            'company_id': cls.company.id, 'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])]})
        cls.other = cls.user.copy({'login': 'product_area_u2', 'name': 'Otra persona'})
        cls.taller_fab = cls.env.ref('corpdiam_product_area.categ_taller_fabrication')
        cls.p_taller = cls.env['product.template'].create({'name': 'Prueba área Taller', 'categ_id': cls.taller_fab.id})
        cls.p_shop = cls.env['product.template'].create({'name': 'Prueba área Tienda'})
        cls.p_nocat = cls.env['product.template'].create({'name': 'Prueba área sin categoría', 'categ_id': False})
        cls.action = cls.env.ref('product.product_template_action_all')

    def _domain(self, user):
        action = self.action.with_user(user).with_company(self.company)._get_action_dict()
        return action.get('domain')

    def _visible(self, user):
        from odoo.tools.safe_eval import safe_eval
        domain = self._domain(user)
        domain = safe_eval(domain) if isinstance(domain, str) else (domain or [])
        names = self.env['product.template'].search(
            domain + [('name', 'like', 'Prueba área')]).mapped('name')
        return set(names)

    def test_tree_and_children(self):
        hidden = self.env['product.category']._cd_taller_category_ids()
        root = self.env.ref('corpdiam_product_area.categ_taller')
        self.assertIn(root.id, hidden)
        self.assertIn(self.taller_fab.id, hidden, 'lo que cuelga de Taller también es de Taller')
        self.assertNotIn(self.env['product.category'].create({'name': 'Tienda prueba'}).id, hidden)

    def test_switch_and_pilot(self):
        everything = {'Prueba área Taller', 'Prueba área Tienda', 'Prueba área sin categoría'}
        self.assertEqual(self._visible(self.user), everything, 'apagado: la lista se ve como siempre')
        self.company.product_area_enabled = True
        self.assertEqual(self._visible(self.user), everything - {'Prueba área Taller'},
                         'encendido: Taller no sale; lo que no tiene categoría sí')
        line = self.env['corpdiam.feature.company'].create({
            'feature_id': self.env.ref('corpdiam_product_area.feature_product_area').id,
            'company_id': self.company.id, 'mode': 'pilot', 'user_ids': [(6, 0, self.user.ids)]})
        self.assertNotIn('Prueba área Taller', self._visible(self.user))
        self.assertIn('Prueba área Taller', self._visible(self.other), 'en piloto, las demás ven todo')
        line.mode = 'off'
        self.assertIn('Prueba área Taller', self._visible(self.user))

    def test_other_actions_untouched(self):
        self.company.product_area_enabled = True
        action = self.env.ref('product.product_variant_action').with_user(self.user).with_company(
            self.company)._get_action_dict()
        self.assertNotIn('categ_id', str(action.get('domain') or ''))

    def test_existing_domain_is_kept(self):
        self.company.product_area_enabled = True
        action = self.env.ref('stock.action_product_stock_view', raise_if_not_found=False)
        if not action:
            self.skipTest('sin Inventario')
        domain = action.with_user(self.user).with_company(self.company)._get_action_dict()['domain']
        self.assertIn('is_storable', domain)
        self.assertIn("'categ_id', 'not in'", domain)

    def test_classify(self):
        if 'workshop_kind' not in self.env['product.template']._fields:
            self.skipTest('sin corpdiam_workshop_quote')
        fab = self.env['product.template'].create({'name': 'Fab prueba área', 'workshop_kind': 'fabrication',
                                                   'type': 'service'})
        srv = self.env['product.template'].create({'name': 'Srv prueba área', 'workshop_kind': 'service',
                                                   'type': 'service'})
        self.env['product.template']._cd_classify_taller_products()
        self.assertEqual(fab.categ_id, self.taller_fab)
        self.assertEqual(srv.categ_id, self.env.ref('corpdiam_product_area.categ_taller_service'))
        # Lo ya acomodado en Taller no se mueve.
        fab.categ_id = self.env.ref('corpdiam_product_area.categ_taller_line')
        self.env['product.template']._cd_classify_taller_products()
        self.assertEqual(fab.categ_id, self.env.ref('corpdiam_product_area.categ_taller_line'))
