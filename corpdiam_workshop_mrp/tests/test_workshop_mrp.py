# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
from datetime import date

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase

from odoo.addons.corpdiam_workshop_quote.tests.photos import sample_png

SCALE_PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='  # báscula

PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
NOTES = ('Anillo de diseño propio con render: halo fino, brazo delgado de 1.8 mm y piedra oval de laboratorio '
         'de un quilate que entrega la empresa en el sobre.')


@tagged('post_install', '-at_install')
class TestWorkshopMrp(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi estaciones', 'folio_prefix': 'DE'})
        cls.taller = cls.env['res.company'].create({'name': 'Taller estaciones', 'folio_prefix': 'TE'})
        cls.env.user.company_ids |= cls.company | cls.taller
        cls.env['res.company'].search([]).is_workshop_company = False
        cls.taller.is_workshop_company = True
        cls.partner = cls.env['res.partner'].create({'name': 'Clienta Render'})

        def user(login, company, groups):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
                'group_ids': [(6, 0, [cls.env.ref(g).id for g in groups])]})
        cls.seller = user('vendedora_mrp', cls.company, ['sales_team.group_sale_salesman_all_leads'])
        cls.colleague = user('colega_mrp', cls.company, ['sales_team.group_sale_salesman_all_leads'])
        cls.pricer = user('taller_mrp', cls.taller, ['corpdiam_sale_quote_validity.group_quote_price'])
        cls.buyer = user('material_mrp', cls.company, ['corpdiam_workshop_quote.group_workshop_material'])
        cls.company.workshop_material_user_id = cls.buyer
        cls.jeweler = cls.env['hr.employee'].create({'name': 'Joyero Prueba', 'company_id': cls.taller.id})
        cls.tmpl = cls.env['product.template'].create({
            'name': 'Fabricación de Anillo de Diseño (Render) prueba', 'type': 'service', 'sale_ok': True,
            'list_price': 600, 'workshop_kind': 'fabrication'})
        cls.mss = cls.env.ref('corpdiam_folio.workshop_mss')
        cls.rfm = cls.env.ref('corpdiam_folio.workshop_rfm')

    def _as(self, records, user):
        return records.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _sold_piece(self):
        order = self.env['sale.order'].with_user(self.seller).with_company(self.company).create({'partner_id': self.partner.id})
        photos = self.env['ir.attachment'].with_user(self.seller).create([
            {'name': f'f{i}.png', 'raw': sample_png(i), 'res_model': 'workshop.fabrication.wizard'} for i in range(3)])
        self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': self.tmpl.id, 'notes': NOTES,
            'photo_ids': [Command.set(photos.ids)]}).action_add()
        order.with_user(self.seller).action_request_workshop_quote()
        request = order.workshop_request_ids
        request.sudo().write({'labor_cost': 5000})
        request.sudo().action_send_price()
        order.order_line.with_user(self.seller).price_unit = 9000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self._as(request, self.buyer).action_release_to_workshop()
        return order, request

    def _accept(self, request, workshop):
        wizard = self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(default_request_id=request.id).create({
            'workshop_id': workshop.id, 'commitment_date': date(2026, 12, 20),
            'planned_date_start': date(2026, 12, 1), 'planned_date_end': date(2026, 12, 15)})
        self.assertTrue(wizard.needs_render, 'la fabricación dice «Render»')
        wizard.action_accept()
        return request.folio_id

    def _station(self, folio):
        folio.invalidate_recordset()
        return folio.sudo()._workshop_current_workorder()

    def _do(self, folio, custody=None):
        """Taller empieza y termina la estación actual (con la pieza donde toca)."""
        if custody is not None:
            folio.sudo().custody_workshop_id = custody
        as_taller = self._as(folio, self.pricer)
        as_taller.action_station_start()
        as_taller.action_station_finish()

    def test_render_request_pdf_and_mail(self):
        """«Solicitud de render»: PDF con fotos, descripción de la vendedora y especificaciones, y el correo
        al diseñador de Ajustes listo para mandar."""
        designer = self.env['res.partner'].create({'name': 'Diseñador prueba', 'email': 'disenador@example.com'})
        self.taller.workshop_render_designer_id = designer
        _order, request = self._sold_piece()
        folio = request.folio_id
        values = folio._render_request_values()
        self.assertEqual(values['notes'], NOTES)
        self.assertEqual(len(values['photos']), 3)
        self.assertNotIn('Clienta Render', str(values), 'sin datos del cliente')
        with self.assertRaises(UserError):
            self._as(folio, self.seller).action_render_request()
        action = self._as(folio, self.pricer).action_render_request()
        self.assertEqual(action['res_model'], 'mail.compose.message')
        self.assertEqual(action['context']['default_partner_ids'], designer.ids)
        pdf = self.env['ir.attachment'].browse(action['context']['default_attachment_ids'])
        self.assertIn(folio.code, pdf.name)
        self.assertTrue(folio.needs_render)

        # Mensaje para el grupo «Renders» de WhatsApp, con el formato del SOP.
        folio.sudo().write({'render_stone_types': 'Diamante natural centro',
                            'render_stone_ids': [Command.create({'name': 'Centro', 'shape': 'Round',
                                                                'q_mm': 6.2, 'f_mm': 3.95})]})
        text = folio.render_whatsapp_text
        self.assertTrue(text.startswith('Solicitud de Render %s' % folio.code))
        self.assertIn('%s // ' % folio.code, text)
        self.assertIn('Tipo de piedras: Diamante natural centro', text)
        self.assertIn('ROUND CENTRO:\nQ= 6.20 MM\nF= 3.95 MM', text)
        self.assertIn('Fotos de referencia: 3', text)
        self.taller.workshop_render_whatsapp_enabled = False
        folio.invalidate_recordset(['render_whatsapp_text'])
        self.assertFalse(folio.render_whatsapp_text)

    def test_render_whatsapp_link_and_stones_from_sale(self):
        """22-dic: «Mandar al diseñador por WhatsApp» abre el chat del diseñador con el mensaje y la liga a la
        solicitud; las medidas salen del corte y los mm que capturó la vendedora (sin los diamantes en N/A)."""
        _order, request = self._sold_piece()
        folio = request.folio_id
        Attr = self.env['product.attribute']

        def attribute(name, values, custom=()):
            attr = Attr.create({'name': name, 'create_variant': 'no_variant', 'display_type': 'radio',
                                'value_ids': [Command.create({'name': v, 'is_custom': v in custom}) for v in values]})
            self.tmpl.write({'attribute_line_ids': [Command.create({
                'attribute_id': attr.id, 'value_ids': [Command.set(attr.value_ids.ids)]})]})
            return self.tmpl.attribute_line_ids.filtered(lambda l: l.attribute_id == attr).product_template_value_ids

        cut1 = attribute('Cortes Diamante 1', ['Oval', 'N/A']).filtered(lambda v: v.name == 'Oval')
        mm1 = attribute('Medida de diamante mm', ['MM', 'N/A'], custom=('MM',)).filtered('is_custom')
        cut2 = attribute('Cortes Diamante 2', ['Pear', 'N/A']).filtered(lambda v: v.name == 'N/A')
        cut3 = attribute('Cortes Diamante 3', ['Pear', 'N/A']).filtered(lambda v: v.name == 'Pear')
        mm3 = attribute('Medida de diamante mm 3', ['MM', 'N/A'], custom=('MM',)).filtered('is_custom')
        request.sale_line_id.sudo().write({
            'product_no_variant_attribute_value_ids': [Command.set((cut1 | mm1 | cut2 | cut3 | mm3).ids)],
            'product_custom_attribute_value_ids': [
                Command.create({'custom_product_template_attribute_value_id': mm1.id, 'custom_value': '6.2 x 3,95'}),
                Command.create({'custom_product_template_attribute_value_id': mm3.id, 'custom_value': '4'})]})
        self.assertEqual(folio._render_stones_from_sale(), [
            {'sequence': 10, 'name': 'Centro', 'shape': 'Oval', 'q_mm': 6.2, 'f_mm': 3.95},
            {'sequence': 30, 'name': 'Diamante 3', 'shape': 'Pear', 'q_mm': 4.0, 'f_mm': 0.0}])

        with self.assertRaises(UserError):
            self._as(folio, self.seller).action_render_whatsapp()
        # Sin teléfono del diseñador: WhatsApp pide elegir el chat o grupo.
        action = self._as(folio, self.pricer).action_render_whatsapp()
        self.assertTrue(action['url'].startswith('https://api.whatsapp.com/send?text='))
        self.assertEqual(folio.render_stone_ids.mapped('name'), ['Centro', 'Diamante 3'])
        text = folio._render_whatsapp_text(link=folio._render_share_url())
        self.assertIn('OVAL CENTRO:\nQ= 6.20 MM\nF= 3.95 MM', text)
        self.assertIn('/render-taller/%s/' % folio.id, text)
        self.assertIn('PEAR DIAMANTE 3:\nQ= 4.00 MM', text)
        self.assertNotIn('Clienta Render', text)
        # Lo que Taller ya corrigió no se vuelve a llenar.
        folio.render_stone_ids[0].sudo().q_mm = 7
        folio.action_render_fill_stones()
        self.assertEqual(folio.render_stone_ids[0].q_mm, 7)
        # Con teléfono: se abre directo el chat del diseñador.
        self.taller.workshop_render_designer_id = self.env['res.partner'].create(
            {'name': 'Diseñador WA', 'phone': '81 1234 5678'})
        action = self._as(folio, self.pricer).action_render_whatsapp()
        self.assertTrue(action['url'].startswith('https://wa.me/528112345678?text='))
        self.assertEqual(folio._render_share_url(), folio._render_share_url(), 'la liga no cambia')
        self.taller.workshop_render_whatsapp_enabled = False
        with self.assertRaises(UserError):
            self._as(folio, self.pricer).action_render_whatsapp()

    def test_render_stones_from_the_vault_stone(self):
        """22-dic: con la piedra del Catálogo, el render lleva sus medidas como en el certificado y la liga al
        certificado (ahí viene el mapa de inclusiones)."""
        Lot = self.env['stock.lot']
        if 'gem_length_mm' not in Lot._fields:
            self.skipTest('sin Catálogo de gemas')
        _order, request = self._sold_piece()
        folio = request.folio_id
        product = self.env['product.product'].create({'name': 'Diamante render prueba', 'is_storable': True,
                                                      'tracking': 'serial'})
        lot = Lot.create({'name': 'RND-PRUEBA-1', 'product_id': product.id, 'company_id': self.company.id,
                          'gem_shape': 'Round', 'gem_length_mm': 6.43, 'gem_width_mm': 6.41, 'gem_depth_mm': 3.97,
                          'gem_cert_number': '2175924831', 'gem_lab': 'GIA'})
        self.assertEqual(folio._vault_measurements(lot), '6.41 - 6.43 × 3.97 mm')
        lot.gem_shape = 'Oval'
        self.assertEqual(folio._vault_measurements(lot), '6.43 × 6.41 × 3.97 mm')
        lot.gem_shape = 'Round'
        if 'gem_lot_id' not in request.sale_line_id._fields:
            self.skipTest('sin piedra en la venta')
        request.sale_line_id.sudo().gem_lot_id = lot
        folio.action_render_fill_stones()
        stone = folio.render_stone_ids
        self.assertEqual((stone.name, stone.shape, stone.q_mm, stone.f_mm, stone.measurements),
                         ('Centro', 'Round', 6.43, 3.97, '6.41 - 6.43 × 3.97 mm'))
        self.assertIn('2175924831', stone.cert_url)
        text = folio.render_whatsapp_text
        self.assertIn('Medidas: 6.41 - 6.43 × 3.97 mm', text)
        self.assertIn('Inclusiones (certificado): ', text)

    def test_full_route_render_casting_transfer_and_seller_status(self):
        order, request = self._sold_piece()
        folio = self._accept(request, self.rfm)
        production = folio.production_id
        self.assertEqual(production.company_id, self.taller)
        self.assertEqual(production.folio_id, folio)
        kinds = production.workorder_ids.sorted(lambda w: (w.operation_id.sequence, w.id)).mapped('station_kind')
        self.assertEqual(kinds, ['validation', 'render', 'resin', 'casting', 'fabrication', 'setting', 'finishing',
                                 'plating', 'quality', 'quality', 'quality', 'ready'])
        fabrication = production.workorder_ids.filtered(lambda w: w.station_kind == 'fabrication')
        self.assertEqual(fabrication.workcenter_id.workshop_id, self.rfm, 'fabrica en el taller elegido')

        # La vendedora no mueve estaciones.
        with self.assertRaises(UserError):
            self._as(folio, self.seller).action_station_start()

        # Validación y render: sin la aprobación del cliente no se termina el render.
        self._do(folio)
        self.assertEqual(self._station(folio).station_kind, 'render')
        self._as(folio, self.pricer).action_station_start()
        self.assertEqual(folio.stage_id, self.env.ref('corpdiam_folio.stage_design'))
        self.assertEqual(request.seller_step, 'design')
        with self.assertRaisesRegex(UserError, 'aprobar una versión'):
            self._as(folio, self.pricer).action_station_finish()
        Render = self._as(self.env['folio.render'], self.pricer)
        image = self._as(self.env['ir.attachment'], self.pricer).create({'name': 'v1.png', 'raw': PNG})
        v1 = Render.create({'folio_id': folio.id, 'image_ids': [Command.set(image.ids)]})
        v1.action_send()
        self.assertIn(self.seller.partner_id, request.message_ids[:1].sudo().notified_partner_ids)
        reminder = request.sudo().activity_ids.filtered(lambda a: a.summary == 'Confirma el render con tu cliente')
        self.assertEqual(reminder.user_id, self.seller, 'la vendedora tiene la tarea de confirmar el render')
        self.assertTrue(reminder.date_deadline)
        self.assertTrue(self._as(request, self.seller).render_waiting, 'aviso en «Mi pieza»')
        mine = self._as(request, self.seller)
        self.assertEqual(mine.render_ids, v1, 'la vendedora ve el render en «Mi pieza»')
        self.assertFalse(self._as(self.env['folio.render'], self.colleague).search([('id', '=', v1.id)]),
                         'otra vendedora no lo ve')
        with self.assertRaises(UserError):
            self._as(v1, self.seller).write({'note': 'yo no subo renders'})
        action = self._as(v1, self.seller).action_open_changes()
        self._as(self.env['folio.render.changes.wizard'], self.seller).with_context(action['context']).create(
            {'comment': 'Halo más delgado'}).action_apply()
        self.assertEqual(v1.state, 'changes')
        self.assertFalse(request.sudo().activity_ids.filtered(lambda a: a.summary == 'Confirma el render con tu cliente'),
                         'registró la respuesta: la tarea se cierra')
        v2 = Render.create({'folio_id': folio.id, 'image_ids': [Command.set(
            self._as(self.env['ir.attachment'], self.pricer).create({'name': 'v2.png', 'raw': PNG}).ids)]})
        self.assertTrue(v2.is_extra, 'render adicional: se cobra')
        self.assertEqual(folio.extra_render_count, 1)
        self.seller.company_id.workshop_render_reminder = False
        v2.action_send()
        self.assertFalse(request.sudo().activity_ids.filtered(lambda a: a.summary == 'Confirma el render con tu cliente'),
                         'apagado en Ajustes: sin tarea')
        self.seller.company_id.workshop_render_reminder = True
        self._as(v2, self.seller).action_client_approve()
        self.assertEqual(folio.approved_render_id, v2)
        request.invalidate_recordset(['render_waiting'])
        self.assertFalse(request.render_waiting)
        self._as(folio, self.pricer).action_station_finish()

        # Resina y casteo (con su peso de oro en el árbol).
        self._do(folio)
        tree = self.env['workshop.cast.tree'].create({'metal': 'Oro blanco 14K', 'gold_weight_in': 20})
        folio.sudo().cast_tree_id = tree
        self._as(folio, self.pricer).action_station_start()
        self.assertEqual(folio.stage_id.name, 'Casteo')
        self._as(folio, self.pricer).action_station_finish()   # el casteo termina sin peso…
        self.assertEqual(folio.weight_pending, 'cast')
        self.assertIn(folio, self.env['folio.folio'].search([('weight_pending', '!=', False)]), '«Por pesar»')
        with self.assertRaisesRegex(UserError, 'por pesar'):   # …pero la siguiente estación espera el peso
            self._as(folio, self.pricer).action_station_start()
        action = self._as(folio, self.pricer).action_register_weight()
        dialog = Form(self._as(self.env['folio.weight.wizard'], self.pricer).with_context(action['context']))
        self.assertEqual(dialog.folio_code, folio.code, 'el diálogo (vista real) muestra el folio')
        wizard = self._as(self.env['folio.weight.wizard'], self.pricer).with_context(action['context']).create({'weight': 6.2})
        self.assertEqual(wizard.kind, 'cast')
        with self.assertRaisesRegex(UserError, 'foto de la báscula'):
            wizard.action_save()
        wizard.photo = SCALE_PNG
        wizard.action_save()
        self.assertFalse(folio.weight_pending)
        log = folio.sudo().weight_log_ids.filtered(lambda l: l.kind == 'cast')[:1]
        self.assertEqual((log.weight, log.user_id, bool(log.photo)), (6.2, self.pricer, True), 'bitácora de pesos')
        tree.gold_weight_rest = 12
        tree.action_cast()
        self.assertAlmostEqual(tree.gold_weight_loss, 1.8)

        # Fabricación en Reforma: la pieza tiene que estar ahí (traslado).
        with self.assertRaisesRegex(UserError, 'traslado'):
            self._as(folio, self.pricer).action_station_start()
        folio.sudo().custody_workshop_id = self.rfm
        self._as(folio, self.pricer).station_employee_id = self.jeweler
        self._as(folio, self.pricer).action_station_start()
        self.assertEqual(self._station(folio).time_ids.employee_id, self.jeweler, 'tiempo por joyero')
        self.assertEqual(request.seller_step, 'production')
        # Ya se trabaja: un cambio de diseño ya no se acepta.
        v3 = Render.create({'folio_id': folio.id, 'image_ids': [Command.set(
            self._as(self.env['ir.attachment'], self.pricer).create({'name': 'v3.png', 'raw': PNG}).ids)]})
        v3.action_send()
        with self.assertRaisesRegex(UserError, 'ya se empezó'):
            self._as(v3, self.seller)._client_changes('otro cambio')
        self._as(folio, self.pricer).action_station_finish()
        self.assertEqual(folio.weight_pending, 'final')
        folio.sudo().write({'gold_weight_final': 5.4, 'weight_photo_final': SCALE_PNG})

        # De vuelta a Mississippi para montado, acabados y rodinado; luego calidad y LPE.
        for _i in range(3):
            self._do(folio, custody=self.mss)
        self._as(folio, self.pricer).action_station_start()
        self.assertEqual(request.seller_step, 'quality')
        self._as(folio, self.pricer).action_station_finish()
        for _i in range(3):
            self._do(folio)
        folio.invalidate_recordset()
        self.assertTrue(folio.stage_id.is_final)
        self.assertEqual(folio.current_station, 'Terminada')
        self.assertEqual(production.state, 'done')
        self.assertEqual(request.seller_step, 'ready')
        self.assertGreater(folio.planned_minutes, 0)

    def test_piece_without_render_skips_design_and_resin(self):
        order, request = self._sold_piece()
        wizard = self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(default_request_id=request.id).create({
            'workshop_id': self.mss.id, 'commitment_date': date(2026, 12, 20), 'needs_render': False,
            'planned_date_start': date(2026, 12, 1), 'planned_date_end': date(2026, 12, 15)})
        wizard.action_accept()
        folio = request.folio_id
        kinds = folio.production_id.workorder_ids.mapped('station_kind')
        self.assertNotIn('render', kinds)
        self.assertNotIn('resin', kinds)
        self.assertEqual(folio.production_id.workorder_ids.filtered(lambda w: w.station_kind == 'fabrication')
                         .workcenter_id.workshop_id, self.mss)
        self._do(folio)
        self.assertEqual(self._station(folio).station_kind, 'casting')
        self.assertIn(self._station(folio).state, ('ready', 'waiting', 'pending'), 'sigue la siguiente estación')

    def test_views_load(self):
        self._as(self.env['folio.folio'], self.pricer).get_views([(False, 'form'), (False, 'kanban')])
        self.env['folio.render'].get_views([(False, 'form')])
        self.env['workshop.cast.tree'].get_views([(False, 'form'), (False, 'list')])
        seller_form = self.env.ref('corpdiam_workshop_quote.workshop_quote_request_view_form_seller')
        arch = self._as(self.env['workshop.quote.request'], self.seller).get_views([(seller_form.id, 'form')])['views']['form']['arch']
        self.assertIn('action_client_approve', arch)
        self.assertNotIn('workshop_price', arch, 'sin datos internos de Taller')

    def test_stations_switch_off_in_settings(self):
        """Ajustes > Taller: sin estaciones, el folio se autoriza sin orden de fabricación (como antes)."""
        self.taller.workshop_stations_enabled = False
        order, request = self._sold_piece()
        self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(default_request_id=request.id).create({
            'workshop_id': self.mss.id, 'commitment_date': date(2026, 12, 20), 'needs_render': False,
            'planned_date_start': date(2026, 12, 1), 'planned_date_end': date(2026, 12, 15)}).action_accept()
        self.assertEqual(request.state, 'accepted')
        self.assertFalse(request.folio_id.production_id)
        with self.assertRaisesRegex(UserError, 'apagadas'):
            self._as(request.folio_id, self.pricer).action_create_production()
