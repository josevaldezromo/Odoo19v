# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.corpdiam_folio.tests.common import LONG_DESCRIPTION, FolioCase


@tagged('post_install', '-at_install')
class TestWorkshopCalendar(FolioCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = cls._user('anahi_cal', cls.company_a, ['corpdiam_workshop_calendar.group_workshop_planner'])
        cls.jeweler = cls._user('kike_cal', cls.company_a, ['corpdiam_workshop_jeweler.group_workshop_jeweler'])
        if not cls.env['res.company'].search_count([('is_workshop_company', '=', True)]):
            cls.company_a.is_workshop_company = True   # base sin empresa Taller marcada (staging)
        cls.company = cls.env['res.company']._workshop_calendar_company()
        cls.company.write({'workshop_calendar_enabled': True, 'workshop_cap_fabrication': 2,
                           'workshop_cap_saturated': 3, 'workshop_cap_service': 1})
        cls.day = fields.Date.context_today(cls.env.user) + timedelta(days=400)

    def _folio(self, **vals):
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': LONG_DESCRIPTION, **vals})
        self._add_photos(folio, 3)
        return folio

    def _plan(self, folio, user, day=None):
        return self.Folio.with_user(user).calendar_plan(folio.id, day or self.day)

    def test_planner_fixes_dates_karen_adds_but_cannot_move(self):
        mine = self._folio()
        self._plan(mine, self.planner)
        self.assertEqual(mine.planned_date_end, self.day)
        self.assertTrue(mine.plan_fixed)
        self.assertEqual(mine.planned_by_id, self.planner)
        with self.assertRaisesMsg(UserError, 'la fijó'):
            self._plan(mine, self.taller, self.day + timedelta(days=1))
        other = self._folio()
        self._plan(other, self.taller)   # Karen agrega donde hay cupo
        self.assertFalse(other.plan_fixed)
        self._plan(other, self.taller, self.day - timedelta(days=1))   # y mueve lo suyo
        self._plan(other, self.planner, self.day + timedelta(days=2))  # planeación mueve todo
        self.assertTrue(other.plan_fixed)

    def test_full_day_only_express_or_planner(self):
        for _i in range(2):
            self._plan(self._folio(), self.taller)
        late = self._folio()
        with self.assertRaisesMsg(UserError, 'tope del día'):
            self._plan(late, self.taller)
        late.is_express = True
        self._plan(late, self.taller)   # exprés: ya negociada
        self._plan(self._folio(), self.planner)   # planeación puede pasar el tope
        data = self.Folio.with_user(self.taller).calendar_data(self.day, self.day)
        self.assertEqual(data['load'][fields.Date.to_string(self.day)]['fabrication'], 4)
        self.assertEqual(data['caps']['saturated'], 3)
        # Los servicios tienen su propio tope.
        self._plan(self._folio(work_kind='service'), self.taller)
        with self.assertRaisesMsg(UserError, 'servicios'):
            self._plan(self._folio(work_kind='service'), self.taller)

    def test_switch_off_frees_dates(self):
        self.company.workshop_calendar_enabled = False
        folio = self._folio()
        self._plan(folio, self.planner)
        self._plan(folio, self.taller, self.day + timedelta(days=3))
        self.assertEqual(folio.planned_date_end, self.day + timedelta(days=3))

    def test_not_after_commitment_and_unplan_only_planner(self):
        folio = self._folio(commitment_date=self.day)
        with self.assertRaisesMsg(UserError, 'después de la fecha compromiso'):
            self._plan(folio, self.taller, self.day + timedelta(days=1))
        self._plan(folio, self.taller)
        with self.assertRaisesMsg(UserError, 'Solo planeación'):
            self.Folio.with_user(self.taller).calendar_plan(folio.id, False)
        self.Folio.with_user(self.planner).calendar_plan(folio.id, False)
        self.assertFalse(folio.planned_date_end)

    def test_jeweler_slots(self):
        folio = self._folio()
        Slot = self.env['folio.work.slot']
        fixed = Slot.with_user(self.planner).create({'folio_id': folio.id, 'date': self.day,
                                                     'jeweler_id': self.jeweler.id})
        self.assertTrue(fixed.by_planner)
        with self.assertRaisesMsg(UserError, 'no se mueve'):
            fixed.with_user(self.taller).date = self.day + timedelta(days=1)
        with self.assertRaisesMsg(UserError, 'no se mueve'):
            fixed.with_user(self.taller).unlink()
        own = Slot.with_user(self.taller).create({'folio_id': folio.id, 'date': self.day + timedelta(days=1),
                                                  'jeweler_id': self.jeweler.id})
        own.with_user(self.taller).unlink()
        # El joyero solo ve lo suyo; el calendario lo trae en su renglón.
        self.assertEqual(Slot.with_user(self.jeweler).search([]), fixed)
        data = self.Folio.with_user(self.taller).calendar_data(self.day, self.day)
        self.assertIn(self.jeweler.id, [j['id'] for j in data['jewelers']])
        self.assertEqual([s['code'] for s in data['slots']], [folio.code])
        self.assertTrue(data['slots'][0]['fixed'], 'para Karen sale con candado')

    def test_planner_role_from_users_panel(self):
        user = self._user('karen_cal', self.company_a, ['corpdiam_folio.group_folio_taller'])
        self.assertFalse(user.workshop_is_planner)
        user.workshop_is_planner = True
        self.assertTrue(user.has_group('corpdiam_workshop_calendar.group_workshop_planner'))

    def test_work_category_from_piece_and_manual(self):
        """Tipo de trabajo: sale solo del tipo de pieza (o servicio) y se respeta si se elige a mano."""
        band = self.Folio.create({'company_id': self.company_a.id,
                                  'description': 'Argolla media caña oro amarillo 14k 5 mm talla 11'})
        self.assertEqual(band.work_category_id, self.env.ref('corpdiam_workshop_calendar.category_band'))
        service = self.Folio.create({'company_id': self.company_a.id, 'work_kind': 'service',
                                     'description': 'Cambio de talla de 6 a 7'})
        self.assertEqual(service.work_category_id, self.env.ref('corpdiam_workshop_calendar.category_service'))
        warranty = self.env.ref('corpdiam_workshop_calendar.category_warranty')
        service.work_category_id = warranty
        service.description = 'Cambio de talla de 6 a 7.5, garantía'
        self.assertEqual(service.work_category_id, warranty, 'lo que se eligió a mano no se pisa')

    def test_deliveries_calendar(self):
        """Calendario de entregas (Karen): por fecha compromiso, con colores de taller y tipo, totales,
        cambio de fecha (la meta interna se recorre con el colchón) y observaciones."""
        mss = self.env.ref('corpdiam_folio.workshop_mss')
        folio = self._folio(commitment_date=self.day, workshop_id=mss.id, work_kind='service')
        data = self.Folio.with_user(self.taller).calendar_data(self.day, self.day, date_field='commitment')
        key = fields.Date.to_string(self.day)
        self.assertEqual(data['load'][key], {'service': 1})
        item = next(i for i in data['items'] if i['id'] == folio.id)
        self.assertTrue(item['ws_color'].startswith('#'), 'color de Mississippi')
        self.assertEqual(item['category'], 'Servicio')
        self.assertIn('Casting 1', [w['name'] for w in data['workshops']])
        self.assertIn('Garantía', [c['name'] for c in data['categories']])

        new_day = self.day + timedelta(days=7)
        self.Folio.with_user(self.taller).calendar_set_commitment(folio.id, new_day)
        self.assertEqual(folio.commitment_date, new_day)
        self.assertLess(folio.planned_date_end, new_day, 'meta interna antes de la entrega (colchón)')
        self.Folio.with_user(self.taller).calendar_set_note(folio.id, '  Trae grabado  ')
        self.assertEqual(folio.calendar_note, 'Trae grabado')
        with self.assertRaisesMsg(UserError, 'Taller'):
            self.Folio.with_user(self.operator_a).calendar_set_note(folio.id, 'x')

        # Si planeación fijó la meta interna, Karen no puede dejar la entrega antes de ella.
        self._plan(folio, self.planner, new_day - timedelta(days=1))
        with self.assertRaisesMsg(UserError, 'fijó planeación'):
            self.Folio.with_user(self.taller).calendar_set_commitment(folio.id, new_day - timedelta(days=3))

    def test_lead_days_and_category_workshop(self):
        """SOP: la meta interna se propone a los días de programación del tipo (o del taller) y el tipo
        de trabajo puede traer su taller (churumbelas a Reforma). Exprés y el interruptor no cambian."""
        mss, rfm = self.env.ref('corpdiam_folio.workshop_mss'), self.env.ref('corpdiam_folio.workshop_rfm')
        self.assertEqual((mss.lead_days, rfm.lead_days), (7, 10))
        Wizard = self.env['workshop.accept.wizard']
        monday = self.day - timedelta(days=self.day.weekday())
        wizard = Wizard.new({'workshop_id': rfm.id, 'planned_date_start': monday})
        self.company.workshop_lead_days_enabled = True
        self.assertEqual(wizard._internal_target(monday + timedelta(days=30)), monday + timedelta(days=10))
        self.assertEqual(wizard._internal_target(monday + timedelta(days=5)), monday + timedelta(days=5),
                         'si el compromiso llega antes, manda el compromiso')
        self.company.workshop_lead_days_enabled = False
        self.assertEqual(wizard._internal_target(monday + timedelta(days=30)), monday + timedelta(days=30))
        self.company.workshop_lead_days_enabled = True

        ring = self.env.ref('corpdiam_workshop_calendar.category_eternity')
        ring.workshop_id = rfm
        folio = self.Folio.create({'company_id': self.company_a.id,
                                   'description': 'Churumbela montado compartido medio brazo oro blanco 14k talla 6'})
        self.assertEqual(folio.work_category_id, ring)
        self.assertEqual(Wizard._category_workshop(folio), rfm)
        gold18 = self.Folio.create({'company_id': self.company_a.id,
                                    'description': 'Churumbela montado compartido oro amarillo 18k talla 6'})
        if gold18._is_18k():
            self.assertFalse(Wizard._category_workshop(gold18), 'el 18k lo decide la regla de 18k')

    def test_seller_availability_preview(self):
        """«+ Fabricación»: la vendedora ve colores por día (sin folios ni números). Lleno o antes del
        tiempo normal = gris (solo exprés); domingo cerrado; el cupo es el de su tipo de trabajo."""
        self.company_a.write({'workshop_buffer_days': 0, 'workshop_express_line_days': 5})
        today = fields.Date.context_today(self.env.user)
        target = today + timedelta(days=20)
        target += timedelta(days=(2 - target.weekday()) % 7)   # un miércoles, después del tiempo normal
        for _i in range(2):   # cupo de fabricaciones = 2 en esta prueba
            self._folio(planned_date_end=target)
        days = {d['date']: d for d in self.Folio.with_user(self.taller)._workshop_availability(
            self.company_a, 'fabrication', 'line')}
        self.assertEqual(days[fields.Date.to_string(target)]['status'], 'full')
        tomorrow = today + timedelta(days=1)
        if tomorrow.weekday() != 6:
            self.assertEqual(days[fields.Date.to_string(tomorrow)]['status'], 'express')
        sunday = target + timedelta(days=4)
        self.assertEqual(days[fields.Date.to_string(sunday)]['status'], 'closed')
        self.assertNotIn('count', days[fields.Date.to_string(target)], 'la vendedora no ve cuántas piezas hay')
        services = {d['date']: d for d in self.Folio._workshop_availability(self.company_a, 'service', 'line')}
        self.assertNotEqual(services[fields.Date.to_string(target)]['status'], 'full',
                            'las fabricaciones no llenan el cupo de servicios')
        self.company.workshop_calendar_enabled = False
        self.assertEqual(self.Folio._workshop_availability(self.company_a, 'fabrication', 'line'), [])
        self.company.workshop_calendar_enabled = True
