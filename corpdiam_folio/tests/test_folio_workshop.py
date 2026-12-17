# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import date, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import PNG_1PX, FolioCase


@tagged('post_install', '-at_install')
class TestFolioWorkshop(FolioCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mss = cls.env.ref('corpdiam_folio.workshop_mss')
        cls.rfm = cls.env.ref('corpdiam_folio.workshop_rfm')
        cls.stage_fabrication = cls.env.ref('corpdiam_folio.stage_fabrication')
        cls.stage_setting = cls.env.ref('corpdiam_folio.stage_setting')
        cls.stage_final = cls.env.ref('corpdiam_folio.stage_delivered')
        cls.Transfer = cls.env['folio.transfer']

    def _queued(self, workshop=None, **vals):
        """Folio completo, en Producción (espera de taller), con taller asignado."""
        folio = self._complete_folio(**vals)
        folio.with_user(self.taller).write({'stage_id': self.stage_workshop.id})
        if workshop:
            folio.with_user(self.taller).write({'workshop_id': workshop.id})
        return folio

    def _evidence(self, transfer):
        photo = self.env['ir.attachment'].with_user(self.taller).create({
            'name': 'paquete.png', 'raw': PNG_1PX, 'res_model': 'folio.transfer', 'res_id': transfer.id})
        transfer.with_user(self.taller).write({'photo_ids': [(4, photo.id)]})

    def _send_to_rfm(self, folios):
        action = folios.with_user(self.taller).action_create_transfer()
        transfer = self.Transfer.browse(action['res_id'])
        self._evidence(transfer)
        transfer.with_user(self.taller).action_send()
        return transfer

    # ------------------------------------------------------------------ etapas
    def test_stages_in_agreed_order(self):
        names = self.env['folio.stage'].search([]).mapped('name')
        expected = ['Asignado', 'Diseño / Render', 'Producción', 'Impresión / Resina', 'Casteo', 'Fabricación',
                    'Montados / Engastes', 'Acabados', 'Calidad', 'Entregas']
        self.assertEqual([n for n in names if n in expected], expected)
        self.assertTrue(self.stage_workshop.is_queue)
        self.assertEqual(self.env['folio.stage']._get_fabrication_start(), self.stage_fabrication)
        self.assertTrue(self.stage_final.is_final)

    def test_design_stage_still_allows_incomplete_folio(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        folio.with_user(self.taller).write({'stage_id': self.env.ref('corpdiam_folio.stage_design').id})
        self.assertFalse(folio.description)

    # ------------------------------------------------------------------ permisos
    def test_only_taller_sets_workshop_and_planning(self):
        folio = self._complete_folio()
        for vals in ({'workshop_id': self.mss.id}, {'fabrication_method': 'mold'},
                     {'planned_date_start': date.today()}):
            with self.assertRaisesMsg(UserError, 'los define Producción'):
                folio.with_user(self.operator_a).write(vals)
        # La vendedora sí marca exprés y la fecha compromiso.
        folio.with_user(self.operator_a).write({'is_express': True, 'commitment_date': date.today()})
        folio.with_user(self.taller).write({'workshop_id': self.mss.id, 'fabrication_method': 'mold'})
        self.assertEqual(folio.workshop_id, self.mss)

    def test_custody_only_changes_with_a_transfer(self):
        folio = self._queued(self.mss)
        with self.assertRaisesMsg(UserError, 'solo cambia con un traslado'):
            folio.with_user(self.manager).write({'custody_workshop_id': self.mss.id})

    def test_planned_dates_order(self):
        folio = self._queued(self.mss)
        with self.assertRaises(ValidationError):
            folio.with_user(self.taller).write({
                'planned_date_start': date(2026, 11, 20), 'planned_date_end': date(2026, 11, 18)})

    # ------------------------------------------------------------------ inicio de fabricación
    def test_fabrication_needs_workshop(self):
        folio = self._queued()
        with self.assertRaisesMsg(UserError, 'no tiene taller de trabajo'):
            folio.with_user(self.taller).write({'stage_id': self.stage_fabrication.id})

    def test_fabrication_needs_piece_in_workshop(self):
        folio = self._queued(self.rfm)
        self.assertTrue(folio.needs_transfer)
        with self.assertRaisesMsg(UserError, 'todavía no está en Reforma'):
            folio.with_user(self.taller).write({'stage_id': self.stage_fabrication.id})
        # Tampoco saltándose Fabricación.
        with self.assertRaisesMsg(UserError, 'todavía no está en Reforma'):
            folio.with_user(self.taller).write({'stage_id': self.stage_setting.id})

    def test_admin_can_override_fabrication_rule(self):
        folio = self._queued(self.rfm)
        folio.with_user(self.manager).write({'stage_id': self.stage_fabrication.id})
        self.assertEqual(folio.stage_id, self.stage_fabrication)

    # ------------------------------------------------------------------ traslado a RFM
    def test_rfm_transfer_full_cycle(self):
        f1, f2 = self._queued(self.rfm), self._queued(self.rfm)
        action = (f1 | f2).with_user(self.taller).action_create_transfer()
        transfer = self.Transfer.browse(action['res_id'])
        self.assertTrue(transfer.name.startswith('ENV-'))
        self.assertFalse(transfer.origin_workshop_id)   # sale de Administración
        self.assertEqual(transfer.dest_workshop_id, self.rfm)
        self.assertTrue(transfer.needs_transport)
        with self.assertRaisesMsg(UserError, 'Falta la evidencia'):
            transfer.with_user(self.taller).action_send()
        self._evidence(transfer)
        transfer.with_user(self.taller).action_send()
        self.assertEqual(transfer.state, 'sent')
        self.assertEqual(transfer.sent_by, self.taller)
        self.assertEqual(f1.transit_transfer_id, transfer)
        self.assertFalse(f1.needs_transfer)
        self.assertIn('En camino a Reforma', f1.custody_label)
        # En camino: no arranca fabricación ni cambia de taller.
        with self.assertRaisesMsg(UserError, 'todavía no está en Reforma'):
            f1.with_user(self.taller).write({'stage_id': self.stage_fabrication.id})
        with self.assertRaisesMsg(UserError, 'va en camino'):
            f1.with_user(self.taller).write({'workshop_id': self.mss.id})
        # Recepción: solo lo marcado en «Llegó».
        with self.assertRaisesMsg(UserError, 'Marca en «Llegó»'):
            transfer.with_user(self.taller).action_confirm_receipt()
        transfer.line_ids.with_user(self.taller).write({'received': True})
        transfer.with_user(self.taller).action_confirm_receipt()
        self.assertEqual(transfer.state, 'received')
        self.assertEqual(transfer.received_by, self.taller)
        for folio in f1 | f2:
            self.assertEqual(folio.custody_workshop_id, self.rfm)
            self.assertFalse(folio.transit_transfer_id)
            self.assertEqual(folio.stage_id, self.stage_fabrication, 'al recibirse pasa a Fabricación')
            self.assertIn('Recibido en Reforma', folio.message_ids[:1].body)

    def test_rfm_receipt_with_missing_piece(self):
        f1, f2 = self._queued(self.rfm), self._queued(self.rfm)
        transfer = self._send_to_rfm(f1 | f2)
        transfer.line_ids.filtered(lambda l: l.folio_id == f1).with_user(self.taller).write({'received': True})
        transfer.with_user(self.taller).action_confirm_receipt()
        self.assertEqual(transfer.state, 'discrepancy')
        self.assertEqual(transfer.missing_count, 1)
        self.assertEqual(f1.stage_id, self.stage_fabrication)
        self.assertEqual(f2.stage_id, self.stage_workshop, 'lo que no llegó no arranca')
        self.assertEqual(f2.transit_transfer_id, transfer)
        # Llega después.
        transfer.line_ids.filtered(lambda l: l.folio_id == f2).with_user(self.taller).write({'received': True})
        transfer.with_user(self.taller).action_confirm_receipt()
        self.assertEqual(transfer.state, 'received')
        self.assertEqual(f2.stage_id, self.stage_fabrication)

    def test_sent_transfer_is_a_log(self):
        f1, f2 = self._queued(self.rfm), self._queued(self.rfm)
        transfer = self._send_to_rfm(f1)
        with self.assertRaisesMsg(UserError, 'no admite piezas nuevas'):
            transfer.with_user(self.taller).write({'line_ids': [(0, 0, {'folio_id': f2.id})]})
        with self.assertRaisesMsg(UserError, 'no se elimina'):
            transfer.with_user(self.taller).unlink()
        with self.assertRaisesMsg(UserError, 'no se puede cambiar'):
            transfer.with_user(self.taller).write({'carrier': 'Otra persona'})
        with self.assertRaisesMsg(UserError, 'no se pueden quitar'):
            transfer.with_user(self.taller).write({'photo_ids': [(5, 0, 0)]})

    def test_cannot_send_piece_twice_or_from_wrong_place(self):
        folio = self._queued(self.rfm)
        self._send_to_rfm(folio)
        other = self.Transfer.with_user(self.taller).create({
            'dest_workshop_id': self.rfm.id, 'line_ids': [(0, 0, {'folio_id': folio.id})]})
        self._evidence(other)
        with self.assertRaisesMsg(UserError, 'ya va en camino'):
            other.with_user(self.taller).action_send()

    def test_only_taller_handles_transfers(self):
        folio = self._queued(self.rfm)
        with self.assertRaises(UserError):
            folio.with_user(self.operator_a).action_create_transfer()

    # ------------------------------------------------------------------ entrega directa MSS
    def test_mss_direct_delivery_records_custody(self):
        folio = self._queued(self.mss)
        transfer = self.Transfer.browse(folio.with_user(self.taller).action_create_transfer()['res_id'])
        self.assertFalse(transfer.needs_transport)
        with self.assertRaisesMsg(UserError, 'envío y recepción por separado'):
            self._send_to_rfm(self._queued(self.rfm)).action_deliver_direct()
        transfer.with_user(self.taller).action_deliver_direct()
        self.assertEqual(transfer.state, 'received')
        self.assertEqual(transfer.received_by, self.taller)
        self.assertEqual(folio.custody_workshop_id, self.mss)
        self.assertEqual(folio.stage_id, self.stage_fabrication)

    # ------------------------------------------------------------------ planeación e histórico
    def test_planning_opens_two_weeks_from_monday(self):
        with patch.object(fields.Date, 'context_today', return_value=date(2026, 11, 18)):  # miércoles
            action = self.Folio.action_open_planning()
        self.assertEqual(action['context']['default_start_date'], '2026-11-16')
        self.assertEqual(action['context']['default_stop_date'], '2026-11-29')
        self.assertIn('gantt', action['view_mode'])

    def test_delivered_date_and_history(self):
        folio = self._queued(self.mss)
        folio.with_user(self.manager).write({'stage_id': self.stage_final.id})
        self.assertEqual(folio.delivered_date, fields.Date.context_today(folio))
        self.assertTrue(folio.date_stage_update)
        self.assertFalse(folio.needs_transfer, 'una pieza entregada no está pendiente de traslado')
        history = self.Folio.search([('stage_id.is_final', '=', True), ('id', '=', folio.id)])
        self.assertEqual(history, folio)

    def test_backlog_filters(self):
        express = self._queued(self.rfm, is_express=True, commitment_date=date.today() - timedelta(days=1))
        self.env.flush_all()
        late = self.Folio.search([('commitment_date', '<', date.today()), ('stage_id.is_final', '=', False)])
        self.assertIn(express, late)
        self.assertIn(express, self.Folio.search([('needs_transfer', '=', True)]))

    # ------------------------------------------------------------------ catálogo
    def test_style_tags_and_search_panel(self):
        folio = self._complete_folio(description=(
            'Anillo solitario con halo de diamantes, oro blanco 18K, montura de cuatro uñas, '
            'talla 6, acabado pulido espejo, con grabado interior y una banda delgada de pavé.'))
        styles = folio.auto_tag_ids.filtered(lambda t: t.category == 'style').mapped('name')
        self.assertEqual(sorted(styles), ['Halo', 'Pavé', 'Solitario'])
        self.env.flush_all()
        panel = self.Folio.search_panel_select_multi_range('tag_ids', group_by='category', enable_counters=True)
        self.assertIn('style', {v.get('group_id') for v in panel['values']})
        found = self.Folio.search([('tag_ids.name', 'ilike', 'halo')])
        self.assertIn(folio, found)

    def test_new_views_load(self):
        for xmlid, view_type in (
            ('corpdiam_folio.folio_folio_view_kanban_stage', 'kanban'),
            ('corpdiam_folio.folio_folio_view_kanban_backlog', 'kanban'),
            ('corpdiam_folio.folio_folio_view_kanban_catalog', 'kanban'),
            ('corpdiam_folio.folio_folio_view_gantt', 'gantt'),
            ('corpdiam_folio.folio_folio_view_form', 'form'),
        ):
            view = self.env.ref(xmlid)
            result = self.Folio.with_user(self.viewer_b).get_views([(view.id, view_type)])
            self.assertIn(view_type, result['views'])
        transfer_views = self.Transfer.with_user(self.taller).get_views([(False, 'list'), (False, 'form')])
        self.assertIn('form', transfer_views['views'])


@tagged('post_install', '-at_install')
class TestFolioSchedule(FolioCase):

    def test_late_only_after_commitment(self):
        """Pasar la meta interna NO es atraso (quedan los días de colchón); atrasado = pasó el compromiso."""
        today = fields.Date.context_today(self.env.user)
        folio = self._complete_folio()
        self.assertEqual(folio.schedule_state, 'no_date')
        folio.write({'commitment_date': today + timedelta(days=1), 'planned_date_end': today - timedelta(days=1)})
        self.assertEqual(folio.schedule_state, 'buffer')
        folio.planned_date_end = today + timedelta(days=1)
        self.assertEqual(folio.schedule_state, 'on_time')
        folio.write({'commitment_date': today - timedelta(days=1), 'planned_date_end': today - timedelta(days=3)})
        self.assertEqual(folio.schedule_state, 'late')
        self.assertIn(folio, self.Folio.search([('schedule_state', '=', 'late')]))
        folio.sudo().stage_id = self.env.ref('corpdiam_folio.stage_delivered')
        self.assertFalse(folio.schedule_state, 'entregado: ya no cuenta')

    def test_cron_refreshes_with_the_day(self):
        today = fields.Date.context_today(self.env.user)
        folio = self._complete_folio(commitment_date=today + timedelta(days=1))
        self.assertEqual(folio.schedule_state, 'on_time')
        tomorrow_plus = today + timedelta(days=2)
        with patch.object(fields.Date, 'context_today', lambda *a, **k: tomorrow_plus):
            self.Folio._cron_refresh_schedule_state()
        self.assertEqual(folio.schedule_state, 'late')
