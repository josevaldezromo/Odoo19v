# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_vault_enabled = fields.Boolean(
        string='Piedras del Catálogo en Taller',
        help='El sobre se llena con las piedras del pedido, el corte sale de la forma del Catálogo y las piedras '
             'se nombran con sus datos. Apagado, la empresa trabaja como antes.')

    def write(self, vals):
        turning_on = self.filtered(lambda c: not c.workshop_vault_enabled) if vals.get('workshop_vault_enabled') else self.browse()
        res = super().write(vals)
        for company in turning_on:
            lots = self.env['stock.lot'].sudo().search([
                ('company_id', '=', company.id), ('gem_shape', '!=', False), ('stone_cut', '=', False)])
            lots._workshop_vault_sync_cut()
        return res


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_vault_enabled = fields.Boolean(related='company_id.workshop_vault_enabled', readonly=False)
