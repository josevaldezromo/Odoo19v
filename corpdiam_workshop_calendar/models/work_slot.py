# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

GROUP_JEWELER = 'corpdiam_workshop_jeweler.group_workshop_jeweler'


class FolioWorkSlot(models.Model):
    """Qué trabaja cada joyero cada día. Sin hora de inicio ni de fin: las piezas se pausan cuando
    entra algo exprés. Lo que pone la jefa de producción queda fijo para los demás."""
    _name = 'folio.work.slot'
    _description = 'Pieza del día de un joyero'
    _order = 'date, jeweler_id, sequence, id'

    _slot_uniq = models.Constraint('UNIQUE(folio_id, date, jeweler_id)',
                                   'Esa pieza ya está con ese joyero ese día.')

    folio_id = fields.Many2one('folio.folio', string='Folio', required=True, index=True, ondelete='cascade')
    date = fields.Date(string='Día', required=True, index=True)
    jeweler_id = fields.Many2one('res.users', string='Joyero', required=True, index=True, ondelete='cascade',
                                 domain=lambda self: [('all_group_ids', 'in', self.env.ref(GROUP_JEWELER).ids)])
    sequence = fields.Integer(default=10)
    note = fields.Char(string='Nota')
    by_planner = fields.Boolean(string='Lo puso planeación', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        planner = self.env.su or self.env.user._is_workshop_planner()
        for vals in vals_list:
            vals['by_planner'] = planner and not self.env.su
        return super().create(vals_list)

    def _check_not_fixed(self):
        if self.env.su or self.env.user._is_workshop_planner():
            return
        fixed = self.filtered('by_planner')
        if fixed:
            raise UserError(_('El folio %(code)s del %(day)s lo planeó la jefa de producción: no se mueve ni se '
                              'quita. Pídele el cambio.', code=fixed[0].folio_id.code,
                              day=fixed[0].date.strftime('%d/%m')))

    def write(self, vals):
        self._check_not_fixed()
        return super().write(vals)

    def unlink(self):
        self._check_not_fixed()
        return super().unlink()
