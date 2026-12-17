# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestCrmMarketing(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Tier = cls.env['crm.mkt.tier']
        cls.Tier.search([]).unlink()
        cls.basic = cls.Tier.create({'name': 'Basic', 'amount_min': 15000, 'amount_max': 30000})
        cls.premium = cls.Tier.create({'name': 'Premium', 'amount_min': 30000, 'amount_max': 100000})
        cls.vip = cls.Tier.create({'name': 'VIP', 'amount_min': 200000})
        sales = cls.env.ref('sales_team.group_sale_salesman_all_leads')
        cls.mkt = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Mkt captura', 'login': 'mkt_captura_t',
            'group_ids': [(6, 0, [sales.id, cls.env.ref('corpdiam_crm_marketing.group_crm_mkt_user').id])]})
        cls.admin_mkt = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Mkt admin', 'login': 'mkt_admin_t',
            'group_ids': [(6, 0, [sales.id, cls.env.ref('corpdiam_crm_marketing.group_crm_mkt_manager').id])]})
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente Mkt'})

    def test_budget_classifies_and_ranges_reclassify(self):
        lead = self.env['crm.lead'].with_user(self.mkt).create({'name': 'Lead budget', 'mkt_budget': 22000})
        self.assertEqual(lead.mkt_tier_id, self.basic, '$22,000 es Basic')
        lead.mkt_budget = 250000
        self.assertEqual(lead.mkt_tier_id, self.vip)
        lead.mkt_budget = 150000
        self.assertFalse(lead.mkt_tier_id, 'entre 100k y 200k no hay rango')
        lead.mkt_budget = 0
        self.assertFalse(lead.mkt_tier_id)
        # La administradora cambia un rango: los leads se reclasifican solos.
        lead.mkt_budget = 25000
        self.basic.with_user(self.admin_mkt).amount_max = 20000
        self.premium.with_user(self.admin_mkt).amount_min = 20000
        self.env.flush_all()
        self.assertEqual(lead.mkt_tier_id, self.premium)

    def test_overlapping_ranges_rejected(self):
        with self.assertRaises(ValidationError):
            self.Tier.create({'name': 'Encimado', 'amount_min': 25000, 'amount_max': 40000})
        with self.assertRaises(ValidationError):
            self.Tier.create({'name': 'Al revés', 'amount_min': 120000, 'amount_max': 110000})

    def test_only_admin_edits_options_and_sees_ticket(self):
        with self.assertRaises(AccessError):
            self.env['crm.mkt.option'].with_user(self.mkt).create({'name': 'X', 'kind': 'channel'})
        self.env['crm.mkt.option'].with_user(self.admin_mkt).create({'name': 'TikTok', 'kind': 'channel'})
        lead = self.env['crm.lead'].create({'name': 'Lead venta', 'partner_id': self.partner.id})
        product = self.env['product.product'].create({'name': 'Anillo prueba', 'list_price': 22000, 'type': 'consu'})
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'opportunity_id': lead.id,
            'order_line': [(0, 0, {'product_id': product.id, 'product_uom_qty': 1, 'price_unit': 22000, 'tax_ids': [(6, 0, [])]})]})
        self.assertEqual(lead.with_user(self.admin_mkt).mkt_ticket, 0, 'cotización sin confirmar no cuenta')
        order.action_confirm()
        self.assertEqual(lead.with_user(self.admin_mkt).mkt_ticket, 22000)
        self.assertEqual(lead.with_user(self.admin_mkt).mkt_sale_count, 1)
        with self.assertRaises(AccessError):
            lead.with_user(self.mkt).read(['mkt_ticket'])

    def test_confirmed_sale_closes_lead(self):
        """Al confirmar la venta, el prospecto pasa a «Cerrado»; «Ganado» no se toca y sin Marketing no cambia."""
        closed = self.env.ref('corpdiam_crm_marketing.opt_status_cerrado')
        won = self.env.ref('corpdiam_crm_marketing.opt_status_ganado')
        open_status = self.env.ref('corpdiam_crm_marketing.opt_status_por_contactar')
        product = self.env['product.product'].create({'name': 'Anillo cierre', 'list_price': 1000, 'type': 'consu'})

        def sell(lead):
            order = self.env['sale.order'].create({
                'partner_id': self.partner.id, 'opportunity_id': lead.id,
                'order_line': [(0, 0, {'product_id': product.id, 'product_uom_qty': 1, 'price_unit': 1000})]})
            order.action_confirm()

        Lead = self.env['crm.lead']
        lead = Lead.create({'name': 'Por cerrar', 'mkt_status_id': open_status.id})
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'opportunity_id': lead.id,
            'order_line': [(0, 0, {'product_id': product.id, 'product_uom_qty': 1, 'price_unit': 1000})]})
        self.assertEqual(lead.mkt_status_id, open_status, 'la cotización sola no lo cierra')
        order.action_confirm()
        self.assertEqual(lead.mkt_status_id, closed)
        already_won = Lead.create({'name': 'Ya ganado', 'mkt_status_id': won.id})
        sell(already_won)
        self.assertEqual(already_won.mkt_status_id, won)
        self.env.company.crm_mkt_enabled = False
        off = Lead.create({'name': 'Sin Marketing', 'mkt_status_id': open_status.id})
        sell(off)
        self.assertEqual(off.mkt_status_id, open_status, 'empresa sin Marketing: como antes')

    def test_company_switch_and_views(self):
        lead = self.env['crm.lead'].create({'name': 'Lead empresa'})
        self.assertTrue(lead.mkt_enabled)
        self.env.company.crm_mkt_enabled = False
        lead.invalidate_recordset(['mkt_enabled'])
        self.assertFalse(lead.mkt_enabled)
        Lead = self.env['crm.lead'].with_user(self.admin_mkt)
        for xmlid in ('crm.crm_lead_view_form', 'crm.crm_case_kanban_view_leads', 'crm.view_crm_lead_kanban',
                      'corpdiam_crm_marketing.crm_lead_view_list_mkt', 'corpdiam_crm_marketing.crm_lead_view_search_mkt',
                      'corpdiam_crm_marketing.crm_lead_view_pivot_mkt_sales'):
            view = self.env.ref(xmlid)
            Lead.get_views([(view.id, view.type)])
        self.env['res.config.settings'].get_views([(False, 'form')])
        # El filtro «Creados este mes» se evalúa sin error.
        self.assertIn(lead, Lead.search([('create_date', '>=', lead.create_date.strftime('%Y-%m-%d'))]))

    def test_seed_options(self):
        Option = self.env['crm.mkt.option']
        for kind, name in (('lead_type', 'Pautado'), ('channel', 'WhatsApp'), ('piece', 'Argolla + Churumbela'),
                           ('status', 'Fuera de presupuesto')):
            self.assertTrue(Option.search([('kind', '=', kind), ('name', '=', name)]), name)
