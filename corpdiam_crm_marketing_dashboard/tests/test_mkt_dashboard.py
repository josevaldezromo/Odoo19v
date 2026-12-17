# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import date

from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestMktDashboard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = lambda x: cls.env.ref('corpdiam_crm_marketing.%s' % x)
        cls.company = cls.env.company
        cls.company.crm_mkt_qualified_budget = 35000
        sales = cls.env.ref('sales_team.group_sale_salesman_all_leads')
        cls.admin_mkt = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Mkt admin tablero', 'login': 'mkt_admin_dash',
            'company_id': cls.company.id, 'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [sales.id, ref('group_crm_mkt_manager').id])]})
        cls.capture = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Mkt captura tablero', 'login': 'mkt_capture_dash',
            'group_ids': [(6, 0, [sales.id, ref('group_crm_mkt_user').id])]})
        cls.seller = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Ivanna prueba', 'login': 'ivanna_dash', 'group_ids': [(6, 0, [sales.id])]})
        Option = cls.env['crm.mkt.option']
        cls.nl = Option.create({'name': 'Nuevo León prueba', 'kind': 'plaza'})
        cls.cdmx = Option.create({'name': 'CDMX prueba', 'kind': 'plaza'})
        cls.whatsapp, cls.ig_paid, cls.ig_org = ref('opt_channel_whatsapp'), ref('opt_channel_ig_pautado'), ref('opt_channel_ig_organico')
        cls.paid_type = ref('opt_lead_type_pautado')
        cls.closed, cls.quoting, cls.lost = ref('opt_status_cerrado'), ref('opt_status_cotizando'), ref('opt_status_perdido')
        cls.ring = ref('opt_piece_anillo')
        # Diciembre 2025 (año cerrado, para que el resultado no dependa de la fecha de hoy).
        cls.day = date(2025, 12, 5)
        Lead = cls.env['crm.lead'].with_context(tracking_disable=True)
        mk = lambda **v: Lead.create(dict({'company_id': cls.company.id, 'mkt_entry_date': cls.day,
                                           'user_id': cls.seller.id}, **v))
        cls.l1 = mk(name='WhatsApp pautado cerrado', email_from='a@x.com', mkt_channel_id=cls.whatsapp.id,
                    mkt_lead_type_id=cls.paid_type.id, mkt_status_id=cls.closed.id, mkt_plaza_id=cls.nl.id,
                    mkt_piece_id=cls.ring.id, mkt_budget=50000, mkt_sale_amount=30250, mkt_hubspot_id='HS1')
        cls.l1_dup = mk(name='Mismo correo', email_from='A@x.com ', mkt_channel_id=cls.whatsapp.id)
        cls.l2 = mk(name='IG pautado cotizando', phone='+52 81 1234 5678', mkt_channel_id=cls.ig_paid.id,
                    mkt_status_id=cls.quoting.id, mkt_plaza_id=cls.cdmx.id, mkt_budget=20000)
        cls.l3 = mk(name='IG orgánico cerrado sin monto', mkt_channel_id=cls.ig_org.id, mkt_status_id=cls.closed.id)
        cls.l4 = mk(name='Sin nada', mkt_status_id=cls.lost.id)
        cls.other_month = mk(name='Noviembre', mkt_entry_date=date(2025, 11, 20), mkt_channel_id=cls.whatsapp.id)
        cls.env['crm.mkt.month'].create({'company_id': cls.company.id, 'month': '2025-12-17', 'ad_spend': 10000,
                                         'agency_fee': 2000})
        cls.env['crm.mkt.month'].create({'company_id': cls.company.id, 'month': '2025-11-01', 'ad_spend': 5000,
                                         'reported_sales': 99000, 'reported_closings': 4, 'reported_qualified': 12})

    def data(self, **params):
        params = dict({'year': 2025, 'month': 12, 'company_ids': self.company.ids}, **params)
        return self.env['crm.lead'].with_user(self.admin_mkt).mkt_dashboard_data(params)

    def test_origin_and_result_come_from_options(self):
        self.assertEqual(self.l1.mkt_origin, 'paid', 'tipo de lead manda')
        self.assertEqual(self.l2.mkt_origin, 'paid', 'sin tipo: el canal «IG pautado»')
        self.assertEqual(self.l3.mkt_origin, 'organic')
        self.assertEqual(self.l4.mkt_origin, 'unknown')
        self.assertTrue(self.l1.mkt_won and self.l4.mkt_lost)
        self.assertFalse(self.l2.mkt_won or self.l2.mkt_lost)
        self.assertEqual(self.l1.sudo().mkt_amount, 30250, 'sin venta en Odoo: el monto reportado')
        # Marketing reclasifica un canal y los contactos cambian solos.
        self.whatsapp.mkt_origin = 'organic'
        self.assertEqual(self.l1_dup.mkt_origin, 'organic')

    def test_dashboard_numbers(self):
        d = self.data()
        detail = d['detail']
        self.assertEqual(detail['contacts'], 4, 'el duplicado por correo cuenta una vez')
        self.assertEqual(detail['duplicates'], 1)
        self.assertEqual(detail['duplicate_ids'], [self.l1_dup.id])
        self.assertEqual((detail['won'], detail['with_amount'], detail['without_amount']), (2, 1, 1))
        self.assertEqual(detail['amount'], 30250)
        self.assertEqual(detail['qualified'], 1, 'budget ≥ 35,000')
        self.assertEqual(detail['no_hubspot'], 3)
        kpis = d['kpis']
        self.assertEqual((kpis['ad_spend'], kpis['sales'], kpis['closings'], kpis['qualified']), (10000, 30250, 2, 1))
        self.assertAlmostEqual(kpis['roas'], 3.025)
        self.assertEqual(kpis['spend_per_closing'], 5000)
        nov = d['monthly'][10]
        self.assertEqual((nov['sales'], nov['closings'], nov['qualified'], nov['ad_spend']), (99000, 4, 12, 5000),
                         'noviembre usa las cifras del resumen')
        self.assertTrue(nov['reported'])
        self.assertEqual(len(d['monthly']), 12)
        by_origin = {g['key']: g for g in d['by_origin']}
        self.assertEqual(by_origin['paid']['contacts'], 2)
        self.assertEqual(by_origin['unknown']['ids'], [self.l4.id])
        plaza = {g['label']: g for g in d['by_plaza']}
        self.assertEqual(plaza['Nuevo León prueba']['amount'], 30250)
        self.assertEqual(plaza['Sin capturar']['contacts'], 2)
        # Canal × origen: WhatsApp (el cerrado) va en «Pautado».
        row = next(r for r in d['channel_origin']['rows'] if r['key'] == self.whatsapp.id)
        self.assertEqual(row['cells'][0]['ids'], [self.l1.id])
        # Pendientes: IG pautado está «Cotizando».
        cols = [c['id'] for c in d['channel_pending']['columns']]
        row = next(r for r in d['channel_pending']['rows'] if r['key'] == self.ig_paid.id)
        self.assertEqual(row['cells'][cols.index(self.quoting.id)]['ids'], [self.l2.id])
        quality = {q['label']: q for q in d['quality']}
        self.assertEqual(quality['Cerrados sin monto']['ids'], [self.l3.id])
        self.assertEqual(quality['Sin canal']['ids'], [self.l4.id])
        self.assertTrue(d['tips'])
        self.assertTrue(all(d['raw_views'].values()), 'vistas de la lista en crudo')
        self.assertEqual(d['by_user'][0]['label'], 'Ivanna prueba')

    def test_filters_and_year(self):
        d = self.data(channel_id=self.whatsapp.id)
        self.assertEqual(d['detail']['ids'], [self.l1.id])
        d = self.data(plaza_id=False)
        self.assertEqual(sorted(d['detail']['ids']), sorted([self.l1_dup.id, self.l3.id, self.l4.id]),
                         '«Sin capturar» (sin el cerrado, el repetido ya no es duplicado)')
        d = self.data(origin='organic')
        self.assertEqual(d['detail']['ids'], [self.l3.id])
        # Clic en las tarjetas: filtra el tablero por resultado; clic en un estado del embudo, por estado.
        self.assertEqual(self.data(result='with_amount')['detail']['ids'], [self.l1.id])
        self.assertEqual(self.data(result='without_amount')['detail']['ids'], [self.l3.id])
        self.assertEqual(self.data(result='won')['detail']['contacts'], 2)
        self.assertEqual(self.data(result='open')['detail']['ids'], [self.l2.id])
        self.assertEqual(self.data(result='qualified')['detail']['ids'], [self.l1.id])
        self.assertEqual(self.data(status_id=self.quoting.id)['detail']['ids'], [self.l2.id])
        d = self.data(result='won', origin='paid')
        self.assertEqual(d['detail']['ids'], [self.l1.id], 'se combinan')
        self.assertTrue(any(o['id'] == self.quoting.id for o in d['filters']['status']))
        d = self.data(month=0)
        self.assertEqual(d['detail']['contacts'], 5, 'todo el año incluye noviembre')
        self.assertEqual(d['kpis']['ad_spend'], 15000)
        self.assertEqual(d['kpis']['sales'], 99000 + 30250)

    def test_only_marketing_admin(self):
        with self.assertRaises(AccessError):
            self.env['crm.lead'].with_user(self.capture).mkt_dashboard_data({'year': 2025, 'month': 12})
        with self.assertRaises(AccessError):
            self.env['crm.mkt.month'].with_user(self.capture).search([])
        with self.assertRaises(AccessError):
            self.l1.with_user(self.capture).read(['mkt_amount'])

    def test_month_is_first_day_and_unique(self):
        rec = self.env['crm.mkt.month'].search([('month', '=', '2025-12-01'), ('company_id', '=', self.company.id)])
        self.assertEqual(rec.name, 'Diciembre 2025')
        from psycopg2 import IntegrityError
        from odoo.tools import mute_logger
        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env['crm.mkt.month'].create({'company_id': self.company.id, 'month': '2025-12-31'})
