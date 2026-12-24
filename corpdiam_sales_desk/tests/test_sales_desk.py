# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
from unittest.mock import patch

from dateutil.relativedelta import relativedelta

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.corpdiam_sales_desk.models.phone import phone_digits
from odoo.addons.corpdiam_workshop_quote.tests.photos import sample_png

PROOF = base64.b64encode(sample_png(3))


@tagged('post_install', '-at_install')
class TestSalesDesk(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi ventas', 'folio_prefix': 'DV',
                                                     'desk_enabled': True, 'desk_release_percent': 70})
        cls.supplier_company = cls.env['res.company'].create({'name': 'Corpdiam ventas', 'folio_prefix': 'CV'})
        cls.env.user.company_ids |= cls.company | cls.supplier_company

        def user(login, groups, **extra):
            return cls.env['res.users'].with_context(no_reset_password=True).create(dict({
                'name': login, 'login': login, 'company_id': cls.company.id, 'company_ids': [(6, 0, cls.company.ids)],
                'group_ids': [(6, 0, [cls.env.ref(g).id for g in groups])]}, **extra))
        cls.maria = user('maria_ventas', ['sales_team.group_sale_salesman'])
        cls.paulina = user('paulina_ventas', ['sales_team.group_sale_salesman'])
        cls.meli = user('asistente_ventas', ['corpdiam_sales_desk.group_desk_assistant'],
                        desk_seller_ids=[Command.set(cls.maria.ids)])
        cls.alberto = user('alberto_ventas', ['corpdiam_sales_desk.group_desk_payment_confirm'])
        cls.manager = user('gerente_ventas', ['sales_team.group_sale_manager'])
        cls.andrea = user('andrea_ventas', ['purchase.group_purchase_user'])
        cls.company.write({'desk_purchase_user_id': cls.andrea.id,
                           'desk_purchase_partner_id': cls.supplier_company.partner_id.id})
        cls.ring = cls.env['product.product'].create({
            'name': 'Anillo halo ventas', 'is_storable': True, 'list_price': 10000, 'sale_ok': True,
            'purchase_ok': True})
        warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.env['stock.quant'].with_company(cls.company)._update_available_quantity(cls.ring, warehouse.lot_stock_id, 3)
        cls.client = cls.env['res.partner'].create({'name': 'Clienta Ventas', 'phone': '+52 1 (492) 123-4567',
                                                    'user_id': cls.maria.id})

    def _as(self, records, user):
        return records.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _quick(self, user, **vals):
        vals.setdefault('order_type', 'inventory')
        if vals['order_type'] not in ('fabrication', 'service'):
            vals.setdefault('line_ids', [Command.create({'product_id': self.ring.id, 'quantity': 1,
                                                         'price_unit': 10000})])
        wizard = self._as(self.env['sales.desk.quick.sale'], user).create(vals)
        return wizard.action_save()

    def _order(self, action):
        return self.env['sale.order'].browse(action['res_id'])

    # ------------------------------------------------------------------ V4 teléfono
    def test_phone_search_with_or_without_country_code(self):
        self.assertEqual(phone_digits('+52 1 (492) 123-4567'), '4921234567')
        self.assertEqual(phone_digits('52 492 123 4567'), '4921234567')
        self.assertEqual(self.client.desk_phone_digits, '4921234567')
        Partner = self.env['res.partner']
        for typed in ('4921234567', '492-123-4567', '+52 492 123 4567', '(492) 123 45', '123-4567'):
            self.assertIn(self.client, Partner.search([('display_name', 'ilike', typed)]), typed)
            self.assertIn(self.client.id, [r[0] for r in Partner.name_search(typed)], typed)
        self.assertNotIn(self.client, Partner.search([('display_name', 'ilike', '999 888 7777')]))
        self.assertIn(self.client, Partner.search([('display_name', 'ilike', 'Clienta Ventas')]), 'por nombre sigue igual')

    # ------------------------------------------------------------------ V1 + V3 + V2 inventario
    def test_stock_sale_payment_release_and_delivery(self):
        self.company.desk_finance_gate_sync = True  # donde hay compuerta de Finanzas (Studio), confirmar pagos la abre
        action = self._quick(self.maria, phone_search='492 123 4567', pay_amount=5000, pay_method='transfer',
                             pay_proof=PROOF, pay_proof_name='pago.png', promise_days=3, note='La quiere en caja')
        order = self._order(action)
        self.assertEqual(order.partner_id, self.client, 'la encontró por teléfono')
        self.assertEqual((order.user_id, order.state, order.desk_order_type), (self.maria, 'sale', 'inventory'))
        self.assertEqual(order.desk_stage, 'payment')
        payment = order.desk_payment_ids
        self.assertEqual((payment.amount, payment.state), (5000, 'pending'))

        # La vendedora no confirma; Finanzas no confirma su propia venta; Alberto sí, varios de un jalón.
        with self.assertRaises(UserError):
            self._as(payment, self.maria).action_confirm()
        self._as(payment, self.alberto).action_confirm()
        self.assertEqual(payment.state, 'confirmed')
        self.assertEqual(order.desk_paid_percent, 50)
        self.assertFalse(order.desk_released_date, '50 % no alcanza el 70 %')
        self.assertEqual(order.desk_stage, 'new')

        second = self._as(self.env['sales.desk.payment'], self.maria).create({
            'order_id': order.id, 'amount': 2500, 'method': 'cash', 'proof': PROOF})
        self.assertEqual(order.desk_stage, 'payment')
        self._as(second, self.alberto).action_confirm()
        self.assertTrue(order.desk_released_date, '75 %: pago liberado')
        self.assertTrue(order.desk_promise_date)
        self.assertEqual(order.desk_stage, 'ready', 'había stock: se apartó y está lista para entregar')
        todo = order.activity_ids.filtered(lambda a: a.summary == 'Entregar a la clienta')
        self.assertEqual(todo.user_id, self.maria, 'le queda en sus pendientes')
        with self.assertRaises(UserError):
            self._as(second, self.alberto).write({'amount': 1})  # un pago confirmado no se cambia

        # Entrega con comprobante y la liquidación como pago por confirmar.
        mine = self._as(order, self.maria)
        self.assertTrue(mine.desk_can_deliver)
        delivery = self._as(self.env['sales.desk.delivery'], self.maria).create({
            'order_id': order.id, 'proof': PROOF, 'pay_amount': 2500, 'pay_method': 'cash', 'pay_proof': PROOF})
        delivery.action_confirm()
        self.assertEqual(order.desk_stage, 'delivered')
        self.assertEqual(order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing').state, 'done')
        self.assertEqual(order.desk_delivered_by_id, self.maria)
        self.assertFalse(todo.exists() and todo.active, 'al entregar se marca hecho')
        self.assertEqual(len(order.desk_payment_ids.filtered(lambda p: p.state == 'pending')), 1)

    # ------------------------------------------------------------------ cotizar y convertir en venta
    def test_quote_then_convert_to_sale(self):
        order = self._order(self._quick(self.maria, partner_id=self.client.id, mode='quote',
                                        pay_amount=999, pay_proof=PROOF))
        self.assertEqual((order.state, order.desk_stage), ('draft', 'quote'))
        self.assertFalse(order.desk_payment_ids, 'la cotización no lleva pago')
        action = self._as(order, self.maria).action_desk_convert_to_sale()
        self.assertEqual(action['res_model'], 'sales.desk.payment', 'pide el pago')
        self.assertEqual((order.state, order.desk_stage), ('sale', 'new'))
        # Una orden hecha desde Ventas (por la gerente) también entra al tablero, como cotización.
        backend = self.env['sale.order'].with_company(self.company).create({
            'partner_id': self.client.id, 'company_id': self.company.id, 'user_id': self.maria.id})
        self.assertEqual(backend.desk_stage, 'quote')

    def test_sellers_only_see_mis_ventas(self):
        Menu = self.env['ir.ui.menu']
        sales_root = self.env.ref('sale.sale_menu_root')
        crm_root = self.env.ref('crm.crm_menu_root')
        def visible(user):
            return Menu.with_user(user).with_company(self.company)._visible_menu_ids()
        self.assertNotIn(sales_root.id, visible(self.maria))
        self.assertNotIn(crm_root.id, visible(self.maria))
        self.assertIn(self.env.ref('corpdiam_sales_desk.menu_desk_root').id, visible(self.maria))
        self.assertIn(sales_root.id, visible(self.manager), 'la gerente sí ve Ventas')
        self.company.desk_enabled = False
        self.assertIn(sales_root.id, visible(self.maria), 'empresa sin Mis ventas: como siempre')

    # ------------------------------------------------------------------ prospectos que pasa Marketing
    def test_leads_from_marketing(self):
        Lead = self.env['crm.lead'].with_company(self.company)
        mine = Lead.create({'name': 'Anillo compromiso', 'contact_name': 'Lucía Prospecto', 'phone': '55 4444 3333',
                            'user_id': self.maria.id, 'company_id': self.company.id, 'mkt_budget': 40000})
        other = Lead.create({'name': 'De Paulina', 'user_id': self.paulina.id, 'company_id': self.company.id})
        unassigned = Lead.create({'name': 'Sin asignar', 'company_id': self.company.id})
        Screen = self._as(Lead, self.maria).with_context(desk_leads_scope=1)
        seen = {r['id'] for r in Screen.web_search_read([], {'display_name': {}})['records']}
        self.assertIn(mine.id, seen)
        self.assertFalse({other.id, unassigned.id} & seen, 'ni de otras ni sin asignar')
        # Desde el prospecto: «Vender» abre la venta rápida ya llena y la venta queda ligada al prospecto.
        action = self._as(mine, self.maria).action_desk_sell()
        self.assertEqual((action['context']['default_lead_id'], action['context']['default_mode']), (mine.id, 'sale'))
        wizard = self._as(self.env['sales.desk.quick.sale'], self.maria).new({'lead_id': mine.id})
        wizard._onchange_lead_id()
        self.assertEqual((wizard.new_name, wizard.phone_search), ('Lucía Prospecto', '55 4444 3333'))
        order = self._order(self._quick(self.maria, lead_id=mine.id, phone_search=mine.phone, new_name='Lucía Prospecto'))
        self.assertEqual(order.opportunity_id, mine)
        self.assertEqual(mine.partner_id, order.partner_id)

    # ------------------------------------------------------------------ metas (María)
    def test_goals_by_amount_and_count(self):
        Goal = self._as(self.env['sales.desk.goal'], self.manager)
        today = self.env.cr.now().date()
        amount_goal = Goal.create({'user_id': self.maria.id, 'company_id': self.company.id, 'month': today,
                                   'measure': 'amount', 'target': 40000})
        count_goal = Goal.create({'user_id': self.maria.id, 'company_id': self.company.id, 'month': today,
                                  'measure': 'count', 'target': 4})
        self.assertEqual(amount_goal.month.day, 1)
        self._quick(self.maria, partner_id=self.client.id)
        self._quick(self.maria, partner_id=self.client.id, mode='quote')  # la cotización no cuenta
        self.env.invalidate_all()
        self.assertEqual(count_goal.sale_count, 1)
        self.assertAlmostEqual(count_goal.percent, 25.0)
        self.assertAlmostEqual(amount_goal.percent, amount_goal.sale_amount / 400.0)
        self.assertTrue(amount_goal.sale_amount > 0)
        # La vendedora ve las suyas y no las cambia; Paulina no las ve.
        self.assertEqual(self._as(self.env['sales.desk.goal'], self.maria).search([]), amount_goal | count_goal)
        self.assertFalse(self._as(self.env['sales.desk.goal'], self.paulina).search([]))
        with self.assertRaises(AccessError):
            self._as(amount_goal, self.maria).write({'target': 1})

    # ------------------------------------------------------------------ resumen por vendedora (María)
    def _teams(self):
        """Didi: líder (María gerente comercial de Didi) con Maria y Paulina; Corpdiam: Naho con su vendedora."""
        def user(login, groups):
            return self.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': self.company.id, 'company_ids': [(6, 0, self.company.ids)],
                'group_ids': [(6, 0, [self.env.ref(g).id for g in groups])]})
        leader = user('lider_didi', ['corpdiam_sales_desk.group_desk_team_leader'])
        naho = user('naho_corp', ['corpdiam_sales_desk.group_desk_team_leader'])
        corp_seller = user('vendedora_corp', ['sales_team.group_sale_salesman'])
        Team = self.env['crm.team']
        didi = Team.create({'name': 'Didi prueba', 'user_id': leader.id, 'company_id': self.company.id,
                            'member_ids': [Command.set((self.maria | self.paulina).ids)]})
        corp = Team.create({'name': 'Corpdiam prueba', 'user_id': naho.id, 'company_id': self.company.id,
                            'member_ids': [Command.set(corp_seller.ids)]})
        return leader, naho, corp_seller, didi, corp

    def test_seller_summary(self):
        leader, naho, corp_seller, didi, corp = self._teams()
        today = self.env.cr.now().date()
        self.env['sales.desk.goal'].create({'user_id': self.maria.id, 'company_id': self.company.id, 'month': today,
                                            'measure': 'count', 'target': 2})
        self._quick(self.maria, partner_id=self.client.id)
        self._quick(self.maria, partner_id=self.client.id, mode='quote')
        self._quick(self.maria, partner_id=self.client.id, pay_amount=100, pay_proof=PROOF)
        self.env.flush_all()
        Summary = self.env['sales.desk.seller.summary']
        self.assertEqual(set(self._as(Summary, leader).search([]).user_id.ids), {self.maria.id, self.paulina.id},
                         'la líder ve a su equipo y no a las de Corpdiam')
        self.assertEqual(self._as(Summary, naho).search([]).user_id, corp_seller, 'Naho ve solo a su equipo')
        self.assertTrue({self.maria.id, corp_seller.id} <= set(self._as(Summary, self.manager).search([]).user_id.ids),
                        'la gerente de Ventas ve todos los equipos')
        self.assertNotIn(leader, self._as(Summary, self.manager).search([]).user_id, 'sin equipo no sale')
        mine = self._as(Summary, self.maria).search([])
        self.assertEqual(mine.user_id, self.maria, 'la vendedora solo la suya')
        self.assertEqual((mine.month_count, mine.quote_count, mine.payment_count), (2, 1, 1))
        self.assertAlmostEqual(mine.goal_percent, 100.0)
        self.assertEqual(mine.action_open_quotes()['res_model'], 'sale.order')

    def test_team_leader_manages_own_team(self):
        leader, naho, corp_seller, didi, corp = self._teams()
        order = self._order(self._quick(self.maria, partner_id=self.client.id))
        self.assertIn(order, self._as(self.env['sale.order'], leader).search([]), 've las ventas de su equipo')
        self.assertNotIn(order, self._as(self.env['sale.order'], naho).search([]), 'Naho no las ve')
        # Da de alta a una vendedora nueva en su equipo; el de otra líder no lo puede tocar.
        nueva = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Nueva', 'login': 'nueva_didi', 'company_id': self.company.id,
            'company_ids': [(6, 0, self.company.ids)],
            'group_ids': [(6, 0, [self.env.ref('sales_team.group_sale_salesman').id])]})
        self._as(didi, leader).write({'member_ids': [Command.link(nueva.id)]})
        self.assertIn(nueva, didi.member_ids)
        with self.assertRaises(AccessError):
            self._as(corp, leader).write({'member_ids': [Command.link(self.paulina.id)]})
        # Metas: a las de su equipo sí; a las de otro equipo no.
        Goal = self._as(self.env['sales.desk.goal'], leader)
        Goal.create({'user_id': nueva.id, 'company_id': self.company.id, 'measure': 'amount', 'target': 1000})
        with self.assertRaises(AccessError):
            Goal.create({'user_id': corp_seller.id, 'company_id': self.company.id, 'measure': 'amount', 'target': 1})
        self.assertNotIn(corp_seller, Goal.new({}).allowed_user_ids)

    def test_team_goals_and_performance_dashboard(self):
        leader, naho, corp_seller, didi, corp = self._teams()
        today = self.env.cr.now().date()
        Goal = self._as(self.env['sales.desk.goal'], self.manager)
        team_goal = Goal.create({'scope': 'team', 'team_id': didi.id, 'company_id': self.company.id,
                                 'month': today, 'measure': 'count', 'target': 4})
        seller_goal = Goal.create({'user_id': self.maria.id, 'company_id': self.company.id, 'month': today,
                                   'measure': 'count', 'target': 1})
        self.assertFalse(team_goal.user_id)
        with self.assertRaises(Exception):
            with self.env.cr.savepoint():
                Goal.create({'scope': 'team', 'team_id': didi.id, 'company_id': self.company.id, 'month': today,
                             'measure': 'count', 'target': 9})
        ring_type = self.env['crm.mkt.option'].create({'name': 'Anillo prueba', 'kind': 'piece'})
        order = self._order(self._quick(self.maria, partner_id=self.client.id))
        order.write({'desk_piece_id': ring_type.id, 'desk_metal_color': 'rose'})
        self._quick(self.paulina, partner_id=self.client.id)
        self._quick(corp_seller, partner_id=self.client.id)  # no es del equipo: no cuenta para Didi
        self.env.invalidate_all()
        self.assertEqual(team_goal.sale_count, 2, 'suma las ventas de las integrantes')
        self.assertAlmostEqual(team_goal.percent, 50.0)
        # La integrante ve la meta de su equipo; la de otro equipo no.
        self.assertIn(team_goal, self._as(self.env['sales.desk.goal'], self.paulina).search([]))
        self.assertNotIn(team_goal, self._as(self.env['sales.desk.goal'], corp_seller).search([]))
        # La líder pone la meta de su equipo, no la del otro.
        LeaderGoal = self._as(self.env['sales.desk.goal'], leader)
        self.assertEqual(LeaderGoal.new({}).allowed_team_ids.ids, didi.ids)
        with self.assertRaises(AccessError):
            LeaderGoal.create({'scope': 'team', 'team_id': corp.id, 'company_id': self.company.id,
                               'measure': 'amount', 'target': 5})
        # Prospectos por región (plaza) y % de cierre.
        plaza = self.env['crm.mkt.option'].create({'name': 'Monterrey prueba', 'kind': 'plaza'})
        won_stage = self.env['crm.stage'].search([('is_won', '=', True)], limit=1)
        leads = self.env['crm.lead'].create([{'name': 'R%s' % i, 'user_id': self.maria.id,
                                              'company_id': self.company.id, 'mkt_plaza_id': plaza.id}
                                             for i in range(2)])
        leads[0].stage_id = won_stage
        self.env.flush_all()

        Dashboard = self.env['sales.desk.dashboard']
        data = self._as(Dashboard, self.manager).get_data(today.year, today.month, team_id=didi.id)
        self.assertEqual(data['sales']['count'], 2, 'solo las del equipo filtrado')
        self.assertEqual({r['id'] for r in data['sales']['by_seller']}, {self.maria.id, self.paulina.id})
        types = {r['label']: r['count'] for r in data['sales']['by_type']}
        self.assertEqual(types, {'Anillo prueba': 1, 'Anillo': 1}, 'lo elegido por la vendedora; si no, el producto')
        metals = {r['label']: r['count'] for r in data['sales']['by_metal']}
        self.assertEqual(metals.get('Oro rosa'), 1)
        self.assertEqual([r['label'] for r in data['goals']['teams']], [didi.name])
        self.assertEqual([r['label'] for r in data['goals']['sellers']], [self.maria.name])
        region = next(r for r in data['leads']['regions'] if r['label'] == 'Monterrey prueba')
        self.assertEqual((region['total'], region['won']), (2, 1))
        self.assertAlmostEqual(data['leads']['close_rate'], 50.0)
        self.assertEqual(data['monthly'], [], 'mes por mes solo con «Todo el año»')
        Goal.create({'scope': 'team', 'team_id': didi.id, 'company_id': self.company.id, 'month': today,
                     'measure': 'amount', 'target': 1000})
        year = self._as(Dashboard, self.manager).get_data(today.year, 0, team_id=didi.id)
        self.assertEqual(len(year['monthly']), 12)
        this_month = year['monthly'][today.month - 1]
        self.assertEqual(this_month['count'], 2)
        self.assertEqual(this_month['target'], 1000)
        self.assertAlmostEqual(this_month['percent'], this_month['amount'] / 10.0)
        # La vendedora solo se ve a sí misma, sin filtro de equipos.
        mine = self._as(Dashboard, self.maria).get_data(today.year, today.month)
        self.assertEqual({r['id'] for r in mine['sales']['by_seller']}, {self.maria.id})
        self.assertEqual(mine['teams'], [])
        action = self._as(Dashboard, self.maria).action_open_sales(mine['sales_domain'], 'Ventas')
        self.assertEqual(action['res_model'], 'sale.order')
        # Copiar metas del mes pasado también copia las de equipo.
        team_goal.month = today.replace(day=1) - relativedelta(months=1)
        seller_goal.unlink()
        Goal.action_desk_copy_last_month()
        self.assertTrue(Goal.search([('team_id', '=', didi.id), ('month', '=', today.replace(day=1))]))

    def test_metal_and_piece_from_text(self):
        from odoo.addons.corpdiam_sales_desk.models.dashboard import _metal_from_text, _piece_from_text
        self.assertEqual(_metal_from_text('White Gold14k'), 'Oro blanco')
        self.assertEqual(_metal_from_text('Rose gold 18k'), 'Oro rosa')
        self.assertEqual(_metal_from_text('Oro Amarillo 14K (Brazo) - Oro Blanco 14K(Boquilla)'), 'Dos tonos')
        self.assertEqual(_metal_from_text('Platino'), 'Platino')
        self.assertFalse(_metal_from_text('----'))
        self.assertEqual(_piece_from_text('Fabricación de Churumbela'), 'Churumbela')
        self.assertEqual(_piece_from_text('Fabricación de Studs'), 'Aretes')
        self.assertEqual(_piece_from_text('Fabricación de Anillo Solitario'), 'Anillo')

    def test_managers_do_not_mix_companies(self):
        # Gerente de Corpdiam (Naho) y gerente de Didi (María): cada una sus empresas, aunque los contactos se compartan.
        corp = self.supplier_company
        naho = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Naho gerente', 'login': 'naho_gerente', 'company_id': corp.id, 'company_ids': [(6, 0, corp.ids)],
            'group_ids': [(6, 0, [self.env.ref('sales_team.group_sale_manager').id])]})
        corp_seller = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Vendedora Corp', 'login': 'vend_corp2', 'company_id': corp.id, 'company_ids': [(6, 0, corp.ids)],
            'group_ids': [(6, 0, [self.env.ref('sales_team.group_sale_salesman').id])]})
        corp_client = self.env['res.partner'].create({'name': 'Clienta Corp', 'user_id': corp_seller.id})
        Partner = self.env['res.partner']
        didi_clients = Partner.search(self._as(Partner, self.manager)._desk_clients_domain())
        corp_clients = Partner.search(self._as(Partner, naho)._desk_clients_domain())
        self.assertIn(self.client, didi_clients)
        self.assertNotIn(corp_client, didi_clients, 'María no ve clientes de Corpdiam')
        self.assertIn(corp_client, corp_clients)
        self.assertNotIn(self.client, corp_clients, 'Naho no ve clientes de Didi')
        sellers = self._as(self.env['res.users'], naho)._desk_company_users()
        self.assertIn(corp_seller, sellers)
        self.assertNotIn(self.maria, sellers)

    # ------------------------------------------------------------------ V9 folio y datos de la pieza
    def test_folio_in_quick_sale(self):
        folio = self.env['folio.folio'].create({'company_id': self.company.id})
        order = self._order(self._quick(self.maria, partner_id=self.client.id, folio_id=folio.id))
        self.assertEqual(order.desk_folio_id, folio)
        self.assertIn(folio.code, self._as(order, self.maria).desk_folios_label)

    # ------------------------------------------------------------------ V12 conversión
    def test_conversion_by_seller(self):
        Lead = self.env['crm.lead'].with_company(self.company)
        won_stage = self.env['crm.stage'].search([('is_won', '=', True)], limit=1)
        leads = Lead.create([{'name': 'P%s' % i, 'user_id': self.maria.id, 'company_id': self.company.id}
                             for i in range(4)])
        leads[0].stage_id = won_stage
        leads[1].action_set_lost()
        # Cerrado con el «Estado del lead» de Marketing (como lo marcan hoy), no solo con Ganado de Odoo.
        mkt_won = self.env['crm.mkt.option'].create({'name': 'Cerrado prueba', 'kind': 'status', 'mkt_bucket': 'won'})
        leads[2].mkt_status_id = mkt_won
        Lead.create({'name': 'De Paulina', 'user_id': self.paulina.id, 'company_id': self.company.id})
        self.env.flush_all()
        Report = self.env['sales.desk.conversion']
        mine = self._as(Report, self.maria).search([])
        self.assertEqual(set(mine.lead_id.ids), set(leads.ids), 'María solo ve los suyos')
        group = self._as(Report, self.maria)._read_group(
            [], [], ['__count', 'open_count:sum', 'won_count:sum', 'lost_count:sum', 'close_rate:avg'])[0]
        self.assertEqual(group[:4], (4, 1, 2, 1))
        self.assertAlmostEqual(group[4], 50.0, msg='2 cerrados de 4')
        self.assertEqual(set(self._as(Report, self.meli).search([]).user_id.ids), {self.maria.id},
                         'la asistente ve la de su vendedora')
        self.assertTrue({self.maria.id, self.paulina.id} <= set(self._as(Report, self.manager).search([]).user_id.ids))

    def test_payment_reject_and_own_sale(self):
        order = self._order(self._quick(self.maria, partner_id=self.client.id, pay_amount=8000, pay_proof=PROOF))
        payment = order.desk_payment_ids
        wizard = self._as(self.env['sales.desk.payment.reject'], self.alberto).create(
            {'payment_ids': [Command.set(payment.ids)], 'reason': ''})
        with self.assertRaises(UserError):
            wizard.action_reject()
        wizard.reason = 'No aparece en el banco'
        wizard.action_reject()
        self.assertEqual((payment.state, payment.reject_reason), ('rejected', 'No aparece en el banco'))
        self.assertEqual(order.desk_stage, 'new')
        # Alberto también vende: su propia venta la confirma otra persona.
        own = self._order(self._quick(self.manager, partner_id=self.client.id, seller_id=self.alberto.id,
                                      pay_amount=9000, pay_proof=PROOF))
        with self.assertRaises(UserError):
            self._as(own.desk_payment_ids, self.alberto).action_confirm()

    # ------------------------------------------------------------------ V2 pedido y taller
    def test_purchase_route_goes_to_purchasing(self):
        bracelet = self.env['product.product'].create({'name': 'Pulsera por pedido', 'is_storable': True,
                                                       'list_price': 10000, 'sale_ok': True, 'purchase_ok': True})
        action = self._quick(self.maria, partner_id=self.client.id, order_type='purchase', pay_amount=10000,
                             pay_proof=PROOF, line_ids=[Command.create({'product_id': bracelet.id, 'quantity': 1,
                                                                        'price_unit': 10000})])
        order = self._order(action)
        self._as(order.desk_payment_ids, self.alberto).action_confirm()
        purchase = order.sudo().desk_purchase_order_id
        self.assertTrue(purchase, 'nace la solicitud de compra para Compras')
        self.assertEqual(purchase.partner_id, self.supplier_company.partner_id)
        self.assertEqual(purchase.order_line.product_id, bracelet)
        self.assertEqual(purchase.state, 'draft')
        self.assertTrue(purchase.activity_ids.filtered(lambda a: a.user_id == self.andrea))
        self.assertEqual(order.desk_stage, 'in_transit')
        with self.assertRaises(AccessError):
            self._as(purchase, self.maria).read(['name'])  # la vendedora no ve Compras

    def test_fabrication_opens_workshop_wizard(self):
        action = self._quick(self.maria, partner_id=self.client.id, order_type='fabrication')
        self.assertEqual(action['res_model'], 'workshop.fabrication.wizard')
        order = self.env['sale.order'].search([('partner_id', '=', self.client.id), ('desk_order_type', '=', 'fabrication')])
        self.assertEqual(order.state, 'draft', 'sigue el flujo de Taller (no se confirma sola)')
        self.assertEqual(order.desk_stage, 'new')

    # ------------------------------------------------------------------ clientas y visibilidad
    def test_new_client_without_duplicates_and_visibility(self):
        with self.assertRaises(UserError):
            self._quick(self.paulina, phone_search='492 123 4567', new_name='Otra')  # ya es clienta de María
        order = self._order(self._quick(self.paulina, phone_search='81 5555 0000', new_name='Clienta Nueva',
                                        new_email='nueva@example.com'))
        client = order.partner_id
        self.assertEqual((client.user_id, client.desk_phone_digits), (self.paulina, '8155550000'))
        again = self._order(self._quick(self.paulina, phone_search='+52 81-5555-0000', new_name='Clienta Nueva'))
        self.assertEqual(again.partner_id, client, 'no se duplica')

        maria_order = self._order(self._quick(self.maria, partner_id=self.client.id))
        Order = self.env['sale.order']
        self.assertNotIn(maria_order, self._as(Order, self.paulina).search([]), 'Paulina no ve ventas de María')
        self.assertIn(maria_order, self._as(Order, self.meli).search([]), 'su asistente sí')
        self.assertIn(maria_order, self._as(Order, self.manager).search([]), 'la gerente comercial ve todas')
        clients = self._as(self.env['res.partner'], self.paulina).action_desk_my_clients()['domain']
        self.assertNotIn(self.client, self.env['res.partner'].search(clients))
        # La pantalla «Clientes» filtra sola según quién la abre (también al recargar la página).
        Screen = self._as(self.env['res.partner'], self.paulina).with_context(desk_clients_scope=1)
        seen = [r['id'] for r in Screen.web_search_read([], {'display_name': {}})['records']]
        self.assertNotIn(self.client.id, seen)
        seen = [r['id'] for r in Screen.with_user(self.maria).web_search_read([], {'display_name': {}})['records']]
        self.assertIn(self.client.id, seen)
        # La asistente captura a nombre de María, no de otras.
        by_meli = self._order(self._quick(self.meli, partner_id=self.client.id, seller_id=self.maria.id))
        self.assertEqual(by_meli.user_id, self.maria)
        with self.assertRaises(UserError):
            self._quick(self.meli, partner_id=self.client.id, seller_id=self.paulina.id)

    def test_company_off(self):
        self.company.desk_enabled = False
        with self.assertRaises(UserError):
            self._quick(self.maria, partner_id=self.client.id)

    # ------------------------------------------------------------------ Funciones Corpdiam: piloto por persona
    def test_pilot_only_for_chosen_sellers(self):
        feature = self.env.ref('corpdiam_rollout.feature_sales_desk')
        self.company.desk_enabled = False
        line = self.env['corpdiam.feature.company'].create({
            'feature_id': feature.id, 'company_id': self.company.id, 'mode': 'pilot',
            'user_ids': [Command.set(self.maria.ids)]})
        self.assertTrue(self.company.desk_enabled, 'el piloto enciende el interruptor de la empresa')
        Menu = self.env['ir.ui.menu']
        def visible(user):
            return Menu.with_user(user).with_company(self.company)._visible_menu_ids()
        desk_root = self.env.ref('corpdiam_sales_desk.menu_desk_root').id
        sales_root = self.env.ref('sale.sale_menu_root').id
        self.assertIn(desk_root, visible(self.maria))
        self.assertNotIn(sales_root, visible(self.maria))
        self.assertNotIn(desk_root, visible(self.paulina), 'fuera del piloto no ve Mis ventas')
        self.assertIn(sales_root, visible(self.paulina), 'y sigue en Ventas como siempre')
        with self.assertRaises(UserError):
            self._quick(self.paulina, partner_id=self.client.id)
        mine = self._order(self._quick(self.maria, partner_id=self.client.id, mode='quote'))
        self.assertEqual(mine.desk_stage, 'quote')
        theirs = self.env['sale.order'].with_company(self.company).create({
            'partner_id': self.client.id, 'company_id': self.company.id, 'user_id': self.paulina.id})
        self.assertFalse(theirs.desk_stage, 'las ventas de quien no está en el piloto no se mueven solas')

        # Ajustes y el mapa van juntos.
        self.company.desk_enabled = False
        self.assertEqual(line.mode, 'off')
        self.assertNotIn(desk_root, visible(self.maria), 'Apagado esconde el menú')
        line.mode = 'all'
        self.assertTrue(self.company.desk_enabled)
        self.assertIn(desk_root, visible(self.paulina))

    def test_finance_gate_switch_off_by_default(self):
        self.assertFalse(self.company.desk_finance_gate_sync)
        SaleOrder = type(self.env['sale.order'])
        order = self._order(self._quick(self.maria, partner_id=self.client.id, pay_amount=10000,
                                        pay_method='transfer', pay_proof=PROOF))
        with patch.object(SaleOrder, '_desk_sync_finance_gates', autospec=True) as sync:
            self._as(order.desk_payment_ids, self.alberto).action_confirm()
            sync.assert_not_called()
        self.assertTrue(order.desk_released_date, 'liberar el pago sigue igual')
        self.company.desk_finance_gate_sync = True
        second = self._as(self.env['sales.desk.payment'], self.maria).create({
            'order_id': order.id, 'amount': 100, 'method': 'cash', 'proof': PROOF})
        with patch.object(SaleOrder, '_desk_sync_finance_gates', autospec=True) as sync:
            self._as(second, self.alberto).action_confirm()
            sync.assert_called_once()

    # ------------------------------------------------------------------ V7 importación
    def test_import_hubspot_twice_does_not_duplicate(self):
        csv_text = ('Record ID,Nombre,Apellidos,Correo,Número de teléfono,Canal,Pieza de interés,Usuario de Instagram\n'
                    '101,Ana,López,ana@example.com,+52 55 1111 2222,Referred,Joyería,@ana\n'
                    '102,Bety,Ruiz,,55-3333-4444,Nuevo canal,,\n'
                    '103,Clienta,Ventas,,492 123 4567,,,\n'
                    ',,,,,,,\n')
        Wizard = self._as(self.env['sales.desk.import.contacts'], self.manager)
        wizard = Wizard.create({'file': base64.b64encode(csv_text.encode()), 'filename': 'maria.csv',
                                'seller_id': self.paulina.id})
        wizard.action_import()
        self.assertIn('Nuevos: 2', wizard.result)
        self.assertIn('De otra vendedora: 1', wizard.result, 'la 103 ya es de María y no se le quita')
        ana = self.env['res.partner'].search([('desk_hubspot_id', '=', '101')])
        self.assertEqual((ana.name, ana.user_id, ana.desk_instagram, ana.desk_channel_id.name),
                         ('Ana López', self.paulina, 'ana', 'Referred'))
        self.assertTrue(self.env['crm.mkt.option'].search([('kind', '=', 'channel'), ('name', '=', 'Nuevo canal')]))
        self.assertEqual(self.client.user_id, self.maria)
        again = Wizard.create({'file': base64.b64encode(csv_text.encode()), 'filename': 'maria.csv',
                               'seller_id': self.paulina.id})
        again.action_import()
        self.assertIn('Nuevos: 0', again.result)
        self.assertEqual(self.env['res.partner'].search_count([('desk_hubspot_id', 'in', ('101', '102'))]), 2)
        with self.assertRaises(UserError):
            self._as(self.env['sales.desk.import.contacts'], self.maria).create({
                'file': base64.b64encode(csv_text.encode()), 'filename': 'x.csv',
                'seller_id': self.maria.id}).action_import()
