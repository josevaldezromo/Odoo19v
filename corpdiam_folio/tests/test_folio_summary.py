# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.tests import tagged

from .common import FolioCase

SPECS = """Fabricación de Anillo Solitario (N/A)
Anillo tipo solitario
Tipo de Brazo: Alambre
Ancho de Brazo: 1.6 mm
Tipo de Boquilla: Predeterminada
TIPO DE METAL: Oro Amarillo 14K
Talla: 7
TIPO DE GRABADO: N/A
Número de Serie: No tiene

Pulido espejo."""


@tagged('post_install', '-at_install')
class TestFolioSummary(FolioCase):
    """Descripción en una línea para la lista, exportar e imprimir."""

    def test_summary_skips_empty_options(self):
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': SPECS})
        self.assertEqual(folio.summary, 'Anillo Solitario // Alambre // Ancho de brazo 1.6 mm // '
                                        'Oro Amarillo 14K // Talla 7 // Pulido espejo')

    def test_summary_of_handwritten_lines(self):
        folio = self.Folio.create({'company_id': self.company_a.id,
                                   'description': 'Churumbela Montado Compartido\nTalla 6.5\n12 meeles de .04'})
        self.assertEqual(folio.summary, 'Churumbela Montado Compartido // Talla 6.5 // 12 meeles de .04')
        folio.description = 'Fabricación Anillo Moño (N/A, N/A)\nTipo de Anillo Moño\nGrabado: Laser: : J&G'
        self.assertEqual(folio.summary, 'Anillo Moño // Laser: J&G')
        folio.description = 'Argolla media caña'
        self.assertEqual(folio.summary, 'Argolla media caña')

    def test_history_report_renders(self):
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': SPECS})
        html = self.env['ir.actions.report']._render_qweb_html(
            'corpdiam_folio.action_report_folio_history', folio.ids)[0].decode()
        self.assertIn('Anillo Solitario // Alambre', html)
        self.assertIn(folio.code, html)
