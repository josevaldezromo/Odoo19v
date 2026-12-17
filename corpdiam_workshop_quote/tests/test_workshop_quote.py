# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
from datetime import date, datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase

from odoo.addons.corpdiam_workshop_quote.tests.photos import sample_png

NOW = datetime(2026, 11, 18, 18, 0, 0)
PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
NOTES = ('Anillo halo para compromiso, la clienta quiere el halo muy fino con melees pequeños, '
         'brazo delgado y la piedra central oval de laboratorio de un quilate aproximadamente.')


@tagged('post_install', '-at_install')
class TestWorkshopQuote(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi prueba', 'folio_prefix': 'DP'})
        cls.other = cls.env['res.company'].create({'name': 'Taller prueba', 'folio_prefix': 'TP'})
        cls.env.user.company_ids |= cls.company | cls.other
        cls.env['res.company'].search([]).is_workshop_company = False
        cls.other.is_workshop_company = True
        cls.partner = cls.env['res.partner'].create({'name': 'Clienta'})

        def user(login, company, groups):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'tz': 'America/Mexico_City',
                'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
                'group_ids': [(6, 0, [cls.env.ref(g).id for g in groups])],
                'notification_type': 'email',
            })
        cls.seller = user('vendedora_wq', cls.company, ['sales_team.group_sale_salesman'])
        cls.other_seller = user('vendedora_otra_wq', cls.other, ['sales_team.group_sale_salesman'])
        cls.pricer = user('taller_wq', cls.other, ['corpdiam_sale_quote_validity.group_quote_price'])
        cls.buyer = user('compras_wq', cls.company, ['corpdiam_workshop_quote.group_workshop_material'])
        # Producción (Karen): no cotiza, pero autoriza la entrada y pone fechas.
        cls.produccion = user('karen_wq', cls.other, ['corpdiam_folio.group_folio_taller'])
        cls.company.workshop_material_user_id = cls.buyer
        cls.corpdiam = cls.env['res.company'].create({'name': 'Corpdiam prueba'})
        cls.company.workshop_supplier_company_id = cls.corpdiam

        # Material de la empresa en su almacén: un diamante con número de serie y melees.
        cls.diamonds = cls.env['product.category'].create({'name': 'Diamantes prueba',
                                                           'workshop_requires_serial_cut': True})
        cls.diamond = cls.env['product.product'].create({
            'name': 'Diamante oval 1 ct prueba', 'is_storable': True, 'tracking': 'serial',
            'categ_id': cls.diamonds.id, 'purchase_ok': True})
        cls.melee = cls.env['product.product'].create({'name': 'Melee redondo 1.2 mm prueba', 'is_storable': True})
        cls.lot = cls.env['stock.lot'].create({'name': 'GIA-0001', 'product_id': cls.diamond.id,
                                               'company_id': cls.company.id})
        cls.stock = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1).lot_stock_id
        Quant = cls.env['stock.quant']
        Quant._update_available_quantity(cls.diamond, cls.stock, 1, lot_id=cls.lot)
        Quant._update_available_quantity(cls.melee, cls.stock, 100)

        Attr = cls.env['product.attribute']
        cls.metal = Attr.create({'name': 'Metal', 'create_variant': 'no_variant', 'display_type': 'image',
                                 'value_ids': [Command.create({'name': 'Oro Blanco 14K'}),
                                               Command.create({'name': 'Oro Rosa 14K'}),
                                               Command.create({'name': 'Otro', 'is_custom': True})]})
        cls.halo = Attr.create({'name': 'Halo', 'create_variant': 'always', 'display_type': 'radio',
                                'value_ids': [Command.create({'name': 'Halo Redondo'}),
                                              Command.create({'name': 'Doble Halo'})]})
        cls.tmpl = cls.env['product.template'].create({
            'name': 'Fabricación de Anillo Halo prueba', 'type': 'service', 'sale_ok': True,
            'list_price': 600,
            'attribute_line_ids': [
                Command.create({'attribute_id': cls.halo.id, 'value_ids': [Command.set(cls.halo.value_ids.ids)]}),
                Command.create({'attribute_id': cls.metal.id, 'value_ids': [Command.set(cls.metal.value_ids.ids)]}),
            ],
        })
        cls.env['product.template']._classify_workshop_kind()

    def _as(self, records, user):
        return records.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _order(self):
        return self.env['sale.order'].with_user(self.seller).with_company(self.company).create({
            'partner_id': self.partner.id, 'company_id': self.company.id})

    def _photos(self, n=3):
        return self.env['ir.attachment'].with_user(self.seller).create([
            {'name': f'foto{i}.png', 'raw': sample_png(), 'res_model': 'workshop.fabrication.wizard'} for i in range(n)])

    def _add_fabrication(self, order, notes=NOTES, photos=3, custom=None, **extra):
        wizard = self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': self.tmpl.id,
            'notes': notes, 'photo_ids': [Command.set(self._photos(photos).ids)], 'is_express': True, **extra,
        })
        doble = wizard.line_ids.filtered(lambda l: l.attribute_line_id.attribute_id == self.halo)
        doble.value_id = doble.attribute_line_id.product_template_value_ids.filtered(lambda v: v.name == 'Doble Halo')
        if custom:
            metal = wizard.line_ids.filtered(lambda l: l.attribute_line_id.attribute_id == self.metal)
            metal.value_id = metal.attribute_line_id.product_template_value_ids.filtered('is_custom')
            metal.custom_value = custom
        wizard.action_add()
        return order.order_line[-1:]

    def test_size_stone_and_cut_from_the_sale(self):
        """Las opciones de la venta (talla, piedra, corte) quedan como etiquetas filtrables del folio."""
        from odoo.addons.corpdiam_workshop_quote.models.folio_specs import attribute_kind, tag_names
        self.assertEqual(attribute_kind('Talla (Actual)'), None)
        self.assertEqual(attribute_kind('Talla (Nueva)'), 'size')
        self.assertEqual(attribute_kind('Corte de piedras Churumbela'), 'cut')
        self.assertEqual(attribute_kind('Cut'), None, '«Cut» es la calidad del corte, no la forma')
        self.assertEqual(tag_names('cut', 'Round/Marquise'), ['Redondo', 'Marquesa'])
        self.assertEqual(tag_names('size', '----'), [])
        self.assertEqual(tag_names('stone', 'Diamantes Lab'), ['Diamante de laboratorio'])
        Attr = self.env['product.attribute']

        def attribute(name, values):
            return Attr.create({'name': name, 'create_variant': 'no_variant', 'display_type': 'select',
                                'value_ids': [Command.create({'name': v}) for v in values]})
        size = attribute('Talla', ['----', '6', '6.5'])
        stone = attribute('Tipo de Piedra', ['----', 'Diamante LAB', 'Diamante Natural'])
        cut = attribute('Cortes Diamante 1', ['----', 'Oval', 'Pear'])
        tmpl = self.env['product.template'].create({
            'name': 'Fabricación de Anillo con talla prueba', 'type': 'service', 'sale_ok': True, 'list_price': 600,
            'workshop_kind': 'fabrication',
            'attribute_line_ids': [Command.create({'attribute_id': a.id, 'value_ids': [Command.set(a.value_ids.ids)]})
                                   for a in (size, stone, cut)]})
        order = self._order()
        wizard = self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': tmpl.id, 'notes': NOTES,
            'photo_ids': [Command.set(self._photos().ids)]})
        for line, value in zip(wizard.line_ids.sorted(lambda l: l.attribute_line_id.attribute_id.id),
                               ('6.5', 'Diamante LAB', 'Pear')):
            line.value_id = line.attribute_line_id.product_template_value_ids.filtered(lambda v: v.name == value)
        wizard.action_add()
        order.with_user(self.seller).action_request_workshop_quote()
        request = order.order_line.workshop_request_ids
        request.sudo().write({'labor_cost': 1000})
        request.sudo().action_send_price()
        order.order_line.with_user(self.seller).price_unit = 9000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        folio = request.folio_id.sudo()
        self.assertEqual((folio.size_label, folio.cut_label), ('Talla 6.5', 'Pera'))
        self.assertIn('Diamante de laboratorio', folio.stone_label, '(«Diamante» también sale de la descripción)')
        Folio = self.env['folio.folio'].sudo()
        self.assertIn(folio, Folio.search([('tag_ids', 'any', [('category', '=', 'cut'), ('name', 'ilike', 'pera')])]))
        self.assertIn(folio, Folio.search([('size_label', '=', 'Talla 6.5')]))

    def test_empty_options_removed_from_specs(self):
        from odoo.addons.corpdiam_workshop_quote.wizard.fabrication_wizard import clean_specs
        text = 'Fabricación\nTalla: ----\nAncho: " "\nPavé:\nMetal: Oro Blanco 14K\nGrabado: N/A'
        self.assertEqual(clean_specs(text), 'Fabricación\nMetal: Oro Blanco 14K\nGrabado: N/A')

    def test_products_classified(self):
        self.assertEqual(self.tmpl.workshop_kind, 'fabrication')

    def test_wizard_builds_options_and_line(self):
        order = self._order()
        line = self._add_fabrication(order, custom='Oro verde 18K')
        self.assertEqual(line.product_id.product_template_attribute_value_ids.name, 'Doble Halo',
                         'la variante correcta')
        self.assertIn('Metal: Otro: Oro verde 18K', line.name)
        self.assertIn(NOTES, line.name)
        request = line.workshop_request_ids
        self.assertEqual(request.state, 'draft')
        self.assertEqual(request.photo_count, 3)
        self.assertTrue(request.is_express)
        self.assertEqual(set(request.photo_ids.mapped('res_model')), {'workshop.quote.request'})
        self.assertNotIn(NOTES, request.specs)

    def test_wizard_preview_and_status(self):
        order = self._order()
        form = Form(self.env['workshop.fabrication.wizard'].with_user(self.seller).with_context(
            default_order_id=order.id, default_kind='fabrication'))
        form.product_tmpl_id = self.tmpl.product_variant_id.product_tmpl_id
        self.assertEqual(len(form.line_ids), 2)
        self.assertIn('Halo: Halo Redondo', form.preview)
        self.assertIn('faltan 3 fotos', form.capture_status)

    def test_send_requires_notes_and_photos(self):
        order = self._order()
        line = self._add_fabrication(order, notes='corto', photos=1)
        request = line.workshop_request_ids
        # La solicitud directa sigue validando...
        with self.assertRaises(UserError) as err:
            request.with_user(self.seller).action_send_to_workshop()
        self.assertIn('faltan 2', str(err.exception))
        self.assertIn('Descripción', str(err.exception))
        # ...pero desde la cotización se abre la ventana para completarla, sin error.
        self.assertEqual(order.workshop_incomplete_count, 1)
        action = order.with_user(self.seller).action_request_workshop_quote()
        self.assertEqual((action['res_model'], action['res_id'], action['target']),
                         ('workshop.quote.request', request.id, 'new'))
        self.assertEqual(action['views'][0][0], self.env.ref(
            'corpdiam_workshop_quote.workshop_quote_request_view_form_capture').id)
        self.assertEqual(line.with_user(self.seller).action_open_workshop_capture()['res_id'], request.id)

    def test_capture_popup_completes_and_sends(self):
        order = self._order()
        first = self._add_fabrication(order, notes='', photos=0).workshop_request_ids
        second = self._add_fabrication(order, notes='', photos=3).workshop_request_ids
        self.assertEqual(first.description_min, 100)
        self.assertEqual(order.workshop_incomplete_count, 2)
        # Lo que la vendedora escribe en la ventana (no en la línea de la orden) es lo que cuenta.
        mine = first.with_user(self.seller)
        mine.write({'notes': 'x' * 99, 'photo_ids': [Command.set(self._photos(3).ids)]})
        self.assertIn('faltan 1', mine.capture_missing)
        with self.assertRaises(UserError):
            mine.action_capture_send()
        mine.write({'notes': 'x' * 100})
        self.assertFalse(mine.capture_missing)
        action = mine.action_capture_send()
        self.assertEqual(first.state, 'requested')
        # Al enviar una, se abre sola la siguiente pieza incompleta de la misma venta.
        self.assertEqual(action['res_id'], second.id)
        second.with_user(self.seller).write({'notes': NOTES})
        self.assertEqual(second.with_user(self.seller).action_capture_send(), {'type': 'ir.actions.act_window_close'})
        self.assertEqual(second.state, 'requested')
        self.assertEqual(order.workshop_incomplete_count, 0)

    def test_full_cycle_price_back_to_sales(self):
        order = self._order()
        line = self._add_fabrication(order)
        request = line.workshop_request_ids
        with self.assertRaises(UserError):
            order.with_user(self.seller).action_confirm()  # sin precio de Taller
        self.assertFalse(order.price_validity_applies, 'sin precio de Taller no hay «vigente hasta»')
        order.with_user(self.seller).action_request_workshop_quote()
        self.assertEqual(request.state, 'requested')
        self.assertFalse(order.price_validity_applies)
        self.assertIn(self.pricer.partner_id, request.message_ids.sudo().notified_partner_ids)
        bell = self.env['mail.notification'].sudo().search([
            ('mail_message_id', 'in', request.message_ids.ids), ('res_partner_id', '=', self.pricer.partner_id.id)])
        self.assertEqual(bell.mapped('notification_type'), ['inbox'],
                         'a Taller le llega a la campanita aunque tenga «por correo»')

        # Taller (otra empresa) la ve y la cotiza; la vendedora no puede tocar el precio.
        as_taller = self._as(request, self.pricer)
        self.assertEqual(as_taller.company_id, self.company)
        with self.assertRaises(UserError):
            request.with_user(self.seller).write({'labor_cost': 1})
        with self.assertRaises(UserError):
            request.with_user(self.seller).write({'notes': NOTES + ' cambio'})
        later = NOW + timedelta(hours=3)
        with patch.object(fields.Datetime, 'now', return_value=later):
            as_taller.write({
                'cost_line_ids': [Command.create({'kind': 'gold', 'description': 'Oro blanco 14K',
                                                  'quantity': 4, 'uom': 'g', 'unit_cost': 1500}),
                                  Command.create({'kind': 'melee', 'description': 'redondo 1.2 mm',
                                                  'quantity': 20, 'uom': 'pz', 'unit_cost': 400})],
                'labor_cost': 3000, 'profit_percent': 10, 'price_note': 'Oro a $1,500 el gramo hoy',
            })
            gold, melee = as_taller.cost_line_ids
            self.assertEqual(gold.waste_percent, 10, 'merma estándar del oro')
            self.assertAlmostEqual(gold.charged_qty, 4.4)
            self.assertTrue(melee.supplied_by_company, 'las piedras las entrega la empresa')
            self.assertEqual(melee.subtotal, 0)
            self.assertEqual(request.profit_amount, 960)
            self.assertEqual(request.workshop_price, 10560, '(4.4 g × 1,500 + 3,000) + 10% de utilidad')
            self.assertIn('20 Melees', request.company_material)
            as_taller.action_send_price()
        self.assertEqual(request.state, 'quoted')
        # El precio de Taller es lo que Taller le cobra a la empresa; la vendedora pone el del cliente.
        self.assertEqual(line.workshop_cost, 10560)
        self.assertEqual(line.price_unit, 0, 'el precio al cliente lo pone la vendedora (no el de lista)')
        if 'purchase_price' in line._fields:
            self.assertEqual(line.purchase_price, 10560, 'costo para el margen')
        self.assertEqual(order.workshop_unpriced_count, 1)
        with self.assertRaisesRegex(UserError, 'precio para el cliente'):
            order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self.assertEqual(order.workshop_quoted_count, 1)
        action = order.with_user(self.seller).action_open_client_price()
        prices = self.env['workshop.client.price.wizard'].with_user(self.seller).with_context(action['context']).create({})
        self.assertEqual(prices.line_ids.workshop_cost, 10560)
        with self.assertRaisesRegex(UserError, 'Pon el precio'):
            prices.action_apply()
        prices.line_ids.client_price = 9000
        self.assertTrue(prices.line_ids.below_cost)
        prices.action_apply()
        self.assertTrue(order.workshop_below_cost)
        prices = self.env['workshop.client.price.wizard'].with_user(self.seller).with_context(action['context']).create({})
        self.assertEqual(prices.line_ids.client_price, 9000, 'abre con el precio que ya tenía')
        prices.line_ids.client_price = 18000
        self.assertEqual((prices.line_ids.margin, round(prices.line_ids.margin_percent)), (7440, 70))
        self.assertEqual(prices.amount_margin, 7440)
        prices.action_apply()
        self.assertFalse(order.workshop_below_cost)
        self.assertEqual(order.workshop_unpriced_count, 0)
        self.assertTrue(order.price_validity_applies)
        self.assertIn(self.seller.partner_id, request.message_ids[:1].sudo().notified_partner_ids)
        self.assertEqual(request.message_ids[:1].sudo().notification_ids.mapped('notification_type'), ['inbox'])
        self.assertEqual(order.price_start_date, later, 'empieza la vigencia de 24 h')
        self.assertTrue(order.message_ids.filtered(lambda m: 'Taller cotizó' in (m.body or '')))
        with patch.object(fields.Datetime, 'now', return_value=later + timedelta(hours=2)):
            order.invalidate_recordset(['price_expired'])
            order.with_user(self.seller).action_confirm()
        self.assertEqual(order.state, 'sale')
        self.assertEqual(request.state, 'material', 'primero la revisa la encargada del material')

        # La información pasa sola al folio (prefijo de la empresa que vendió).
        folio = request.folio_id
        self.assertTrue(folio.code.startswith('DP'))
        self.assertEqual(folio.company_id, self.company)
        self.assertIn(NOTES, folio.description)
        self.assertIn('Doble Halo', folio.description)
        self.assertEqual(folio.photo_count, 3)
        self.assertEqual(set(folio.photo_ids.mapped('res_model')), {'folio.folio'})
        self.assertTrue(folio.is_express)
        self.assertEqual(order.workshop_folio_ids, folio)
        self.assertEqual(line.workshop_folio_code, folio.code)
        confirmed = request.message_ids.filtered(lambda m: 'Venta confirmada' in (m.body or ''))
        self.assertIn(self.buyer.partner_id, confirmed.sudo().notified_partner_ids, 'aviso a la encargada')
        self.assertNotIn(self.pricer.partner_id, confirmed.sudo().notified_partner_ids, 'Taller espera la revisión')
        self.assertIn('Piedras que pide la cotización', confirmed.body)
        self.assertEqual(request.activity_ids.user_id, self.buyer)
        self.assertFalse(self.env['stock.picking'].search([('folio_id', '=', folio.id)]), 'el sobre lo arma ella')
        self.assertEqual(order.order_line[:1].price_unit, 18000, 'precio al cliente')
        with self.assertRaises(UserError):
            request.with_user(self.seller).action_open_accept()
        with self.assertRaises(UserError):
            request.with_user(self.seller).action_release_to_workshop()

        # La encargada arma el sobre: el diamante pide número de serie y corte; los melees llegan después.
        as_buyer = self._as(request, self.buyer)
        self.assertTrue(as_buyer.can_review_material)
        Envelope = self._as(self.env['workshop.envelope.wizard'], self.buyer).with_context(
            as_buyer.action_open_envelope()['context'])
        with self.assertRaisesRegex(UserError, 'el corte'):
            Envelope.create({'line_ids': [Command.create({'product_id': self.diamond.id, 'lot_id': self.lot.id})]}).action_apply()
        with self.assertRaisesRegex(UserError, 'qué piedra falta'):
            Envelope.create({'still_missing': True, 'line_ids': [Command.create({
                'product_id': self.diamond.id, 'lot_id': self.lot.id, 'stone_cut': 'oval'})]}).action_apply()
        Envelope.create({'still_missing': True, 'missing_note': '20 melees llegan mañana',
                         'line_ids': [Command.create({'product_id': self.diamond.id, 'lot_id': self.lot.id,
                                                      'stone_cut': 'oval'})]}).action_apply()
        self.assertEqual(self.lot.stone_cut, 'oval', 'el corte queda en el número de serie')
        envelope = self.env['stock.picking'].search([('folio_id', '=', folio.id)])
        self.assertEqual((envelope.state, envelope.workshop_kind), ('done', 'deliver'))
        self.assertEqual(envelope.location_id, self.stock)
        self.assertEqual(envelope.location_dest_id, self.company.workshop_location_id)
        workshop_loc = self.company.workshop_location_id
        self.assertEqual(self._qty(self.diamond, self.stock), 0, 'Didiamant: -1 en Existencias')
        self.assertEqual(self._qty(self.diamond, workshop_loc), 1, '+1 En Taller, el mismo número de serie')
        self.assertEqual(self.diamond.with_company(self.company).qty_available, 1, 'sigue siendo de la empresa')
        self.assertEqual(request.material_note, '20 melees llegan mañana')
        self.assertIn('GIA-0001', folio.message_ids[:1].body)
        with self.assertRaisesRegex(UserError, 'No alcanza'):
            Envelope.create({'line_ids': [Command.create({'product_id': self.melee.id, 'quantity': 500})]}).action_apply()

        # Pide a Corpdiam lo que falta: solicitud de compra de su empresa a Corpdiam.
        Purchase = self._as(self.env['workshop.stone.purchase.wizard'], self.buyer).with_context(
            as_buyer.action_open_stone_purchase()['context'])
        Purchase.create({'line_ids': [Command.create({'product_id': self.diamond.id, 'quantity': 1,
                                                      'description': 'oval 1 ct G VS1'})]}).action_apply()
        po = self.env['purchase.order'].search([('origin', 'ilike', folio.code)])
        self.assertEqual((po.partner_id, po.company_id, po.state), (self.corpdiam.partner_id, self.company, 'draft'))
        self.assertIn(order.name, po.origin)

        # Sobre impreso con QR y las piedras (ya sin botón ni entrada en «Imprimir»: lo reemplaza la etiqueta).
        self.assertFalse(self.env.ref('corpdiam_workshop_quote.action_report_workshop_envelope').binding_model_id)
        html = self.env['ir.actions.report']._render_qweb_html(
            'corpdiam_workshop_quote.report_workshop_envelope', request.ids)[0].decode()
        self.assertIn(folio.code, html)
        self.assertIn('GIA-0001', html)
        self.assertIn('Oval', html)
        self.assertIn('data:image/png;base64', html)

        # Etiqueta 10 × 5 de la etiquetadora: clienta, descripción compacta, piedras como las anota
        # Taller («1 - 1 ct diamante») y lo que falta.
        self.assertEqual(as_buyer.action_print_envelope_label()['report_name'],
                         'corpdiam_workshop_quote.report_workshop_envelope_label')
        values = request._label_values()
        self.assertEqual(values['folio'], folio.code)
        self.assertEqual(values['client'], 'Clienta')
        self.assertEqual(values['stones'], ['1 - 1 ct diamante · S/N GIA-0001'])
        self.assertEqual(values['missing'], '20 melees llegan mañana')
        self.assertIn('// VENDEDORA: %s' % self.seller.name, values['description'])
        self.assertNotIn('pv $', values['description'], 'el precio de venta no va en la etiqueta')
        self.assertIn('pv $', folio.compact_description, 'en el histórico sí va el precio de Taller')
        self.assertIn(' '.join(NOTES.split())[:40], values['description'])
        label = self.env['ir.actions.report']._render_qweb_html(
            'corpdiam_workshop_quote.report_workshop_envelope_label', request.ids)[0].decode()
        for text in (folio.code, 'Clienta', 'GIA-0001', 'FALTA', 'data:image/png;base64'):
            self.assertIn(text, label)
        self.assertNotIn('pv $', label)

        # Libera a Taller (aunque falten los melees): ahora sí le llega a Taller.
        as_buyer.action_release_to_workshop()
        self.assertEqual(request.state, 'won')
        self.assertEqual(request.material_checked_by, self.buyer)
        self.assertIn('Oval', folio.sudo().cut_label or '', 'el corte del sobre se vuelve filtro del folio')
        released = request.message_ids[:1]
        self.assertIn(self.pricer.partner_id, released.sudo().notified_partner_ids)
        self.assertIn('GIA-0001', released.body)
        self.assertIn('Por llegar', released.body)
        self.assertFalse(request.activity_ids)

        # La vendedora lo consulta, no lo cambia; otra empresa ni lo ve.
        as_seller = self._as(folio, self.seller)
        self.assertEqual(as_seller.read(['code'])[0]['code'], folio.code)
        self.assertFalse(as_seller.can_edit_description)
        with self.assertRaises(UserError):
            as_seller.write({'is_express': False})
        self.assertFalse(self._as(self.env['folio.folio'], self.other_seller).search([('id', '=', folio.id)]))
        self.assertTrue(self._as(self.env['folio.folio'], self.pricer).search([('id', '=', folio.id)]))


        # Taller acepta: taller de trabajo y fechas; el folio pasa a Producción y Ventas se entera.
        with self.assertRaises(UserError):
            request.with_user(self.seller).action_open_accept()
        action = self._as(request, self.pricer).action_open_accept()
        # Como en el navegador (vista real del diálogo): abre con la pieza y su folio.
        dialog = Form(self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(action['context']))
        self.assertEqual(dialog.folio_id, folio)
        self.assertEqual(dialog.sale_order_name, request.sale_order_name)
        # Recepción en el mismo paso: propuesta en Mississippi (sin traslado), no en Reforma.
        dialog.workshop_id = self.env.ref('corpdiam_folio.workshop_rfm')
        self.assertFalse(dialog.received_here)
        dialog.workshop_id = self.env.ref('corpdiam_folio.workshop_mss')
        self.assertTrue(dialog.received_here)
        wizard = self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(action['context']).create({
            'workshop_id': self.env.ref('corpdiam_folio.workshop_mss').id,
            'commitment_date': date(2026, 12, 10),
            'planned_date_start': date(2026, 11, 23), 'planned_date_end': date(2026, 12, 5),
        })
        wizard.action_accept()
        self.assertEqual(request.state, 'accepted')
        self.assertEqual(folio.workshop_id, self.env.ref('corpdiam_folio.workshop_mss'))
        self.assertEqual(folio.planned_date_end, date(2026, 12, 5))
        self.assertEqual(folio.commitment_date, date(2026, 12, 10))
        self.assertTrue(folio.stage_id.is_queue)
        self.assertEqual(folio.custody_workshop_id, self.env.ref('corpdiam_folio.workshop_mss'),
                         'el sobre queda recibido al autorizar: sin traslado ni «Confirmar recepción» aparte')
        self.assertFalse(folio.needs_transfer)
        self.assertIn(self.seller.partner_id, request.message_ids[:1].sudo().notified_partner_ids)
        self.assertIn('Taller autorizó', order.message_ids[:1].body)

        # Cotización de Taller a la empresa que vendió, al precio de Taller; se confirma al cerrar.
        taller_order = request.sudo().workshop_order_id
        self.assertEqual(taller_order.company_id, self.other)
        self.assertEqual(taller_order.partner_id, self.company.partner_id)
        self.assertEqual(taller_order.state, 'draft')
        self.assertEqual(taller_order.order_line.price_unit, 10560)
        self.assertEqual(len(as_taller.final_cost_line_ids), 2, 'el costo real arranca con lo cotizado')
        self.assertEqual(request.final_price, 10560)
        self.assertEqual(taller_order.order_line.product_id, line.product_id)
        self.assertFalse(taller_order.order_line.task_id)
        self.assertFalse(taller_order.order_line.project_id)
        self.assertIn(folio.code, taller_order.client_order_ref)

        # Cierre: solo con la pieza entregada y el material de la empresa cuadrado.
        as_taller.write({'final_labor_cost': 3500, 'final_note': 'Retrabajo en el halo'})
        self.assertEqual(request.final_price, 11110)
        self.assertEqual(request.final_difference, 550)
        with self.assertRaisesRegex(UserError, 'Calidad'):
            as_taller.action_close_cost()
        folio.sudo().stage_id = self.env['folio.stage'].search([('is_final', '=', True)], limit=1)

        # Llegan los melees: la encargada los mete al sobre y ya no falta nada.
        self._as(self.env['workshop.envelope.wizard'], self.buyer).with_context(default_request_id=request.id).create({
            'still_missing': False,
            'line_ids': [Command.create({'product_id': self.melee.id, 'quantity': 20})]}).action_apply()
        self.assertFalse(request.material_note)
        self.assertIn(self.pricer.partner_id, request.message_ids[:1].sudo().notified_partner_ids,
                      'Taller recibe el aviso de la entrega')
        with self.assertRaisesRegex(UserError, 'cuadra el material'):
            as_taller.action_close_cost()

        # Taller pide 4 melees más, con justificación; la encargada los entrega.
        Wizard = self._as(self.env['workshop.material.wizard'], self.pricer)
        with self.assertRaises(UserError):
            Wizard.create({'folio_id': folio.id, 'mode': 'request', 'product_id': self.melee.id,
                           'quantity': 4}).action_apply()
        Wizard.create({'folio_id': folio.id, 'mode': 'request', 'product_id': self.melee.id, 'quantity': 4,
                       'note': 'Se rompieron dos al engastar y el halo lleva 2 más'}).action_apply()
        extra = self.env['stock.picking'].search([('folio_id', '=', folio.id), ('workshop_kind', '=', 'extra')])
        self.assertIn(extra.state, ('confirmed', 'assigned'), 'por entregar')
        self.assertIn('Se rompieron', extra.workshop_note)
        self.assertEqual(extra.activity_ids.user_id, self.buyer)
        self.assertTrue(folio.workshop_material_pending)
        self._deliver(extra, {self.melee: 4})
        self.assertEqual(extra.state, 'done')
        folio.invalidate_recordset()
        self.assertFalse(folio.workshop_material_pending)

        # En el folio: devolver 2 melees que sobraron, y un clic para lo usado.
        folio.invalidate_recordset()
        rows = self._as(folio._material_rows(), self.pricer)
        melee_row = rows.filtered(lambda r: r.product_id == self.melee)
        self.assertEqual(melee_row.qty_in, 24)
        with self.assertRaises(UserError):
            self._as(melee_row, self.seller).action_used()
        action = melee_row.action_open_other()
        Wizard.with_context(action['context']).create({'mode': 'return', 'quantity': 2}).action_apply()
        self.assertEqual(self._qty(self.melee, self.stock), 100 - 24 + 2)
        with self.assertRaisesRegex(UserError, 'solo hay'):
            Wizard.with_context(action['context']).create({'mode': 'used', 'quantity': 30}).action_apply()
        self._as(folio._material_rows(), self.pricer).filtered(
            lambda r: r.product_id == self.melee).action_used()
        self.assertTrue(folio.workshop_material_open, 'falta el diamante')
        self._as(folio, self.pricer).action_workshop_material_all_used()
        folio.invalidate_recordset()
        self.assertFalse(folio.workshop_material_open)
        used = self.company.workshop_used_location_id
        self.assertEqual(self._qty(self.melee, used), 22)
        self.assertEqual(self._qty(self.diamond, used), 1)
        self.assertEqual(self._qty(self.diamond, workshop_loc), 0)
        melee_row = folio._material_rows().filtered(lambda r: r.product_id == self.melee)
        self.assertEqual((melee_row.qty_in, melee_row.qty_used, melee_row.qty_returned, melee_row.qty_at_workshop),
                         (24, 22, 2, 0))
        # La pestaña Material se abre para Taller (sin permisos de Inventario) y para la vendedora.
        spec = {'workshop_material_ids': {'fields': {'product_id': {'fields': {'display_name': {}}},
                                                     'lot_name': {}, 'qty_at_workshop': {}}},
                'workshop_material_pending': {}, 'workshop_material_open': {}, 'workshop_material_picking_count': {}}
        for user in (self.pricer, self.seller):
            data = self._as(folio, user).web_read(spec)[0]
            self.assertEqual(len(data['workshop_material_ids']), 2)
        self.assertIn('GIA-0001', [r['lot_name'] for r in data['workshop_material_ids']])
        as_taller.action_close_cost()
        self.assertEqual(request.state, 'closed')
        self.assertEqual(taller_order.state, 'sale')
        # La compra a Taller (regla entre empresas) queda ligada a la venta del cliente, como con «SdC Taller».
        if 'auto_sale_order_id' in self.env['purchase.order']._fields:
            ic_po = self.env['purchase.order'].create({
                'partner_id': self.other.partner_id.id, 'company_id': self.company.id, 'origin': taller_order.name,
                'auto_sale_order_id': taller_order.id})
            self.assertIn(order.name, ic_po.origin.split())
            self.assertIn(self.seller.partner_id, ic_po.message_partner_ids)
            if ic_po.STUDIO_SALE_ON_PURCHASE in ic_po._fields:
                self.assertEqual(ic_po[ic_po.STUDIO_SALE_ON_PURCHASE], order)
        self.assertEqual(taller_order.order_line.price_unit, 11110)
        self.assertFalse(taller_order.order_line.task_id)
        self.assertIn(self.seller.partner_id, request.message_ids[:1].sudo().notified_partner_ids)
        with self.assertRaises(UserError):
            as_taller.write({'final_labor_cost': 1})

    def _qty(self, product, location):
        return sum(self.env['stock.quant'].search([('product_id', '=', product.id),
                                                   ('location_id', '=', location.id)]).mapped('quantity'))

    def _deliver(self, picking, quantities):
        """La encargada del material arma el traslado en Inventario y lo valida."""
        picking = picking.with_user(self.buyer).with_company(self.company)
        for product, qty in quantities.items():
            move = picking.move_ids.filtered(lambda m: m.product_id == product)
            if not move:
                picking.write({'move_ids': [Command.create({
                    'product_id': product.id, 'product_uom_qty': qty, 'product_uom': product.uom_id.id,
                    'location_id': picking.location_id.id, 'location_dest_id': picking.location_dest_id.id})]})
        if picking.state == 'draft':
            picking.action_confirm()
        picking.action_assign()
        picking.move_ids.picked = True
        picking.button_validate()

    def test_sibling_pieces_continue_the_folio(self):
        """Dos fabricaciones en la misma venta (p. ej. argollas de matrimonio): D00223 y D00223.1,
        ligadas para ir y salir juntas. Con el interruptor apagado, cada una lleva su número."""
        order = self._order()
        first = self._add_fabrication(order, entry_type='direct', is_express=False)
        second = self._add_fabrication(order, entry_type='direct', is_express=False)
        order.order_line.price_unit = 25000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        base, sister = first.workshop_request_ids.folio_id, second.workshop_request_ids.folio_id
        self.assertEqual(sister.code, base.code + '.1')
        self.assertEqual(sister.set_parent_id, base)
        self.assertEqual((base.set_label, sister.set_label), (sister.code, base.code))
        self.assertEqual(self.env['folio.folio'].search([('code', 'ilike', base.code)]), base | sister)
        self.company.workshop_sibling_folio_enabled = False
        order2 = self._order()
        self._add_fabrication(order2, entry_type='direct', is_express=False)
        self._add_fabrication(order2, entry_type='direct', is_express=False)
        order2.order_line.price_unit = 25000
        order2.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        folios = order2.order_line.workshop_request_ids.folio_id
        self.assertEqual(len(folios), 2)
        self.assertFalse(folios.set_parent_id)
        self.assertFalse(any('.' in code for code in folios.mapped('code')))

    def test_direct_sale_skips_quote_but_not_material(self):
        """Venta directa: ya vendida, sin cotizar; igual pasa por la encargada del material y Taller
        la autoriza con las tres fechas (cliente, compromiso y meta interna con colchón)."""
        order = self._order()
        line = self._add_fabrication(order, photos=2, entry_type='direct', is_express=False,
                                     commitment_date=date(2026, 12, 8))
        request = line.workshop_request_ids
        self.assertEqual((request.entry_type, request.state, request.is_express), ('direct', 'draft', False))
        self.assertEqual((order.workshop_direct_count, order.workshop_draft_count), (1, 0))
        with self.assertRaisesRegex(UserError, 'Es venta directa'):
            request.with_user(self.seller).action_send_to_workshop()
        with self.assertRaisesRegex(UserError, 'fotos'):
            order.with_user(self.seller).action_confirm()   # le falta una foto
        request.with_user(self.seller).photo_ids = [Command.link(self._photos(1).id)]
        line.price_unit = 0
        with self.assertRaisesRegex(UserError, 'precio de venta'):
            order.with_user(self.seller).action_confirm()
        line.price_unit = 25000
        self.assertTrue(order.price_validity_applies, 'sin cotización pendiente, la venta usa su vigencia normal')
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self.assertEqual((order.state, request.state), ('sale', 'material'), 'la encargada revisa el sobre')
        folio = request.folio_id
        self.assertEqual((folio.entry_type, folio.client_date), ('direct', date(2026, 12, 8)))
        self.assertEqual(folio.seller_id, self.seller, 'la vendedora se ve junto al folio')
        self.assertIn('venta directa', request.message_ids.filtered(
            lambda m: 'Venta confirmada' in (m.body or ''))[:1].body.lower() + request._format_price())

        self._as(request, self.buyer).action_release_to_workshop()
        self.assertEqual(request.state, 'won')
        self.assertIn('sin cotizar', request.message_ids[:1].body)

        # Taller promete el 12 (el cliente pidió el 8): meta interna = 12 − 2 días de colchón.
        self.company.workshop_buffer_days = 2
        if 'workshop_lead_days_enabled' in self.company._fields:
            # Esta prueba es de la regla del colchón; los días por tipo de trabajo se prueban en el calendario.
            self.env['res.company'].search([]).workshop_lead_days_enabled = False
        # Lo autoriza Producción (Karen) desde el folio, sin ser de precios.
        self.assertTrue(self._as(self.env['folio.folio'], self.produccion).search(
            [('entry_pending', '=', True), ('id', '=', folio.id)]), 'sale en «Por autorizar entrada»')
        with self.assertRaises(UserError):
            self._as(folio, self.seller).action_authorize_entry()
        action = self._as(folio, self.produccion).action_authorize_entry()
        Wizard = self._as(self.env['workshop.accept.wizard'], self.produccion).with_context(action['context'])
        wizard = Wizard.create({'workshop_id': self.env.ref('corpdiam_folio.workshop_rfm').id,
                                'commitment_date': date(2026, 12, 12), 'planned_date_start': date(2026, 12, 1)})
        self.assertEqual(wizard.client_date, date(2026, 12, 8))
        self.assertEqual(wizard.planned_date_end, date(2026, 12, 10))
        self.assertTrue(wizard.is_late_for_client)
        with Form(wizard) as form:
            form.commitment_date = date(2026, 12, 15)
            self.assertEqual(form.planned_date_end, date(2026, 12, 12),
                             'se recalcula: 15 − 2 = domingo 13, se adelanta al sábado 12')
            form.planned_date_end = date(2026, 12, 9)   # Karen/Anahí la adelantan (p. ej. por un vaciado)
        wizard.planned_date_end = date(2026, 12, 16)
        with self.assertRaisesRegex(UserError, 'después de la fecha compromiso'):
            wizard.action_accept()
        wizard.planned_date_end = date(2026, 12, 9)
        wizard.action_accept()
        self.assertEqual((folio.client_date, folio.commitment_date, folio.planned_date_end),
                         (date(2026, 12, 8), date(2026, 12, 15), date(2026, 12, 9)))
        self.assertIn('el cliente la pidió para el 08/12/2026', request.message_ids[:1].body)
        self.assertEqual(request.accepted_by, self.produccion)
        self.assertFalse(folio.custody_workshop_id, 'Reforma: el sobre todavía no llega')
        self.assertTrue(folio.needs_transfer, 'queda pendiente de traslado')
        self.assertFalse(folio.entry_pending)
        self.assertEqual(request.sudo().workshop_order_id.order_line.price_unit, 0,
                         'Taller pone su costo al cerrar')

    def test_three_distinct_photos(self):
        """La misma foto subida 3 veces (o reducida) no cuenta: se piden 3 ángulos distintos."""
        import io
        from PIL import Image
        from odoo.addons.corpdiam_workshop_quote.models.photo_check import distinct_photo_count
        same = sample_png(7)
        smaller = io.BytesIO()
        Image.open(io.BytesIO(same)).resize((16, 16)).save(smaller, format='PNG')
        Attachment = self.env['ir.attachment'].with_user(self.seller)
        photos = Attachment.create([
            {'name': 'frente.png', 'raw': same, 'res_model': 'workshop.fabrication.wizard'},
            {'name': 'frente copia.png', 'raw': same, 'res_model': 'workshop.fabrication.wizard'},
            {'name': 'frente chica.png', 'raw': smaller.getvalue(), 'res_model': 'workshop.fabrication.wizard'},
        ])
        count, groups = distinct_photo_count(photos)
        self.assertEqual((count, len(groups), len(groups[0])), (1, 1, 3))
        # El cliente web lee con bin_size: la pantalla debe decir lo mismo que el servidor.
        self.assertEqual(distinct_photo_count(photos.with_context(bin_size=True))[0], 1)
        order = self._order()
        wizard = self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': self.tmpl.id,
            'notes': NOTES, 'photo_ids': [Command.set(photos.ids)]})
        self.assertFalse(wizard.capture_ok)
        self.assertIn('repetidas', wizard.capture_status)
        wizard.action_add()
        request = order.order_line[-1:].workshop_request_ids
        self.assertEqual(request.photo_count, 1)
        self.assertIn('frente copia', request.photo_repeated)
        with self.assertRaisesRegex(UserError, 'repetidas'):
            request.with_user(self.seller).action_send_to_workshop()
        request.with_user(self.seller).photo_ids = [Command.set(photos[:1].ids + self._photos(2).ids)]
        self.assertEqual((request.photo_count, request.photo_repeated), (3, False))
        request.with_user(self.seller).action_send_to_workshop()
        self.assertEqual(request.state, 'requested')

    def test_line_direct_sale_needs_no_photos(self):
        """Venta directa de una pieza de línea: basta la descripción. Diseño/render y cotizaciones
        siguen pidiendo 3 fotos distintas; el interruptor de la empresa lo regresa a 3."""
        self.tmpl.workshop_piece_type = 'line'
        order = self._order()
        request = self._add_fabrication(order, photos=0, entry_type='direct', is_express=False).workshop_request_ids
        self.assertEqual(request.required_photos, 0)
        self.assertFalse(request.capture_missing)
        self.company.workshop_line_direct_no_photos = False
        request.invalidate_recordset(['required_photos', 'capture_missing'])
        self.assertEqual(request.required_photos, 3)
        self.company.workshop_line_direct_no_photos = True
        self.tmpl.workshop_piece_type = 'design'
        request.invalidate_recordset(['piece_type', 'required_photos', 'capture_missing'])
        self.assertEqual(request.required_photos, 3, 'diseño / render: siempre 3 fotos')
        self.assertIn('Fotos', request.capture_missing)
        self.tmpl.workshop_piece_type = 'line'
        request.invalidate_recordset(['piece_type', 'required_photos', 'capture_missing'])
        order.order_line.price_unit = 9000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self.assertEqual(request.folio_id._get_capture_missing(), [], 'el folio tampoco pide fotos')

    def test_product_piece_type_by_name(self):
        Product = self.env['product.template']
        names = {'Fabricación-Molde-Anillo de diseño para joyería SKU BRM1 prueba': 'line',
                 'Fabricación de Anillo Lady Di (Render) prueba': 'design',
                 'Fabricación de Anillo de Diseño prueba': 'design',
                 'Fabricación de Argolla prueba': 'line'}
        products = Product.create([{'name': n, 'sale_ok': True, 'workshop_kind': 'fabrication'} for n in names])
        Product._classify_workshop_piece_type()
        self.assertEqual(dict(zip(products.mapped('name'), products.mapped('workshop_piece_type'))), names)

    def test_express_by_date(self):
        """Exprés sola por fecha: línea con menos de 5 días hábiles, diseño con menos de 10."""
        from odoo.addons.corpdiam_workshop_quote.models.workshop_rules import business_days_until
        friday = date(2026, 12, 4)
        self.assertEqual(business_days_until(friday, date(2026, 12, 7)), 1, 'el fin de semana no cuenta')
        self.assertEqual(business_days_until(friday, date(2026, 12, 11)), 5)
        today = fields.Date.context_today(self.env.user)
        self.tmpl.workshop_piece_type = 'line'
        order = self._order()
        soon = self._add_fabrication(order, is_express=False, commitment_date=today + timedelta(days=3))
        later = self._add_fabrication(order, is_express=False, commitment_date=today + timedelta(days=21))
        self.assertTrue(soon.workshop_request_ids.is_express)
        self.assertFalse(later.workshop_request_ids.is_express)
        self.tmpl.workshop_piece_type = 'design'
        design = self._add_fabrication(order, is_express=False, commitment_date=today + timedelta(days=10))
        self.assertTrue(design.workshop_request_ids.is_express, 'diseño: menos de 2 semanas hábiles')
        self.company.workshop_express_design_days = 0
        off = self._add_fabrication(order, is_express=False, commitment_date=today + timedelta(days=3))
        self.assertFalse(off.workshop_request_ids.is_express, '0 = regla apagada')

    def test_suggested_workshop_and_18k_only_reforma(self):
        Workshop = self.env['folio.workshop']
        mss, rfm = self.env.ref('corpdiam_folio.workshop_mss'), self.env.ref('corpdiam_folio.workshop_rfm')
        self.assertEqual((Workshop._suggest('line'), Workshop._suggest('design')), (mss, rfm))
        self.assertEqual(Workshop._suggest('line', is_18k=True), rfm, '18k va a Reforma aunque sea de línea')
        folio = self.env['folio.folio'].create({'company_id': self.company.id,
                                                'description': 'Argolla media caña oro amarillo 18k talla 7'})
        self.assertTrue(folio._is_18k())
        with self.assertRaisesRegex(ValidationError, 'no trabaja 18k'):
            folio.workshop_id = mss
        folio.workshop_id = rfm
        self.assertEqual(folio.workshop_id, rfm)

    def test_service_sale_creates_its_folio(self):
        """«+ Servicio»: al confirmar la venta se crea su folio tipo Servicio (sin fecha, sin fotos
        obligatorias), con la vendedora; no se duplica."""
        service = self.env['product.template'].create({
            'name': 'Servicio-Cambio de Talla prueba', 'type': 'service', 'sale_ok': True, 'list_price': 450,
            'workshop_kind': 'service'})
        order = self._order()
        self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'service', 'product_tmpl_id': service.id,
            'notes': 'Subir de talla 6 a 7'}).action_add()
        line = order.order_line
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        folio = line.workshop_service_folio_id
        self.assertTrue(folio)
        self.assertEqual((folio.work_kind, folio.company_id, folio.seller_id), ('service', self.company, self.seller))
        self.assertEqual(line.workshop_folio_code, folio.code)
        self.assertEqual(folio._get_capture_missing(), [], 'el servicio no pide fotos')
        self.assertIn('talla', folio.description.lower())
        order._create_service_folios()
        self.assertEqual(self.env['folio.folio'].search_count([('service_line_id', '=', line.id)]), 1)
        with self.assertRaises(UserError):
            folio.with_user(self.seller).description = 'otra cosa'
        self.company.workshop_service_folio_enabled = False
        order2 = self._order()
        self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order2.id, 'kind': 'service', 'product_tmpl_id': service.id}).action_add()
        order2.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self.assertFalse(order2.order_line.workshop_service_folio_id, 'interruptor apagado')

    def test_required_and_numeric_options(self):
        from odoo.addons.corpdiam_workshop_quote.models.product_attribute import parse_number
        self.assertEqual([parse_number(t) for t in ('6,5', '2.3 mm', '0.75ct', 'dos', '')],
                         ['6.5', '2.3', '0.75', None, None])
        width = self.env['product.attribute'].create({
            'name': 'Ancho Argollas prueba', 'create_variant': 'no_variant', 'display_type': 'select',
            'workshop_required': True, 'workshop_numeric': True,
            'value_ids': [Command.create({'name': '----'}), Command.create({'name': '2.0mm'}),
                          Command.create({'name': 'Otro', 'is_custom': True})]})
        tmpl = self.env['product.template'].create({
            'name': 'Fabricación de Argolla prueba', 'type': 'service', 'sale_ok': True, 'list_price': 600,
            'workshop_kind': 'fabrication',
            'attribute_line_ids': [Command.create({'attribute_id': width.id, 'value_ids': [Command.set(width.value_ids.ids)]})]})
        wizard = self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': self._order().id, 'kind': 'fabrication', 'product_tmpl_id': tmpl.id, 'notes': NOTES,
            'photo_ids': [Command.set(self._photos().ids)]})
        line = wizard.line_ids
        self.assertIn('"required": true', line.options_json)
        with self.assertRaisesRegex(UserError, 'Taller la necesita'):
            wizard.action_add()
        line.value_id = line.attribute_line_id.product_template_value_ids.filtered('is_custom')
        line.custom_value = 'dos milímetros'
        with self.assertRaisesRegex(UserError, 'no es un número'):
            wizard.action_add()
        line.custom_value = '2,5 mm'
        wizard.action_add()
        sale_line = wizard.order_id.order_line
        self.assertEqual(sale_line.product_custom_attribute_value_ids.custom_value, '2.5')

    def test_size_in_quarter_steps(self):
        """Talla de .25 en .25 y dentro del rango (SOP de Taller)."""
        size = self.env['product.attribute'].create({
            'name': 'Talla prueba', 'create_variant': 'no_variant', 'display_type': 'select',
            'workshop_numeric': True, 'workshop_num_step': 0.25, 'workshop_num_min': 3, 'workshop_num_max': 13,
            'value_ids': [Command.create({'name': 'Otra', 'is_custom': True})]})
        self.assertFalse(size._workshop_number_problem('6.75'))
        self.assertRegex(size._workshop_number_problem('6.3'), r'de 0\.25 en 0\.25 \(por ejemplo 6, 6\.25, 6\.5, 6\.75\)')
        self.assertRegex(size._workshop_number_problem('15'), 'va de 3 a 13')
        self.assertEqual(size._workshop_number_hint(), 'de 3 a 13, de 0.25 en 0.25')
        tmpl = self.env['product.template'].create({
            'name': 'Fabricación de Anillo talla prueba', 'type': 'service', 'sale_ok': True, 'list_price': 600,
            'workshop_kind': 'fabrication',
            'attribute_line_ids': [Command.create({'attribute_id': size.id, 'value_ids': [Command.set(size.value_ids.ids)]})]})
        wizard = self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': self._order().id, 'kind': 'fabrication', 'product_tmpl_id': tmpl.id, 'notes': NOTES,
            'photo_ids': [Command.set(self._photos().ids)]})
        wizard.line_ids.value_id = wizard.line_ids.attribute_line_id.product_template_value_ids
        wizard.line_ids.custom_value = '6,3'
        with self.assertRaisesRegex(UserError, 'en 0.25'):
            wizard.action_add()
        wizard.line_ids.custom_value = '6,25'
        wizard.action_add()
        self.assertEqual(wizard.order_id.order_line.product_custom_attribute_value_ids.custom_value, '6.25')

    def test_buffer_days_not_negative(self):
        with self.assertRaises(ValidationError):
            self.company.workshop_buffer_days = -1

    def test_my_pieces_only_mine_and_simple_status(self):
        """«Mis piezas»: cada vendedora solo ve lo suyo (aunque tenga «Todos los documentos»), con el
        estado en palabras simples; Taller no ve el nombre del cliente."""
        colleague = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'colega_wq', 'login': 'colega_wq', 'company_id': self.company.id,
            'company_ids': [(6, 0, self.company.ids)],
            'group_ids': [(6, 0, [self.env.ref('sales_team.group_sale_salesman_all_leads').id])]})
        order = self._order()
        request = self._add_fabrication(order).workshop_request_ids
        Request = self.env['workshop.quote.request']
        self.assertTrue(self._as(Request, self.seller).search([('id', '=', request.id)]))
        self.assertFalse(self._as(Request, colleague).search([('id', '=', request.id)]),
                         'otra vendedora de la misma empresa no la ve')
        self.assertEqual(request.seller_step, 'quote')
        self.assertEqual(self._as(request, self.seller).customer_name, 'Clienta')
        self.assertFalse(self._as(request, self.pricer).customer_name, 'Taller no ve al cliente')
        order.with_user(self.seller).action_request_workshop_quote()
        request.sudo().write({'labor_cost': 5000})
        request.sudo().action_send_price()
        order.order_line.with_user(self.seller).price_unit = 9000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self.assertEqual(request.seller_step, 'preparing')
        request.sudo().state = 'accepted'
        folio = request.folio_id.sudo()
        folio.stage_id = self.env.ref('corpdiam_folio.stage_design')
        self.assertEqual(request.seller_step, 'design')
        folio.stage_id = self.env.ref('corpdiam_folio.stage_fabrication')
        self.assertEqual(request.seller_step, 'production')
        folio.stage_id = self.env.ref('corpdiam_folio.stage_done')
        self.assertEqual(request.seller_step, 'quality')
        folio.stage_id = self.env.ref('corpdiam_folio.stage_delivered')
        self.assertEqual((request.seller_step, request.seller_progress), ('ready', 100))
        self.assertIn('fa-check-circle', request.seller_timeline)
        request.sudo().state = 'closed'
        self.assertTrue(request.is_archived_piece, 'queda en su archivo para reentradas')
        action = self.env.ref('corpdiam_workshop_quote.workshop_quote_request_action_my_pieces')
        self._as(Request, self.seller).get_views([(v.view_id.id, v.view_mode) for v in action.view_ids])
        menu = self.env.ref('corpdiam_folio.folio_menu_board_stage')
        self.assertFalse(menu.with_user(self.seller)._filter_visible_menus(), 'sin el tablero de Taller')

    def test_unreadable_photo_does_not_break_cards(self):
        """Una foto que Odoo no puede abrir (AVIF, HEIC…) no rompe las tarjetas y no se deja subir."""
        order = self._order()
        request = self._add_fabrication(order).workshop_request_ids
        broken = self.env['ir.attachment'].sudo().create({
            'name': 'img-123.avif', 'raw': b'\x89PNG\r\n\x1a\n' + b'0' * 64, 'mimetype': 'image/png',
            'res_model': 'workshop.quote.request', 'res_id': request.id})
        self.env.cr.execute('INSERT INTO workshop_quote_request_photo_rel (request_id, attachment_id) VALUES (%s, %s)',
                            (request.id, broken.id))
        request.invalidate_recordset()
        self.assertTrue(request.cover_image, 'usa la siguiente foto que sí se puede ver')
        self._as(request, self.pricer).get_views([(False, 'kanban')])
        self._as(request, self.pricer).web_search_read([('id', '=', request.id)], {'cover_image': {}})
        with self.assertRaisesRegex(ValidationError, 'JPG o PNG'):
            request.sudo().write({'photo_ids': [Command.link(broken.id)], 'state': 'draft'})

    def test_seller_isolation_and_costs_hidden(self):
        order = self._order()
        request = self._add_fabrication(order).workshop_request_ids
        Request = self.env['workshop.quote.request']
        self.assertFalse(self._as(Request, self.other_seller).search([('id', '=', request.id)]),
                         'otra empresa no la ve')
        self.assertTrue(self._as(Request, self.pricer).search([('id', '=', request.id)]))
        with self.assertRaises(AccessError):
            self.env['workshop.quote.cost.line'].with_user(self.seller).search([])

    def test_similar_works(self):
        past = self._order()
        past_line = self._add_fabrication(past)
        past_line.workshop_request_ids.sudo().write({'state': 'quoted'})
        past_line.price_unit = 12345
        past.sudo().with_context(skip_price_validity=True).action_confirm()
        order = self._order()
        request = self._add_fabrication(order).workshop_request_ids
        with self.assertRaisesRegex(UserError, 'Solo Taller'):
            self._as(request, self.seller).action_find_similar()
        self._as(request, self.pricer).action_find_similar()
        self.assertEqual(request.similar_ids[:1].source, past.name)
        self.assertEqual(request.similar_ids[:1].price, 12345)
        self.assertFalse(request.similar_ids[:1].workshop_price)
        # Una vendedora de otra empresa no puede cancelar la solicitud llamando al botón directo.
        with self.assertRaises(AccessError):
            self._as(request, self.other_seller).action_cancel()
        self.assertNotEqual(request.state, 'cancel')
        self._as(request, self.seller).action_cancel()
        self.assertEqual(request.state, 'cancel')

    def test_views_load(self):
        # El botón «SdC Taller» de Studio se oculta (la solicitud ahora es «Solicitar cotización a Taller»).
        sdc = self.env['ir.actions.server'].create({'name': 'SdC prueba', 'model_id': self.env.ref('sale.model_sale_order').id,
                                                    'state': 'code', 'code': 'pass'})
        self.env['ir.ui.view'].create({
            'name': 'sdc prueba', 'model': 'sale.order', 'inherit_id': self.env.ref('sale.view_order_form').id,
            'arch': '<xpath expr="//header" position="inside"><button string="SdC Taller" type="action" name="%d"/></xpath>' % sdc.id})
        views = self.env['sale.order'].with_user(self.seller).get_views([(False, 'form')])
        self.assertIn('action_add_fabrication', views['views']['form']['arch'])
        self.assertRegex(views['views']['form']['arch'], r'<button[^>]*string="SdC Taller"[^>]*invisible="workshop_quote_enabled"')
        for model in ('workshop.envelope.wizard', 'workshop.stone.purchase.wizard'):
            self._as(self.env[model], self.buyer).get_views([(False, 'form')])
        self.env['workshop.client.price.wizard'].with_user(self.seller).get_views([(False, 'form')])
        self._as(self.env['workshop.quote.request'], self.buyer).get_views(
            [(self.env.ref('corpdiam_workshop_quote.workshop_quote_request_view_kanban_material').id, 'kanban')])
        self._as(self.env['workshop.quote.request'], self.pricer).get_views(
            [(False, 'kanban'), (False, 'list'), (False, 'form'), (False, 'search')])
        self.env['workshop.fabrication.wizard'].with_user(self.seller).get_views([(False, 'form')])
        self._as(self.env['workshop.accept.wizard'], self.pricer).get_views([(False, 'form')])
        readonly = self.env.ref('corpdiam_workshop_quote.folio_folio_view_form_readonly')
        arch = self.env['folio.folio'].with_user(self.seller).get_views(
            [(readonly.id, 'form')])['views']['form']['arch']
        self.assertIn('edit="0"', arch)

    def test_close_waits_for_supervisor_approval(self):
        """Con «Solicitar autorización» (sale_confirm_approval), la venta de Taller espera al
        supervisor y se confirma sola cuando la aprueba."""
        if 'approval_state' not in self.env['sale.order']._fields:
            self.skipTest('sin sale_confirm_approval')
        self.pricer.sudo().sale_requires_approval = True
        order = self._order()
        request = self._add_fabrication(order).workshop_request_ids
        order.with_user(self.seller).action_request_workshop_quote()
        as_taller = self._as(request, self.pricer)
        as_taller.write({'labor_cost': 5000})
        as_taller.action_send_price()
        order.order_line.with_user(self.seller).price_unit = 9000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self._as(request, self.buyer).action_release_to_workshop()
        self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(default_request_id=request.id).create({
            'workshop_id': self.env.ref('corpdiam_folio.workshop_mss').id, 'commitment_date': date(2026, 12, 10),
            'planned_date_start': date(2026, 11, 23), 'planned_date_end': date(2026, 12, 5)}).action_accept()
        request.folio_id.sudo().stage_id = self.env['folio.stage'].search([('is_final', '=', True)], limit=1)
        as_taller.action_close_cost()
        taller_order = request.workshop_order_id
        self.assertEqual(request.state, 'closed')
        self.assertEqual(taller_order.state, 'draft')
        self.assertEqual(taller_order.approval_state, 'pending')
        self.assertIn('espera la autorización', request.message_ids[:1].body)
        taller_order.sudo().write({'approval_state': 'approved'})
        self.assertEqual(taller_order.state, 'sale', 'al aprobarse se confirma sola')
        self.assertEqual(taller_order.order_line.price_unit, 5000)

    def test_company_switches_in_settings(self):
        """Ajustes > Taller: cada empresa enciende o apaga la cotización a Taller y la revisión de material."""
        settings = self.env['res.config.settings'].with_company(self.company).create({})
        self.assertTrue(settings.workshop_quote_enabled)
        self.assertTrue(settings.workshop_material_review_enabled)

        # Sin revisión de material: al confirmar, la pieza pasa directo a Taller.
        settings.workshop_material_review_enabled = False
        settings.execute()
        self.assertFalse(self.company.workshop_material_review_enabled)
        order = self._order()
        request = self._add_fabrication(order).workshop_request_ids
        order.with_user(self.seller).action_request_workshop_quote()
        self._as(request, self.pricer).write({'labor_cost': 5000})
        self._as(request, self.pricer).action_send_price()
        order.order_line.with_user(self.seller).price_unit = 9000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self.assertEqual(request.state, 'won', 'sin revisión de material va directo a «Pendiente de autorizar»')
        self.assertTrue(request.folio_id)

        # Sin cotización a Taller: la vendedora ya no agrega fabricaciones (vuelve «SdC Taller»).
        self.company.workshop_quote_enabled = False
        with self.assertRaisesRegex(UserError, 'no cotiza fabricaciones'):
            self._order().with_user(self.seller).action_add_fabrication()
        self.assertTrue(self.other.workshop_quote_enabled, 'la otra empresa sigue igual')

    def test_user_role_switches(self):
        """Folios > Configuración > Usuarios: roles de Taller con un sí/no (solo administradores)."""
        self.assertFalse(self.seller.workshop_is_material)
        self.seller.workshop_is_material = True
        self.assertTrue(self.seller.has_group('corpdiam_workshop_quote.group_workshop_material'))
        self.seller.workshop_is_material = False
        self.assertFalse(self.seller.has_group('corpdiam_workshop_quote.group_workshop_material'))
        with self.assertRaises(AccessError):
            self.seller.with_user(self.pricer).write({'workshop_is_pricer': True})
