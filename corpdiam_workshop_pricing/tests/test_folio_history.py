# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import date, datetime

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .test_price_sheet import TestPriceSheet


@tagged('post_install', '-at_install')
class TestFolioHistory(TestPriceSheet):
    """Histórico de Taller como el Excel: columnas fijas y, al imprimir, las de costo que se elijan."""

    def _folio(self):
        request = self._request('Argolla 5 mm oro blanco 14K talla 9.5 con diamante GIA del cliente')
        request.with_user(self.pricer).write({
            'gold_weight': 4.1, 'profit_fixed': 1800,
            'price_line_ids': [(1, self._line(request, 'concept_labor').id, {'amount': 1500}),
                               (1, self._line(request, 'concept_melee').id, {'quantity': 12})]})
        folio = self.env['folio.folio'].create({'company_id': self.company.id,
                                                'description': 'Argolla 5 mm oro blanco 14K talla 9.5',
                                                'planned_date_end': date(2026, 12, 2)})
        request.write({'folio_id': folio.id, 'accepted_date': datetime(2026, 11, 18, 18, 0)})
        return request, folio

    def test_history_columns(self):
        request, folio = self._folio()
        self.assertEqual(folio.history_week, 'SEM 49')
        self.assertTrue(folio.history_diamond_check, 'el diamante GIA se revisa')
        self.assertEqual(folio.history_entry_month, 'NOVIEMBRE')
        self.assertEqual(folio.history_bte, '12', 'Bte = meleés que se colocan')
        folio.history_diamond_check = False
        self.assertFalse(folio.history_diamond_check, 'Taller la puede desmarcar')
        folio.history_diamond_check = True
        self.assertIn('// VENDEDORA: vendedora_hoja', folio.compact_description)
        as_pricer = folio.with_user(self.pricer)
        self.assertAlmostEqual(as_pricer.history_cost_total, request.workshop_price, places=2)
        self.assertAlmostEqual(as_pricer.history_plating, 500, places=2)
        self.assertAlmostEqual(as_pricer.history_gold_amount, request.gold_amount, places=2)
        self.assertAlmostEqual(as_pricer.history_profit, 1800, places=2)
        with self.assertRaises(AccessError):
            folio.with_user(self.seller).read(['history_cost_total'])

    def test_print_with_chosen_columns(self):
        request, folio = self._folio()
        Wizard = self.env['folio.history.print.wizard']
        wizard = Wizard.with_user(self.pricer).with_context(
            active_model='folio.folio', active_ids=folio.ids).create({'show_profit': True})
        self.assertEqual(wizard.folio_ids, folio)
        self.assertEqual([c[1] for c in wizard._columns()], ['Costo total', 'Utilidad'])
        self.assertEqual(wizard.action_print()['report_name'], 'corpdiam_workshop_pricing.report_folio_history_workshop')
        self.env.invalidate_all()  # sin caché: Taller no pertenece a la empresa del folio
        html = self.env['ir.actions.report'].with_user(self.pricer)._render_qweb_html(
            'corpdiam_workshop_pricing.report_folio_history_workshop', wizard.ids)[0].decode()
        for text in (folio.code, 'SEM 49', 'NOVIEMBRE', 'Utilidad', '$1,800.00', 'TRUE', 'pv $'):
            self.assertIn(text, html)
        # Sin permiso de precios, las columnas de costo no salen aunque se marquen.
        production = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'produccion_hist', 'login': 'produccion_hist', 'company_id': self.taller.id,
            'company_ids': [(6, 0, (self.taller | self.company).ids)],
            'group_ids': [(6, 0, [self.env.ref('corpdiam_folio.group_folio_taller').id])]})
        plain = Wizard.with_user(production).create(
            {'folio_ids': [(6, 0, folio.ids)], 'show_profit': True, 'show_comments': True})
        self.assertEqual([c[1] for c in plain._columns()], ['Comentarios'])
        self.assertFalse(plain.can_see_costs)
        self.taller.workshop_history_print_enabled = False
        with self.assertRaisesRegex(UserError, 'apagada'):
            wizard.action_print()
