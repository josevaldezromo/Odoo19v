# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.exceptions import AccessError
from odoo.tests.common import tagged

from .common import FolioCase
from ..models.folio_tag import normalize_text

EXAMPLE = 'Fabricación Anillo Moño … Oro Rosa 14K (Brazo) - Oro Blanco 14K(Boquilla)'


@tagged('post_install', '-at_install')
class TestFolioTags(FolioCase):

    def _tag(self, xmlid):
        return self.env.ref('corpdiam_folio.' + xmlid)

    def test_normalize(self):
        self.assertEqual(normalize_text('Moño ORO Rosa 14K(Boquilla)'), 'mono oro rosa 14k boquilla')

    def test_user_example(self):
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': EXAMPLE})
        expected = (self._tag('tag_ring') | self._tag('tag_rose_gold')
                    | self._tag('tag_white_gold') | self._tag('tag_14k'))
        self.assertEqual(folio.auto_tag_ids, expected)
        self.assertNotIn(self._tag('tag_yellow_gold'), folio.auto_tag_ids)

    def test_card_shows_piece_type_and_top_tags(self):
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': EXAMPLE})
        self.assertEqual(folio.piece_type, 'Anillo')
        self.assertNotIn(self._tag('tag_ring'), folio.card_tag_ids, 'el tipo va aparte')
        self.assertEqual(folio.card_tag_ids.mapped('category'), ['metal', 'metal', 'karat'], 'metal antes que quilataje')
        many = self.env['folio.tag'].create([{'name': 'Extra %s' % i, 'category': 'other'} for i in range(5)])
        folio.manual_tag_ids = many
        self.assertEqual(len(folio.card_tag_ids), 6, 'solo las 6 más importantes')
        self.assertNotIn(many[-1], folio.card_tag_ids)

    def test_accents_case_synonyms(self):
        folio = self.Folio.create({'company_id': self.company_a.id,
                                   'description': 'ARRACADAS de oro BLANCO con rubíes y una esmeralda'})
        self.assertEqual(folio.auto_tag_ids, self._tag('tag_earring') | self._tag('tag_white_gold')
                         | self._tag('tag_ruby') | self._tag('tag_emerald'))

    def test_whole_word_only(self):
        tag = self.env['folio.tag'].create({'name': 'Prueba', 'rule_ids': [(0, 0, {'keywords': 'oro'})]})
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': 'Un tesoro, sin metal'})
        self.assertNotIn(tag, folio.auto_tag_ids)
        folio.write({'description': 'Dije de oro'})
        self.assertIn(tag, folio.auto_tag_ids)

    def test_manual_tags_survive_description_change(self):
        other = self.env['folio.tag'].create({'name': 'Diseño especial'})
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': 'Anillo de platino',
                                   'manual_tag_ids': [(4, other.id)]})
        self.assertEqual(folio.tag_ids, self._tag('tag_ring') | self._tag('tag_platinum') | other)
        folio.with_user(self.operator_a).write({'description': 'Collar de platino'})
        self.assertEqual(folio.auto_tag_ids, self._tag('tag_necklace') | self._tag('tag_platinum'))
        self.assertEqual(folio.manual_tag_ids, other)
        self.assertEqual(folio.tag_ids, self._tag('tag_necklace') | self._tag('tag_platinum') | other)

    def test_manual_tag_also_matched_is_kept_when_text_changes(self):
        """Una etiqueta puesta a mano no desaparece aunque la descripción deje de mencionarla."""
        ring = self._tag('tag_ring')
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': 'Anillo',
                                   'manual_tag_ids': [(4, ring.id)]})
        folio.write({'description': 'Pieza sin tipo'})
        self.assertFalse(folio.auto_tag_ids)
        self.assertIn(ring, folio.tag_ids)

    def test_recompute_after_rule_change_keeps_manual(self):
        other = self.env['folio.tag'].create({'name': 'Manual'})
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': 'Gargantilla con gota',
                                   'manual_tag_ids': [(4, other.id)]})
        drop = self.env['folio.tag'].create({'name': 'Gota', 'category': 'other'})
        self.assertNotIn(drop, folio.auto_tag_ids)
        self.env['folio.tag.rule'].create({'tag_id': drop.id, 'keywords': 'gota, gotas'})
        with self.assertRaises(AccessError, msg='solo quien administra etiquetas recalcula todos los folios'):
            drop.with_user(self.operator_a).action_recompute_auto_tags()
        drop.with_user(self.manager).action_recompute_auto_tags()
        self.assertEqual(folio.auto_tag_ids, self._tag('tag_necklace') | drop)
        self.assertEqual(folio.manual_tag_ids, other)

    def test_search_and_group_by_tag(self):
        ring = self._tag('tag_ring')
        f1 = self.Folio.create({'company_id': self.company_a.id, 'description': 'Anillo oro blanco'})
        self.Folio.create({'company_id': self.company_a.id, 'description': 'Collar de plata'})
        # En Odoo 19 buscar por un many2many calculado no fuerza su cálculo pendiente en
        # la misma transacción; en pantalla crear y buscar son peticiones distintas.
        self.env.flush_all()
        found = self.Folio.with_user(self.taller).search([("tag_ids", "in", ring.ids)])
        self.assertIn(f1, found)
        groups = self.Folio.with_user(self.taller).web_read_group(
            [('company_id', '=', self.company_a.id)], ['tag_ids'], ['__count'])['groups']
        counts = {g['tag_ids'][0]: g['__count'] for g in groups if g['tag_ids']}
        self.assertEqual(counts.get(ring.id), 1)


@tagged('post_install', '-at_install')
class TestFolioTagOptions(FolioCase):

    def test_only_the_chosen_value_counts(self):
        from odoo.addons.corpdiam_folio.models.folio_tag import tag_text
        text = 'Fabricación de Anillo Solitario\nAncho Argollas: N/A\nHalo: No Aplica\nNota: la clienta quiere pavé'
        self.assertEqual(tag_text(text), 'Fabricación de Anillo Solitario\n la clienta quiere pavé')
        tags = self.env['folio.tag.rule']._match_tags(text)
        self.assertIn('Anillo', tags.mapped('name'))
        self.assertNotIn('Halo', tags.mapped('name'))
