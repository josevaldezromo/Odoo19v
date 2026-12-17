# Desarrollado por Carolina Ruiz (Corpdiam).
from unittest.mock import patch

from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestFolio(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env['res.company'].create({'name': 'Test Taller', 'folio_prefix': 'TT'})
        cls.company_b = cls.env['res.company'].create({'name': 'Test Comercial', 'folio_prefix': 'TC'})
        cls.Folio = cls.env['folio.folio']
        cls.Reentry = cls.env['folio.reentry']

    def _user(self, login, company, group_xmlids):
        groups = [self.env.ref('base.group_user').id] + [self.env.ref(x).id for x in group_xmlids]
        return self.env['res.users'].create({
            'name': login, 'login': login,
            'company_id': company.id, 'company_ids': [(6, 0, [company.id])],
            'group_ids': [(6, 0, groups)],
        })

    def test_code_uses_company_prefix_and_increments(self):
        f1 = self.Folio.create({'company_id': self.company_a.id})
        f2 = self.Folio.create({'company_id': self.company_a.id})
        fb = self.Folio.create({'company_id': self.company_b.id})
        self.assertTrue(f1.code.startswith('TT'))
        self.assertEqual(len(f1.code), len('TT') + 5)
        self.assertGreater(f2.code, f1.code)
        self.assertTrue(fb.code.startswith('TC'))

    def test_moved_prefix_skips_codes_already_used(self):
        # TT emite TT00001 y TT00002; luego el prefijo pasa a otra empresa (contador en 1).
        f1 = self.Folio.create({'company_id': self.company_a.id})
        f2 = self.Folio.create({'company_id': self.company_a.id})
        self.company_a.write({'folio_prefix': 'TX'})
        self.env.flush_all()
        company_new = self.env['res.company'].create({'name': 'Nueva TT', 'folio_prefix': 'TT'})
        f3 = self.Folio.create({'company_id': company_new.id})
        self.assertNotIn(f3.code, (f1.code, f2.code))
        self.assertTrue(f3.code.startswith('TT'))
        self.assertTrue(f1.code.startswith('TT'))

    def test_company_without_prefix_cannot_create(self):
        company = self.env['res.company'].create({'name': 'Sin prefijo'})
        with self.assertRaises(UserError):
            self.Folio.create({'company_id': company.id})

    def test_prefix_format(self):
        with self.assertRaises(ValidationError):
            self.company_a.folio_prefix = 'tlr'

    def test_prefix_unique(self):
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'):
            self.company_b.folio_prefix = 'TT'
            self.env.flush_all()

    def test_code_immutable_and_no_unlink(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        with self.assertRaises(UserError):
            folio.code = 'X00001'
        with self.assertRaises(UserError):
            folio.unlink()

    def test_each_company_sees_only_its_folios(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        self.Reentry.create({'folio_id': folio.id, 'kind': 'customer', 'reason': 'x'})
        user = self._user('user_b_folio', self.company_b, [])
        self.assertFalse(self.Folio.with_user(user).search([('id', '=', folio.id)]),
                         'otra empresa no ve el folio')
        self.assertFalse(self.Reentry.with_user(user).search([('folio_id', '=', folio.id)]))
        own = self._user('user_a_folio', self.company_a, [])
        self.assertTrue(self.Folio.with_user(own).search([('id', '=', folio.id)]))

    def test_taller_opens_any_company_folio_and_reentries(self):
        """Lo que pide el formulario: nombre de la empresa de origen y reentradas."""
        folio = self.Folio.create({'company_id': self.company_b.id})
        self.Reentry.create({'folio_id': folio.id, 'kind': 'customer', 'reason': 'x'})
        taller = self._user('taller_open', self.company_a, ['corpdiam_folio.group_folio_taller'])
        data = self.Folio.with_user(taller).browse(folio.id).web_read({
            'code': {},
            'company_id': {'fields': {'display_name': {}}},
            'reentry_ids': {'fields': {'full_code': {}, 'reason': {}, 'user_id': {'fields': {'display_name': {}}}}},
        })[0]
        self.assertEqual(data['company_id']['display_name'], self.company_b.name)
        self.assertEqual(data['reentry_ids'][0]['full_code'], folio.code + '-A')

    def test_reentry_suffixes(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        r0 = self.Reentry.create({'folio_id': folio.id, 'kind': 'workshop', 'reason': 'x'})
        ra = self.Reentry.create({'folio_id': folio.id, 'kind': 'customer', 'reason': 'x'})
        rb = self.Reentry.create({'folio_id': folio.id, 'kind': 'customer', 'reason': 'x'})
        self.assertEqual(r0.full_code, folio.code + '-0')
        self.assertEqual(ra.full_code, folio.code + '-A')
        self.assertEqual(rb.full_code, folio.code + '-B')
        self.assertEqual(folio.reentry_count, 3)

    def test_reentry_letters_beyond_z(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        recs = self.Reentry.create([
            {'folio_id': folio.id, 'kind': 'customer', 'reason': 'x'} for _i in range(27)
        ])
        self.assertEqual(recs[25].suffix, 'Z')
        self.assertEqual(recs[26].suffix, 'AA')

    def test_reentry_immutable_and_no_unlink(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        reentry = self.Reentry.create({'folio_id': folio.id, 'kind': 'customer', 'reason': 'x'})
        with self.assertRaises(UserError):
            reentry.write({'kind': 'workshop'})
        with self.assertRaises(UserError):
            reentry.unlink()

    def test_customer_suffix_unique_in_database(self):
        """Simula dos registros simultáneos: ambos cuentan 0 reentradas y calculan 'A'."""
        folio = self.Folio.create({'company_id': self.company_a.id})
        vals = {'folio_id': folio.id, 'kind': 'customer', 'reason': 'x'}
        self.Reentry.create(vals)
        with patch.object(type(self.Reentry), 'search_count', return_value=0), \
                self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.Reentry.create(vals)
            self.env.flush_all()

    def test_reentry_reason_not_editable_even_by_manager(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        reentry = self.Reentry.create({'folio_id': folio.id, 'kind': 'workshop', 'reason': 'original'})
        manager = self._user('manager_folio', self.company_a, ['corpdiam_folio.group_folio_manager'])
        with self.assertRaises(UserError):
            reentry.with_user(manager).write({'reason': 'cambiado'})
        self.assertEqual(reentry.reason, 'original')

    def test_search_folio_by_reentry_code(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        reentry = self.Reentry.create({'folio_id': folio.id, 'kind': 'customer', 'reason': 'x'})
        ids = [rec_id for rec_id, _name in self.Folio.name_search(reentry.full_code)]
        self.assertIn(folio.id, ids)

    def test_only_taller_registers_reentries(self):
        folio = self.Folio.create({'company_id': self.company_a.id})
        vals = {'folio_id': folio.id, 'kind': 'workshop', 'reason': 'x'}
        taller = self._user('taller_folio', self.company_a, ['corpdiam_folio.group_folio_taller'])
        operator = self._user('operator_folio', self.company_b, ['corpdiam_folio.group_folio_operator'])
        self.assertTrue(self.Reentry.with_user(taller).create(vals))
        with self.assertRaises(AccessError):
            self.Reentry.with_user(operator).create(vals)
