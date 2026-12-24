# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestPriceSheet(TransactionCase):
    """La hoja de cotización de Taller calcula igual que el Excel (cotización 344)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi hoja', 'folio_prefix': 'DH'})
        cls.taller = cls.env['res.company'].create({'name': 'Taller hoja', 'folio_prefix': 'TH'})
        cls.env.user.company_ids |= cls.company | cls.taller
        cls.env['res.company'].search([]).is_workshop_company = False
        cls.taller.write({'is_workshop_company': True, 'workshop_price_sheet_enabled': True,
                          'workshop_gold_price': 1760.0})

        def user(login, company, groups):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
                'group_ids': [(6, 0, [cls.env.ref(g).id for g in groups])]})
        cls.seller = user('vendedora_hoja', cls.company, ['sales_team.group_sale_salesman'])
        cls.pricer = user('taller_hoja', cls.taller, ['corpdiam_sale_quote_validity.group_quote_price',
                                                      'sales_team.group_sale_salesman'])
        cls.product = cls.env['product.product'].create({'name': 'Argolla de diseño prueba', 'sale_ok': True})
        cls.partner = cls.env['res.partner'].create({'name': 'Clienta hoja'})

    def _request(self, notes):
        order = self.env['sale.order'].with_company(self.company).create({
            'partner_id': self.partner.id, 'company_id': self.company.id, 'user_id': self.seller.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 1})]})
        return self.env['workshop.quote.request'].create({
            'sale_line_id': order.order_line.id, 'notes': notes, 'state': 'requested'})

    def _line(self, request, xmlid):
        concept = self.env.ref('corpdiam_workshop_pricing.' + xmlid)
        return request.price_line_ids.filtered(lambda l: l.concept_id == concept)

    def test_rows_are_preloaded(self):
        white = self._request('Argolla con incrustaciones por fuera, talla 4.75, oro blanco 14K')
        self.assertEqual(len(white.price_line_ids), 9)
        self.assertEqual(self._line(white, 'concept_plating').amount, 500)
        self.assertEqual(self._line(white, 'concept_casting').amount, 250)
        self.assertEqual(self._line(white, 'concept_render').amount, 500, 'Argolla «de diseño» lleva render.')
        self.assertEqual(self._line(white, 'concept_melee').rate, 30)
        self.assertEqual(white.gold_price, 1760)
        self.assertEqual(white.gold_waste_percent, 10)
        yellow = self._request('Churumbela oro amarillo 14K, talla 6')
        self.assertEqual(self._line(yellow, 'concept_plating').amount, 0, 'Sin oro blanco no hay platinado.')

    def test_quote_344(self):
        request = self._request('Argolla de diseño con incrustaciones por fuera / Talla 4.75 / oro blanco 14K')
        sheet = request.with_user(self.pricer)
        sheet.write({
            'gold_weight': 4.1,
            'profit_fixed': 1800,
            'price_line_ids': [(1, self._line(request, 'concept_labor').id, {'amount': 1500}),
                               (1, self._line(request, 'concept_melee').id, {'quantity': 42})],
        })
        self.assertAlmostEqual(request.gold_waste_qty, 0.41, places=3)
        self.assertAlmostEqual(request.gold_amount, 7937.60, places=2)
        self.assertAlmostEqual(self._line(request, 'concept_melee').amount, 1260, places=2)
        self.assertAlmostEqual(request.sheet_cost_total, 11947.60, places=2)
        self.assertAlmostEqual(request.workshop_price, 13747.60, places=2)
        self.assertEqual(request.labor_cost, 1500, 'La mano de obra pasa al campo que usa el costeo.')
        self.assertEqual(request.profit_amount, 1800)

    def test_gold_price_is_remembered(self):
        request = self._request('Solitario oro amarillo')
        request.with_user(self.pricer).gold_price = 1800
        self.assertEqual(self.taller.workshop_gold_price, 1800)
        self.assertEqual(self._request('Otro solitario').gold_price, 1800)

    def test_only_workshop_prices(self):
        request = self._request('Argolla lisa oro amarillo')
        with self.assertRaises(UserError):
            request.with_user(self.seller).write({'profit_fixed': 999})
        request.state = 'won'
        with self.assertRaises(UserError):
            request.with_user(self.pricer).write({'gold_weight': 3})

    def test_final_cost_starts_from_sheet(self):
        request = self._request('Argolla oro blanco 14K')
        request.with_user(self.pricer).write({
            'gold_weight': 4.1, 'profit_fixed': 1800,
            'price_line_ids': [(1, self._line(request, 'concept_labor').id, {'amount': 1500})]})
        quoted = request.workshop_price
        request.state = 'accepted'
        request._start_final_cost()
        self.assertAlmostEqual(request.final_price, quoted, places=2)
        self.assertEqual(request.final_profit_amount, 1800)

    def test_sheet_off_keeps_old_price(self):
        self.taller.workshop_price_sheet_enabled = False
        request = self._request('Argolla oro blanco')
        self.assertFalse(request.price_line_ids)
        self.assertFalse(request.price_sheet_used)

    def test_pdf_renders(self):
        request = self._request('Argolla de diseño oro blanco 14K')
        request.with_user(self.pricer).write({'gold_weight': 4.1, 'profit_fixed': 1800})
        html = self.env['ir.actions.report']._render_qweb_html(
            'corpdiam_workshop_pricing.action_report_workshop_quote_sheet', request.ids)[0].decode()
        self.assertIn('Precio por pieza', html)
        self.assertIn('Políticas de cotización', html)
        self.assertNotIn('UTILIDAD', html)
        self.assertNotIn('Utilidad', html)
        self.assertNotIn('Mano de obra', html)

    def test_whatsapp_link(self):
        request = self._request('Argolla de diseño oro blanco 14K')
        request.with_user(self.pricer).write({'gold_weight': 4.1, 'profit_fixed': 1800})
        action = request.with_user(self.pricer).action_send_whatsapp()
        self.assertTrue(action['url'].startswith('https://api.whatsapp.com/send?text='))
        self.assertTrue(request.share_token and len(request.share_token) >= 40)
        self.assertIn(request.share_token, action['url'])
        self.assertIn('/cotizacion-taller/%s/' % request.id, request._share_url())
        token = request.share_token
        request.with_user(self.pricer).action_send_whatsapp()
        self.assertEqual(request.share_token, token, 'la liga no cambia al volver a enviarla')
        with self.assertRaises(UserError):
            request.with_user(self.seller).action_send_whatsapp()

    def test_external_client_quote(self):
        """Taller cotiza directo a Lorenza: sin fotos, su número de Taller, el precio es el precio al cliente."""
        self.taller.write({'workshop_external_quote_enabled': True, 'workshop_quote_number_enabled': True,
                           'workshop_quote_prefix': 'TALLER'})
        self.pricer.company_ids |= self.taller
        lorenza = self.env['res.partner'].create({'name': 'Lorenza mayorista'})
        tmpl = self.env['product.template'].create({'name': 'Fabricación de Argolla externa', 'sale_ok': True,
                                                    'workshop_kind': 'fabrication'})
        start = self.env['workshop.external.quote'].with_user(self.pricer).create({'partner_id': lorenza.id})
        action = start.action_next()
        order = self.env['sale.order'].browse(action['context']['default_order_id'])
        self.assertEqual((order.company_id, order.partner_id), (self.taller, lorenza))
        wizard = self.env['workshop.fabrication.wizard'].with_user(self.pricer).with_context(
            action['context']).create({'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': tmpl.id,
                                       'notes': 'Argolla 4 mm oro amarillo, como la foto del WhatsApp'})
        self.assertEqual(wizard.photos_needed, 0, 'Taller no necesita 3 fotos para un cliente externo')
        self.assertTrue(wizard.capture_ok, 'ni el mínimo de descripción')
        opened = wizard.action_add()
        request = self.env['workshop.quote.request'].browse(opened['res_id'])
        self.assertEqual((request.entry_type, request.state), ('external', 'requested'))
        self.assertTrue(request.quote_number.startswith('TALLER-'))
        self.assertEqual(request.client_partner_id, lorenza)
        request.with_user(self.pricer).write({'gold_weight': 4.1, 'profit_fixed': 1800})
        request.with_user(self.pricer).action_send_price()
        self.assertEqual(request.state, 'quoted')
        self.assertAlmostEqual(request.sale_line_id.price_unit, request.workshop_price,
                               msg='el precio de Taller es el precio al cliente')
        html = self.env['ir.actions.report']._render_qweb_html(
            'corpdiam_workshop_pricing.action_report_workshop_quote_sheet', request.ids)[0].decode()
        self.assertIn('Lorenza mayorista', html)
        self.assertIn('Cotizó', html)
        self.assertTrue(request.with_user(self.pricer).action_send_whatsapp()['url'])
        # Lorenza aceptó: Taller confirma su venta y la pieza sigue el flujo normal, sin revisión de material.
        self.taller.folio_prefix = self.taller.folio_prefix or 'TX'
        with self.assertRaises(UserError):
            request.with_user(self.seller).action_external_confirm()
        request.with_user(self.pricer).action_external_confirm()
        self.assertEqual((order.state, request.state), ('sale', 'won'))
        folio = request.folio_id
        self.assertEqual((folio.company_id, folio.entry_type), (self.taller, 'external'))
        self.assertFalse(folio._get_capture_missing(), 'sin fotos ni descripción mínima')
        today = fields.Date.context_today(request)
        self.env['workshop.accept.wizard'].with_user(self.pricer).create({
            'request_id': request.id, 'workshop_id': self.env.ref('corpdiam_folio.workshop_mss').id,
            'commitment_date': today + timedelta(days=20), 'planned_date_start': today}).action_accept()
        self.assertEqual(request.state, 'accepted')
        self.assertFalse(request.workshop_order_id, 'la venta ya es de Taller: no hay venta entre empresas')
        body = request._workshop_close_body_no_order(folio, '$ 1.00')
        self.assertIn('Lorenza mayorista', body)
        self.assertNotIn('compra', body)
        # La vendedora no usa el cotizador; apagado en Ajustes, tampoco Taller.
        with self.assertRaises(UserError):
            self.env['workshop.external.quote'].with_user(self.seller).create(
                {'partner_id': lorenza.id}).action_next()
        self.taller.workshop_external_quote_enabled = False
        with self.assertRaises(UserError):
            start.action_next()

    def test_pdf_renders_for_workshop_user(self):
        """Taller imprime la cotización de una venta de otra empresa (a la que no pertenece)."""
        request = self._request('Argolla de diseño oro blanco 14K')
        request.with_user(self.pricer).write({'gold_weight': 4.1, 'profit_fixed': 1800})
        self.env.invalidate_all()
        html = self.env['ir.actions.report'].with_user(self.pricer)._render_qweb_html(
            'corpdiam_workshop_pricing.action_report_workshop_quote_sheet', request.ids)[0].decode()
        self.assertIn('Didi hoja', html, 'el nombre y logo de la empresa de la venta')

    def test_waste_is_locked_and_calculation_shown(self):
        """Minuta con la Dra. (18-dic): merma 10 % con candado (solo ella), la cuenta a la vista y el oro
        guardado en cada cotización (si cambia, las pasadas no se mueven)."""
        request = self._request('Argolla oro amarillo 14K')
        sheet = request.with_user(self.pricer)
        self.assertFalse(sheet.can_edit_waste)
        with self.assertRaisesRegex(UserError, 'merma'):
            sheet.write({'gold_waste_percent': 5})
        sheet.write({'gold_waste_percent': 10, 'gold_weight': 4.1})  # mismo valor: no estorba
        self.assertIn('4.100 g + 10 % de merma (0.410 g) = 4.510 g ×', request.gold_calc_text)
        self.assertIn('1,760.00', request.gold_calc_text)
        self.assertIn('7,937.60', request.gold_calc_text)

        self.pricer.group_ids |= self.env.ref('corpdiam_workshop_pricing.group_waste_edit')
        self.assertTrue(request.with_user(self.pricer).can_edit_waste)
        request.with_user(self.pricer).write({'gold_waste_percent': 8})
        self.assertAlmostEqual(request.gold_waste_qty, 0.328, places=3)

        # El oro de cada cotización se queda: otra cotización con otro precio no la cambia.
        before = request.gold_amount
        self._request('Otra argolla').with_user(self.pricer).gold_price = 2000
        self.assertEqual(request.gold_price, 1760)
        self.assertEqual(request.gold_amount, before)

    def test_legends(self):
        """Leyendas editables: incluye / no incluye montado, piedra, cadena y un renglón libre."""
        request = self._request('Solitario oro amarillo')
        self.assertEqual(request.legend_line_ids.mapped('name'), ['Montado', 'Piedra', 'Cadena'])
        self.assertFalse(request.legend_text, 'sin marcar no se dice nada')
        rows = {l.name: l for l in request.legend_line_ids}
        with self.assertRaises(UserError):
            rows['Montado'].with_user(self.seller).choice = 'no'
        request.with_user(self.pricer).write({
            'legend_line_ids': [(1, rows['Montado'].id, {'choice': 'no'}), (1, rows['Piedra'].id, {'choice': 'yes'}),
                                (1, rows['Cadena'].id, {'choice': 'yes'})],
            'legend_extra': 'Incluye estuche.'})
        self.assertEqual(request.legend_text, 'Incluye piedra y cadena.\nNo incluye montado.\nIncluye estuche.')
        self.assertIn('No incluye montado', request._price_notice_extra())
        html = self.env['ir.actions.report']._render_qweb_html(
            'corpdiam_workshop_pricing.report_workshop_quote_sheet', request.ids)[0].decode()
        self.assertIn('No incluye montado', html)
        request.state = 'won'
        with self.assertRaises(UserError):
            request.with_user(self.pricer).legend_extra = 'otra cosa'

    def test_requote_copies_the_sheet_with_todays_gold(self):
        old = self._request('Argolla oro blanco 14K')
        rows = {l.name: l for l in old.legend_line_ids}
        old.with_user(self.pricer).write({
            'gold_weight': 4.1, 'profit_fixed': 1800,
            'price_line_ids': [(1, self._line(old, 'concept_labor').id, {'amount': 1500}),
                               (1, self._line(old, 'concept_melee').id, {'quantity': 42})],
            'legend_line_ids': [(1, rows['Montado'].id, {'choice': 'no'})]})
        old.with_context(workshop_copy_base=True).sudo().gold_waste_percent = 12
        new = self._request('Argolla oro blanco 14K')
        new.sudo().base_request_id = old
        new.with_user(self.pricer).gold_price = 1900  # el oro de hoy
        new.with_user(self.pricer).action_copy_base_price()
        self.assertEqual((new.gold_weight, new.gold_waste_percent, new.profit_fixed), (4.1, 12, 1800))
        self.assertEqual(new.gold_price, 1900, 'el oro no se copia: queda el de hoy')
        self.assertEqual(self._line(new, 'concept_labor').amount, 1500)
        self.assertAlmostEqual(self._line(new, 'concept_melee').amount, 1260, places=2)
        self.assertIn('No incluye montado', new.legend_text)
        self.assertGreater(new.workshop_price, old.workshop_price)
