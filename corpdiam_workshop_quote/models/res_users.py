# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
GROUP_MATERIAL = 'corpdiam_workshop_quote.group_workshop_material'


class ResUsers(models.Model):
    _inherit = 'res.users'

    workshop_is_pricer = fields.Boolean(string='Cotiza precios (Taller)', compute='_compute_workshop_is_pricer',
                                        inverse='_inverse_workshop_is_pricer')
    workshop_is_material = fields.Boolean(string='Revisa material', compute='_compute_workshop_is_material',
                                          inverse='_inverse_workshop_is_material')

    def _compute_workshop_is_pricer(self):
        self._workshop_has_group('workshop_is_pricer', GROUP_PRICE)

    def _inverse_workshop_is_pricer(self):
        self._workshop_set_group('workshop_is_pricer', GROUP_PRICE)

    def _compute_workshop_is_material(self):
        self._workshop_has_group('workshop_is_material', GROUP_MATERIAL)

    def _inverse_workshop_is_material(self):
        self._workshop_set_group('workshop_is_material', GROUP_MATERIAL)
