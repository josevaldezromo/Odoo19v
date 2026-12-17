# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import tagged

from .common import LONG_DESCRIPTION, PNG_1PX, FolioCase


@tagged('post_install', '-at_install')
class TestFolioCapture(FolioCase):
    """Salida de la etapa de captura (Asignado -> En taller)."""

    def _to_workshop(self, folio, user=None):
        folio.with_user(user or self.taller).write({'stage_id': self.stage_workshop.id})

    def test_can_save_incomplete_while_assigned(self):
        folio = self.Folio.with_user(self.operator_a).create({'company_id': self.company_a.id})
        folio.with_user(self.operator_a).write({'description': 'Anillo'})
        self.assertEqual(folio.stage_id, self.stage_assigned)

    def test_short_description_blocks(self):
        folio = self._complete_folio(description='Anillo oro blanco')
        with self.assertRaisesMsg(UserError, r'tiene 17 caracteres y se necesitan al menos 100 \(faltan 83\)'):
            self._to_workshop(folio)
        self.assertEqual(folio.stage_id, self.stage_assigned)

    def test_spaces_do_not_count(self):
        folio = self._complete_folio(description=' ' * 200)
        with self.assertRaisesMsg(UserError, 'tiene 0 caracteres'):
            self._to_workshop(folio)

    def test_few_photos_blocks(self):
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': LONG_DESCRIPTION})
        self._add_photos(folio, 2)
        with self.assertRaisesMsg(UserError, r'Fotos: tiene 2 y se necesitan al menos 3 \(faltan 1\)'):
            self._to_workshop(folio)

    def test_both_missing_listed_together(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        with self.assertRaises(UserError) as err:
            self._to_workshop(folio)
        message = str(err.exception)
        self.assertIn('Descripción más completa', message)
        self.assertIn('Fotos: tiene 0', message)
        self.assertIn('puedes guardarlo en «Asignado»', message)

    def test_cannot_skip_capture_check_by_jumping_stages(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        done = self.env.ref('corpdiam_folio.stage_done')
        with self.assertRaises(UserError):
            folio.with_user(self.taller).write({'stage_id': done.id})
        with self.assertRaises(UserError):
            self.Folio.create({'company_id': self.company_a.id, 'stage_id': done.id})

    def test_admin_also_needs_complete_folio(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        with self.assertRaises(UserError):
            self._to_workshop(folio, self.manager)

    def test_complete_folio_passes(self):
        folio = self._complete_folio()
        self._to_workshop(folio)
        self.assertEqual(folio.stage_id, self.stage_workshop)

    def test_minimum_is_per_company_setting(self):
        self.company_a.folio_min_description_length = 10
        folio = self._complete_folio(description='Anillo oro blanco')
        self._to_workshop(folio)
        self.assertEqual(folio.stage_id, self.stage_workshop)

    def test_complete_and_move_in_same_save(self):
        folio = self.Folio.create({'company_id': self.company_a.id, 'description': 'corta'})
        self._add_photos(folio, 3)
        folio.with_user(self.taller).write({'description': LONG_DESCRIPTION, 'stage_id': self.stage_workshop.id})
        self.assertEqual(folio.stage_id, self.stage_workshop)

    def test_description_locked_after_capture_except_admin(self):
        folio = self._complete_folio()
        self._to_workshop(folio)
        for user in (self.operator_a, self.taller):
            with self.assertRaisesMsg(UserError, 'ya no se puede cambiar'):
                folio.with_user(user).write({'description': 'cambio'})
        self.assertFalse(folio.with_user(self.taller).can_edit_description)
        self.assertTrue(folio.with_user(self.manager).can_edit_description)
        self.env.cr.precommit.run()
        folio.with_user(self.manager).write({'description': LONG_DESCRIPTION + ' Corregido.'})
        self.env.cr.precommit.run()
        tracked = self.env['mail.tracking.value'].search([
            ('mail_message_id.res_id', '=', folio.id), ('mail_message_id.model', '=', 'folio.folio'),
            ('field_id.name', '=', 'description')])
        self.assertTrue(tracked, 'el cambio de descripción del administrador debe quedar en el historial')


@tagged('post_install', '-at_install')
class TestFolioPhotos(FolioCase):

    def test_taller_uploads_photos_to_any_company_folio(self):
        folio = self.Folio.create({'company_id': self.company_b.id})
        self._add_photos(folio, 1, user=self.taller)
        self.assertEqual(folio.photo_count, 1)

    def test_operator_cannot_upload_to_other_company_folio(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        # Ni siquiera lo ve (es de otra empresa); y si lo viera, el candado del folio lo frena.
        with self.assertRaises(AccessError):
            self._add_photos(folio, 1, user=self.operator_b)

    def test_only_images(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        with self.assertRaisesMsg(ValidationError, 'no es una imagen'):
            self._add_photos(folio, 1, mimetype_data=b'%PDF-1.4 documento disfrazado de .png')

    def test_photos_uploaded_before_saving_are_linked(self):
        """El widget sube con res_id=0 cuando el folio aún no existe."""
        att = self.env['ir.attachment'].with_user(self.operator_a).create({
            'name': 'nueva.png', 'raw': PNG_1PX, 'res_model': 'folio.folio', 'res_id': 0})
        folio = self.Folio.with_user(self.operator_a).create({
            'company_id': self.company_a.id, 'photo_ids': [(6, 0, att.ids)]})
        self.assertEqual((att.res_model, att.res_id), ('folio.folio', folio.id))
        # ...y así Taller puede verla.
        self.assertTrue(att.with_user(self.taller).read(['datas'])[0]['datas'])

    def test_cannot_claim_someone_elses_upload(self):
        att = self.env['ir.attachment'].with_user(self.operator_a).create({
            'name': 'ajena.png', 'raw': PNG_1PX, 'res_model': 'folio.folio', 'res_id': 0})
        folio = self.Folio.create({'company_id': self.company_a.id})
        # Odoo ya lo impide (no puede leer la foto ajena); nuestro candado es la segunda barrera.
        with self.assertRaises(AccessError):
            folio.with_user(self.taller).write({'photo_ids': [(4, att.id)]})
        self.assertFalse(att.res_id)

    def test_cannot_link_attachment_of_other_document(self):
        partner_att = self.env['ir.attachment'].create({
            'name': 'otra.png', 'raw': PNG_1PX, 'res_model': 'res.partner', 'res_id': self.env.user.partner_id.id})
        folio = self.Folio.create({'company_id': self.company_a.id})
        with self.assertRaisesMsg(ValidationError, 'pertenece a otro documento'):
            folio.write({'photo_ids': [(4, partner_att.id)]})

    def test_photos_cannot_be_removed_by_operator_or_taller(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        photos = self._add_photos(folio, 2)
        for user in (self.operator_a, self.taller):
            with self.assertRaisesMsg(UserError, 'no se pueden quitar'):
                folio.with_user(user).write({'photo_ids': [(3, photos[0].id)]})
            with self.assertRaisesMsg(UserError, 'no se puede borrar'):
                photos[0].with_user(user).unlink()
            with self.assertRaisesMsg(UserError, 'no se puede reemplazar'):
                photos[0].with_user(user).write({'raw': PNG_1PX})
        self.assertEqual(folio.photo_count, 2)

    def test_admin_removes_photo_with_note(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        photos = self._add_photos(folio, 2)
        folio.with_user(self.manager).write({'photo_ids': [(3, photos[0].id)]})
        self.assertEqual(folio.photo_ids, photos[1])
        self.assertFalse(photos[0].exists(), 'la foto quitada por el administrador se borra')
        note = folio.message_ids.filtered(lambda m: 'Fotos quitadas por el administrador' in (m.body or ''))
        self.assertTrue(note)
        self.assertIn('foto_0.png', note[0].body)
        self.assertEqual(note[0].author_id, self.manager.partner_id)
