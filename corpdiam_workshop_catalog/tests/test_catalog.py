# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase

from odoo.addons.corpdiam_workshop_catalog.models.catalog_codes import (
    family_from_text, material_code, value_code, variable_code)
from odoo.addons.corpdiam_workshop_quote.tests.photos import sample_png

NOTES = ('Anillo para compromiso, la clienta quiere la piedra central oval de laboratorio de un quilate '
         'aproximadamente, brazo delgado y acabado brillante en oro blanco.')


@tagged('post_install', '-at_install')
class TestWorkshopCatalog(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Didi catálogo', 'folio_prefix': 'DK'})
        cls.taller = cls.env['res.company'].create({'name': 'Taller catálogo', 'folio_prefix': 'TK'})
        cls.env.user.company_ids |= cls.company | cls.taller
        cls.env['res.company'].search([]).is_workshop_company = False
        cls.taller.is_workshop_company = True
        cls.partner = cls.env['res.partner'].create({'name': 'Clienta catálogo'})
        cls.seller = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'vendedora_cat', 'login': 'vendedora_cat', 'company_id': cls.company.id,
            'company_ids': [(6, 0, cls.company.ids)], 'notification_type': 'email',
            'group_ids': [(6, 0, [cls.env.ref('sales_team.group_sale_salesman').id])]})

        def attribute(name, values, custom=()):
            return cls.env['product.attribute'].create({
                'name': name, 'create_variant': 'no_variant',
                'value_ids': [Command.create({'name': v, 'is_custom': v in custom}) for v in values]})

        cls.setting = attribute('Tipo de Boquilla', ['Predeterminada: estándar', 'Bisel: rodea la piedra'])
        cls.prongs = attribute('Número de Uñas', ['No Aplica', '4 Uñas: cuatro uñas', '6 Uñas'])
        cls.prong_type = attribute('Tipo Uña', ['No Aplica', 'Boleadas: redondas', 'Gavilán: en punta'])
        cls.width = attribute('Ancho de Brazo', ['------', '1.6 mm', 'Predeterminado (1.8 mm)', 'Personalizado'],
                              custom=('Personalizado',))
        cls.halo = attribute('Halo', ['Redondo: circular', 'Doble Halo: dos hileras'])
        cls.metal = attribute('Tipo de Metal', ['----', 'Oro Blanco 14K',
                                                'Oro Amarillo 14K (Brazo) - Oro Blanco 18K(Boquilla)'])
        cls.carats = attribute('Tamaño de diamante ct', ['----', 'CT'], custom=('CT',))
        cls.env['product.attribute']._workshop_assign_codes()

        def product(name, attributes):
            return cls.env['product.template'].create({
                'name': name, 'type': 'service', 'sale_ok': True, 'list_price': 500,
                'attribute_line_ids': [Command.create({'attribute_id': a.id, 'value_ids': [Command.set(a.value_ids.ids)]})
                                       for a in attributes]})
        cls.solitaire = product('Fabricación de Anillo Solitario prueba',
                                [cls.setting, cls.prongs, cls.prong_type, cls.width, cls.metal, cls.carats])
        cls.halo_ring = product('Fabricación de Anillo Halo prueba', [cls.halo, cls.width, cls.metal])
        cls.env['product.template']._classify_workshop_kind()
        cls.env['product.template']._workshop_assign_family()

    # ------------------------------------------------------------------ códigos por nombre
    def test_codes_from_names(self):
        self.assertEqual(material_code('Oro Blanco 14K'), 'OB14')
        self.assertEqual(material_code('Oro Amarillo 14K (Brazo) - Oro Blanco 14K(Boquilla)'), 'OBA14')
        self.assertEqual(material_code('Oro Blanco/Oro Rosa14K'), 'ORB14')
        self.assertEqual(material_code('Oro Rosa 18K y Oro Blanco 14K'), 'OR18OB14')
        self.assertEqual(material_code('Oro Blanco / Oro Rosa / Oro Amarillo 14K'), 'OBAR14')
        self.assertEqual(material_code('Oro Blanco 14K + Oro Amarillo 18K + Oro Rosa 18K'), 'OBARM3')
        self.assertEqual(material_code('Platino'), 'PT')
        self.assertEqual(value_code('BB', 'Tiffany Setting/Dos Aguas: con perfil'), 'BSDA')
        self.assertEqual(value_code('BB', 'Predeterminado (Media caña)'), 'BPRED')
        self.assertEqual(value_code('GP', '3-3-2-2-1-1'), 'GP3')
        self.assertEqual(value_code('GP', '3-2-1: distribución'), 'GP2')
        self.assertEqual(value_code('GP', '3/4: tres cuartas partes'), 'GP5')
        self.assertEqual(value_code('FG', '1.4 mm (Predeterminado)'), 'FGPRED')
        self.assertEqual(value_code('FG', 'Predeterminado (1.8 mm)'), 'FG1')
        self.assertEqual(value_code('TC', 'Montado en U: montura'), 'U')
        self.assertEqual(value_code('CP', 'Tres Cuartos (3/4): piedras'), 'CP2')
        self.assertIsNone(value_code('ETU', 'Gavilán: en punta'), 'no está en el catálogo: se pone a mano')
        self.assertIsNone(value_code('DU', '----'))
        self.assertEqual(value_code('DU', 'Ninguno'), 'DU0')
        self.assertEqual(value_code('GP', 'N/A'), 'GP0')
        self.assertIsNone(value_code('TMP', 'N/A'), 'en tamaños N/A es vacío')
        self.assertEqual(material_code('White Gold 14k'), 'OB14')
        self.assertEqual(variable_code('Churumbelas tipo de montado'), 'TC')
        self.assertEqual(variable_code('Ancho Argollas'), 'ANCHO')
        self.assertEqual(variable_code('Tipo de meeles para pave'), 'TIMP')
        self.assertEqual(family_from_text('Fabricación-Molde-Churumbela Diseño de Baguettes'), 'CH')
        self.assertEqual(family_from_text('Fabricación de Anillo Lady Di (Render)'), 'LD')

    def test_assign_fills_only_empty(self):
        self.assertEqual(self.setting.workshop_code, 'CB')
        bisel = self.setting.value_ids.filtered(lambda v: v.name.startswith('Bisel'))
        self.assertEqual(bisel.workshop_code, 'CBI')
        self.assertEqual(self.solitaire.workshop_family, 'S')
        self.assertEqual(self.halo_ring.workshop_family, 'H')
        bisel.workshop_code = 'XYZ'   # Taller lo corrige a mano: no se pisa
        self.env['product.attribute']._workshop_assign_codes()
        self.assertEqual(bisel.workshop_code, 'XYZ')

    # ------------------------------------------------------------------ «+ Fabricación»
    def _wizard(self, product, choices, custom=None):
        order = self.env['sale.order'].with_user(self.seller).with_company(self.company).create({
            'partner_id': self.partner.id, 'company_id': self.company.id})
        photos = self.env['ir.attachment'].with_user(self.seller).create([
            {'name': f'foto{i}.png', 'raw': sample_png(), 'res_model': 'workshop.fabrication.wizard'} for i in range(3)])
        wizard = self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).create({
            'order_id': order.id, 'kind': 'fabrication', 'product_tmpl_id': product.id, 'notes': NOTES,
            'photo_ids': [Command.set(photos.ids)]})
        for attribute, prefix in choices.items():
            line = wizard.line_ids.filtered(lambda l: l.attribute_line_id.attribute_id == attribute)
            line.value_id = line.attribute_line_id.product_template_value_ids.filtered(
                lambda v: v.name.startswith(prefix))
            if custom and attribute in custom:
                line.custom_value = custom[attribute]
        return wizard

    def test_bezel_with_prongs_is_blocked(self):
        wizard = self._wizard(self.solitaire, {self.setting: 'Bisel', self.prongs: '4 Uñas', self.prong_type: 'Boleadas',
                                               self.width: 'Predeterminado', self.metal: 'Oro Blanco'})
        self.assertTrue(wizard.catalog_blocked)
        self.assertIn('bisel no lleva uñas', wizard.catalog_review)
        with self.assertRaisesRegex(UserError, 'Así no se puede fabricar'):
            wizard.action_add()
        wizard = self._wizard(self.solitaire, {self.setting: 'Bisel', self.prongs: 'No Aplica', self.prong_type: 'No Aplica',
                                               self.width: 'Predeterminado', self.metal: 'Oro Blanco'})
        self.assertFalse(wizard.catalog_blocked)
        self.assertEqual(wizard.config_code, 'S-CBI-DU0-ETU0-FG1-OB14')
        self.assertIn('Cumple', wizard.catalog_review)
        wizard.action_add()
        request = self.env['workshop.quote.request'].search([('sale_line_id.order_id', '=', wizard.order_id.id)])
        self.assertEqual(request.config_code, 'S-CBI-DU0-ETU0-FG1-OB14')
        self.assertFalse(request.rule_notes)

    def test_recommendations_travel_to_taller(self):
        wizard = self._wizard(self.halo_ring, {self.halo: 'Doble Halo', self.width: 'Personalizado',
                                               self.metal: 'Oro Amarillo'}, custom={self.width: '1.6'})
        self.assertFalse(wizard.catalog_blocked)
        self.assertIn('grosor mínimo es 1.8 mm (elegiste 1.6)', wizard.catalog_review)
        self.assertIn('qué parte va de cada color', wizard.catalog_review)
        self.assertIn('Oro mixto 14K y 18K', wizard.catalog_review)
        self.assertEqual(wizard.config_code, 'H-FGPZ-HH4-OA14OB18')
        wizard.action_add()
        request = self.env['workshop.quote.request'].search([('sale_line_id.order_id', '=', wizard.order_id.id)])
        self.assertIn('R-03', request.rule_notes)
        self.assertIn('Para revisar en Taller', request._folio_description())

    def test_center_size_from_custom_number(self):
        wizard = self._wizard(self.solitaire, {self.setting: 'Predeterminada', self.prongs: '4 Uñas',
                                               self.prong_type: 'Boleadas', self.width: 'Predeterminado',
                                               self.metal: 'Oro Blanco', self.carats: 'CT'},
                              custom={self.carats: '2.5'})
        self.env['workshop.config.rule'].create({
            'name': 'R-99', 'family_codes': 'S', 'when': 'CT>2', 'check': 'in', 'variable': 'DU', 'codes': 'DU6',
            'severity': 'warn', 'message': 'Centro grande, mejor 6 uñas'})
        wizard.invalidate_recordset(['catalog_review'])
        self.assertIn('mejor 6 uñas', wizard.catalog_review)

    def test_switch_off_per_company(self):
        self.company.workshop_catalog_rules_enabled = False
        wizard = self._wizard(self.solitaire, {self.setting: 'Bisel', self.prongs: '4 Uñas', self.prong_type: 'Boleadas',
                                               self.width: 'Predeterminado', self.metal: 'Oro Blanco'})
        self.assertFalse(wizard.catalog_enabled)
        self.assertFalse(wizard.catalog_blocked)
        wizard.action_add()   # sin reglas: como antes

    def test_dialog_shows_review_live(self):
        form = Form(self.env['workshop.fabrication.wizard'].with_user(self.seller).with_company(self.company).with_context(
            default_order_id=self.env['sale.order'].with_company(self.company).create(
                {'partner_id': self.partner.id, 'company_id': self.company.id}).id,
            default_kind='fabrication'))
        form.product_tmpl_id = self.halo_ring
        self.assertTrue(form.catalog_enabled)
        self.assertEqual(form.config_code[:2], 'H-')
