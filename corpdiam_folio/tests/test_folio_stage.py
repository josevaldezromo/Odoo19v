# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.exceptions import UserError
from odoo.tests.common import tagged

from .common import FolioCase


@tagged('post_install', '-at_install')
class TestFolioStage(FolioCase):

    def test_default_stage_is_first(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        self.assertEqual(folio.stage_id, self.stage_assigned)

    def test_only_taller_changes_stage(self):
        folio = self._complete_folio()
        with self.assertRaisesMsg(UserError, 'Solo Taller puede cambiar la etapa'):
            folio.with_user(self.operator_a).write({'stage_id': self.stage_workshop.id})
        folio.with_user(self.taller).write({'stage_id': self.stage_workshop.id})
        self.assertEqual(folio.stage_id, self.stage_workshop)

    def test_stage_change_logged_in_chatter(self):
        folio = self._complete_folio()
        # Odoo no registra cambios hechos en la misma transacción en que se creó el
        # registro; en la vida real crear y cambiar de etapa son guardados distintos.
        self.env.cr.precommit.run()
        folio.with_user(self.taller).write({'stage_id': self.stage_workshop.id})
        self.env.cr.precommit.run()  # el chatter registra los cambios al confirmar
        tracked = self.env['mail.tracking.value'].search([
            ('mail_message_id.model', '=', 'folio.folio'),
            ('mail_message_id.res_id', '=', folio.id),
            ('field_id.name', '=', 'stage_id'),
        ])
        self.assertTrue(tracked)
        self.assertEqual(tracked[0].new_value_char, self.stage_workshop.name)

    def test_cannot_go_back_to_capture_except_admin(self):
        folio = self._complete_folio()
        folio.with_user(self.taller).write({'stage_id': self.stage_workshop.id})
        with self.assertRaisesMsg(UserError, 'no puede regresar'):
            folio.with_user(self.taller).write({'stage_id': self.stage_assigned.id})
        folio.with_user(self.manager).write({'stage_id': self.stage_assigned.id})
        self.assertEqual(folio.stage_id, self.stage_assigned)

    def test_operator_edits_only_own_company_folios(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        with self.assertRaisesMsg(UserError, 'Solo Test Taller o Taller pueden modificarlo'):
            folio.with_user(self.operator_b).write({'description': 'otra cosa'})
        folio.with_user(self.operator_a).write({'description': 'Anillo'})
        folio.with_user(self.taller).write({'description': 'Anillo de oro'})

    def test_create_only_for_own_companies(self):
        with self.assertRaisesMsg(UserError, 'no es una de tus empresas'):
            self.Folio.with_user(self.operator_b).create({'company_id': self.company_a.id})
        folio = self.Folio.with_user(self.operator_b).create({'company_id': self.company_b.id})
        self.assertTrue(folio.code.startswith('TC'))

    def test_company_cannot_change(self):
        """Segundo candado (servidor) además del tablero sin arrastre."""
        folio = self.Folio.create({'company_id': self.company_a.id})
        for user in (self.operator_a, self.taller, self.manager):
            with self.assertRaisesMsg(UserError, 'no se puede cambiar'):
                folio.with_user(user).write({'company_id': self.company_b.id})
        with self.assertRaises(UserError):
            folio.write({'company_id': self.company_b.id})  # ni siquiera como superusuario
        self.assertEqual(folio.company_id, self.company_a)
