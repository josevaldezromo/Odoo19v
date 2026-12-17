# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from odoo.addons.corpdiam_workshop_quote.models.workshop_quote_request import METAL_KINDS

# Reglas de partida: (nombre, producto, cuándo, estaciones, cantidad, precio). Solo se crean si
# el producto existe; después se editan en pantalla (Folios > Configuración > Reglas de costeo).
DEFAULT_RULES = [
    ('Oro', 'Costos-Oro', 'always', [], 'gold', 'product'),
    ('Merma', 'Costos-Merma', 'always', [], 'waste', 'product'),
    ('Render', 'Costos-Render', 'always', [], 'renders', 'product'),
    ('Vaciado', 'Costos-Vaciado', 'station', ['CST'], 'one', 'product'),
    ('Montado', 'Costos-Montado', 'station', ['MMS', 'MRF'], 'one', 'product'),
    ('Platinado', 'Costos-Platinado', 'station', ['ROD'], 'one', 'product'),
    ('Exprés', 'Costos-Express', 'express', [], 'one', 'product'),
    ('Mano de obra', 'Costos-Mano de Obra', 'always', [], 'one', 'labor'),
    ('Utilidad', 'Costo-Utilidad', 'always', [], 'one', 'profit'),
]


class WorkshopCostRule(models.Model):
    """Qué producto «Costos-*» entra a la venta de Taller de una pieza, cuánto y a qué precio."""
    _name = 'workshop.cost.rule'
    _description = 'Regla de costeo de Taller'
    _order = 'company_id, sequence, id'

    name = fields.Char(string='Concepto', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Empresa (Taller)', required=True,
                                 default=lambda self: self.env.company, index=True)
    product_id = fields.Many2one('product.product', string='Producto', required=True,
                                 domain="[('sale_ok', '=', True), ('company_id', 'in', [False, company_id])]")
    trigger = fields.Selection(
        [('always', 'Siempre'), ('station', 'Si pasó por una de estas estaciones'), ('express', 'Si la pieza es exprés')],
        string='Cuándo se cobra', required=True, default='always')
    workcenter_ids = fields.Many2many('mrp.workcenter', string='Estaciones',
                                      domain="[('company_id', 'in', [False, company_id])]")
    quantity_source = fields.Selection(
        [('one', '1'), ('fixed', 'Cantidad fija'), ('gold', 'Peso final del oro (g)'),
         ('waste', 'Merma del oro (g): % del peso final'), ('renders', 'Una por cada versión de render'),
         ('extra_renders', 'Una por cada render adicional')],
        string='Cantidad', required=True, default='one')
    quantity = fields.Float(string='Cantidad fija', default=1.0, digits=(12, 3))
    waste_percent = fields.Float(string='Merma %', default=10.0, digits=(5, 2))
    price_source = fields.Selection(
        [('product', 'Precio de venta del producto'), ('fixed', 'Precio fijo'),
         ('labor', 'Mano de obra cotizada'), ('profit', 'Utilidad cotizada')],
        string='Precio', required=True, default='product')
    price_unit = fields.Float(string='Precio fijo', digits='Product Price')

    @api.constrains('trigger', 'workcenter_ids')
    def _check_stations(self):
        for rule in self:
            if rule.trigger == 'station' and not rule.workcenter_ids:
                raise ValidationError(_('La regla «%s» se cobra por estación: elige al menos una.', rule.name))

    # ------------------------------------------------------------------ cálculo
    def _applies(self, folio, request):
        self.ensure_one()
        if self.trigger == 'express':
            return bool(request.is_express or folio.is_express)
        if self.trigger == 'station':
            done = folio.production_id.workorder_ids.filtered(lambda w: w.state == 'done').workcenter_id
            return bool(done & self.workcenter_ids)
        return True

    @staticmethod
    def _gold_weight(folio, request):
        """Peso final registrado en Fabricación; si falta, el oro cotizado (sin merma)."""
        if folio.gold_weight_final:
            return folio.gold_weight_final
        lines = request.cost_line_ids.filtered(lambda l: l.kind in METAL_KINDS and not l.supplied_by_company)
        return sum(lines.mapped('quantity'))

    def _quantity(self, folio, request):
        self.ensure_one()
        source = self.quantity_source
        if source == 'fixed':
            return self.quantity
        if source == 'gold':
            return self._gold_weight(folio, request)
        if source == 'waste':
            return self._gold_weight(folio, request) * (self.waste_percent or 0.0) / 100.0
        if source == 'renders':
            return len(folio.render_ids)
        if source == 'extra_renders':
            return folio.extra_render_count
        return 1.0

    def _price(self, folio, request, order):
        self.ensure_one()
        if self.price_source == 'fixed':
            return self.price_unit
        if self.price_source == 'labor':
            return request.costing_labor or request.final_labor_cost or request.labor_cost
        if self.price_source == 'profit':
            return request.costing_profit or request.final_profit_amount or request.profit_amount
        return self.product_id.with_company(order.company_id).lst_price

    def _order_line_values(self, folio, request, order):
        """Renglón de la venta de Taller, o nada si no aplica o queda en cero."""
        self.ensure_one()
        if not self._applies(folio, request):
            return False
        quantity = self._quantity(folio, request)
        price = self._price(folio, request, order)
        if quantity <= 0 or (self.price_source in ('labor', 'profit') and price <= 0):
            return False
        return {'product_id': self.product_id.id, 'product_uom_qty': quantity, 'price_unit': price,
                'workshop_cost_rule_id': self.id, 'workshop_no_project': True}


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_cost_rule_ids = fields.One2many('workshop.cost.rule', 'company_id', string='Reglas de costeo')
    workshop_costing_enabled = fields.Boolean(
        string='Costeo automático con «Costos-…»', default=True,
        help='Empresa Taller: al pasar Calidad la venta de Taller se llena con los productos «Costos-…» según las '
             'reglas, y al cerrar queda la factura en borrador. Apagado: el costo real se captura a mano, como antes.')

    def _workshop_costing_setup(self, products=None):
        """Reglas de partida que falten (con los productos que existan) y Check Admin pide el costeo.
        products: {nombre «Costos-…»: producto} para usar esos en lugar de buscarlos por nombre."""
        Product = self.env['product.product'].sudo()
        Rule = self.env['workshop.cost.rule'].sudo().with_context(active_test=False)
        langs = [code for code, _name in self.env['res.lang'].get_installed()]

        def find_product(name, company):
            if products and name in products:
                return products[name]
            # El nombre puede estar traducido (en inglés «ORO», en español «Costos-Oro»).
            for lang in langs:
                product = Product.with_context(lang=lang).search(
                    [('name', '=ilike', name), ('company_id', 'in', [False, company.id])], limit=1)
                if product:
                    return product
            return Product
        for company in self.sudo():
            company._workshop_mrp_setup()
            centers = self.env['mrp.workcenter'].sudo().search([('company_id', '=', company.id),
                                                                ('workshop_station_code', '!=', False)])
            by_code = {c.workshop_station_code: c for c in centers}
            if 'ADM' in by_code:
                by_code['ADM'].workshop_requires_costing = True
            existing = set(Rule.search([('company_id', '=', company.id)]).mapped('name'))
            for index, (name, product_name, trigger, codes, qty, price) in enumerate(DEFAULT_RULES):
                if name in existing:
                    continue
                product = find_product(product_name, company)
                stations = [by_code[c].id for c in codes if c in by_code]
                if not product or (trigger == 'station' and not stations):
                    continue
                Rule.create({'name': name, 'sequence': (index + 1) * 10, 'company_id': company.id,
                             'product_id': product.id, 'trigger': trigger, 'workcenter_ids': [(6, 0, stations)],
                             'quantity_source': qty, 'price_source': price})
        return True
