# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.corpdiam_workshop_quote.tests.photos import sample_png

SCALE_PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='  # báscula

PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
NOTES = ('Anillo solitario de molde con oro amarillo 14K, cuatro uñas boleadas, brazo de 1.8 mm y diamante oval '
         'que entrega la empresa en el sobre con su certificado.')


@tagged('post_install', '-at_install')
class TestWorkshopCosting(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi costeo', 'folio_prefix': 'DC'})
        cls.taller = cls.env['res.company'].create({'name': 'Taller costeo', 'folio_prefix': 'TC'})
        cls.env.user.company_ids |= cls.company | cls.taller
        Chart = cls.env['account.chart.template']
        mapping = Chart._get_chart_template_mapping()
        cls.chart = next((code for code in ('generic_coa', 'mx') if code in mapping and mapping[code].get('installed')), False)
        if cls.chart:
            Chart.try_loading(cls.chart, company=cls.taller, install_demo=False)
        cls.env['res.company'].search([]).is_workshop_company = False
        cls.taller.is_workshop_company = True
        cls.partner = cls.env['res.partner'].create({'name': 'Clienta Costeo'})

        def user(login, company, groups):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
                'group_ids': [(6, 0, [cls.env.ref(g).id for g in groups])]})
        cls.seller = user('vendedora_costeo', cls.company, ['sales_team.group_sale_salesman_all_leads'])
        cls.pricer = user('taller_costeo', cls.taller, ['corpdiam_sale_quote_validity.group_quote_price'])
        cls.doctor = user('dra_costeo', cls.taller, ['corpdiam_sale_quote_validity.group_quote_price'])
        cls.buyer = user('material_costeo', cls.company, ['corpdiam_workshop_quote.group_workshop_material'])
        cls.company.workshop_material_user_id = cls.buyer
        cls.tmpl = cls.env['product.template'].create({
            'name': 'Fabricación de Anillo Solitario costeo', 'type': 'service', 'sale_ok': True,
            'list_price': 600, 'workshop_kind': 'fabrication'})
        gram = cls.env.ref('uom.product_uom_gram')
        cls.costs = {}
        for name, price, uom in [('Costos-Oro', 1760, gram), ('Costos-Merma', 1760, gram), ('Costos-Render', 500, None),
                                 ('Costos-Montado', 500, None), ('Costos-Platinado', 500, None),
                                 ('Costos-Express', 1000, None), ('Costos-Mano de Obra', 0, None)]:
            vals = {'name': name, 'type': 'consu', 'list_price': price, 'sale_ok': True, 'invoice_policy': 'order'}
            if name == 'Costos-Oro':
                vals['name'] = 'ORO prueba'  # en inglés se llama distinto (como en el lab)
            if uom:
                vals['uom_id'] = uom.id
            cls.costs[name] = cls.env['product.product'].create(vals)
        cls.env['res.lang']._activate_lang('es_MX')
        cls.costs['Costos-Oro'].product_tmpl_id.with_context(lang='es_MX').name = 'Costos-Oro prueba'
        # Con los productos de la prueba, aunque la base no tenga «Costos-…» (staging) o ya tenga otros.
        cls.taller._workshop_costing_setup(products=cls.costs)
        cls.rules = cls.env['workshop.cost.rule'].search([('company_id', '=', cls.taller.id)])
        by_rule = {'Oro': 'Costos-Oro', 'Merma': 'Costos-Merma', 'Render': 'Costos-Render', 'Montado': 'Costos-Montado',
                   'Platinado': 'Costos-Platinado', 'Exprés': 'Costos-Express', 'Mano de obra': 'Costos-Mano de Obra'}
        for rule in cls.rules:
            if rule.name in by_rule:
                rule.product_id = cls.costs[by_rule[rule.name]]
            else:
                rule.active = False
        cls.mss = cls.env.ref('corpdiam_folio.workshop_mss')
        centers = cls.env['mrp.workcenter'].search([('company_id', '=', cls.taller.id)])
        cls.center = {c.workshop_station_code: c for c in centers}

    def _as(self, records, user):
        return records.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _sold_piece(self, express=False):
        order = self.env['sale.order'].with_user(self.seller).with_company(self.company).create({'partner_id': self.partner.id})
        photos = self.env['ir.attachment'].with_user(self.seller).create([
            {'name': f'f{i}.png', 'raw': sample_png(i), 'res_model': 'workshop.fabrication.wizard'} for i in range(3)])
        self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': self.tmpl.id, 'notes': NOTES,
            'photo_ids': [Command.set(photos.ids)]}).action_add()
        order.with_user(self.seller).action_request_workshop_quote()
        request = order.workshop_request_ids
        request.sudo().write({'labor_cost': 1300, 'is_express': express, 'cost_line_ids': [Command.create({
            'kind': 'gold', 'quantity': 2.5, 'unit_cost': 1760})]})
        request.sudo().action_send_price()
        order.order_line.with_user(self.seller).price_unit = 15000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self._as(request, self.buyer).action_release_to_workshop()
        wizard = self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(default_request_id=request.id).create({
            'workshop_id': self.mss.id, 'commitment_date': date(2026, 12, 20), 'needs_render': False,
            'planned_date_start': date(2026, 12, 1), 'planned_date_end': date(2026, 12, 15)})
        wizard.action_accept()
        folio = request.folio_id
        folio.sudo().custody_workshop_id = self.mss
        return request, folio

    def _station(self, folio):
        folio.invalidate_recordset()
        return folio.sudo()._workshop_current_workorder()

    def _do(self, folio, user=None):
        as_user = self._as(folio, user or self.pricer)
        as_user.action_station_start()
        as_user.action_station_finish()

    def _until_quality(self, folio):
        while self._station(folio).station_kind != 'quality':
            kind = self._station(folio).station_kind
            if kind == 'casting':
                folio.sudo().write({'gold_weight_cast': 6.0, 'weight_photo_cast': SCALE_PNG})
            if kind == 'fabrication':
                folio.sudo().write({'gold_weight_final': 3.0, 'weight_photo_final': SCALE_PNG})
            self._do(folio)

    def test_default_rules_only_for_existing_products(self):
        gold = self.env['workshop.cost.rule'].search([('company_id', '=', self.taller.id), ('name', '=', 'Oro')])
        gold.unlink()
        self.costs['Costos-Oro'].product_tmpl_id.with_context(lang='es_MX').name = 'Costos-Oro'
        self.taller._workshop_costing_setup()
        gold = self.env['workshop.cost.rule'].search([('company_id', '=', self.taller.id), ('name', '=', 'Oro')])
        self.assertEqual(gold.product_id.with_context(lang='es_MX').name, 'Costos-Oro',
                         'lo encuentra por su nombre en español y solo agrega la regla que falta')
        self.assertEqual(self.env['workshop.cost.rule'].search_count(
            [('company_id', '=', self.taller.id), ('name', '=', 'Merma')]), 1)
        self.rules = self.env['workshop.cost.rule'].search([('company_id', '=', self.taller.id)])
        names = self.rules.mapped('name')
        self.assertEqual(names[:7], ['Oro', 'Merma', 'Render', 'Montado', 'Platinado', 'Exprés', 'Mano de obra'])
        has_casting = self.env['product.product'].search_count([('name', '=ilike', 'Costos-Vaciado')])
        self.assertEqual('Vaciado' in names, bool(has_casting), 'sin el producto no se crea su regla')
        self.assertTrue(self.center['ADM'].workshop_requires_costing)
        self.assertFalse(self.center['QC'].workshop_requires_costing)

    def test_quality_checks_costing_and_invoice(self):
        request, folio = self._sold_piece(express=True)
        order = request.sudo().workshop_order_id
        self.assertTrue(order, 'la venta de Taller nace al autorizar')
        self.center['DRA'].workshop_signer_ids = self.doctor

        self._until_quality(folio)
        self.assertEqual(self._station(folio).workcenter_id, self.center['QC'])
        self.assertFalse(folio.sudo().activity_ids, 'Calidad sin firmantes: no se avisa a nadie')

        # Calidad no pasa: regresa a acabados con el motivo; el check espera.
        self._as(folio, self.pricer).action_station_start()
        folio.invalidate_recordset()
        self.assertEqual(folio.current_station_kind, 'quality')
        action = self._as(folio, self.pricer).action_quality_reject()
        self._as(self.env['workshop.quality.reject.wizard'], self.pricer).with_context(action['context']).create({
            'workcenter_id': self.center['AMS'].id, 'reason': 'Rayón en el brazo'}).action_reject()
        rework = self._station(folio)
        self.assertEqual(rework.workcenter_id, self.center['AMS'])
        incident = self.env['folio.incident'].search([('folio_id', '=', folio.id)])
        self.assertEqual((incident.kind, incident.check_id, incident.workcenter_id, incident.description),
                         ('rework', self.center['QC'], self.center['AMS'], 'Rayón en el brazo'))
        folio.invalidate_recordset()
        self.assertEqual(folio.current_rework_reason, 'Rayón en el brazo')
        self.assertIn('Rayón en el brazo', folio.message_ids[:1].body)
        self.assertFalse(request.sudo().costing_date)
        self._do(folio)
        self.assertEqual(self._station(folio).workcenter_id, self.center['QC'], 'después del retrabajo, vuelve el check')

        # Calidad pasa: firma y se arma el costeo solo.
        self._do(folio)
        self.assertIn('firmó', folio.message_ids.filtered(lambda m: 'Control de calidad' in (m.body or ''))[:1].body)
        self.assertTrue(request.sudo().costing_date)
        lines = order.order_line.filtered('workshop_cost_rule_id')
        names = {product: key for key, product in self.costs.items()}
        got = {names[l.product_id]: (round(l.product_uom_qty, 3), l.price_unit) for l in lines}
        self.assertEqual(got, {
            'Costos-Oro': (3.0, 1760), 'Costos-Merma': (0.3, 1760), 'Costos-Montado': (1.0, 500),
            'Costos-Platinado': (1.0, 500), 'Costos-Express': (1.0, 1000), 'Costos-Mano de Obra': (1.0, 1300)})
        self.assertNotIn('Costos-Render', got, 'sin render no se cobra')
        self.assertEqual(order.order_line.filtered(lambda l: not l.workshop_cost_rule_id).price_unit, 0.0,
                         'la pieza queda como renglón descriptivo')
        self.assertEqual(self._as(request, self.pricer).costing_total, order.amount_untaxed)

        # La vendedora no ve el costeo.
        with self.assertRaises(AccessError):
            self._as(request, self.seller).read(['costing_total'])

        # Taller agrega algo a mano: recalcular no lo borra.
        order.sudo().write({'order_line': [Command.create({'product_id': self.costs['Costos-Montado'].id,
                                                           'name': 'Montado de melees', 'product_uom_qty': 10,
                                                           'price_unit': 30})]})
        self._as(request, self.pricer).action_compute_costing()
        self.assertEqual(len(order.order_line.filtered('workshop_cost_rule_id')), 6)
        self.assertTrue(order.order_line.filtered(lambda l: l.name == 'Montado de melees'))

        # Check Dra: a la Dra. le llega la actividad «Firmar»; solo ella firma.
        folio.invalidate_recordset()
        todo = folio.sudo().activity_ids
        self.assertEqual((todo.user_id, todo.summary), (self.doctor, 'Firmar «%s»' % self.center['DRA'].name))
        with self.assertRaisesRegex(UserError, 'lo firma'):
            self._as(folio, self.pricer).action_station_finish()   # sin «Empezar»: tampoco
        self.assertEqual(self._station(folio).state, 'ready', 'si no puede firmar, no queda empezada')
        self._as(folio, self.pricer).action_station_start()
        with self.assertRaisesRegex(UserError, 'lo firma'):
            self._as(folio, self.pricer).action_station_finish()
        self._as(folio, self.doctor).action_station_finish()
        folio.invalidate_recordset()
        self.assertFalse(folio.sudo().activity_ids, 'al firmar se marca hecha')
        self.assertTrue(any('Firmado por' in (m.body or '') for m in folio.sudo().message_ids))

        # Check Admin pide el costeo listo.
        request.sudo().costing_date = False
        with self.assertRaisesRegex(UserError, 'calcula el costeo'):
            self._as(folio, self.pricer).action_station_finish()
        self._as(request, self.pricer).action_compute_costing()
        self._as(folio, self.pricer).action_station_finish()   # el check se firma sin «Empezar»
        self._do(folio)  # LPE
        folio.invalidate_recordset()
        self.assertTrue(folio.stage_id.is_final)

        # Cerrar costo: confirma la venta de Taller con el costeo y deja la factura en borrador.
        total = order.amount_untaxed
        self._as(request, self.pricer).action_close_cost()
        self.assertEqual(request.state, 'closed')
        self.assertEqual(order.state, 'sale')
        self.assertEqual(order.amount_untaxed, total, 'el cierre no toca los precios del costeo')
        if self.chart:
            self.assertEqual(order.invoice_ids.state, 'draft', order.message_ids.mapped('body')[:3])
            self.assertEqual(order.invoice_ids.amount_untaxed, total)

    def test_render_versions_are_charged(self):
        request, folio = self._sold_piece()
        folio.sudo().needs_render = True
        Render = self._as(self.env['folio.render'], self.pricer)
        for name in ('v1.png', 'v2.png'):
            image = self._as(self.env['ir.attachment'], self.pricer).create({'name': name, 'raw': PNG})
            Render.create({'folio_id': folio.id, 'image_ids': [Command.set(image.ids)]})
        self._as(request, self.pricer).action_compute_costing()
        line = request.sudo().workshop_order_id.order_line.filtered(lambda l: l.product_id == self.costs['Costos-Render'])
        self.assertEqual(line.product_uom_qty, 2, 'render original + uno adicional')
        self.assertFalse(request.sudo().workshop_order_id.order_line.filtered(
            lambda l: l.product_id == self.costs['Costos-Express']), 'no es exprés')

    def test_views_load(self):
        self.env['folio.incident'].with_user(self.pricer).get_views([(False, 'list'), (False, 'pivot'), (False, 'search')])
        self._as(self.env['folio.folio'], self.pricer).get_views([(False, 'form')])
        self._as(self.env['workshop.quote.request'], self.pricer).get_views([(False, 'form')])
        self._as(self.env['workshop.quote.request'], self.seller).get_views([(False, 'form')])
        self.env['workshop.cost.rule'].get_views([(False, 'list')])
        self.env['mrp.workcenter'].get_views([(False, 'form')])
        self.env['workshop.quality.reject.wizard'].get_views([(False, 'form')])

    def _costed_piece(self):
        request, folio = self._sold_piece()
        self._until_quality(folio)
        self._do(folio)  # Calidad: arma el costeo
        return request, folio, request.sudo().workshop_order_id

    def test_quick_adjust_labor_and_profit(self):
        """Lo que más se reajusta: mano de obra y utilidad, desde el costeo, sin abrir la venta."""
        profit_rule = self.rules.filtered(lambda r: r.price_source == 'profit' and r.active)
        if not profit_rule:
            profit_rule = self.env['workshop.cost.rule'].create({
                'name': 'Utilidad prueba', 'company_id': self.taller.id, 'sequence': 99,
                'product_id': self.env['product.product'].create({'name': 'Utilidad prueba', 'type': 'consu',
                                                                  'sale_ok': True, 'invoice_policy': 'order'}).id,
                'price_source': 'profit'})
        request, folio, order = self._costed_piece()
        as_taller = self._as(request, self.pricer)
        self.assertEqual(as_taller.costing_labor, 1300, 'arranca con la mano de obra cotizada')
        as_taller.write({'costing_labor': 1800, 'costing_profit': 900})
        labor = order.order_line.filtered(lambda l: l.workshop_cost_rule_id.price_source == 'labor')
        profit = order.order_line.filtered(lambda l: l.workshop_cost_rule_id == profit_rule)
        self.assertEqual(labor.price_unit, 1800)
        self.assertEqual(profit.price_unit, 900, 'si no había utilidad, se agrega el renglón')
        self.assertAlmostEqual(as_taller.costing_profit_percent, 900 * 100 / (order.amount_untaxed - 900), places=1)
        as_taller.action_compute_costing()
        self.assertEqual(labor.exists() and labor.price_unit or order.order_line.filtered(
            lambda l: l.workshop_cost_rule_id.price_source == 'labor').price_unit, 1800, 'recalcular respeta el ajuste')
        with self.assertRaises(UserError):
            self._as(request, self.seller).write({'costing_labor': 1})

    def test_costing_switch_off_in_settings(self):
        """Ajustes > Taller: sin costeo automático, el costo real se captura a mano (como antes)."""
        self.taller.workshop_costing_enabled = False
        request, folio = self._sold_piece()
        self._until_quality(folio)
        for _i in range(4):  # Calidad, Dra (sin firmantes), Admin, LPE
            self._do(folio)
        self.assertFalse(request.sudo().costing_date)
        self.assertFalse(request.sudo().workshop_order_id.order_line.filtered('workshop_cost_rule_id'))
        with self.assertRaisesRegex(UserError, 'apagado'):
            self._as(request, self.pricer).action_compute_costing()
        self._as(request, self.pricer).action_close_cost()
        self.assertEqual(request.sudo().workshop_order_id.order_line[:1].price_unit, request.final_price)
