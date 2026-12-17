# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.tests import tagged

from .common import FolioCase


@tagged('post_install', '-at_install')
class TestFolioMarks(FolioCase):
    """Colores de la columna A del Drive de Taller como marcas del folio."""

    def test_marks_from_description(self):
        folio = self.Folio.create({
            'company_id': self.company_a.id,
            'description': 'Aretes de ZAFIRO con halo; el cliente trae oro; grabado «J&G 04/10/25».'})
        self.assertTrue(folio.mark_semiprecious)
        self.assertTrue(folio.mark_gold_delivery)
        self.assertTrue(folio.mark_engraving)
        self.assertFalse(folio.mark_external)

    def test_option_not_applying_is_no_mark(self):
        # Opciones de la venta: «TIPO DE GRABADO: N/A» no es grabado; «Tipo de grabado: Láser» sí.
        folio = self.Folio.create({'company_id': self.company_a.id,
                                   'description': 'Fabricación de Argolla\nTalla: 4.75\nTIPO DE GRABADO: N/A'})
        self.assertFalse(folio.mark_engraving)
        other = self.Folio.create({'company_id': self.company_a.id,
                                   'description': 'Fabricación de Argolla\nTipo de grabado: Láser'})
        self.assertTrue(other.mark_engraving)

    def test_negated_word_is_no_mark(self):
        folio = self.Folio.create({'company_id': self.company_a.id,
                                   'description': 'Argolla de línea, pulido espejo. La clienta ya pagó; sin grabado.'})
        self.assertFalse(folio.mark_engraving, '«sin grabado» no lleva grabado')
        other = self.Folio.create({'company_id': self.company_a.id,
                                   'description': 'Argolla sin piedras, con grabado interior «J&G».'})
        self.assertTrue(other.mark_engraving)

    def test_whole_words_only(self):
        # «rubio» no es «rubí»; «perlado» no es «perla».
        folio = self.Folio.create({'company_id': self.company_a.id,
                                   'description': 'Anillo acabado perlado, cliente rubio'})
        self.assertFalse(folio.mark_semiprecious)

    def test_manual_mark_is_kept(self):
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': 'Argolla media caña 4 mm'})
        folio.mark_external = True
        folio.description = 'Argolla media caña 4 mm, oro amarillo 14k, talla 7.5'
        self.assertTrue(folio.mark_external, 'Una marca puesta a mano no se apaga al cambiar la descripción.')

    def test_switch_off_per_company(self):
        self.company_a.folio_marks_enabled = False
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': 'Churumbela con zafiros'})
        self.assertFalse(folio.mark_semiprecious)
        self.assertFalse(folio.marks_enabled)
        other = self.Folio.create({'company_id': self.company_b.id, 'description': 'Churumbela con zafiros'})
        self.assertTrue(other.mark_semiprecious)
