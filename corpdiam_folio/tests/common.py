# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
from contextlib import contextmanager

from odoo.tests.common import TransactionCase

# PNG 1x1 válido: suficiente para que Odoo lo reconozca como imagen.
PNG_1PX = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
)
LONG_DESCRIPTION = (
    'Fabricación Anillo Moño con piedra central redonda de 1 ct, montura de cuatro uñas, '
    'Oro Rosa 14K (Brazo) - Oro Blanco 14K(Boquilla), talla 6, acabado pulido espejo, '
    'grabado interior con fecha.'
)


class FolioCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env['res.company'].create({'name': 'Test Taller', 'folio_prefix': 'TT'})
        cls.company_b = cls.env['res.company'].create({'name': 'Test Comercial', 'folio_prefix': 'TC'})
        cls.Folio = cls.env['folio.folio']
        cls.Reentry = cls.env['folio.reentry']
        cls.stage_assigned = cls.env.ref('corpdiam_folio.stage_assigned')
        cls.stage_workshop = cls.env.ref('corpdiam_folio.stage_workshop')
        cls.operator_a = cls._user('op_a', cls.company_a, ['corpdiam_folio.group_folio_operator'])
        cls.operator_b = cls._user('op_b', cls.company_b, ['corpdiam_folio.group_folio_operator'])
        cls.taller = cls._user('taller_u', cls.company_a, ['corpdiam_folio.group_folio_taller'])
        cls.manager = cls._user('manager_u', cls.company_a, ['corpdiam_folio.group_folio_manager'])
        cls.viewer_b = cls._user('viewer_b', cls.company_b, [])

    @classmethod
    def _user(cls, login, company, group_xmlids):
        groups = [cls.env.ref('base.group_user').id] + [cls.env.ref(x).id for x in group_xmlids]
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login,
            'company_id': company.id, 'company_ids': [(6, 0, [company.id])],
            'group_ids': [(6, 0, groups)],
        })

    @contextmanager
    def assertRaisesMsg(self, exception, regex):
        """Como assertRaisesRegex, pero con el assertRaises de Odoo, que deshace los cambios
        (savepoint) como ocurre en una petición real cuando hay un error."""
        with self.assertRaises(exception) as cm:
            yield cm
        self.assertRegex(str(cm.exception), regex)

    def _complete_folio(self, company=None, **vals):
        """Folio que cumple todo lo necesario para salir de la etapa de captura."""
        values = {'company_id': (company or self.company_a).id, 'description': LONG_DESCRIPTION}
        values.update(vals)
        folio = self.Folio.create(values)
        if 'photo_ids' in folio._fields and 'photo_ids' not in vals:
            self._add_photos(folio, 3)
        return folio

    def _add_photos(self, folio, count, user=None, mimetype_data=PNG_1PX):
        attachments = self.env['ir.attachment'].with_user(user or self.env.user).create([{
            'name': 'foto_%s.png' % i, 'raw': mimetype_data,
            'res_model': 'folio.folio', 'res_id': folio.id,
        } for i in range(count)])
        folio.with_user(user or self.env.user).write({'photo_ids': [(4, a.id) for a in attachments]})
        return attachments
