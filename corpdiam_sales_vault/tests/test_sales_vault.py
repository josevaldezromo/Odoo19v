# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestSalesVault(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({
            'name': 'Didi catálogo ventas', 'folio_prefix': 'DC', 'desk_enabled': True, 'desk_release_percent': 70,
            'sales_vault_enabled': True})
        cls.other = cls.env['res.company'].create({'name': 'Otra catálogo ventas', 'folio_prefix': 'OC',
                                                   'desk_enabled': True})
        cls.env.user.company_ids |= cls.company | cls.other
        cls.seller = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Vendedora catálogo', 'login': 'vendedora_catalogo', 'company_id': cls.company.id,
            'company_ids': [Command.set((cls.company | cls.other).ids)],
            'group_ids': [Command.set([cls.env.ref('sales_team.group_sale_salesman').id,
                                       cls.env.ref('corpdiam_gem_vault.group_gem_vault_user').id])]})
        cls.client = cls.env['res.partner'].create({'name': 'Clienta catálogo', 'phone': '4921112233',
                                                    'user_id': cls.seller.id})
        cls.lab = cls.env['product.product'].create({
            'name': 'Diamante lab catálogo', 'is_storable': True, 'tracking': 'serial', 'sale_ok': True,
            'is_gem_vault_master': True, 'gem_master_kind': 'diamond_lab'})
        cls.stock = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1).lot_stock_id

    def _lot(self, name, price=25000.0, company=None):
        company = company or self.company
        lot = self.env['stock.lot'].create({
            'name': name, 'product_id': self.lab.id, 'company_id': company.id, 'gem_shape': 'Oval',
            'gem_carat': 1.01, 'gem_color': 'E', 'gem_clarity': 'VS1', 'gem_price_oro': price})
        stock = self.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1).lot_stock_id
        self.env['stock.quant'].with_company(company)._update_available_quantity(self.lab, stock, 1, lot_id=lot)
        return lot

    def _wizards(self, company=None):
        company = company or self.company
        return self.env['sales.desk.quick.sale'].with_user(self.seller).with_company(company).with_context(
            allowed_company_ids=[company.id])

    def _from_cart(self, entries, **kw):
        action = self._wizards().cd_from_catalog_cart(entries, **kw)
        return self._wizards().browse(action['res_id'])

    def test_cart_opens_new_sale_filled_and_selling_reserves_the_piece(self):
        lot = self._lot('FV-1')
        wizard = self._from_cart([{'lot_id': lot.id, 'qty': 1, 'price_unit': 23000}], partner_id=self.client.id,
                                 company_id=self.company.id, note='La quiere para el viernes')
        self.assertEqual(wizard.partner_id, self.client)
        self.assertEqual(wizard.line_ids.gem_lot_id, lot)
        self.assertEqual(wizard.line_ids.price_unit, 23000, 'respeta el precio que escribió en el carrito')
        self.assertIn('FV-1', wizard.line_ids.name)
        self.assertTrue(wizard.cd_vault_on)
        order = self.env['sale.order'].browse(wizard.action_save()['res_id'])
        self.assertEqual(order.order_line.gem_lot_id, lot)
        self.assertEqual(order.desk_order_type, 'inventory')
        self.assertEqual(order.state, 'sale')
        self.assertEqual(lot.gem_state, 'reserved', 'vendida: queda apartada para esa venta en el Catálogo')
        self.assertEqual(lot.gem_reserved_sale_id, order)
        self.assertEqual(order.order_line.cd_vault_label, 'FV-1 · Oval · 1.01 ct · Color E · Claridad VS1',
                         'la tarjeta «Piezas» dice qué piedra es')

    def test_quote_does_not_reserve(self):
        lot = self._lot('FV-2')
        wizard = self._from_cart([{'lot_id': lot.id}], partner_id=self.client.id)
        self.assertEqual(wizard.line_ids.price_unit, 25000, 'sin precio del carrito: el del Catálogo')
        wizard.mode = 'quote'
        order = self.env['sale.order'].browse(wizard.action_save()['res_id'])
        self.assertEqual(order.state, 'draft')
        self.assertEqual(lot.gem_state, 'available', 'una cotización no aparta la pieza')

    def test_pick_by_folio_in_new_sale(self):
        lot = self._lot('FV-3')
        form = Form(self._wizards())
        form.partner_id = self.client
        with form.line_ids.new() as line:
            line.gem_lot_id = lot
            self.assertEqual(line.product_id, self.lab)
            self.assertEqual(line.price_unit, 25000)
            self.assertIn('FV-3', line.name)
        wizard = form.save()
        order = self.env['sale.order'].browse(wizard.action_save()['res_id'])
        self.assertEqual(order.order_line.gem_lot_id, lot)

    def test_clear_warnings(self):
        no_price = self._lot('FV-4', price=0)
        with self.assertRaisesRegex(UserError, 'Por cotizar'):
            self._from_cart([{'lot_id': no_price.id}], partner_id=self.client.id).action_save()
        master = self._wizards().create({'partner_id': self.client.id, 'line_ids': [Command.create(
            {'product_id': self.lab.id, 'quantity': 1, 'price_unit': 100})]})
        with self.assertRaisesRegex(UserError, 'elige la pieza'):
            master.action_save()
        sold = self._lot('FV-5')
        self._from_cart([{'lot_id': sold.id}], partner_id=self.client.id).action_save()
        with self.assertRaisesRegex(UserError, 'no está disponible'):
            self._from_cart([{'lot_id': sold.id}], partner_id=self.client.id).action_save()
        foreign = self._lot('FV-6', company=self.other)
        with self.assertRaisesRegex(UserError, 'Cambia de empresa'):
            self._from_cart([{'lot_id': foreign.id}], company_id=self.company.id)

    def test_switched_off_works_as_before(self):
        lot = self._lot('FV-7')
        self.company.sales_vault_enabled = False
        with self.assertRaisesRegex(UserError, 'no está encendido'):
            self._from_cart([{'lot_id': lot.id}])
        self.assertFalse(self.seller._sales_vault_on(self.company))
        self.company.sales_vault_enabled = True
        self.assertTrue(self.seller._sales_vault_on(self.company))
        self.assertFalse(self.seller._sales_vault_on(self.other), 'otra empresa sin el puente')

    def test_fabrication_keeps_catalog_stones_and_selling_reserves_them(self):
        lot = self._lot('FV-8')
        wizard = self._from_cart([{'lot_id': lot.id}], partner_id=self.client.id)
        wizard.order_type = 'fabrication'
        action = wizard.action_save()
        self.assertEqual(action['res_model'], 'workshop.fabrication.wizard', 'se abre «+ Fabricación»')
        order = self.env['sale.order'].browse(action['context']['default_order_id'])
        self.assertEqual(order.desk_order_type, 'fabrication')
        self.assertEqual(order.state, 'draft', 'se confirma cuando Taller cotiza')
        self.assertEqual(order.order_line.gem_lot_id, lot, 'la piedra va en el pedido para el sobre de Taller')
        self.assertEqual((lot.gem_state, lot.gem_reserved_sale_id), ('reserved', order), 'vendida: apartada')
        other = self._lot('FV-9')
        quote = self._from_cart([{'lot_id': other.id}], partner_id=self.client.id)
        quote.write({'order_type': 'fabrication', 'mode': 'quote'})
        quote.action_save()
        self.assertEqual(other.gem_state, 'available', 'cotización de Taller: no aparta')

    def test_inventory_sale_goes_to_workshop_without_releasing_the_piece(self):
        self.company.workshop_quote_enabled = True
        lot = self._lot('FV-10')
        wizard = self._from_cart([{'lot_id': lot.id}], partner_id=self.client.id)
        order = self.env['sale.order'].browse(wizard.action_save()['res_id']).with_user(self.seller)
        self.assertTrue(order.cd_can_go_workshop)
        action = order.action_cd_go_workshop()
        self.assertEqual(action['res_model'], 'workshop.fabrication.wizard')
        self.assertEqual((order.state, order.desk_order_type), ('draft', 'fabrication'))
        self.assertEqual((lot.gem_state, lot.gem_reserved_sale_id), ('reserved', order.sudo()),
                         'la pieza no se suelta: nadie más la puede tomar')
        self.assertFalse(order.cd_can_go_workshop)

    def test_fabrication_suggests_pieces_of_the_interest(self):
        Option = self.env['crm.mkt.option']
        ring = Option.search([('kind', '=', 'piece'), ('name', '=', 'Anillo')], limit=1) or \
            Option.create({'kind': 'piece', 'name': 'Anillo'})
        Template = self.env['product.template']
        solitaire = Template.create({'name': 'Fabricación de Anillo Prueba', 'workshop_kind': 'fabrication',
                                     'sale_ok': True})
        band = Template.create({'name': 'Fabricación de Argolla Prueba', 'workshop_kind': 'fabrication',
                                'sale_ok': True})
        order = self.env['sale.order'].create({'partner_id': self.client.id, 'company_id': self.company.id,
                                               'desk_piece_id': ring.id})
        wizard = self.env['workshop.fabrication.wizard'].create({'order_id': order.id, 'kind': 'fabrication'})
        self.assertTrue(wizard.desk_interest_active)
        self.assertIn(solitaire, wizard.desk_tmpl_ids)
        self.assertNotIn(band, wizard.desk_tmpl_ids)
        wizard.desk_interest_only = False
        self.assertIn(band, wizard.desk_tmpl_ids, 'quitando la palomita se ven todas')
        wizard.write({'desk_interest_only': True, 'product_tmpl_id': band.id})
        self.assertEqual(order.desk_piece_id, ring, 'la pieza de interés no cambia')

    def test_fabrication_options_come_from_the_order_stone(self):
        Attribute = self.env['product.attribute']
        cut = Attribute.create({'name': 'Cortes Diamante', 'create_variant': 'no_variant', 'value_ids': [
            Command.create({'name': '-------'}), Command.create({'name': 'Oval'}), Command.create({'name': 'Round'})]})
        size = Attribute.create({'name': 'Tamaño de diamante ct', 'create_variant': 'no_variant', 'value_ids': [
            Command.create({'name': 'CT', 'is_custom': True})]})
        serial = Attribute.create({'name': 'Número de Serie', 'create_variant': 'no_variant', 'value_ids': [
            Command.create({'name': '----'}), Command.create({'name': 'GIA', 'is_custom': True}),
            Command.create({'name': 'LG', 'is_custom': True})]})
        cut2 = Attribute.create({'name': 'Cortes Diamante 2', 'create_variant': 'no_variant', 'value_ids': [
            Command.create({'name': 'N/A'}), Command.create({'name': 'Oval'})]})
        size2 = Attribute.create({'name': 'Tamaño de diamante ct (2)', 'create_variant': 'no_variant', 'value_ids': [
            Command.create({'name': 'CT 2', 'is_custom': True}), Command.create({'name': 'N/A'})]})
        ring = self.env['product.template'].create({
            'name': 'Fabricación de Anillo Piedra', 'workshop_kind': 'fabrication', 'sale_ok': True,
            'attribute_line_ids': [Command.create({'attribute_id': a.id, 'value_ids': [Command.set(a.value_ids.ids)]})
                                   for a in (cut, size, serial, cut2, size2)]})
        lot = self._lot('FV-11')
        lot.gem_cert_number = '779662207'
        lot.gem_lab = 'IGI'
        wizard = self._from_cart([{'lot_id': lot.id}], partner_id=self.client.id)
        wizard.write({'order_type': 'fabrication', 'mode': 'quote'})
        order = self.env['sale.order'].browse(wizard.action_save()['context']['default_order_id'])
        fab = self.env['workshop.fabrication.wizard'].with_user(self.seller).create(
            {'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': ring.id})
        self.assertIn('FV-11', fab.cd_stone_label)
        got = {l.attribute_name: (l.value_id.name, l.custom_value or False) for l in fab.line_ids}
        self.assertEqual(got['Cortes Diamante'], ('Oval', False))
        self.assertEqual(got['Tamaño de diamante ct'], ('CT', '1.01'))
        self.assertEqual(got['Número de Serie'], ('LG', 'IGI 779662207'))
        self.assertEqual(got['Cortes Diamante 2'], ('N/A', False), 'la piedra del pedido es solo el diamante 1')
        self.assertEqual(got['Tamaño de diamante ct (2)'], ('CT 2', False))
        # Una opción con cargo extra (como «Oro Blanco 14K» +$500) no es precio: lo pone Taller.
        ring.attribute_line_ids.product_template_value_ids.filtered(
            lambda v: v.name == 'Oval').price_extra = 500
        fab.with_context(skip_price_validity=True).action_add()
        added = order.order_line.filtered(lambda l: l.product_id.product_tmpl_id == ring)
        self.assertEqual(added.price_unit, 0, 'pieza de fabricación sin precio hasta que Taller cotice')
