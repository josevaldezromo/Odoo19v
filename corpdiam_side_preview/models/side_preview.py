# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models

PARAM = 'corpdiam_side_preview.action_ids'
PARAM_ALL = 'corpdiam_side_preview.all'
PARAM_EXCLUDED = 'corpdiam_side_preview.excluded_ids'


class IrConfigParameter(models.Model):
    _inherit = 'ir.config_parameter'

    @api.model
    def _side_preview_action_ids(self, key=PARAM):
        raw = self.sudo().get_param(key, '')
        ids = [int(x) for x in raw.split(',') if x.strip().isdigit()]
        return self.env['ir.actions.act_window'].sudo().browse(ids).exists().ids

    @api.model
    def _side_preview_set_actions(self, actions, key=PARAM):
        self.sudo().set_param(key, ','.join(str(i) for i in actions.ids))

    @api.model
    def _side_preview_all(self):
        return self.sudo().get_param(PARAM_ALL, '') in ('True', '1')


class ResCompany(models.Model):
    _inherit = 'res.company'

    side_preview_enabled = fields.Boolean(
        string='Vista previa lateral', default=True,
        help='Apagado: nadie de esta empresa ve el panel, aunque lo tenga encendido en sus preferencias.')


class ResUsers(models.Model):
    _inherit = 'res.users'

    side_preview = fields.Boolean(
        string='Vista previa lateral', default=True,
        help='En las pantallas que lo tienen encendido (Ajustes > Generales), el botón de vista rápida de '
             'cada renglón o tarjeta abre el registro a la derecha, sin salir de la lista.')

    def _side_preview_session_info(self):
        self.ensure_one()
        return {
            'enabled': bool(self.side_preview and self.env.company.side_preview_enabled),
            # El navegador decide con la empresa en la que se está trabajando (selector de empresas), no con la
            # predeterminada de la persona.
            'user_on': bool(self.side_preview),
            'company_ids': self.company_ids.filtered('side_preview_enabled').ids,
            'all': self.env['ir.config_parameter']._side_preview_all(),
            'action_ids': self.env['ir.config_parameter']._side_preview_action_ids(),
            'excluded_ids': self.env['ir.config_parameter']._side_preview_action_ids(PARAM_EXCLUDED),
        }

    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + ['side_preview']

    @property
    def SELF_WRITEABLE_FIELDS(self):
        return super().SELF_WRITEABLE_FIELDS + ['side_preview']


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        info = super().session_info()
        user = self.env.user
        if user and user._is_internal():
            info['corpdiam_side_preview'] = user._side_preview_session_info()
        return info


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    side_preview_enabled = fields.Boolean(related='company_id.side_preview_enabled', readonly=False)
    side_preview_action_ids = fields.Many2many(
        'ir.actions.act_window', string='Pantallas con vista previa lateral',
        compute='_compute_side_preview_action_ids', inverse='_inverse_side_preview_action_ids',
        help='En estas pantallas, quien tenga encendida la vista previa en sus preferencias abre los '
             'registros en un panel a la derecha.')
    side_preview_all = fields.Boolean(
        string='En todas las pantallas', config_parameter=PARAM_ALL,
        help='Todas las listas y tableros llevan el botón de vista rápida, salvo las pantallas de «Excepto».')
    side_preview_excluded_action_ids = fields.Many2many(
        'ir.actions.act_window', 'side_preview_excluded_rel', string='Excepto estas pantallas',
        compute='_compute_side_preview_action_ids', inverse='_inverse_side_preview_excluded_action_ids')
    side_preview_user_count = fields.Integer(compute='_compute_side_preview_action_ids')
    side_preview_internal_count = fields.Integer(compute='_compute_side_preview_action_ids')

    def _compute_side_preview_action_ids(self):
        params = self.env['ir.config_parameter']
        ids = params._side_preview_action_ids()
        excluded = params._side_preview_action_ids(PARAM_EXCLUDED)
        Users = self.env['res.users'].sudo()
        count = Users.search_count([('side_preview', '=', True), ('share', '=', False)])
        internal = Users.search_count([('share', '=', False)])
        for settings in self:
            settings.side_preview_action_ids = [(6, 0, ids)]
            settings.side_preview_excluded_action_ids = [(6, 0, excluded)]
            settings.side_preview_user_count = count
            settings.side_preview_internal_count = internal

    def _inverse_side_preview_excluded_action_ids(self):
        for settings in self:
            self.env['ir.config_parameter']._side_preview_set_actions(
                settings.side_preview_excluded_action_ids, PARAM_EXCLUDED)

    def action_side_preview_everyone(self):
        """Enciende la vista previa a todas las personas internas (cada una la puede apagar en sus preferencias)."""
        self.env['res.users'].sudo().search([('share', '=', False), ('side_preview', '=', False)]).write(
            {'side_preview': True})
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def _inverse_side_preview_action_ids(self):
        for settings in self:
            self.env['ir.config_parameter']._side_preview_set_actions(settings.side_preview_action_ids)

    def action_side_preview_users(self):
        return {
            'type': 'ir.actions.act_window', 'name': 'Vista previa lateral por persona',
            'res_model': 'res.users', 'view_mode': 'list',
            'views': [(self.env.ref('corpdiam_side_preview.res_users_view_list_side_preview').id, 'list')],
            'domain': [('share', '=', False)],
        }
