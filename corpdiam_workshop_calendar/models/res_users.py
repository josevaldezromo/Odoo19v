# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models

GROUP_PLANNER = 'corpdiam_workshop_calendar.group_workshop_planner'


class ResUsers(models.Model):
    _inherit = 'res.users'

    workshop_is_planner = fields.Boolean(string='Planea el calendario', compute='_compute_workshop_is_planner',
                                         inverse='_inverse_workshop_is_planner')
    workshop_daily_pieces = fields.Integer(
        string='Piezas por día', default=5,
        help='Cuántas piezas puede trabajar este joyero en un día (por ejemplo Kike: 4–5 argollas o 3–4 '
             'anillos). En el calendario se pinta en rojo si se le asignan más.')

    def _compute_workshop_is_planner(self):
        self._workshop_has_group('workshop_is_planner', GROUP_PLANNER)

    def _inverse_workshop_is_planner(self):
        self._workshop_set_group('workshop_is_planner', GROUP_PLANNER)

    def _is_workshop_planner(self):
        self.ensure_one()
        return self.has_group(GROUP_PLANNER) or self._is_admin()
