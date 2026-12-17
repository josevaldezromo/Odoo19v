# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import FolioCase


@tagged('post_install', '-at_install')
class TestFolioDelivered(FolioCase):
    """Entregadas: «Entregado hace N días» en la tarjeta y fuera del tablero a los N días
    (Ajustes > Taller); siguen en Folios y en el Catálogo."""

    def _delivered(self, days_ago):
        folio = self._complete_folio()
        delivered = self.env.ref('corpdiam_folio.stage_delivered')
        folio.sudo().write({'stage_id': delivered.id})
        folio.sudo().delivered_date = fields.Date.context_today(folio) - timedelta(days=days_ago)
        folio.invalidate_recordset()
        return folio

    def test_label_and_board(self):
        self.company_a.folio_board_delivered_days = 8
        Folio = self.Folio.with_company(self.company_a)
        today, yesterday, week, old = (self._delivered(d) for d in (0, 1, 7, 8))
        in_process = self._complete_folio()
        self.assertEqual(today.delivered_label, 'Entregado hoy')
        self.assertEqual(yesterday.delivered_label, 'Entregado ayer')
        self.assertEqual(week.with_company(self.company_a).delivered_label, 'Entregado hace 7 días')
        self.assertFalse(in_process.delivered_label)

        on_board = Folio.search([('on_board', '=', True)])
        self.assertIn(week, on_board, 'a los 7 días todavía se ve')
        self.assertNotIn(old, on_board, 'al llegar a 8 días sale del tablero')
        self.assertIn(in_process, on_board)
        self.assertIn(old, Folio.search([('on_board', '=', False)]))
        self.assertIn(old, Folio.search([('code', '=', old.code)]), 'sigue existiendo y se busca')
        self.assertTrue(week.with_company(self.company_a).on_board)
        self.assertFalse(old.with_company(self.company_a).on_board)

        self.company_a.folio_board_delivered_days = 3
        self.assertNotIn(week, Folio.search([('on_board', '=', True)]), 'los días se ajustan por empresa')
        with self.assertRaises(ValidationError):
            self.company_a.folio_board_delivered_days = 0

    def test_boards_open_with_recent_filter(self):
        for xmlid in ('corpdiam_folio.folio_folio_action_stage', 'corpdiam_folio.folio_folio_action_board'):
            self.assertIn("'search_default_on_board': 1", self.env.ref(xmlid).context)
        self.assertNotIn('on_board', self.env.ref('corpdiam_folio.folio_folio_action_catalog').context or '')

    def test_size_from_description(self):
        folio = self._complete_folio(description='Anillo solitario en oro blanco 14K, talla 6,5, uñas boleadas.')
        self.assertIn('Talla 6.5', folio.tag_ids.filtered(lambda t: t.category == 'size').mapped('name'))
        self.assertEqual(folio.size_label, 'Talla 6.5')
        tag = self.env['folio.tag'].search([('name', '=', 'Diamante'), ('category', '=', 'stone')])
        folio.manual_tag_ids = tag
        self.assertEqual(folio.stone_label, 'Diamante')
        self.assertEqual(self.Folio.search([('tag_ids', 'any', [('category', '=', 'size'), ('name', 'ilike', '6.5')])]),
                         folio)
