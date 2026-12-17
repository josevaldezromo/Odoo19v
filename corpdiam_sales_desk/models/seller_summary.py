# Desarrollado por Carolina Ruiz (Corpdiam).
"""Resumen por vendedora (Desempeño > Resumen): una tarjeta por integrante de cada equipo de venta, con lo del mes y lo
pendiente. Sale quien está en un equipo (Mi equipo); la líder ve a su equipo, la gerente de Ventas a todos y cada
vendedora a sí misma. Todo se calcula al abrir (no se guarda nada)."""
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models, tools


class SalesDeskSellerSummary(models.Model):
    _name = 'sales.desk.seller.summary'
    _description = 'Resumen por vendedora'
    _auto = False
    _order = 'team_id, user_id'
    _rec_name = 'user_id'

    user_id = fields.Many2one('res.users', string='Vendedora', readonly=True)
    team_id = fields.Many2one('crm.team', string='Equipo', readonly=True)
    company_id = fields.Many2one('res.company', string='Empresa', readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    month_amount = fields.Monetary(string='Vendido este mes', compute='_compute_summary')
    month_count = fields.Integer(string='Ventas este mes', compute='_compute_summary')
    goal_id = fields.Many2one('sales.desk.goal', string='Meta del mes', compute='_compute_summary')
    goal_percent = fields.Float(string='% de la meta', compute='_compute_summary')
    goal_target = fields.Float(string='Meta', compute='_compute_summary')
    goal_measure = fields.Selection([('amount', 'Monto'), ('count', 'Ventas')], compute='_compute_summary')
    quote_count = fields.Integer(string='Cotizaciones abiertas', compute='_compute_summary')
    payment_count = fields.Integer(string='Pagos por confirmar', compute='_compute_summary')
    ready_count = fields.Integer(string='Listas para entregar', compute='_compute_summary')
    lead_count = fields.Integer(string='Prospectos en contacto', compute='_compute_summary')
    close_rate = fields.Float(string='% de cierre (año)', compute='_compute_summary')
    overdue_count = fields.Integer(string='Tareas vencidas', compute='_compute_summary')

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT m.id AS id, m.user_id, m.crm_team_id AS team_id,
                       COALESCE(t.company_id, u.company_id) AS company_id
                  FROM crm_team_member m
                  JOIN crm_team t ON t.id = m.crm_team_id AND t.active
                  JOIN res_users u ON u.id = m.user_id AND u.active AND NOT u.share
                 WHERE m.active
            )""")

    def _month(self):
        start = fields.Date.context_today(self).replace(day=1)
        return start, start + relativedelta(months=1)

    def _orders_domain(self, extra):
        self.ensure_one()
        return [('user_id', '=', self.user_id.id), ('company_id', '=', self.company_id.id)] + extra

    def _compute_summary(self):
        start, end = self._month()
        year_start = start.replace(month=1)
        Order = self.env['sale.order'].sudo()
        Payment = self.env['sales.desk.payment'].sudo()
        Goal = self.env['sales.desk.goal'].sudo()
        Conversion = self.env['sales.desk.conversion'].sudo()
        Activity = self.env['mail.activity'].sudo()
        today = fields.Date.context_today(self)
        for row in self:
            month_domain = row._orders_domain([('state', '=', 'sale'), ('date_order', '>=', start),
                                               ('date_order', '<', end)])
            count, amount = Order._read_group(month_domain, [], ['__count', 'amount_total:sum'])[0]
            row.month_count, row.month_amount = count, amount or 0.0
            goal = Goal.search([('user_id', '=', row.user_id.id), ('company_id', '=', row.company_id.id),
                                ('month', '=', start)], order='measure', limit=1)
            row.goal_id = goal
            row.goal_percent = goal.percent if goal else 0.0
            row.goal_target = goal.target if goal else 0.0
            row.goal_measure = goal.measure if goal else False
            row.quote_count = Order.search_count(row._orders_domain([('desk_stage', '=', 'quote')]))
            row.ready_count = Order.search_count(row._orders_domain([('desk_stage', '=', 'ready')]))
            row.payment_count = Payment.search_count([('seller_id', '=', row.user_id.id),
                                                      ('company_id', '=', row.company_id.id),
                                                      ('state', '=', 'pending')])
            conv = Conversion._read_group([('user_id', '=', row.user_id.id), ('company_id', '=', row.company_id.id),
                                           ('date', '>=', year_start)], [], ['open_count:sum', 'close_rate:avg'])[0]
            row.lead_count = conv[0] or 0
            row.close_rate = conv[1] or 0.0
            row.overdue_count = Activity.search_count([('user_id', '=', row.user_id.id),
                                                       ('date_deadline', '<', today)])

    # ------------------------------------------------------------------ cada número abre su lista
    def _open_sales(self, name, extra, context=None):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.sale_order_action_desk')
        action.update(name=_('%(what)s · %(seller)s', what=name, seller=self.user_id.name),
                      domain=self._orders_domain(extra), context=context or {})
        return action

    def action_open_month(self):
        start, end = self._month()
        return self._open_sales(_('Ventas del mes'), [('state', '=', 'sale'), ('date_order', '>=', start),
                                                      ('date_order', '<', end)])

    def action_open_quotes(self):
        return self._open_sales(_('Cotizaciones abiertas'), [('desk_stage', '=', 'quote')])

    def action_open_ready(self):
        return self._open_sales(_('Listas para entregar'), [('desk_stage', '=', 'ready')])

    def action_open_payments(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.sales_desk_payment_action_confirm')
        action.update(name=_('Pagos por confirmar · %s', self.user_id.name), context={},
                      domain=[('seller_id', '=', self.user_id.id), ('company_id', '=', self.company_id.id),
                              ('state', '=', 'pending')])
        return action

    def action_open_leads(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.crm_lead_action_desk')
        action.update(name=_('Prospectos · %s', self.user_id.name), domain=[('user_id', '=', self.user_id.id)])
        return action

    def action_open_goals(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.sales_desk_goal_action')
        action.update(domain=[('user_id', '=', self.user_id.id)], context={})
        return action
