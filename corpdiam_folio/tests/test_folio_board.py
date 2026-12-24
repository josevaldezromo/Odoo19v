# Desarrollado por Carolina Ruiz (Corpdiam).
from lxml import etree

from odoo.tests.common import tagged

from .common import FolioCase


@tagged('post_install', '-at_install')
class TestFolioBoard(FolioCase):

    def test_board_shows_every_prefixed_company(self):
        empty = self.env['res.company'].create({'name': 'Test Vacía', 'folio_prefix': 'TV'})
        no_prefix = self.env['res.company'].create({'name': 'Test Sin Prefijo'})
        self.Folio.create({'company_id': self.company_a.id})
        # Como lo pide el tablero de Taller: agrupado por empresa.
        # read_group_expand=True: lo envía el cliente web en kanban (relational_model.js).
        result = self.Folio.with_user(self.taller).with_context(read_group_expand=True).web_read_group(
            [], ['company_id'], ['__count'])
        groups = {g['company_id'][0]: g for g in result['groups'] if g['company_id']}
        self.assertIn(self.company_a.id, groups)
        self.assertEqual(groups[self.company_a.id]['__count'], 1)
        self.assertIn(empty.id, groups, 'la empresa con prefijo y sin folios debe tener columna')
        self.assertEqual(groups[empty.id]['__count'], 0)
        self.assertEqual(groups[empty.id]['company_id'][1], 'Test Vacía')
        self.assertNotIn(no_prefix.id, groups)

    def test_board_view_is_read_only(self):
        board = self.env.ref('corpdiam_folio.folio_folio_view_kanban_board')
        arch = self.Folio.with_user(self.taller).get_views([(board.id, 'kanban')])['views']['kanban']['arch']
        kanban = etree.fromstring(arch)
        self.assertEqual(kanban.get('default_group_by'), 'company_id')
        for attr in ('records_draggable', 'groups_draggable', 'group_create', 'group_edit',
                     'group_delete', 'archivable', 'quick_create', 'create'):
            self.assertEqual(kanban.get(attr), '0', attr)

    def test_main_kanban_is_not_the_board(self):
        arch = self.Folio.get_views([(False, 'kanban')])['views']['kanban']['arch']
        self.assertIsNone(etree.fromstring(arch).get('default_group_by'))

    def test_seller_only_sees_stage_board_menu(self):
        Menu = self.env['ir.ui.menu']
        seller_menus = Menu.with_user(self.viewer_b)._visible_menu_ids()
        taller_menus = Menu.with_user(self.taller)._visible_menu_ids()
        stage = self.env.ref('corpdiam_folio.folio_menu_board_stage').id
        for xmlid in ('folio_menu_catalog', 'folio_menu_taller', 'folio_menu_folios'):
            menu = self.env.ref('corpdiam_folio.' + xmlid).id
            self.assertNotIn(menu, seller_menus, xmlid)
            self.assertIn(menu, taller_menus, xmlid)
        if 'workshop.quote.request' in self.env:
            # Con Cotizaciones a Taller la vendedora ve sus piezas en Ventas > Mis piezas.
            self.assertNotIn(stage, seller_menus)
        else:
            self.assertIn(stage, seller_menus)

    def test_design_catalog_is_curated_by_taller(self):
        """El Catálogo de diseños arranca vacío: salen solo las piezas que Taller agrega desde el folio."""
        folio = self.Folio.create({'company_id': self.company_a.id})
        domain = [('catalog_visible', '=', True)]
        mine = self.Folio.with_user(self.taller).with_company(self.company_a)
        self.assertFalse(mine.search(domain).filtered(lambda f: f == folio), 'arranca en 0')
        with self.assertRaisesMsg(Exception, 'Solo Taller'):
            folio.with_user(self.operator_a).action_add_to_catalog()
        folio.with_user(self.taller).action_add_to_catalog()
        self.assertIn(folio, mine.search([('catalog_visible', '=', True)]))
        folio.with_user(self.taller).action_remove_from_catalog()
        self.assertNotIn(folio, mine.search([('catalog_visible', '=', True)]))
        self.company_a.folio_catalog_curated = False
        self.assertIn(folio, mine.search([('catalog_visible', '=', True)]), 'apagado: salen todos, como antes')

    def test_stage_board_company_buttons(self):
        """Tablero por etapa: un botón (solo filtro) por empresa con nombre corto a la que entra la persona."""
        self.company_a.folio_board_label = 'DIDI'
        hidden = self.env['res.company'].create({'name': 'Test Sin Botón', 'folio_prefix': 'TSB'})
        self.taller.company_ids |= hidden
        Board = self.Folio.with_user(self.taller).with_company(self.company_a)
        buttons = Board.get_board_companies()
        self.assertIn({'id': self.company_a.id, 'label': 'DIDI', 'name': self.company_a.name}, buttons)
        self.assertNotIn(hidden.id, [b['id'] for b in buttons], 'sin nombre corto no hay botón')
        self.company_a.folio_board_buttons_enabled = False
        self.assertEqual(Board.get_board_companies(), [], 'apagado en la empresa: sin botones')
        stage = self.env.ref('corpdiam_folio.folio_folio_view_kanban_stage')
        arch = self.Folio.get_views([(stage.id, 'kanban')])['views']['kanban']['arch']
        self.assertEqual(etree.fromstring(arch).get('js_class'), 'folio_stage_board')
        self.assertFalse(self.env.ref('corpdiam_folio.folio_menu_board').active, '«Tablero por empresa» se quitó')
