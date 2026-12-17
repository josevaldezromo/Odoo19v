# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models

from .catalog_codes import FAMILIES, VARIABLES, family_from_text, value_code, variable_code


class ProductAttribute(models.Model):
    _inherit = 'product.attribute'

    workshop_code = fields.Char(
        string='Variable del catálogo', index=True,
        help='Código de la variable en el catálogo de Taller: BB brazo, CB boquilla, DU número de uñas, '
             'ETU tipo de uña, FG grosor, GP pavé, HH halo, ITP montado, MAT material… Las reglas de '
             'fabricación lo usan. Vacío: la opción no entra en las reglas.')

    @api.model
    def _workshop_assign_codes(self):
        """Llena por nombre los códigos vacíos (variables y opciones). Devuelve cuántos puso."""
        done = 0
        for attribute in self.with_context(lang='es_MX', active_test=False).search([]):
            if not attribute.workshop_code:
                code = variable_code(attribute.name)
                if code:
                    attribute.workshop_code = code
                    done += 1
            if not attribute.workshop_code:
                continue
            for value in attribute.value_ids.filtered(lambda v: not v.workshop_code):
                code = value_code(attribute.workshop_code, value.name)
                if code:
                    value.workshop_code = code
                    done += 1
        return done

    def _workshop_variable_name(self):
        self.ensure_one()
        return VARIABLES.get(self.workshop_code) or self.name


class ProductAttributeValue(models.Model):
    _inherit = 'product.attribute.value'

    workshop_code = fields.Char(
        string='Código del catálogo', index=True,
        help='Código de la opción en el catálogo de Taller (BAL, CBI, DU0, HH4, OB14…).')
    workshop_variable = fields.Char(related='attribute_id.workshop_code', string='Variable')


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    workshop_family = fields.Selection(
        FAMILIES, string='Familia del catálogo', index=True,
        help='Familia de Taller (Solitario S, Halo H, Churumbela CH…): decide qué reglas de fabricación aplican.')

    @api.model
    def _workshop_assign_family(self):
        """Por el «Tipo de anillo» si tiene uno solo, si no por el nombre. Solo llena lo vacío."""
        done = 0
        for product in self.with_context(lang='es_MX', active_test=False).search(
                [('workshop_kind', '=', 'fabrication'), ('workshop_family', '=', False)]):
            kind = product.attribute_line_ids.filtered(lambda l: l.attribute_id.workshop_code == 'TA')
            family = False
            if len(kind.value_ids) == 1:
                family = kind.value_ids.workshop_code or family_from_text(kind.value_ids.name)
            family = family or family_from_text(product.name)
            if family:
                product.workshop_family = family
                done += 1
        return done
