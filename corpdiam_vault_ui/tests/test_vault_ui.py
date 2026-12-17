# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestVaultUi(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Catálogo prueba'})
        cls.user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Vendedora catálogo', 'login': 'vault_ui_u',
            'company_id': cls.company.id, 'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])]})
        cls.other = cls.user.copy({'login': 'vault_ui_u2', 'name': 'Otra vendedora'})

    def _flag(self, user):
        return user.with_user(user).with_company(self.company)._vault_ui_on()

    def test_company_switch_and_pilot(self):
        self.assertFalse(self._flag(self.user), 'apagado de inicio: el Catálogo se ve como siempre')
        self.company.vault_ui_enabled = True
        self.assertTrue(self._flag(self.user))
        feature = self.env.ref('corpdiam_rollout.feature_vault_ui')
        line = self.env['corpdiam.feature.company'].create({
            'feature_id': feature.id, 'company_id': self.company.id, 'mode': 'pilot',
            'user_ids': [(6, 0, self.user.ids)]})
        self.assertTrue(self._flag(self.user), 'en piloto, la persona elegida lo ve')
        self.assertFalse(self._flag(self.other), 'en piloto, las demás no')
        line.mode = 'off'
        self.assertFalse(self._flag(self.user))

    def test_cart_client_search_only_customers(self):
        self.company.vault_ui_enabled = True
        client = self.env['res.partner'].create({'name': 'Zafira Clienta Prueba'})
        self.other.partner_id.name = 'Zafira Vendedora Prueba'
        self.env['res.partner'].create({'name': 'Zafira Proveedor Prueba', 'supplier_rank': 1})
        found = self.env['stock.lot'].with_user(self.user).with_company(self.company).search_gem_catalog_partners('Zafira')
        names = [p['name'] for p in found]
        self.assertIn(client.name, names)
        self.assertNotIn('Zafira Vendedora Prueba', names, 'las usuarias internas no salen como clientes')
        self.assertNotIn('Zafira Proveedor Prueba', names, 'los proveedores tampoco')

    def test_quick_photo(self):
        """Foto rápida: solo Inventario y Logística con la función encendida; «Sin foto» filtra y la foto se guarda."""
        manager = self.env.ref('corpdiam_gem_vault.group_gem_vault_manager')
        self.user.group_ids = [(4, manager.id)]
        product = self.env.ref('corpdiam_gem_vault.product_master_jewelry').product_variant_id
        Lot = self.env['stock.lot'].with_company(self.company)
        bare = Lot.create({'name': 'FOTO-SIN', 'product_id': product.id, 'company_id': self.company.id})
        png = ('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
        Lot.create({'name': 'FOTO-CON', 'product_id': product.id, 'company_id': self.company.id, 'gem_image': png})
        as_user = bare.with_user(self.user).with_company(self.company)

        self.assertFalse(self.user.with_company(self.company)._vault_quick_photo_on(), 'apagada de inicio')
        with self.assertRaises(UserError):
            as_user.cd_set_quick_photo(png)

        self.company.vault_quick_photo_enabled = True
        self.assertTrue(self.user.with_user(self.user).with_company(self.company)._vault_quick_photo_on())
        self.assertFalse(self.other.with_user(self.other).with_company(self.company)._vault_quick_photo_on(),
                         'sin permiso de Inventario y Logística no la ve')

        Catalog = self.env['stock.lot'].with_user(self.user).with_company(self.company)
        names = [i['name'] for i in Catalog.get_gem_catalog_data(
            {'cd_missing_photo': True, 'limit': 50})['items']]
        self.assertIn('FOTO-SIN', names)
        self.assertNotIn('FOTO-CON', names, '«Sin foto» deja fuera las que ya tienen')
        before = Catalog.cd_missing_photo_count({})
        self.assertGreaterEqual(before, 1)

        res = as_user.cd_set_quick_photo('data:image/png;base64,' + png)
        self.assertTrue(bare.gem_image)
        self.assertIn('/web/image/stock.lot/%s/gem_image' % bare.id, res['image_url'])
        self.assertEqual(Catalog.cd_missing_photo_count({}), before - 1)
        with self.assertRaises(UserError):
            as_user.cd_set_quick_photo('esto no es una foto')
