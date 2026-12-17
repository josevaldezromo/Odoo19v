# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, fields, models
from odoo.exceptions import UserError

GROUP_JEWELER = 'corpdiam_workshop_jeweler.group_workshop_jeweler'
OTHER_WORKSHOP_GROUPS = ('corpdiam_folio.group_folio_taller', 'corpdiam_sale_quote_validity.group_quote_price',
                         'mrp.group_mrp_user', 'base.group_system')


class ResUsers(models.Model):
    _inherit = 'res.users'

    workshop_is_jeweler = fields.Boolean(string='Joyero', compute='_compute_workshop_is_jeweler',
                                         inverse='_inverse_workshop_is_jeweler')

    def _compute_workshop_is_jeweler(self):
        self._workshop_has_group('workshop_is_jeweler', GROUP_JEWELER)

    def _inverse_workshop_is_jeweler(self):
        jewelers = self.filtered('workshop_is_jeweler')
        self._workshop_set_group('workshop_is_jeweler', GROUP_JEWELER)
        taller = self.env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)
        for user in jewelers.sudo():
            # Su empleado en Taller: ahí se cuenta su tiempo por estación.
            if taller and not self.env['hr.employee'].sudo().search_count(
                    [('user_id', '=', user.id), ('company_id', '=', taller.id)]):
                if taller not in user.company_ids:
                    raise UserError(_('%(user)s no tiene permitida la empresa %(taller)s: agrégala en su ficha de '
                                      'usuario y vuelve a marcarlo como joyero.', user=user.name, taller=taller.name))
                self.env['hr.employee'].sudo().create({'name': user.name, 'user_id': user.id, 'company_id': taller.id,
                                                      'work_email': user.email})

    def _is_workshop_jeweler_only(self):
        self.ensure_one()
        return self.has_group(GROUP_JEWELER) and not any(self.has_group(g) for g in OTHER_WORKSHOP_GROUPS)
