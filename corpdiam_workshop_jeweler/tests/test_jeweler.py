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
NOTES = ('Anillo solitario de molde con oro blanco 14K, cuatro uñas, brazo de 1.8 mm y diamante oval que entrega '
         'la empresa en el sobre con su certificado; acabado pulido espejo.')


@tagged('post_install', '-at_install')
class TestJeweler(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi joyeros', 'folio_prefix': 'DJ'})
        cls.taller = cls.env['res.company'].create({'name': 'Taller joyeros', 'folio_prefix': 'TJ'})
        cls.env.user.company_ids |= cls.company | cls.taller
        cls.env['res.company'].search([]).is_workshop_company = False
        cls.taller.is_workshop_company = True
        cls.partner = cls.env['res.partner'].create({'name': 'Clienta Joyero'})

        def user(login, company, groups):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': company.id, 'company_ids': [(6, 0, company.ids)],
                'group_ids': [(6, 0, [cls.env.ref(g).id for g in groups])]})
        cls.seller = user('vendedora_joy', cls.company, ['sales_team.group_sale_salesman_all_leads'])
        cls.pricer = user('taller_joy', cls.taller, ['corpdiam_sale_quote_validity.group_quote_price'])
        cls.buyer = user('material_joy', cls.company, ['corpdiam_workshop_quote.group_workshop_material'])
        cls.jeweler = user('joyero_joy', cls.taller, ['base.group_user'])
        cls.other = user('otro_joyero_joy', cls.taller, ['base.group_user'])
        # Alta como joyero desde el panel de usuarios: da el rol y crea su empleado en Taller.
        (cls.jeweler | cls.other).write({'workshop_is_jeweler': True})
        cls.company.workshop_material_user_id = cls.buyer
        cls.tmpl = cls.env['product.template'].create({
            'name': 'Fabricación de Anillo joyero', 'type': 'service', 'sale_ok': True,
            'list_price': 600, 'workshop_kind': 'fabrication'})
        cls.mss = cls.env.ref('corpdiam_folio.workshop_mss')
        cls.taller._workshop_mrp_setup()
        centers = cls.env['mrp.workcenter'].search([('company_id', '=', cls.taller.id)])
        cls.center = {c.workshop_station_code: c for c in centers}
        cls.employee = cls.env['hr.employee'].search([('user_id', '=', cls.jeweler.id)])
        cls.center['FMS'].employee_ids = cls.employee

    def _as(self, records, user):
        return records.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _piece(self):
        order = self.env['sale.order'].with_user(self.seller).with_company(self.company).create({'partner_id': self.partner.id})
        photos = self.env['ir.attachment'].with_user(self.seller).create([
            {'name': f'f{i}.png', 'raw': sample_png(i), 'res_model': 'workshop.fabrication.wizard'} for i in range(3)])
        self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': self.tmpl.id, 'notes': NOTES,
            'photo_ids': [Command.set(photos.ids)]}).action_add()
        order.with_user(self.seller).action_request_workshop_quote()
        request = order.workshop_request_ids
        request.sudo().write({'labor_cost': 1300})
        request.sudo().action_send_price()
        order.order_line.with_user(self.seller).price_unit = 12000
        order.with_user(self.seller).with_context(skip_price_validity=True).action_confirm()
        self._as(request, self.buyer).action_release_to_workshop()
        self._as(self.env['workshop.accept.wizard'], self.pricer).with_context(default_request_id=request.id).create({
            'workshop_id': self.mss.id, 'commitment_date': date(2026, 12, 20), 'needs_render': False,
            'planned_date_start': date(2026, 12, 1), 'planned_date_end': date(2026, 12, 15)}).action_accept()
        folio = request.folio_id
        folio.sudo().custody_workshop_id = self.mss
        return request, folio

    def _taller_does(self, folio):
        as_taller = self._as(folio, self.pricer)
        as_taller.action_station_start()
        as_taller.action_station_finish()

    def test_jeweler_sees_only_his_station_times_and_finishes(self):
        self.assertTrue(self.employee, 'el alta como joyero crea su empleado')
        self.assertEqual(self.employee.company_id, self.taller)
        request, folio = self._piece()
        Workorder = self._as(self.env['mrp.workorder'], self.jeweler)
        action = self.env.ref('corpdiam_workshop_jeweler.mrp_workorder_action_jeweler')
        to_do = [('folio_id', '!=', False), ('jeweler_is_current', '=', True), ('state', 'in', ('ready', 'progress'))]

        # Validación y casteo los hace Taller: el joyero no ve nada todavía.
        self.assertFalse(Workorder.search(to_do))
        self._taller_does(folio)
        folio.sudo().write({'gold_weight_cast': 6.0, 'weight_photo_cast': SCALE_PNG})
        self._taller_does(folio)

        # Llega a Fabricación · Mississippi, donde puede trabajar.
        mine = Workorder.search(to_do)
        self.assertEqual(mine.workcenter_id, self.center['FMS'])
        self.assertEqual(mine.jeweler_folio_code, folio.code)
        self.assertTrue(mine.jeweler_description)
        self.assertEqual(len(mine.jeweler_photo_ids), 3, 've las fotos de la pieza')
        self.assertFalse(self._as(self.env['mrp.workorder'], self.other).search(to_do), 'otro joyero no la ve')
        # Sin ventas aunque otro módulo (sale_confirm_approval) dé lectura de ventas a todos; si nadie
        # la da, ni siquiera puede buscar.
        try:
            self.assertFalse(self._as(self.env['sale.order'], self.jeweler).search([]))
        except AccessError:
            pass
        with self.assertRaises(AccessError):
            self._as(self.env['sale.order.line'], self.jeweler).search([])
        with self.assertRaises(AccessError):
            self._as(request, self.jeweler).read(['name'])

        # Otro joyero no puede empezar ni pausar una estación que no es suya (aunque llame al botón directo).
        for button in ('action_jeweler_start', 'action_jeweler_pause'):
            with self.assertRaises(AccessError):
                getattr(self._as(mine.sudo(), self.other), button)()
        # Empieza: queda asignado, corre su cronómetro y la pieza pasa a la etapa de la estación.
        mine.action_jeweler_start()
        mine.invalidate_recordset()
        self.assertEqual(mine.employee_assigned_ids, self.employee)
        self.assertTrue(mine.is_user_working)
        self.assertEqual(mine.sudo().time_ids.employee_id, self.employee, 'el tiempo queda por joyero')
        self.assertGreaterEqual(mine.get_duration(), 0)
        self.assertEqual(folio.stage_id, self.env.ref('corpdiam_folio.stage_fabrication'))
        mine.action_jeweler_pause()
        mine.invalidate_recordset()
        self.assertFalse(mine.is_user_working)
        mine.action_jeweler_start()

        # Solo sube la foto de su trabajo; sin foto no termina. El peso lo registra Taller después.
        with self.assertRaises(UserError):
            mine.write({'duration_expected': 1})
        with self.assertRaisesRegex(UserError, 'foto de tu trabajo'):
            mine.action_jeweler_finish()
        photos_before = len(folio.sudo().photo_ids)
        mine.jeweler_work_photo = SCALE_PNG
        self.assertEqual(len(folio.sudo().photo_ids), photos_before + 1, 'la foto queda en el folio')
        mine.action_jeweler_finish()
        self.assertEqual(folio.weight_pending, 'final', 'Taller (Anahí) pesa la pieza después')
        self.assertEqual(mine.state, 'done')
        self.assertFalse(Workorder.search(to_do), 'la siguiente estación (montado) no es suya')
        self.assertTrue(action.domain)

    def test_cannot_start_a_station_that_is_not_its_turn(self):
        request, folio = self._piece()
        fabrication = folio.production_id.workorder_ids.filtered(lambda w: w.workcenter_id == self.center['FMS'])
        with self.assertRaisesRegex(UserError, 'Todavía no te toca'):
            self._as(fabrication, self.jeweler).action_jeweler_start()

    def test_only_admin_gives_jeweler_role_and_views_load(self):
        with self.assertRaises(AccessError):
            self._as(self.other, self.pricer).write({'workshop_is_jeweler': False})
        Workorder = self._as(self.env['mrp.workorder'], self.jeweler)
        Workorder.get_views([(self.env.ref('corpdiam_workshop_jeweler.mrp_workorder_view_kanban_jeweler').id, 'kanban'),
                             (self.env.ref('corpdiam_workshop_jeweler.mrp_workorder_view_form_jeweler').id, 'form')])
        self.env['res.users'].get_views([(self.env.ref('corpdiam_folio.res_users_view_list_folio').id, 'list')])
