# Desarrollado por Carolina Ruiz (Corpdiam).
from unittest.mock import patch

from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestWorkshopVault(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi Vault prueba', 'folio_prefix': 'DV'})
        cls.off = cls.env['res.company'].create({'name': 'Apagada Vault prueba', 'folio_prefix': 'AV'})
        cls.env.user.company_ids |= cls.company | cls.off
        cls.company.workshop_vault_enabled = True
        categ = cls.env['product.category'].create({'name': 'Vault prueba'})

        def master(name, kind, tracking):
            return cls.env['product.product'].create({
                'name': name, 'is_storable': True, 'tracking': tracking, 'categ_id': categ.id,
                'is_gem_vault_master': True, 'gem_master_kind': kind})
        cls.lab = master('Diamante de Laboratorio prueba', 'diamond_lab', 'serial')
        cls.melee = master('Melee prueba', 'melee', 'lot')
        cls.jewel = master('Joya prueba', 'jewelry', 'serial')
        cls.service = cls.env['product.product'].create({'name': 'Fabricación prueba', 'type': 'service'})

    def _lot(self, product, name, company=None, **vals):
        return self.env['stock.lot'].create({'name': name, 'product_id': product.id,
                                             'company_id': (company or self.company).id, **vals})

    def test_cut_follows_the_catalog_shape(self):
        lot = self._lot(self.lab, 'F-1', gem_shape='Oval')
        self.assertEqual(lot.stone_cut, 'oval', 'el corte sale de la forma, sin capturarlo otra vez')
        lot.gem_shape = 'Cushion'
        self.assertEqual(lot.stone_cut, 'cushion', 'si corrigen la forma, el corte la sigue')
        apagada = self._lot(self.lab, 'F-2', company=self.off, gem_shape='Pear')
        self.assertFalse(apagada.stone_cut, 'apagado: como antes')
        self.off.workshop_vault_enabled = True
        self.assertEqual(apagada.stone_cut, 'pear', 'al encender se llenan las piedras que ya existen')

    def test_stone_label_from_the_lot(self):
        lot = self._lot(self.lab, 'F126569', gem_shape='Oval', gem_carat=0.93, gem_lab='IGI',
                        gem_cert_number='779662207', gem_color='G', gem_clarity='VS1')
        self.assertEqual(lot._workshop_vault_label(short=True), '0.93 ct | diamante lab oval')
        self.assertEqual(lot._workshop_vault_label(), '0.93 ct | diamante lab oval | IGI 779662207 | G VS1')
        # Con medidas (como en el certificado), van después de los quilates.
        lot.write({'gem_length_mm': 7.9, 'gem_width_mm': 5.81, 'gem_depth_mm': 3.6})
        self.assertEqual(lot._workshop_vault_label(short=True), '0.93 ct | 7.90 × 5.81 × 3.60 mm | diamante lab oval')
        lot.write({'gem_shape': 'Round', 'gem_length_mm': 6.43, 'gem_width_mm': 6.41, 'gem_depth_mm': 3.97})
        self.assertEqual(lot._workshop_vault_measurements(), '6.41 - 6.43 × 3.97 mm')
        melee = self._lot(self.melee, 'M1', gem_shape='Round', gem_subfamily='Melee Rubí',
                          gem_jewelry_stone_type='natural', gem_carat=1.02)
        self.assertEqual(melee._workshop_vault_label(short=True), 'meele rubí nat round')

    def test_serial_and_cut_only_for_diamonds_and_gems(self):
        as_company = lambda p: p.with_company(self.company)  # noqa: E731
        self.assertTrue(as_company(self.lab)._workshop_needs_serial_cut())
        self.assertFalse(as_company(self.melee)._workshop_needs_serial_cut())
        self.assertFalse(as_company(self.jewel)._workshop_needs_serial_cut())
        self.assertFalse(self.lab.with_company(self.off)._workshop_needs_serial_cut(), 'apagado: según la categoría')

    def test_envelope_starts_with_the_stones_of_the_sale(self):
        diamond = self._lot(self.lab, 'F-9', gem_shape='Round', gem_carat=1.0)
        bag = self._lot(self.melee, 'M-9', gem_shape='Round')
        jewel = self._lot(self.jewel, 'J-9')
        partner = self.env['res.partner'].create({'name': 'Clienta Vault'})
        order = self.env['sale.order'].with_company(self.company).create({
            'partner_id': partner.id, 'company_id': self.company.id,
            'order_line': [
                Command.create({'product_id': self.service.id, 'price_unit': 100}),
                Command.create({'product_id': self.lab.id, 'gem_lot_id': diamond.id, 'price_unit': 100}),
                Command.create({'product_id': self.melee.id, 'gem_lot_id': bag.id, 'product_uom_qty': 0.25,
                                'price_unit': 100}),
                Command.create({'product_id': self.jewel.id, 'gem_lot_id': jewel.id, 'price_unit': 100}),
            ]})
        request = self.env['workshop.quote.request'].create({'sale_line_id': order.order_line[0].id})
        lines = request._workshop_vault_envelope_lines()
        self.assertEqual([(v['lot_id'], v['quantity'], v['stone_cut']) for v in lines],
                         [(diamond.id, 1.0, 'round'), (bag.id, 0.25, 'round')], 'sin la joya')
        defaults = self.env['workshop.envelope.wizard'].with_context(default_request_id=request.id).default_get(
            ['request_id', 'line_ids', 'vault_note'])
        self.assertEqual(len(defaults['line_ids']), 2)
        self.assertIn(order.name, defaults['vault_note'])
        self.company.workshop_vault_enabled = False
        self.assertEqual(request._workshop_vault_envelope_lines(), [], 'apagado: el sobre empieza vacío')

    def _confirmed_sale(self, diamond):
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.company.id)], limit=1)
        self.env['stock.quant'].sudo()._update_available_quantity(self.lab, warehouse.lot_stock_id, 1, lot_id=diamond)
        partner = self.env['res.partner'].create({'name': 'Clienta montada'})
        order = self.env['sale.order'].with_company(self.company).create({
            'partner_id': partner.id, 'company_id': self.company.id, 'warehouse_id': warehouse.id,
            'order_line': [
                Command.create({'product_id': self.service.id, 'price_unit': 100}),
                Command.create({'product_id': self.lab.id, 'gem_lot_id': diamond.id, 'price_unit': 5000}),
            ]})
        order.with_company(self.company).action_confirm()
        return order, order.order_line.filtered('gem_lot_id')

    def test_mounted_stone_is_delivered_with_the_piece(self):
        diamond = self._lot(self.lab, 'F-M1', gem_shape='Oval', gem_carat=1.0, gem_price_oro=5000)
        order, line = self._confirmed_sale(diamond)
        self.assertTrue(line.move_ids, 'la venta prepara la entrega de la piedra suelta')
        order._workshop_vault_mount([diamond.id])
        self.assertTrue(line.workshop_mounted)
        self.assertEqual(set(line.move_ids.mapped('state')), {'cancel'}, 'ya no se entrega suelta')
        self.assertEqual(line.qty_delivered, 0, 'todavía no: la pieza no se ha entregado')
        order._workshop_vault_mounted_delivered()
        self.assertEqual(line.qty_delivered, 1, 'se entregó montada en la pieza')
        self.assertEqual(diamond.gem_state, 'sold')
        self.assertEqual(diamond.gem_sold_sale_id, order)

    def test_stone_in_envelope_leaves_the_sellers_catalog(self):
        diamond = self._lot(self.lab, 'F-H1', gem_shape='Round', gem_carat=0.5, gem_price_oro=900)
        other = self._lot(self.lab, 'F-H2', gem_shape='Round', gem_carat=0.6, gem_price_oro=900)
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.company.id)], limit=1)
        for lot in diamond | other:
            self.env['stock.quant'].sudo()._update_available_quantity(self.lab, warehouse.lot_stock_id, 1, lot_id=lot)
        (diamond | other).write({'gem_state': 'available'})
        seller = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Vendedora Vault', 'login': 'vendedora_vault_prueba',
            'company_id': self.company.id, 'company_ids': [Command.set(self.company.ids)],
            'group_ids': [Command.set([self.env.ref('base.group_user').id,
                                       self.env.ref('sales_team.group_sale_salesman').id,
                                       self.env.ref('stock.group_stock_user').id,
                                       self.env.ref('corpdiam_gem_vault.group_gem_vault_user').id])]})
        Lot = self.env['stock.lot'].with_user(seller).with_company(self.company)
        ids = lambda res: {item['id'] for item in res['items']}  # noqa: E731
        self.assertTrue({diamond.id, other.id} <= ids(Lot.get_gem_catalog_data({'kind': 'all', 'state': 'all'})))
        with patch.object(type(self.env['stock.lot']), '_workshop_vault_in_envelope_ids',
                          return_value={diamond.id}):
            seen = ids(Lot.get_gem_catalog_data({'kind': 'all', 'state': 'all'}))
            self.assertNotIn(diamond.id, seen, 'en el sobre: la vendedora ya no la ve')
            self.assertIn(other.id, seen)
            seller.group_ids |= self.env.ref('corpdiam_gem_vault.group_gem_vault_manager')
            admin = Lot.get_gem_catalog_data({'kind': 'all', 'state': 'all'})
            label = {item['id']: item['state_label'] for item in admin['items']}
            self.assertEqual(label.get(diamond.id), 'En sobre de Taller', 'quien administra la sigue viendo')
