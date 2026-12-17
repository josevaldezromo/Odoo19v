# Desarrollado por Carolina Ruiz (Corpdiam).
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

PERIODS = [('month', 'Último mes'), ('quarter', 'Últimos 3 meses'), ('semester', 'Últimos 6 meses'),
           ('year', 'Último año'), ('custom', 'Fechas que yo elijo')]
PERIOD_MONTHS = {'month': 1, 'quarter': 3, 'semester': 6, 'year': 12}


class LogisticsRestockList(models.Model):
    """Lista de favoritos para resurtir: el top de lo más vendido de unas categorías en un periodo, más los
    que Valeria marca como favoritos. Ella crea las que quiera (anillos, aretes, «1er semestre 2027»…)."""
    _name = 'logistics.restock.list'
    _description = 'Favoritos para resurtir'
    _inherit = ['mail.thread']
    _order = 'sequence, id desc'

    name = fields.Char(string='Nombre', required=True, tracking=True, help='Por ejemplo «Anillos · 1er semestre 2027».')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Empresa', required=True, index=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    category_ids = fields.Many2many('product.category', string='Categorías',
                                    help='Vacío: todo lo que se vende (sin servicios).')
    period = fields.Selection(PERIODS, string='Periodo', default='semester', required=True)
    date_from = fields.Date(string='Desde', required=True,
                            default=lambda self: fields.Date.context_today(self) - relativedelta(months=6))
    date_to = fields.Date(string='Hasta', required=True, default=fields.Date.context_today)
    top_n = fields.Integer(string='Cuántos en el top', default=lambda self: self.env.company.logistics_top_n or 5)
    vendor_id = fields.Many2one('res.partner', string='Se le compra a',
                                default=lambda self: self.env.company.logistics_corpdiam_company_id.partner_id,
                                help='A quién se le hace la solicitud de compra para resurtir (por ejemplo Corpdiam).')
    line_ids = fields.One2many('logistics.restock.line', 'list_id', string='Productos')
    line_count = fields.Integer(compute='_compute_counts')
    to_buy_count = fields.Integer(string='Por resurtir', compute='_compute_counts')
    purchase_ids = fields.Many2many('purchase.order', string='Compras para resurtir', copy=False, readonly=True)
    purchase_count = fields.Integer(compute='_compute_counts')
    last_fill = fields.Datetime(string='Top actualizado el', readonly=True, copy=False)
    note = fields.Text(string='Notas')

    @api.depends('line_ids.to_buy', 'purchase_ids')
    def _compute_counts(self):
        for rlist in self:
            rlist.line_count = len(rlist.line_ids)
            rlist.to_buy_count = len(rlist.line_ids.filtered(lambda l: l.to_buy > 0))
            rlist.purchase_count = len(rlist.purchase_ids)

    @api.onchange('period')
    def _onchange_period(self):
        months = PERIOD_MONTHS.get(self.period)
        if months:
            today = fields.Date.context_today(self)
            self.date_from, self.date_to = today - relativedelta(months=months), today

    def _period_dates(self):
        """Las fechas del periodo; los relativos («último mes»…) se recorren solos con el día de hoy."""
        self.ensure_one()
        months = PERIOD_MONTHS.get(self.period)
        if months:
            today = fields.Date.context_today(self)
            return today - relativedelta(months=months), today
        return self.date_from, self.date_to

    # ------------------------------------------------------------------ ventas del periodo
    def _sold_domain(self):
        self.ensure_one()
        date_from, date_to = self._period_dates()
        domain = [('order_id.state', '=', 'sale'), ('company_id', '=', self.company_id.id),
                  ('display_type', '=', False), ('product_id', '!=', False), ('product_id.type', '!=', 'service'),
                  ('order_id.date_order', '>=', fields.Datetime.to_datetime(date_from)),
                  ('order_id.date_order', '<', fields.Datetime.to_datetime(date_to + relativedelta(days=1)))]
        if self.category_ids:
            domain.append(('product_id.categ_id', 'child_of', self.category_ids.ids))
        return domain

    def _sold_rows(self):
        """[{key, label, product_id, qty, amount}] de lo vendido en el periodo, de más a menos.
        La clave es el producto; un puente (por ejemplo con el catálogo Vault) puede agrupar por especificación."""
        self.ensure_one()
        groups = self.env['sale.order.line'].sudo()._read_group(
            self._sold_domain(), ['product_id'], ['product_uom_qty:sum', 'price_subtotal:sum'])
        rows = [{'key': 'product:%s' % product.id, 'label': product.display_name, 'product_id': product.id,
                 'qty': qty, 'amount': amount} for product, qty, amount in groups]
        return sorted(rows, key=lambda r: (r['qty'], r['amount']), reverse=True)

    def action_fill_top(self):
        """Pone el top N del periodo; los favoritos (estrella) se quedan aunque ya no estén en el top."""
        for rlist in self:
            rows = rlist._sold_rows()
            keep = rlist.line_ids.filtered('is_favorite')
            (rlist.line_ids - keep).unlink()
            kept_keys = set(keep.mapped('spec_key'))
            commands = []
            for rank, row in enumerate(rows[:max(rlist.top_n, 0)], start=1):
                if row['key'] in kept_keys:
                    continue
                commands.append(Command.create({
                    'spec_key': row['key'], 'spec_label': row['label'], 'product_id': row['product_id'],
                    'sequence': rank, 'is_favorite': False}))
            rlist.write({'line_ids': commands, 'last_fill': fields.Datetime.now()})
            rlist._refresh_sold(rows)
        return True

    def action_refresh(self):
        for rlist in self:
            rlist._refresh_sold(rlist._sold_rows())
        return True

    def _refresh_sold(self, rows):
        self.ensure_one()
        by_key = {row['key']: row for row in rows}
        ranks = {row['key']: index for index, row in enumerate(rows, start=1)}
        for line in self.line_ids:
            row = by_key.get(line.spec_key) or {}
            line.write({'sold_qty': row.get('qty', 0.0), 'sold_amount': row.get('amount', 0.0),
                        'rank': ranks.get(line.spec_key, 0)})

    def action_purchase(self):
        """Solicitud de compra (borrador) con lo que falta para llegar al mínimo de cada producto."""
        self.ensure_one()
        lines = self.line_ids.filtered(lambda l: l.product_id and l.to_buy > 0)
        if not lines:
            raise UserError(_('No falta nada: pon el «mínimo en stock» de los productos que quieres resurtir.'))
        if not self.vendor_id:
            raise UserError(_('Elige a quién se le compra (por ejemplo Corpdiam).'))
        order = self.env['purchase.order'].with_company(self.company_id).create({
            'partner_id': self.vendor_id.id, 'company_id': self.company_id.id, 'origin': self.name,
            'order_line': [Command.create({'product_id': line.product_id.id, 'product_qty': line.to_buy,
                                           'name': line.spec_label or line.product_id.display_name})
                           for line in lines],
        })
        self.purchase_ids = [Command.link(order.id)]
        self.message_post(body=_('Solicitud de compra %s para resurtir.', order.name))
        return {'type': 'ir.actions.act_window', 'res_model': 'purchase.order', 'res_id': order.id,
                'view_mode': 'form'}

    def action_view_purchases(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Compras para resurtir'), 'res_model': 'purchase.order',
                'view_mode': 'list,form', 'domain': [('id', 'in', self.purchase_ids.ids)]}


class LogisticsRestockLine(models.Model):
    _name = 'logistics.restock.line'
    _description = 'Producto favorito para resurtir'
    _order = 'is_favorite desc, rank, sequence, id'

    list_id = fields.Many2one('logistics.restock.list', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='list_id.company_id', store=True)
    currency_id = fields.Many2one(related='list_id.currency_id')
    sequence = fields.Integer(default=10)
    is_favorite = fields.Boolean(string='Favorito', help='Se queda en la lista aunque salga del top.')
    product_id = fields.Many2one('product.product', string='Producto', domain="[('type', '!=', 'service')]")
    category_id = fields.Many2one(related='product_id.categ_id', string='Categoría')
    spec_key = fields.Char(copy=False)
    spec_label = fields.Char(string='Especificación')
    rank = fields.Integer(string='Lugar', readonly=True, help='Lugar en lo más vendido del periodo (0 = no se vendió).')
    sold_qty = fields.Float(string='Vendidos', readonly=True, digits='Product Unit')
    sold_amount = fields.Monetary(string='Venta', readonly=True)
    on_hand = fields.Float(string='En stock', compute='_compute_stock', digits='Product Unit')
    min_qty = fields.Float(string='Mínimo en stock', digits='Product Unit',
                           help='Cuántos quieres tener siempre. Lo que falte entra a la compra para resurtir.')
    to_buy = fields.Float(string='Por resurtir', compute='_compute_stock', digits='Product Unit')

    @api.onchange('product_id')
    def _onchange_product(self):
        if self.product_id:
            self.spec_key = 'product:%s' % self.product_id.id
            self.spec_label = self.product_id.display_name
            self.is_favorite = True

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('product_id') and not vals.get('spec_key'):
                vals['spec_key'] = 'product:%s' % vals['product_id']
        return super().create(vals_list)

    @api.depends('product_id', 'min_qty', 'list_id.company_id')
    def _compute_stock(self):
        for line in self:
            on_hand = line.product_id.with_company(line.list_id.company_id).sudo().qty_available \
                if line.product_id else 0.0
            line.on_hand = on_hand
            line.to_buy = max(line.min_qty - on_hand, 0.0) if line.min_qty else 0.0

