# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.corpdiam_workshop_quote.tests.photos import sample_png

PNG = base64.b64encode(sample_png(7))
NOTES = ('Anillo solitario de molde con oro amarillo 14K, cuatro uñas boleadas, brazo de 1.8 mm y diamante oval '
         'que entrega la empresa en el sobre con su certificado.')


@tagged('post_install', '-at_install')
class TestLogisticsDesk(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi entregas', 'folio_prefix': 'DE'})
        cls.taller = cls.env['res.company'].create({'name': 'Taller entregas', 'folio_prefix': 'TE'})
        cls.corpdiam = cls.env['res.company'].create({'name': 'Corpdiam entregas', 'folio_prefix': 'CE'})
        cls.env.user.company_ids |= cls.company | cls.taller | cls.corpdiam
        cls.env['res.company'].search([]).is_workshop_company = False
        cls.taller.is_workshop_company = True
        cls.partner = cls.env['res.partner'].create({'name': 'Clienta Entregas'})

        def user(login, company, groups):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
                'group_ids': [(6, 0, [cls.env.ref(g).id for g in groups])]})
        cls.seller = user('vendedora_ent', cls.company, ['sales_team.group_sale_salesman'])
        cls.other_seller = user('otra_vendedora_ent', cls.company, ['sales_team.group_sale_salesman'])
        cls.pricer = user('taller_ent', cls.taller, ['corpdiam_sale_quote_validity.group_quote_price'])
        cls.valeria = user('valeria_ent', cls.company, ['corpdiam_workshop_quote.group_workshop_material'])
        cls.company.write({'workshop_material_user_id': cls.valeria.id, 'logistics_handoff_enabled': True,
                           'logistics_envelope_days': 2})
        cls.tmpl = cls.env['product.template'].create({
            'name': 'Fabricación de Anillo entregas', 'type': 'service', 'sale_ok': True, 'list_price': 600,
            'workshop_kind': 'fabrication'})
        cls.final_stage = cls.env['folio.stage'].search([('is_final', '=', True)], limit=1)
        cls.mss = cls.env.ref('corpdiam_folio.workshop_mss')

    def _as(self, records, user):
        return records.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _photos(self, user, model):
        return self.env['ir.attachment'].with_user(user).create([
            {'name': f'f{i}.png', 'raw': sample_png(i), 'res_model': model} for i in range(3)])

    def _piece_in_workshop(self):
        """Pieza vendida, con material revisado y autorizada por Taller."""
        order = self.env['sale.order'].with_user(self.seller).with_company(self.company).create(
            {'partner_id': self.partner.id})
        self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': self.tmpl.id, 'notes': NOTES,
            'photo_ids': [Command.set(self._photos(self.seller, 'workshop.fabrication.wizard').ids)]}).action_add()
        order.with_user(self.seller).action_request_workshop_quote()
        request = order.workshop_request_ids
        request.sudo().write({'labor_cost': 1300, 'cost_line_ids': [Command.create({
            'kind': 'gold', 'quantity': 2.5, 'unit_cost': 1760})]})
        request.sudo().action_send_price()
        order.order_line.with_user(self.seller).price_unit = 15000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self._as(request, self.valeria).action_release_to_workshop()
        Wizard = self.env['workshop.accept.wizard']
        vals = {'workshop_id': self.mss.id, 'commitment_date': date(2026, 12, 20),
                'planned_date_start': date(2026, 12, 1), 'planned_date_end': date(2026, 12, 15)}
        if 'needs_render' in Wizard._fields:
            vals['needs_render'] = False
        self._as(Wizard, self.pricer).with_context(default_request_id=request.id).create(vals).action_accept()
        self.assertEqual(request.state, 'accepted')
        return order, request

    def _finish(self, request):
        """Taller termina todas las estaciones: el folio llega a la etapa final."""
        request.folio_id.sudo().write({'stage_id': self.final_stage.id})

    def _review_ok(self, request):
        wizard = self._as(self.env['logistics.review.wizard'], self.valeria).create({
            'request_id': request.id, 'check_matches': True, 'check_size': True, 'check_stones': True,
            'check_finish': True, 'check_engraving': True, 'photo': PNG, 'note': 'Todo bien'})
        wizard.action_ready()

    def _deliver(self, request, user=None, **extra):
        vals = dict({'request_id': request.id, 'proof': PNG, 'proof_name': 'comprobante.png',
                     'payment_method': 'transfer', 'amount': 4500}, **extra)
        self._as(self.env['logistics.delivery.wizard'], user or self.seller).create(vals).action_confirm()

    def _todo(self, request, user):
        return request.activity_ids.filtered(lambda a: a.user_id == user)

    # ------------------------------------------------------------------ de Taller a la clienta
    def test_piece_goes_from_workshop_to_client_and_envelope_comes_back(self):
        order, request = self._piece_in_workshop()
        self.assertFalse(request.handoff_state)
        self._finish(request)
        self.assertEqual(request.handoff_state, 'finished', 'Taller la terminó: pasa a revisión de Valeria')
        self.assertTrue(self._todo(request, self.valeria), 'Valeria tiene la actividad «Revisar pieza»')
        self.assertEqual(request.seller_step, 'quality', 'la vendedora todavía no la ve lista')
        self.assertFalse(self._as(order, self.seller).logistics_envelope_ok)

        # La vendedora no revisa; Valeria sin checklist completo o sin foto tampoco puede.
        with self.assertRaises(UserError):
            self._as(request, self.seller)._handoff_ready(PNG)
        wizard = self._as(self.env['logistics.review.wizard'], self.valeria).create({
            'request_id': request.id, 'check_matches': True, 'photo': PNG})
        with self.assertRaises(UserError):
            wizard.action_ready()
        wizard.write({'check_size': True, 'check_stones': True, 'check_finish': True, 'photo': False})
        with self.assertRaises(UserError):
            wizard.action_ready()
        self._review_ok(request)
        self.assertEqual(request.handoff_state, 'ready')
        self.assertEqual(request.review_user_id, self.valeria)
        self.assertEqual((request.seller_step, request.seller_progress), ('ready', 86))
        self.assertFalse(self._todo(request, self.valeria), 'se cerró su actividad')
        self.assertTrue(self._todo(request, self.seller), 'la vendedora tiene «Entregar»')

        # Solo la vendedora de la pieza entrega, y con comprobante.
        with self.assertRaises(UserError):
            self._as(request, self.other_seller)._handoff_delivered({'delivery_proof': PNG})
        with self.assertRaises(UserError):
            self._as(request, self.seller)._handoff_delivered({'delivery_proof': False})
        with self.assertRaises(UserError):
            self._deliver(request, amount=0)  # cobró por transferencia y no dijo cuánto
        self._deliver(request)
        today = fields.Date.context_today(request)
        self.assertEqual(request.handoff_state, 'delivered')
        self.assertEqual(request.delivered_by_id, self.seller)
        self.assertEqual(request.delivery_amount, 4500)
        self.assertEqual(request.envelope_due_date, today + timedelta(days=2))
        self.assertEqual((request.seller_step, request.is_archived_piece), ('delivered', False),
                         'sigue en «Mis piezas» hasta regresar el sobre')
        timeline = self._as(request, self.seller).seller_timeline
        self.assertIn('Entregada', timeline, 'la línea de avance muestra el paso «Entregada» sin romperse')
        self.assertNotIn('fa-dot-circle-o', timeline, 'entregada: todos los pasos hechos')
        self.assertEqual([a.summary for a in self._todo(request, self.seller)],
                         ['Regresar sobre a Valeria · %s' % request.folio_code])
        self.assertFalse(self._as(order, self.seller).logistics_envelope_ok)
        self.assertEqual(order.logistics_envelope_pending, request.folio_code)

        # Se pasa la fecha: un solo aviso.
        request.sudo().envelope_due_date = today - timedelta(days=1)
        self.assertTrue(request.envelope_overdue)
        self.assertIn(request, self.env['workshop.quote.request'].search([('envelope_overdue', '=', True)]))
        Request = self.env['workshop.quote.request']
        Request._cron_handoff_envelope_reminders()
        self.assertTrue(request.envelope_reminded)
        count = len(request.message_ids)
        Request._cron_handoff_envelope_reminders()
        self.assertEqual(len(request.message_ids), count, 'no se repite el aviso')

        # Valeria recibe el sobre con lo que traía de Taller: cerrada y la comisión ya puede aprobarse.
        with self.assertRaises(UserError):
            self._as(request, self.seller)._handoff_envelope_back()
        envelope = self._as(self.env['logistics.envelope.wizard'], self.valeria).create(
            {'request_id': request.id, 'has_extras': True})
        with self.assertRaises(UserError):
            envelope.action_confirm()  # dice que traía algo y no qué
        envelope.extras = '2 melees sobrantes'
        envelope.action_confirm()
        self.assertEqual(request.handoff_state, 'envelope_back')
        self.assertEqual(request.envelope_extras, '2 melees sobrantes')
        self.assertTrue(request.is_archived_piece)
        self.assertFalse(self._todo(request, self.seller))
        order.invalidate_recordset()
        self.assertTrue(order.logistics_envelope_ok)

    def test_valeria_sends_piece_back_to_workshop(self):
        _order, request = self._piece_in_workshop()
        self._finish(request)
        wizard = self._as(self.env['logistics.review.wizard'], self.valeria).create({'request_id': request.id})
        with self.assertRaises(UserError):
            wizard.action_rework()  # sin decir qué corregir
        wizard.note = 'La talla quedó en 6.5 y se pidió 6.'
        wizard.action_rework()
        self.assertEqual((request.handoff_state, request.rework_count), ('rework', 1))
        self.assertEqual(request.rework_reason, 'La talla quedó en 6.5 y se pidió 6.')
        folio = request.folio_id
        self.assertEqual(self._as(folio, self.pricer).logistics_handoff_state, 'rework')
        with self.assertRaises(UserError):
            self._as(request, self.seller).action_handoff_fixed()
        self._as(folio, self.pricer).action_logistics_fixed()
        self.assertEqual(request.handoff_state, 'finished', 'regresa a la revisión de Valeria')
        self._review_ok(request)
        self.assertEqual(request.handoff_state, 'ready')

    def test_folio_buttons_follow_the_piece(self):
        _order, request = self._piece_in_workshop()
        self._finish(request)
        folio = self._as(request.folio_id, self.valeria)
        self.assertEqual(folio.logistics_request_id, request)
        self.assertTrue(folio.logistics_can_review)
        action = folio.action_logistics_review()
        self.assertEqual(action['res_model'], 'logistics.review.wizard')
        self._review_ok(request)
        self._deliver(request, payment_method='paid', amount=0)
        self.assertEqual(request.delivery_amount, 0)
        self.assertEqual(self._as(request.folio_id, self.valeria).action_logistics_envelope()['res_model'],
                         'logistics.envelope.wizard')

    def test_company_without_handoff_works_as_before(self):
        self.company.logistics_handoff_enabled = False
        order, request = self._piece_in_workshop()
        self._finish(request)
        self.assertFalse(request.handoff_state)
        self.assertEqual(request.seller_step, 'ready', 'lista en cuanto Taller la termina, como antes')
        self.assertTrue(self._as(order, self.seller).logistics_envelope_ok, 'no frena comisiones')

    # ------------------------------------------------------------------ recepciones por origen
    def test_receipts_from_corpdiam_and_taller_go_to_their_own_location(self):
        self.company.write({'logistics_receipts_enabled': True, 'logistics_corpdiam_company_id': self.corpdiam.id})
        self.company._logistics_receipts_setup()
        self.company._logistics_receipts_setup()  # dos veces no duplica
        warehouse = self.company._logistics_warehouse()
        self.assertEqual(self.env['stock.location'].search_count([
            ('name', '=', 'Recibido de Corpdiam'), ('company_id', '=', self.company.id)]), 1)
        product = self.env['product.product'].create({'name': 'Diamante recepción', 'is_storable': True})

        def receipt(partner):
            return self.env['stock.picking'].with_company(self.company).create({
                'partner_id': partner.id, 'picking_type_id': warehouse.in_type_id.id,
                'location_id': self.env.ref('stock.stock_location_suppliers').id,
                'location_dest_id': warehouse.lot_stock_id.id,
                'move_ids': [Command.create({'product_id': product.id, 'product_uom_qty': 1,
                                             'location_id': self.env.ref('stock.stock_location_suppliers').id,
                                             'location_dest_id': warehouse.lot_stock_id.id})]})
        from_corpdiam = receipt(self.corpdiam.partner_id)
        self.assertEqual(from_corpdiam.logistics_origin, 'corpdiam')
        self.assertEqual(from_corpdiam.picking_type_id, self.company.logistics_corpdiam_type_id)
        self.assertEqual(from_corpdiam.location_dest_id, self.company.logistics_corpdiam_location_id)
        self.assertEqual(from_corpdiam.move_ids.location_dest_id, self.company.logistics_corpdiam_location_id)
        from_taller = receipt(self.taller.partner_id)
        self.assertEqual(from_taller.logistics_origin, 'taller')
        self.assertEqual(from_taller.location_dest_id, self.company.logistics_taller_location_id)
        from_supplier = receipt(self.env['res.partner'].create({'name': 'Proveedor externo'}))
        self.assertEqual(from_supplier.logistics_origin, 'supplier')
        self.assertEqual(from_supplier.picking_type_id, warehouse.in_type_id, 'proveedores: recepción normal')
        self.assertEqual(self.company.action_logistics_putaway()['context']['default_picking_type_id'],
                         self.company.logistics_putaway_type_id.id)

    # ------------------------------------------------------------------ melees por cajón
    def test_melee_bag_in_carats_enters_the_drawer_in_pieces(self):
        self.company.logistics_melee_enabled = True
        Size = self._as(self.env['logistics.melee.size'], self.valeria)
        size = Size.create({'name': 'A', 'mm': 1.3, 'ct_per_piece': 0.01, 'min_qty': 150, 'barcode': 'CAJ-A'})
        self.assertEqual(size.pieces_per_ct_expected, 100)
        self.assertTrue(size.product_id.is_storable)
        self.assertEqual(size.location_id.location_id, self.company.logistics_melee_location_id)
        self.assertEqual(size.location_id.barcode, 'CAJ-A')
        Intake = self._as(self.env['logistics.melee.intake'], self.valeria)
        intake = Intake.create({'size_id': size.id, 'carats': 1.0, 'pieces': 98, 'total_cost': 9800})
        self.assertFalse(intake.ratio_warning, '98 por ct es normal para 0.01')
        self.assertEqual(intake.unit_cost, 100)
        intake.action_done()
        self.assertEqual(intake.state, 'done')
        self.assertEqual(intake.picking_id.state, 'done')
        size.invalidate_recordset()
        self.assertEqual(size.qty_on_hand, 98)
        self.assertEqual(size.last_pieces_per_ct, 98)
        self.assertTrue(size.is_low, '98 < 150')

        # La bolsa que entró en ct se descuenta al convertirla.
        bag = self.env['product.product'].create({'name': 'Melee bolsa ct', 'is_storable': True})
        stock = self.company._logistics_warehouse().lot_stock_id
        self.env['stock.quant'].with_company(self.company)._update_available_quantity(bag, stock, 2.0)
        odd = Intake.create({'size_id': size.id, 'carats': 0.5, 'pieces': 80, 'source_product_id': bag.id,
                             'source_location_id': stock.id})
        self.assertTrue(odd.ratio_warning, '160 por ct no es normal para este tamaño')
        odd.action_done()
        self.assertEqual(bag.with_company(self.company).qty_available, 1.5)
        size.invalidate_recordset()
        self.assertEqual(size.qty_on_hand, 178)
        self.assertFalse(size.is_low)
        too_much = Intake.create({'size_id': size.id, 'carats': 5, 'pieces': 500, 'source_product_id': bag.id,
                                  'source_location_id': stock.id})
        with self.assertRaises(UserError):
            too_much.action_done()

        # Aviso de pocos: una sola actividad para Valeria.
        size.min_qty = 500
        self.env['logistics.melee.size']._cron_low_stock()
        self.env['logistics.melee.size']._cron_low_stock()
        self.assertEqual(len(size.activity_ids.filtered(lambda a: a.user_id == self.valeria)), 1)
        self.assertIn(size, Size.search([('is_low', '=', True)]))

    def test_melee_off_does_not_register(self):
        size = self.env['logistics.melee.size'].with_company(self.company).create({'name': 'B', 'company_id': self.company.id})
        intake = self.env['logistics.melee.intake'].create({'size_id': size.id, 'company_id': self.company.id,
                                                           'carats': 1, 'pieces': 50})
        with self.assertRaises(UserError):
            intake.action_done()

    # ------------------------------------------------------------------ vendidos y resurtidos
    def test_top_sellers_favorites_and_restock_purchase(self):
        self.company.write({'logistics_restock_enabled': True, 'logistics_corpdiam_company_id': self.corpdiam.id})
        rings = self.env['product.category'].create({'name': 'Anillos resurtido'})
        earrings = self.env['product.category'].create({'name': 'Aretes resurtido'})
        products = {name: self.env['product.product'].create({
            'name': name, 'is_storable': True, 'categ_id': categ.id, 'list_price': 1000, 'purchase_ok': True})
            for name, categ in [('Anillo halo', rings), ('Anillo pavé', rings), ('Anillo solitario', rings),
                                ('Arete broquel', earrings)]}
        for name, qty in [('Anillo halo', 5), ('Anillo pavé', 3), ('Anillo solitario', 1), ('Arete broquel', 9)]:
            order = self.env['sale.order'].with_company(self.company).create({
                'partner_id': self.partner.id, 'order_line': [Command.create({
                    'product_id': products[name].id, 'product_uom_qty': qty})]})
            order.with_context(skip_price_validity=True).action_confirm()
        Lists = self._as(self.env['logistics.restock.list'], self.valeria)
        rlist = Lists.create({'name': 'Anillos · prueba', 'category_ids': [Command.set(rings.ids)],
                              'period': 'month', 'top_n': 2})
        self.assertEqual(rlist.vendor_id, self.corpdiam.partner_id)
        rlist.action_fill_top()
        self.assertEqual(rlist.line_ids.mapped('product_id.name'), ['Anillo halo', 'Anillo pavé'],
                         'top 2 de anillos (el arete no entra)')
        self.assertEqual(rlist.line_ids.mapped('sold_qty'), [5, 3])
        self.assertEqual(rlist.line_ids.mapped('rank'), [1, 2])

        # Un favorito con estrella se queda aunque no esté en el top.
        rlist.write({'line_ids': [Command.create({'product_id': products['Anillo solitario'].id,
                                                  'is_favorite': True, 'min_qty': 2})]})
        rlist.action_fill_top()
        self.assertEqual(sorted(rlist.line_ids.mapped('product_id.name')),
                         ['Anillo halo', 'Anillo pavé', 'Anillo solitario'])
        favorite = rlist.line_ids.filtered('is_favorite')
        self.assertEqual((favorite.sold_qty, favorite.rank), (1, 3))

        # Resurtir: lo que falta para el mínimo.
        halo = rlist.line_ids.filtered(lambda l: l.product_id.name == 'Anillo halo')
        halo.min_qty = 4
        self.assertEqual((halo.on_hand, halo.to_buy), (0, 4))
        action = rlist.action_purchase()
        purchase = self.env['purchase.order'].browse(action['res_id'])
        self.assertEqual(purchase.partner_id, self.corpdiam.partner_id)
        self.assertEqual({l.product_id.name: l.product_qty for l in purchase.order_line},
                         {'Anillo halo': 4, 'Anillo solitario': 2})
        self.assertEqual(rlist.purchase_count, 1)

        empty = Lists.create({'name': 'Sin mínimos', 'period': 'year'})
        self.assertEqual(empty.top_n, 5, 'el top de la empresa (Ajustes)')
        empty.top_n = 2
        empty.action_fill_top()
        self.assertEqual(empty.line_ids.mapped('product_id.name'), ['Arete broquel', 'Anillo halo'],
                         'sin categorías: todo lo vendido, top 2')
        with self.assertRaises(UserError):
            empty.action_purchase()
