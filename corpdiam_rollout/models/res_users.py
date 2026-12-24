# Desarrollado por Carolina Ruiz (Corpdiam).
import json

from odoo import api, fields, models

ALWAYS_FOR_ADMINS = 'base.menu_administration'


class ResUsers(models.Model):
    _inherit = 'res.users'

    home_app_ids = fields.Many2many(
        'ir.ui.menu', 'res_users_home_app_rel', 'user_id', 'menu_id', string='Apps en su inicio',
        domain=[('parent_id', '=', False)],
        help='Las apps que esta persona ve en su pantalla de inicio, primero y en el orden en que se eligen (la '
             'primera arriba a la izquierda). Vacío: ve todas las '
             'que le dan sus permisos. Solo cambia su inicio; no quita permisos ni afecta a nadie más.')
    home_app_order = fields.Char(
        string='Orden de sus apps', copy=False,
        help='Ids de las apps en el orden en que se eligieron (la primera va arriba a la izquierda).')
    home_app_order_text = fields.Char(string='Así se acomodan', compute='_compute_home_app_order_text')
    home_hide_others = fields.Boolean(
        string='Esconder las demás apps', default=True,
        help='Encendido: solo ve las apps elegidas. Apagado: las elegidas van primero y las demás después.')

    def _corpdiam_feature_on(self, code, company=None):
        """¿La función está encendida para esta persona en la empresa (la activa si no se da)?"""
        self.ensure_one()
        return self.env['corpdiam.feature']._is_on(code, company or self.env.company, self)

    def _home_hidden_menu_ids(self):
        """Apps que no eligió (y todo lo que cuelga de ellas), si su inicio está acotado."""
        self.ensure_one()
        user = self.sudo()
        if not (user.home_app_ids and user.home_hide_others):
            return frozenset()
        Menu = self.env['ir.ui.menu'].sudo()
        keep = user.home_app_ids
        if user.has_group('base.group_system'):
            keep |= self.env.ref(ALWAYS_FOR_ADMINS, raise_if_not_found=False) or Menu
        others = Menu.search([('parent_id', '=', False), ('id', 'not in', keep.ids)])
        return frozenset(Menu.search([('id', 'child_of', others.ids)]).ids) if others else frozenset()

    @api.depends('home_app_ids', 'home_app_order')
    def _compute_home_app_order_text(self):
        for user in self:
            user.home_app_order_text = ' → '.join(user._home_ordered_apps().mapped('name')) or False

    def _home_ordered_apps(self):
        """Las apps elegidas en el orden en que se eligieron (las que no tengan orden guardado, al final)."""
        self.ensure_one()
        try:
            order = [int(i) for i in json.loads(self.home_app_order or '[]')]
        except (ValueError, TypeError):
            order = []
        rank = {menu_id: index for index, menu_id in enumerate(order)}
        return self.home_app_ids.sorted(lambda m: (rank.get(m.id, len(rank)), m.sequence, m.id))

    @staticmethod
    def _home_order_from_commands(previous, commands):
        """Aplica los cambios del campo de apps (en el orden en que llegan) a la lista de ids anterior."""
        order = list(previous)
        for command in commands or []:
            if isinstance(command, int):
                command = (4, command)
            code = command[0]
            if code == 6:
                order = list(command[2] or [])
            elif code == 5:
                order = []
            elif code == 4 and command[1] not in order:
                order.append(command[1])
            elif code in (3, 2) and command[1] in order:
                order.remove(command[1])
        return order

    def _home_sync_order(self):
        """Las apps elegidas van primero en el inicio (la persona luego las puede arrastrar a su gusto)."""
        for user in self.filtered('home_app_ids'):
            xmlids = [xid for xid in user._home_ordered_apps().get_external_id().values() if xid]
            settings = self.env['res.users.settings'].sudo()._find_or_create_for_user(user)
            if 'homemenu_config' in settings._fields:
                settings.homemenu_config = json.dumps(xmlids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'home_app_ids' in vals and 'home_app_order' not in vals:
                vals['home_app_order'] = json.dumps(self._home_order_from_commands([], vals['home_app_ids']))
        users = super().create(vals_list)
        users._home_sync_order()
        return users

    def write(self, vals):
        if 'home_app_ids' in vals and 'home_app_order' not in vals:
            for user in self:
                previous = [m.id for m in user.sudo()._home_ordered_apps()]
                order = self._home_order_from_commands(previous, vals['home_app_ids'])
                super(ResUsers, user).write({'home_app_order': json.dumps(order)})
        res = super().write(vals)
        if 'home_app_ids' in vals:
            self._home_sync_order()
        return res
