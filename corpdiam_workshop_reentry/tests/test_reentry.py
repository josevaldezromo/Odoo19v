# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
from datetime import date

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.corpdiam_workshop_quote.tests.photos import sample_png

SCALE_PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='  # báscula

PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
NOTES = ('Anillo solitario de molde con oro amarillo 14K, cuatro uñas boleadas, brazo de 1.8 mm y diamante oval '
         'que entrega la empresa en el sobre con su certificado.')
REASON = 'La clienta pide bajar de talla 7 a 6; el anillo le queda flojo.'


@tagged('post_install', '-at_install')
class TestReentry(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi reentradas', 'folio_prefix': 'DR'})
        cls.taller = cls.env['res.company'].create({'name': 'Taller reentradas', 'folio_prefix': 'TR'})
        cls.env.user.company_ids |= cls.company | cls.taller
        cls.env['res.company'].search([]).is_workshop_company = False
        cls.taller.is_workshop_company = True
        cls.partner = cls.env['res.partner'].create({'name': 'Clienta Reentrada'})

        def user(login, company, groups):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
                'group_ids': [(6, 0, [cls.env.ref(g).id for g in groups])]})
        cls.seller = user('vendedora_re', cls.company, ['sales_team.group_sale_salesman_all_leads'])
        cls.pricer = user('taller_re', cls.taller, ['corpdiam_sale_quote_validity.group_quote_price'])
        cls.buyer = user('material_re', cls.company, ['corpdiam_workshop_quote.group_workshop_material'])
        cls.company.workshop_material_user_id = cls.buyer
        cls.tmpl = cls.env['product.template'].create({
            'name': 'Fabricación de Anillo reentrada', 'type': 'service', 'sale_ok': True,
            'list_price': 600, 'workshop_kind': 'fabrication'})
        cls.resize = cls.env['product.template'].create({
            'name': 'Cambio de talla prueba', 'type': 'service', 'sale_ok': True, 'list_price': 0,
            'workshop_kind': 'service'})
        cls.costs = {}
        for name, price in [('Costos-Platinado', 500), ('Costos-Mano de Obra', 0), ('Costos-Oro', 1760),
                            ('Costos-Montado', 500)]:
            cls.costs[name] = cls.env['product.product'].create({
                'name': name + ' reentrada', 'type': 'consu', 'list_price': price, 'sale_ok': True,
                'invoice_policy': 'order'})
        cls.taller._workshop_costing_setup(products=cls.costs)
        rules = cls.env['workshop.cost.rule'].search([('company_id', '=', cls.taller.id)])
        by_rule = {'Oro': 'Costos-Oro', 'Montado': 'Costos-Montado', 'Platinado': 'Costos-Platinado',
                   'Mano de obra': 'Costos-Mano de Obra'}
        for rule in rules:
            if rule.name in by_rule:
                rule.product_id = cls.costs[by_rule[rule.name]]
            else:
                rule.active = False
        cls.taller._workshop_reentry_setup()
        cls.mss = cls.env.ref('corpdiam_folio.workshop_mss')

    def _as(self, records, user):
        return records.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _photos(self, user, model):
        return self.env['ir.attachment'].with_user(user).create([
            {'name': f'f{i}.png', 'raw': sample_png(i), 'res_model': model} for i in range(3)])

    def _accept(self, request):
        self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(default_request_id=request.id).create({
            'workshop_id': self.mss.id, 'commitment_date': date(2026, 12, 20), 'needs_render': False,
            'planned_date_start': date(2026, 12, 1), 'planned_date_end': date(2026, 12, 15)}).action_accept()

    def _run_stations(self, folio):
        folio.sudo().custody_workshop_id = self.mss
        while True:
            folio.invalidate_recordset()
            current = folio.sudo()._workshop_current_workorder()
            if not current:
                break
            if current.station_kind == 'casting':
                folio.sudo().write({'gold_weight_cast': 6.0, 'weight_photo_cast': SCALE_PNG})
            if current.station_kind == 'fabrication' and not folio.gold_weight_final:
                folio.sudo().write({'gold_weight_final': 3.0, 'weight_photo_final': SCALE_PNG})
            as_taller = self._as(folio, self.pricer)
            as_taller.action_station_start()
            as_taller.action_station_finish()

    def _delivered_piece(self):
        """Pieza nueva vendida, fabricada, costeada y entregada (costo cerrado)."""
        order = self.env['sale.order'].with_user(self.seller).with_company(self.company).create({'partner_id': self.partner.id})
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
        self._as(request, self.buyer).action_release_to_workshop()
        self._accept(request)
        folio = request.folio_id
        self._run_stations(folio)
        self._as(request, self.pricer).action_close_cost()
        self.assertEqual(request.state, 'closed')
        self.assertTrue(folio.is_final_stage)
        return request, folio

    def _ask(self, folio, kind, reason=REASON):
        Wizard = self._as(self.env['workshop.reentry.wizard'], self.seller)
        wizard = Wizard.with_context(default_folio_id=folio.id).create({
            'kind': kind, 'product_tmpl_id': self.resize.id, 'reason': reason,
            'photo_ids': [Command.set(self._photos(self.seller, 'workshop.reentry.wizard')[:1].ids)]})
        action = wizard.action_request()
        order = self.env['sale.order'].browse(action['res_id'])
        return order, order.workshop_request_ids

    def test_customer_reentry_is_quoted_worked_costed_and_invoiced(self):
        original, folio = self._delivered_piece()
        # Quien no tiene Fabricación (Taller que solo cotiza, vendedoras) ve la tarjeta de una pieza terminada.
        self.assertEqual(self._as(folio, self.pricer).current_station, 'Terminada')
        folio = folio.sudo()
        first_production = folio.production_id
        mine = self._as(original, self.seller)
        self.assertTrue(mine.can_request_reentry, 'en el archivo aparece «Pedir reentrada»')

        order, request = self._ask(folio, 'customer')
        self.assertEqual(order.partner_id, self.partner, 'el cliente sale de la venta original')
        self.assertTrue(request.is_reentry)
        self.assertEqual(request.folio_id, folio, 'mismo folio, no uno nuevo')
        self.assertEqual(request.state, 'requested', 'va a Taller por precio')
        mine.invalidate_recordset(['can_request_reentry'])
        self.assertFalse(mine.can_request_reentry, 'una reentrada a la vez')
        self.assertEqual(self._as(request, self.seller).reentry_label, 'Reentrada de %s' % folio.code)

        # Taller cotiza el servicio; la vendedora pone su precio y confirma.
        self._as(request, self.pricer).write({'labor_cost': 800})
        self._as(request, self.pricer).action_send_price()
        order.order_line.with_user(self.seller).price_unit = 1500
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self.assertEqual(request.state, 'material')
        self.assertEqual(folio.quote_request_ids.filtered(lambda r: not r.is_reentry), original, 'no nace otro folio')

        # La encargada recibe la pieza: nace la reentrada folio-A.
        self._as(request, self.buyer).action_release_to_workshop()
        self.assertEqual(request.reentry_id.full_code, '%s-A' % folio.code)
        self.assertEqual(request.reentry_id.kind, 'customer')
        self.assertEqual(request.reentry_id.reason, REASON)

        # Taller autoriza: orden de servicio nueva (sin casteo ni render); la original queda de historial.
        self._accept(request)
        production = folio.production_id
        self.assertNotEqual(production, first_production)
        self.assertEqual(first_production.folio_id, folio)
        kinds = production.workorder_ids.sorted(lambda w: (w.operation_id.sequence, w.id)).mapped('station_kind')
        self.assertEqual(kinds, ['validation', 'fabrication', 'finishing', 'plating', 'quality', 'quality', 'quality',
                                 'ready'])
        self.assertFalse(folio.is_final_stage, 'la pieza vuelve a Taller')
        self.assertEqual(folio._workshop_request(), request)

        # Estaciones y costeo: mano de obra del servicio y platinado; ni oro ni montado.
        self._run_stations(folio)
        taller_order = request.sudo().workshop_order_id
        got = {l.workshop_cost_rule_id.name: l.price_unit for l in taller_order.order_line.filtered('workshop_cost_rule_id')}
        self.assertEqual(got, {'Platinado': 500, 'Mano de obra': 800})
        self.assertTrue(folio.is_final_stage)
        self._as(request, self.pricer).action_close_cost()
        self.assertEqual(request.state, 'closed')
        self.assertEqual(taller_order.state, 'sale')

        # Una segunda reentrada del cliente es la B.
        order2, request2 = self._ask(folio, 'customer', 'Ahora pide rodinado porque se ve opaco el oro.')
        request2.sudo().write({'labor_cost': 300})
        request2.sudo().action_send_price()
        order2.order_line.with_user(self.seller).price_unit = 600
        order2.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self._as(request2, self.buyer).action_release_to_workshop()
        self.assertEqual(request2.reentry_id.full_code, '%s-B' % folio.code)

    def test_warranty_reentry_is_free_and_not_invoiced(self):
        original, folio = self._delivered_piece()
        self.company.workshop_service_folio_enabled = True  # «+ Servicio» con folio, como en Didiamant
        folios_before = self.env['folio.folio'].sudo().search_count([])
        order, request = self._ask(folio, 'workshop', 'La piedra central quedó floja a la semana de entregada.')
        self.assertEqual(self.env['folio.folio'].sudo().search_count([]), folios_before,
                         'la reentrada va en el mismo folio: no nace un folio de servicio')
        self.assertEqual(order.state, 'sale', 'garantía: la cotización en $0 se confirma sola')
        self.assertEqual(order.amount_total, 0)
        self.assertEqual(request.state, 'material')
        self._as(request, self.buyer).action_release_to_workshop()
        self.assertEqual(request.reentry_id.full_code, '%s-0' % folio.code)
        self._accept(request)
        self.assertFalse(request.sudo().workshop_order_id, 'Taller no le vende la garantía a la empresa')
        self._run_stations(folio)  # Check Admin no pide costeo
        self._as(request, self.pricer).action_close_cost()
        self.assertEqual(request.state, 'closed')
        self.assertFalse(request.sudo().workshop_order_id)

    def test_checks_before_asking(self):
        original, folio = self._delivered_piece()
        with self.assertRaisesRegex(UserError, 'motivo'):
            self._ask(folio, 'customer', 'muy corto')
        self.company.workshop_reentry_enabled = False
        with self.assertRaisesRegex(UserError, 'no pide reentradas'):
            self._ask(folio, 'customer')

    def test_views_load(self):
        self._as(self.env['workshop.reentry.wizard'], self.seller).get_views([(False, 'form')])
        Request = self._as(self.env['workshop.quote.request'], self.seller)
        for xmlid, kind in [('corpdiam_workshop_quote.workshop_quote_request_view_form_seller', 'form'),
                            ('corpdiam_workshop_quote.workshop_quote_request_view_kanban_seller', 'kanban')]:
            Request.get_views([(self.env.ref(xmlid).id, kind)])
        self._as(self.env['workshop.quote.request'], self.pricer).get_views([(False, 'form'), (False, 'kanban'),
                                                                             (False, 'search')])
        self.env['workshop.cost.rule'].get_views([(False, 'list')])
