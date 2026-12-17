# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
import io

from PIL import Image

from odoo.exceptions import AccessError
from odoo.tests.common import tagged

from .common import FolioCase


def _png(width, height):
    buf = io.BytesIO()
    Image.new('RGB', (width, height), (200, 120, 40)).save(buf, 'PNG')
    return buf.getvalue()


@tagged('post_install', '-at_install')
class TestFolioUserPanel(FolioCase):

    def _groups(self, user):
        names = {'corpdiam_folio.group_folio_operator': 'op', 'corpdiam_folio.group_folio_taller': 'ta',
                 'corpdiam_folio.group_folio_manager': 'ma'}
        return {short for xmlid, short in names.items() if self.env.ref(xmlid) in user.group_ids}

    def test_roles_map_to_groups(self):
        user = self.viewer_b
        self.assertEqual(user.folio_role, 'none')
        for role, expected in [('operator', {'op'}), ('taller', {'ta'}), ('operator_taller', {'op', 'ta'}),
                               ('manager', {'ma'}), ('none', set())]:
            user.with_user(self.manager).write({'folio_role': role})
            self.assertEqual(self._groups(user), expected, role)
            user.invalidate_recordset(['folio_role'])
            self.assertEqual(user.folio_role, role)

    def test_new_operator_can_create_folio(self):
        self.viewer_b.with_user(self.manager).write({'folio_role': 'operator'})
        folio = self.Folio.with_user(self.viewer_b).create({'company_id': self.company_b.id})
        self.assertTrue(folio.code.startswith('TC'))

    def test_folio_manager_can_only_change_the_role(self):
        with self.assertRaises(AccessError):
            self.viewer_b.with_user(self.manager).write({'folio_role': 'operator', 'name': 'Otro nombre'})
        with self.assertRaises(AccessError):
            self.viewer_b.with_user(self.manager).write({'company_ids': [(4, self.company_a.id)]})

    def test_operator_and_taller_cannot_assign_roles(self):
        for user in (self.operator_a, self.taller, self.viewer_b):
            for target in (self.viewer_b, user):  # tampoco a sí mismos
                with self.assertRaises(AccessError):
                    target.with_user(user).write({'folio_role': 'manager'})
        self.assertEqual(self.viewer_b.folio_role, 'none')
        self.assertEqual(self.operator_a.folio_role, 'operator')

    def test_warning_when_no_prefixed_company(self):
        no_prefix = self.env['res.company'].create({'name': 'Sin prefijo'})
        user = self._user('sin_prefijo', no_prefix, ['corpdiam_folio.group_folio_operator'])
        self.assertIn('No podrá asignar folios', user.folio_warning)
        self.assertFalse(user.folio_companies)
        self.assertEqual(self.operator_a.folio_companies, 'Test Taller (TT)')
        self.assertFalse(self.operator_a.folio_warning)


@tagged('post_install', '-at_install')
class TestFolioCover(FolioCase):

    def test_cover_is_small_copy_of_first_photo(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        self.assertFalse(folio.cover_image)
        self._add_photos(folio, 1, mimetype_data=_png(1600, 1200))
        self._add_photos(folio, 1, mimetype_data=_png(50, 50))
        self.assertTrue(folio.cover_image)
        size = Image.open(io.BytesIO(base64.b64decode(folio.cover_image))).size
        self.assertLessEqual(max(size), 256, 'la vista previa se guarda reducida')
        self.assertEqual(size, (256, 192), 'es la primera foto (1600x1200), no la segunda')

    def test_cover_follows_admin_removal_and_taller_sees_it(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        first = self._add_photos(folio, 1, mimetype_data=_png(400, 400))
        self._add_photos(folio, 1, mimetype_data=_png(300, 100))
        folio.with_user(self.manager).write({'photo_ids': [(3, first.id)]})
        size = Image.open(io.BytesIO(base64.b64decode(folio.cover_image))).size
        self.assertEqual(size, (256, 85))
        data = folio.with_user(self.taller).web_read({'cover_image': {}})[0]
        self.assertTrue(data['cover_image'])
