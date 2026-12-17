# Desarrollado por Carolina Ruiz (Corpdiam).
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
        self.assertIn('POLÍTICAS DE COTIZACIÓN', html)
        self.assertNotIn('UTILIDAD', html)

    def test_pdf_renders_for_workshop_user(self):
        """Taller imprime la cotización de una venta de otra empresa (a la que no pertenece)."""
        request = self._request('Argolla de diseño oro blanco 14K')
        request.with_user(self.pricer).write({'gold_weight': 4.1, 'profit_fixed': 1800})
        self.env.invalidate_all()
        html = self.env['ir.actions.report'].with_user(self.pricer)._render_qweb_html(
            'corpdiam_workshop_pricing.action_report_workshop_quote_sheet', request.ids)[0].decode()
        self.assertIn('EMPRESA A COTIZAR Didi hoja', html)
