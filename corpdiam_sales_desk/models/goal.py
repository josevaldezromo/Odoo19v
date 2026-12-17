# Desarrollado por Carolina Ruiz (Corpdiam).
"""Metas de venta por vendedora y mes (las pone la gerente comercial). Lo logrado sale de las ventas confirmadas del
mes (fecha de la venta), sin capturar nada a mano."""
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

MONTHS = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre',
          'Noviembre', 'Diciembre']


class SalesDeskGoal(models.Model):
    _name = 'sales.desk.goal'
    _description = 'Meta de ventas'
    _order = 'month desc, user_id'

    user_id = fields.Many2one('res.users', string='Vendedora', required=True, index=True,
                              domain="[('id', 'in', allowed_user_ids)]")
    allowed_user_ids = fields.Many2many('res.users', compute='_compute_allowed_user_ids',
                                        help='A quién le puede poner metas: la gerente de Ventas, a todas; la líder, '
                                             'a su equipo.')
    company_id = fields.Many2one('res.company', string='Empresa', required=True, index=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    month = fields.Date(string='Mes', required=True, default=lambda self: fields.Date.context_today(self).replace(day=1),
                        help='Cualquier día del mes; se guarda como el día 1.')
    month_label = fields.Char(string='Periodo', compute='_compute_month_label')
    measure = fields.Selection([('amount', 'Monto vendido'), ('count', 'Número de ventas')], string='Meta por',
                               required=True, default='amount')
    target = fields.Float(string='Meta', required=True)
    achieved = fields.Float(string='Logrado', compute='_compute_achieved')
    percent = fields.Float(string='% cumplido', compute='_compute_achieved')
    sale_count = fields.Integer(string='Ventas', compute='_compute_achieved')
    sale_amount = fields.Monetary(string='Vendido', compute='_compute_achieved')
    days_left = fields.Integer(string='Días que faltan', compute='_compute_achieved')

    _unique_goal = models.Constraint('UNIQUE(user_id, company_id, month, measure)',
                                     'Esa vendedora ya tiene esa meta en ese mes.')

    @api.constrains('target')
    def _check_target(self):
        if any(goal.target <= 0 for goal in self):
            raise ValidationError(_('La meta tiene que ser mayor a cero.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('month'):
                vals['month'] = fields.Date.to_date(vals['month']).replace(day=1)
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('month'):
            vals['month'] = fields.Date.to_date(vals['month']).replace(day=1)
        return super().write(vals)

    @api.depends_context('uid')
    def _compute_allowed_user_ids(self):
        scope = self.env['res.users']._desk_seller_scope()
        allowed = self.env['res.users']._desk_company_users() if scope is None else scope
        for goal in self:
            goal.allowed_user_ids = allowed

    @api.depends('month')
    def _compute_month_label(self):
        for goal in self:
            goal.month_label = '%s %s' % (MONTHS[goal.month.month - 1], goal.month.year) if goal.month else False

    def _period(self):
        self.ensure_one()
        start = self.month.replace(day=1)
        return start, start + relativedelta(months=1)

    @api.depends('user_id', 'company_id', 'month', 'measure', 'target')
    def _compute_achieved(self):
        Order = self.env['sale.order'].sudo()
        today = fields.Date.context_today(self)
        for goal in self:
            if not (goal.user_id and goal.month and goal.company_id):
                goal.achieved = goal.percent = goal.sale_amount = goal.sale_count = goal.days_left = 0
                continue
            start, end = goal._period()
            count, amount = Order._read_group(
                [('user_id', '=', goal.user_id.id), ('company_id', '=', goal.company_id.id), ('state', '=', 'sale'),
                 ('date_order', '>=', start), ('date_order', '<', end)], [], ['__count', 'amount_total:sum'])[0]
            goal.sale_count = count
            goal.sale_amount = amount or 0.0
            goal.achieved = goal.sale_amount if goal.measure == 'amount' else count
            goal.percent = (goal.achieved / goal.target * 100.0) if goal.target else 0.0
            goal.days_left = max((end - today).days, 0) if start <= today < end else 0

    def action_desk_sales(self):
        """Las ventas que cuentan para la meta."""
        self.ensure_one()
        start, end = self._period()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.sale_order_action_desk')
        action.update(name=_('Ventas de %(seller)s · %(month)s', seller=self.user_id.name, month=self.month_label),
                      domain=[('user_id', '=', self.user_id.id), ('company_id', '=', self.company_id.id),
                              ('state', '=', 'sale'), ('date_order', '>=', start), ('date_order', '<', end)],
                      context={})
        return action

    @api.model
    def action_desk_copy_last_month(self):
        """Copia las metas del mes pasado al mes actual (las que todavía no existan)."""
        this_month = fields.Date.context_today(self).replace(day=1)
        last = self.search([('month', '=', this_month - relativedelta(months=1)),
                            ('company_id', 'in', self.env.companies.ids)])
        existing = {(g.user_id.id, g.company_id.id, g.measure) for g in self.search([('month', '=', this_month)])}
        new = [{'user_id': g.user_id.id, 'company_id': g.company_id.id, 'month': this_month, 'measure': g.measure,
                'target': g.target} for g in last if (g.user_id.id, g.company_id.id, g.measure) not in existing]
        self.create(new)
        return {'type': 'ir.actions.client', 'tag': 'reload'}
