# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from odoo.addons.corpdiam_workshop_costing.models.cost_rule import WorkshopCostRule as WorkshopCostRuleBase

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
# Lo que se captura en la hoja (solo Taller, solo mientras la solicitud espera precio).
SHEET_FIELDS = {'gold_weight', 'gold_waste_percent', 'gold_price', 'price_line_ids', 'profit_fixed', 'delivery_time'}
DEFAULT_WASTE = 10.0


def workshop_company(env):
    return env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    price_sheet_enabled = fields.Boolean(compute='_compute_price_sheet_enabled')
    price_sheet_used = fields.Boolean(compute='_compute_price_sheet_enabled')
    sheet_date = fields.Date(string='Fecha', compute='_compute_sheet_texts')
    sheet_policy = fields.Text(string='Políticas de cotización', compute='_compute_sheet_texts')
    sheet_validity = fields.Text(string='Vigencia y precio del oro', compute='_compute_sheet_texts')
    delivery_time = fields.Char(string='Tiempo de entrega',
                                default=lambda self: workshop_company(self.env).workshop_quote_delivery_time)

    gold_weight = fields.Float(string='Peso (g)', digits=(12, 3), groups=GROUP_PRICE)
    gold_waste_percent = fields.Float(string='Merma %', digits=(5, 2), default=DEFAULT_WASTE, groups=GROUP_PRICE)
    gold_waste_qty = fields.Float(string='Merma (g)', digits=(12, 3), compute='_compute_prices', store=True,
                                  groups=GROUP_PRICE)
    gold_price = fields.Monetary(string='Oro ($/g)', groups=GROUP_PRICE,
                                 default=lambda self: workshop_company(self.env).workshop_gold_price)
    gold_amount = fields.Monetary(string='Oro de la pieza', compute='_compute_prices', store=True, groups=GROUP_PRICE)
    price_line_ids = fields.One2many('workshop.quote.price.line', 'request_id', string='Renglones', groups=GROUP_PRICE)
    sheet_cost_total = fields.Monetary(string='Total', compute='_compute_prices', store=True, groups=GROUP_PRICE)
    profit_fixed = fields.Monetary(string='Utilidad ($)', groups=GROUP_PRICE)
    final_profit_fixed = fields.Monetary(string='Utilidad real ($)', groups=GROUP_PRICE)

    def _compute_price_sheet_enabled(self):
        enabled = bool(workshop_company(self.env).workshop_price_sheet_enabled)
        for request in self:
            request.price_sheet_enabled = enabled
            request.price_sheet_used = enabled and bool(request.sudo().price_line_ids)

    @api.depends('quoted_date')
    def _compute_sheet_texts(self):
        taller = workshop_company(self.env)
        today = fields.Date.context_today(self)
        for request in self:
            request.sheet_date = fields.Date.context_today(request, request.quoted_date) if request.quoted_date else today
            request.sheet_policy = taller.workshop_quote_policy
            request.sheet_validity = taller.workshop_quote_validity

    def _uses_sheet(self):
        self.ensure_one()
        return bool(self.price_line_ids) or bool(self.gold_weight)

    @api.depends('gold_weight', 'gold_waste_percent', 'gold_price', 'price_line_ids.amount', 'profit_fixed',
                 'final_profit_fixed')
    def _compute_prices(self):
        super()._compute_prices()
        for request in self:
            request.gold_waste_qty = request.gold_weight * (request.gold_waste_percent or 0.0) / 100.0
            request.gold_amount = (request.gold_weight + request.gold_waste_qty) * request.gold_price
            if not request._uses_sheet():
                request.sheet_cost_total = 0.0
                continue
            labor = sum(request.price_line_ids.filtered(lambda l: l.role == 'labor').mapped('amount'))
            charges = sum(request.price_line_ids.filtered(lambda l: l.role != 'labor').mapped('amount'))
            # Materiales de Taller = los renglones de material que haya + oro de la hoja + los cargos fijos.
            request.materials_total += request.gold_amount + charges
            request.sheet_cost_total = request.materials_total + labor
            request.profit_amount = request.profit_fixed
            request.workshop_price = request.sheet_cost_total + request.profit_fixed
            if request.final_profit_fixed:
                final_base = request.final_materials_total + request.final_labor_cost
                request.final_profit_amount = request.final_profit_fixed
                request.final_price = final_base + request.final_profit_fixed
                request.final_difference = request.final_price - request.workshop_price

    # ------------------------------------------------------------------ renglones precargados
    def _ensure_price_sheet(self):
        """Agrega los renglones fijos que falten, con su precio estándar (solo a lo que no tiene precio)."""
        concepts = self.env['workshop.price.concept'].sudo().search([])
        if not concepts or not workshop_company(self.env).workshop_price_sheet_enabled:
            return
        Line = self.env['workshop.quote.price.line'].sudo()
        for request in self.sudo().filtered(lambda r: r.state in ('draft', 'requested')):
            have = request.price_line_ids.concept_id
            text = ' '.join(filter(None, [request.product_tmpl_id.name, request.specs, request.notes]))
            missing = concepts - have
            if missing:
                Line.create([dict(c._line_values(text), request_id=request.id) for c in missing])

    @api.model_create_multi
    def create(self, vals_list):
        requests = super().create(vals_list)
        requests._ensure_price_sheet()
        requests.sudo()._sync_sheet()
        return requests

    def write(self, vals):
        sheet = set(vals) & SHEET_FIELDS
        if sheet and not self.env.su:
            if not self._is_pricer():
                raise UserError(_('El precio de Taller solo lo captura Taller.'))
            if self.filtered(lambda r: r.state not in ('requested', 'quoted')):
                raise UserError(_('Solo se cotiza una solicitud que está «Por cotizar» o «Cotizada».'))
        if 'final_profit_fixed' in vals and not self.env.su:
            if not self._is_pricer():
                raise UserError(_('El costo real solo lo captura Taller.'))
            if self.filtered(lambda r: r.state != 'accepted'):
                raise UserError(_('El costo real se captura mientras la pieza está en Taller.'))
        res = super().write(vals)
        if sheet:
            self.sudo()._sync_sheet()
        if vals.get('gold_price') and not self.env.context.get('workshop_no_gold_memory'):
            # El último precio del oro que usa Taller es el que sale precargado en la siguiente.
            workshop_company(self.env).write({'workshop_gold_price': vals['gold_price'],
                                              'workshop_gold_price_date': fields.Date.context_today(self)})
        return res

    def _sync_sheet(self):
        """La mano de obra de la hoja pasa al campo de siempre (lo usan el costo real y el costeo)."""
        for request in self.filtered(lambda r: r.price_line_ids):
            labor = sum(request.price_line_ids.filtered(lambda l: l.role == 'labor').mapped('amount'))
            if request.labor_cost != labor:
                super(WorkshopQuoteRequest, request).write({'labor_cost': labor})

    def _start_final_cost(self):
        """El costo real arranca con la hoja: oro (con su merma) y cada cargo como renglón; utilidad igual."""
        starting = self.sudo().filtered(lambda r: not r.final_cost_line_ids and r._uses_sheet())
        res = super()._start_final_cost()
        for request in starting:
            lines = []
            if request.gold_weight:
                lines.append(Command.create({'phase': 'final', 'sequence': 1, 'kind': 'gold',
                                             'description': _('Oro (hoja de cotización)'),
                                             'quantity': request.gold_weight, 'uom': 'g',
                                             'waste_percent': request.gold_waste_percent,
                                             'unit_cost': request.gold_price, 'supplied_by_company': False}))
            for line in request.price_line_ids.filtered(lambda l: l.role != 'labor' and l.amount):
                lines.append(Command.create({'phase': 'final', 'sequence': 50 + line.sequence, 'kind': 'other',
                                             'description': line.name, 'quantity': 1, 'uom': 'pz',
                                             'waste_percent': 0.0, 'unit_cost': line.amount,
                                             'supplied_by_company': False}))
            request.write({'final_cost_line_ids': lines, 'final_profit_fixed': request.profit_fixed})
        return res

    def action_print_price_sheet(self):
        return self.env.ref('corpdiam_workshop_pricing.action_report_workshop_quote_sheet').report_action(self)


class WorkshopCostRule(models.Model):
    _inherit = 'workshop.cost.rule'

    @staticmethod
    def _gold_weight(folio, request):
        """Sin peso final registrado, el costeo toma el peso de la hoja de cotización."""
        if not folio.gold_weight_final and request.sudo().gold_weight:
            return request.sudo().gold_weight
        return WorkshopCostRuleBase._gold_weight(folio, request)

