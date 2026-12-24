# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models

GROUP_ASSISTANT = 'corpdiam_sales_desk.group_desk_assistant'
GROUP_MANAGER = 'sales_team.group_sale_manager'
GROUP_LEADER = 'corpdiam_sales_desk.group_desk_team_leader'


class ResUsers(models.Model):
    _inherit = 'res.users'

    desk_seller_ids = fields.Many2many(
        'res.users', 'res_users_desk_seller_rel', 'assistant_id', 'seller_id', string='Vendedoras que atiende',
        help='Asistente de ventas: captura ventas a nombre de estas vendedoras y ve sus clientes y ventas.')

    desk_team_user_ids = fields.Many2many(
        'res.users', string='Su equipo', compute='_compute_desk_team_user_ids',
        help='Líder de equipo: las integrantes de los equipos de venta que dirige (y ella misma).')

    def _compute_desk_team_user_ids(self):
        Team = self.env['crm.team'].sudo().with_context(active_test=True)
        for user in self:
            teams = Team.search([('user_id', '=', user.id)]) if user.id else Team
            user.desk_team_user_ids = user | teams.crm_team_member_ids.filtered('active').user_id

    @api.model
    def _desk_company_users(self):
        """Las personas internas de las empresas activas (arriba a la derecha): así la gerente de Didi y Born y la de
        Corpdiam no se mezclan aunque los contactos sean compartidos."""
        return self.search([('share', '=', False), ('company_ids', 'in', self.env.companies.ids)])

    @api.model
    def _desk_seller_scope(self):
        """Vendedoras cuyos clientes y ventas ve el usuario: ella misma; si es asistente, las que atiende; si es líder
        de equipo, las de su equipo. None = todas (gerente de ventas o administrador)."""
        user = self.env.user
        if user.has_group(GROUP_MANAGER) or user.has_group('base.group_system'):
            return None
        scope = user
        if user.has_group(GROUP_ASSISTANT):
            scope |= user.desk_seller_ids
        if user.has_group(GROUP_LEADER):
            scope |= user.sudo().desk_team_user_ids
        return scope


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    desk_can_manage = fields.Boolean(compute='_compute_desk_can_manage',
                                     help='La gerente de Ventas cambia líder y empresa; la líder, solo integrantes.')

    @api.depends_context('uid')
    def _compute_desk_can_manage(self):
        manager = self.env.user.has_group(GROUP_MANAGER)
        for team in self:
            team.desk_can_manage = manager

    def action_desk_team_goals(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.sales_desk_goal_action')
        action.update(name=_('Metas · %s', self.name),
                      domain=['|', ('team_id', '=', self.id), ('user_id', 'in', self.member_ids.ids)],
                      context={'search_default_this_month': 1, 'default_scope': 'team', 'default_team_id': self.id,
                               'default_company_id': self.company_id.id or self.env.company.id})
        return action
