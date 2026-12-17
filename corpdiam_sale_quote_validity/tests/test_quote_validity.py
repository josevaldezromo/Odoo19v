# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

NOW = datetime(2026, 11, 18, 18, 0, 0)  # UTC = 12:00 en Ciudad de México


@tagged('post_install', '-at_install')
class TestQuoteValidity(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Joyería prueba'})
        cls.env.user.company_ids |= cls.company
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente prueba'})
        cls.product = cls.env['product.product'].create({'name': 'Anillo', 'list_price': 1000.0})
        cls.seller = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Vendedora', 'login': 'vendedora_qv', 'tz': 'America/Mexico_City',
            'company_id': cls.company.id, 'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('sales_team.group_sale_salesman').id])],
        })
        cls.manager = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Gerente', 'login': 'gerente_qv', 'tz': 'America/Mexico_City',
            'company_id': cls.company.id, 'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('sales_team.group_sale_manager').id])],
        })
        cls.pricer = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Encargada Taller', 'login': 'encargada_qv', 'tz': 'America/Mexico_City',
            'company_id': cls.company.id, 'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('corpdiam_sale_quote_validity.group_quote_price').id])],
        })

    def _quote(self, at=NOW):
        with patch.object(fields.Datetime, 'now', return_value=at):
            return self.env['sale.order'].with_user(self.seller).with_company(self.company).create({
                'partner_id': self.partner.id, 'user_id': self.seller.id, 'company_id': self.company.id,
                'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 1})],
            })

    def _at(self, when):
        return patch.object(fields.Datetime, 'now', return_value=when)

    def test_default_24_hours_and_legend(self):
        order = self._quote()
        self.assertEqual(self.company.quote_validity_hours, 24)
        self.assertEqual(order.price_valid_until, NOW + timedelta(hours=24))
        self.assertEqual(order.validity_date, (NOW + timedelta(hours=24)).date())
        self.assertIn('24 horas', order.quote_legend_text)
        self.assertIn('19/11/2026 12:00 h', order.quote_legend_text, 'hora local de la vendedora')

    def test_same_day_purchase_keeps_price(self):
        order = self._quote()
        with self._at(NOW + timedelta(hours=5)):
            order.invalidate_recordset(['price_expired'])
            self.assertFalse(order.price_expired)
            order.with_user(self.seller).action_confirm()
        self.assertEqual(order.state, 'sale')

    def test_first_send_restarts_clock_only_once(self):
        order = self._quote()
        sent_at = NOW + timedelta(hours=10)
        with self._at(sent_at):
            order.with_user(self.seller).action_quotation_sent()
        self.assertEqual(order.quote_sent_date, sent_at)
        self.assertEqual(order.price_valid_until, sent_at + timedelta(hours=24))
        with self._at(sent_at + timedelta(hours=20)):
            order.with_user(self.seller).write({'state': 'draft'})
            order.with_user(self.seller).write({'state': 'sent'})
        self.assertEqual(order.price_valid_until, sent_at + timedelta(hours=24), 'reenviar no la reinicia')

    def test_expired_blocks_confirmation(self):
        order = self._quote()
        with self._at(NOW + timedelta(hours=49)):
            order.invalidate_recordset(['price_expired'])
            self.assertTrue(order.price_expired)
            with self.assertRaises(UserError) as err:
                order.with_user(self.seller).action_confirm()
        self.assertIn('Precios por vencer', str(err.exception))
        self.assertIn('venció el 19/11/2026 12:00 h', str(err.exception))

    def test_renew_with_pricelist_restarts(self):
        order = self._quote()
        self.product.list_price = 1200.0
        later = NOW + timedelta(hours=60)
        with self._at(later):
            order.with_user(self.pricer).action_renew_quote_price()
            order.invalidate_recordset(['price_expired'])
            self.assertFalse(order.price_expired)
            self.assertEqual(order.price_valid_until, later + timedelta(hours=24))
            self.assertEqual(order.order_line.price_unit, 1200.0)
            order.with_user(self.seller).action_confirm()
        self.assertEqual(order.state, 'sale')

    def test_only_price_group_renews_or_authorizes(self):
        """Ni la vendedora ni un gerente de Ventas: solo quien ajusta precios."""
        order = self._quote()
        with self._at(NOW + timedelta(hours=49)):
            for user in (self.seller, self.manager):
                for method in ('action_authorize_expired_price', 'action_save_reviewed_price',
                               'action_renew_quote_price', 'action_open_price_review'):
                    with self.assertRaises(UserError, msg=f'{user.name} {method}'):
                        getattr(order.with_user(user), method)()
            order.with_user(self.pricer).action_authorize_expired_price()
            self.assertEqual(order.price_override_by, self.pricer)
            self.assertIn('autorizado por Encargada Taller', order.message_ids[:1].body)
            order.invalidate_recordset(['price_expired'])
            order.with_user(self.seller).action_confirm()
        self.assertEqual(order.state, 'sale')

    def test_reviewed_price_keeps_manual_price_and_logs_change(self):
        order = self._quote()
        later = NOW + timedelta(hours=60)
        with self._at(later):
            order.with_user(self.pricer).order_line.write({'price_unit': 1500.0})
            self.assertIn('cambió precios', order.message_ids[:1].body)
            self.assertIn('1,500.00', order.message_ids[:1].body)
            order.with_user(self.pricer).action_save_reviewed_price()
            order.invalidate_recordset(['price_expired'])
            self.assertFalse(order.price_expired)
            self.assertEqual(order.price_valid_until, later + timedelta(hours=24))
            self.assertIn('Precios revisados por Encargada Taller', order.message_ids[:1].body)
            order.with_user(self.seller).action_confirm()
        self.assertEqual(order.order_line.price_unit, 1500.0, 'el precio escrito a mano se respeta')

    def test_review_list_filters(self):
        expired = self._quote(at=NOW - timedelta(hours=26))
        soon = self._quote(at=NOW - timedelta(hours=20))
        fresh = self._quote(at=NOW)
        Order = self.env['sale.order'].with_user(self.pricer)
        ours = expired | soon | fresh
        with self._at(NOW):
            self.assertEqual(Order.search([('id', 'in', ours.ids), ('price_expired', '=', True)]), expired)
            self.assertEqual(Order.search([('id', 'in', ours.ids), ('price_expires_soon', '=', True)]), soon)
            self.assertEqual(Order.search([('id', 'in', ours.ids), ('price_expired', '=', False)]), soon | fresh)
            self.assertEqual(Order.search([('id', 'in', ours.ids), ('price_validity_applies', '=', True)]), ours)
            expired.with_user(self.pricer).action_authorize_expired_price()
            self.assertFalse(Order.search([('id', 'in', ours.ids), ('price_expired', '=', True)]))

    def test_grant_to_current_admins(self):
        from odoo.addons.corpdiam_sale_quote_validity import grant_price_group_to_admins
        admin = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Admin', 'login': 'admin_qv', 'company_id': self.company.id,
            'company_ids': [(6, 0, self.company.ids)],
            'group_ids': [(6, 0, [self.env.ref('base.group_system').id])],
        })
        grant_price_group_to_admins(self.env)
        group = self.env.ref('corpdiam_sale_quote_validity.group_quote_price')
        self.assertIn(admin, group.user_ids)
        self.assertNotIn(self.seller, group.user_ids)
        self.assertNotIn(self.manager, group.user_ids)

    def test_zero_hours_disables(self):
        self.company.quote_validity_hours = 0
        order = self._quote()
        self.assertFalse(order.price_valid_until)
        with self._at(NOW + timedelta(days=10)):
            order.invalidate_recordset(['price_expired'])
            self.assertFalse(order.price_expired)

    def test_no_banner_without_priced_piece(self):
        order = self.env['sale.order'].with_user(self.seller).with_company(self.company).create({
            'partner_id': self.partner.id, 'company_id': self.company.id})
        self.assertFalse(order.price_validity_applies, 'cotización vacía: no hay precio que vigilar')
        self.assertNotIn(order, self.env['sale.order'].search([('price_validity_applies', '=', True)]))
        order.write({'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 1})]})
        self.assertTrue(order.price_validity_applies)

    def test_intercompany_orders_not_blocked(self):
        if 'auto_purchase_order_id' not in self.env['sale.order']._fields:
            self.skipTest('sin regla intercompañía')
        order = self._quote()
        purchase = self.env['purchase.order'].create({'partner_id': self.partner.id})
        order.sudo().auto_purchase_order_id = purchase
        with self._at(NOW + timedelta(hours=100)):
            order.invalidate_recordset(['price_expired', 'price_validity_applies'])
            self.assertFalse(order.price_expired)

    def test_report_shows_legend(self):
        order = self._quote()
        html = self.env['ir.actions.report']._render_qweb_html('sale.action_report_saleorder', order.ids)[0]
        self.assertIn(b'quote_validity_legend', html)
        self.assertIn('Vigencia del precio'.encode(), html)

    def test_views_load(self):
        views = self.env['sale.order'].with_user(self.seller).get_views([(False, 'form'), (False, 'list')])
        self.assertIn('action_open_price_review', views['views']['form']['arch'])
        self.assertNotIn('action_save_reviewed_price', views['views']['form']['arch'],
                         'la vista normal de Ventas no se reemplaza')
        review = self.env['sale.order'].with_user(self.pricer).get_views([
            (self.env.ref('corpdiam_sale_quote_validity.sale_order_view_list_price_review').id, 'list'),
            (self.env.ref('corpdiam_sale_quote_validity.sale_order_view_form_price_review').id, 'form'),
            (self.env.ref('corpdiam_sale_quote_validity.sale_order_view_search_price_review').id, 'search')])
        self.assertIn('action_save_reviewed_price', review['views']['form']['arch'])
        self.env['res.groups'].get_views([
            (self.env.ref('corpdiam_sale_quote_validity.res_groups_view_form_price_people').id, 'form')])
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sale_quote_validity.action_price_review')
        self.assertTrue(self.env['sale.order'].with_user(self.pricer).search(eval(action['domain'])) is not None)
        settings = self.env['res.config.settings'].get_views([(False, 'form')])
        self.assertIn('quote_validity_hours', settings['views']['form']['arch'])
