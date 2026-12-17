# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

# Si al contar sale muy distinto de lo normal para ese tamaño, se avisa (no se bloquea: el rough varía).
RATIO_TOLERANCE = 0.15


class LogisticsMeleeSize(models.Model):
    """Un tamaño de melee = un producto en piezas y su cajón con código de barras."""
    _name = 'logistics.melee.size'
    _description = 'Tamaño de melee (cajón)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'company_id, sequence, mm, id'

    name = fields.Char(string='Tamaño', required=True, tracking=True, help='Como lo dicen ustedes, por ejemplo «A».')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Empresa', required=True, index=True,
                                 default=lambda self: self.env.company)
    mm = fields.Float(string='Medida (mm)', digits=(6, 2))
    ct_per_piece = fields.Float(string='ct por pieza (aprox.)', digits=(8, 4), tracking=True,
                                help='Por ejemplo 0.02: en 1 ct vienen unas 50 piezas.')
    pieces_per_ct_expected = fields.Float(string='Piezas por ct (normal)', compute='_compute_expected', digits=(8, 1))
    product_id = fields.Many2one('product.product', string='Producto (en piezas)', readonly=True, copy=False)
    location_id = fields.Many2one('stock.location', string='Cajón', readonly=True, copy=False)
    barcode = fields.Char(string='Código del cajón', copy=False, tracking=True,
                          help='El código de la etiqueta del cajón (para escanearlo).')
    min_qty = fields.Float(string='Avísame abajo de (piezas)', digits=(12, 0), tracking=True)
    qty_on_hand = fields.Float(string='Piezas en el cajón', compute='_compute_qty', digits=(12, 0))
    is_low = fields.Boolean(string='Quedan pocos', compute='_compute_qty', search='_search_is_low')
    last_pieces_per_ct = fields.Float(string='Última recepción (piezas por ct)', compute='_compute_last',
                                      digits=(8, 1))
    intake_ids = fields.One2many('logistics.melee.intake', 'size_id', string='Recepciones')

    _name_company_uniq = models.Constraint('UNIQUE(name, company_id)',
                                           'Ya hay un tamaño de melee con ese nombre en la empresa.')

    @api.depends('ct_per_piece')
    def _compute_expected(self):
        for size in self:
            size.pieces_per_ct_expected = 1 / size.ct_per_piece if size.ct_per_piece else 0

    def _compute_qty(self):
        Quant = self.env['stock.quant'].sudo()
        for size in self:
            qty = 0.0
            if size.product_id and size.location_id:
                qty = sum(Quant.search([('product_id', '=', size.product_id.id),
                                        ('location_id', 'child_of', size.location_id.id)]).mapped('quantity'))
            size.qty_on_hand = qty
            size.is_low = bool(size.min_qty) and qty < size.min_qty

    def _search_is_low(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise UserError(_('Búsqueda no soportada.'))
        low = self.search([('min_qty', '>', 0)]).filtered('is_low').ids
        return [('id', 'in' if (operator == '=') == value else 'not in', low)]

    @api.depends('intake_ids.state', 'intake_ids.pieces_per_ct')
    def _compute_last(self):
        for size in self:
            done = size.intake_ids.filtered(lambda i: i.state == 'done').sorted('id', reverse=True)
            size.last_pieces_per_ct = done[:1].pieces_per_ct

    @api.model_create_multi
    def create(self, vals_list):
        sizes = super().create(vals_list)
        for size in sizes:
            size._ensure_product_and_drawer()
        return sizes

    def write(self, vals):
        res = super().write(vals)
        if {'name', 'barcode'} & set(vals):
            for size in self.sudo():
                size.product_id.name = _('Melee %s', size.name)
                size.location_id.write({'name': _('Cajón %s', size.name), 'barcode': size.barcode or False})
        return res

    def _ensure_product_and_drawer(self):
        """Producto en piezas (inventariable) y su cajón dentro de «Cajones de melees»."""
        self.ensure_one()
        size = self.sudo()
        company = size.company_id
        company._logistics_melee_setup()
        if not size.product_id:
            size.product_id = self.env['product.product'].sudo().create({
                'name': _('Melee %s', size.name), 'type': 'consu', 'is_storable': True,
                'company_id': company.id, 'sale_ok': False, 'purchase_ok': False,
                'default_code': 'MELEE-%s' % size.name.upper().replace(' ', '')})
        if not size.location_id:
            size.location_id = self.env['stock.location'].sudo().create({
                'name': _('Cajón %s', size.name), 'usage': 'internal', 'company_id': company.id,
                'location_id': company.logistics_melee_location_id.id, 'barcode': size.barcode or False})

    def action_new_intake(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Recibir melees · %s', self.name),
            'res_model': 'logistics.melee.intake', 'view_mode': 'form', 'target': 'new',
            'context': {'default_size_id': self.id, 'default_company_id': self.company_id.id, 'intake_dialog': True},
        }

    def action_view_moves(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('stock.stock_move_line_action')
        action.update(domain=[('product_id', '=', self.product_id.id)], context={})
        return action

    @api.model
    def _cron_low_stock(self):
        """Una actividad para la encargada (Valeria) por cada tamaño que bajó de su mínimo (si no tiene ya una)."""
        todo = self.env.ref('mail.mail_activity_data_todo')
        for size in self.sudo().search([('min_qty', '>', 0)]).filtered('is_low'):
            company = size.company_id
            user = company.workshop_material_user_id
            if not company.logistics_melee_enabled or not user:
                continue
            if size.activity_ids.filtered(lambda a: a.activity_type_id == todo):
                continue
            size.activity_schedule(
                'mail.mail_activity_data_todo', user_id=user.id,
                summary=_('Quedan pocos melees %s', size.name),
                note=_('Hay %(qty)d piezas en el cajón %(size)s (mínimo %(min)d). Pide a Corpdiam para resurtir.',
                       qty=size.qty_on_hand, size=size.name, min=size.min_qty))
        return True


class LogisticsMeleeIntake(models.Model):
    """Valeria recibe una bolsa de melees en quilates y la cuenta en piezas: entra a su cajón."""
    _name = 'logistics.melee.intake'
    _description = 'Recepción de melees (ct → piezas)'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(string='Recepción', compute='_compute_name', store=True)
    state = fields.Selection([('draft', 'Por registrar'), ('done', 'Registrada')], default='draft', required=True,
                             readonly=True, tracking=True)
    size_id = fields.Many2one('logistics.melee.size', string='Tamaño (cajón)', required=True, index=True,
                              domain="[('company_id', '=', company_id)]")
    company_id = fields.Many2one('res.company', string='Empresa', required=True, index=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date = fields.Date(string='Fecha', required=True, default=fields.Date.context_today)
    carats = fields.Float(string='Quilates recibidos (ct)', digits=(8, 3), required=True)
    pieces = fields.Integer(string='Piezas contadas', required=True)
    pieces_per_ct = fields.Float(string='Piezas por ct', compute='_compute_ratio', store=True, digits=(8, 1))
    ratio_warning = fields.Char(string='Aviso', compute='_compute_ratio')
    total_cost = fields.Monetary(string='Costo de la bolsa', help='Lo que costó la bolsa (opcional). Sirve para el costo por pieza.')
    unit_cost = fields.Monetary(string='Costo por pieza', compute='_compute_ratio', store=True)
    source_product_id = fields.Many2one(
        'product.product', string='Bolsa recibida (producto en ct)',
        help='Si la bolsa entró a Inventario en quilates (por ejemplo la recepción de Corpdiam), elígela: se descuenta '
             'al pasarla a piezas. Si no, déjalo vacío.')
    source_lot_id = fields.Many2one('stock.lot', string='Lote de la bolsa',
                                    domain="[('product_id', '=', source_product_id)]")
    source_location_id = fields.Many2one('stock.location', string='Está en',
                                         domain="[('usage', '=', 'internal'), ('company_id', '=', company_id)]")
    picking_id = fields.Many2one('stock.picking', string='Movimiento', readonly=True, copy=False)
    user_id = fields.Many2one('res.users', string='Registró', readonly=True, copy=False)
    note = fields.Text(string='Nota')

    @api.depends('size_id', 'date')
    def _compute_name(self):
        for intake in self:
            intake.name = '%s · %s' % (intake.size_id.name or '', intake.date or '')

    @api.depends('carats', 'pieces', 'total_cost', 'size_id.ct_per_piece')
    def _compute_ratio(self):
        for intake in self:
            intake.pieces_per_ct = intake.pieces / intake.carats if intake.carats else 0
            intake.unit_cost = intake.total_cost / intake.pieces if intake.pieces else 0
            expected = intake.size_id.pieces_per_ct_expected
            if expected and intake.pieces_per_ct and abs(intake.pieces_per_ct - expected) / expected > RATIO_TOLERANCE:
                intake.ratio_warning = _('Salen %(got).0f piezas por ct y lo normal para %(size)s es %(exp).0f. '
                                         'Revisa el conteo o el tamaño.', got=intake.pieces_per_ct,
                                         size=intake.size_id.name, exp=expected)
            else:
                intake.ratio_warning = False

    @api.onchange('company_id')
    def _onchange_company_location(self):
        if self.company_id and not self.source_location_id:
            warehouse = self.company_id._logistics_warehouse(strict=False)
            self.source_location_id = warehouse.lot_stock_id

    def action_done(self):
        """Mete las piezas al cajón (y saca la bolsa en ct, si se eligió), ya validado."""
        for intake in self:
            if intake.state != 'draft':
                continue
            if intake.carats <= 0 or intake.pieces <= 0:
                raise UserError(_('Escribe los quilates recibidos y las piezas contadas.'))
            if not intake.company_id.sudo().logistics_melee_enabled:
                raise UserError(_('«Melees por cajón» está apagado para %s (Ajustes > Taller).', intake.company_id.name))
            size = intake.size_id.sudo()
            size._ensure_product_and_drawer()
            intake.picking_id = intake._make_moves(size)
            intake.write({'state': 'done', 'user_id': self.env.uid})
            intake.message_post(body=_('%(pieces)d piezas al cajón %(size)s (%(ct).3f ct, %(ratio).1f por ct).',
                                       pieces=intake.pieces, size=size.name, ct=intake.carats,
                                       ratio=intake.pieces_per_ct))
        return {'type': 'ir.actions.act_window_close'}

    def _conversion_location(self):
        """Ubicación virtual donde la bolsa en ct «se convierte» en piezas."""
        self.ensure_one()
        Location = self.env['stock.location'].sudo()
        company = self.company_id
        return Location.search([('name', '=', _('Conversión de melees')), ('usage', '=', 'inventory'),
                                ('company_id', '=', company.id)], limit=1) or Location.create({
            'name': _('Conversión de melees'), 'usage': 'inventory', 'company_id': company.id})

    def _make_moves(self, size):
        self.ensure_one()
        company = self.company_id.sudo()
        conversion = self._conversion_location()
        warehouse = company._logistics_warehouse()
        Picking = self.env['stock.picking'].sudo().with_company(company).with_context(allowed_company_ids=company.ids)
        moves = [(size.product_id, False, self.pieces, conversion, size.location_id, self.unit_cost)]
        if self.source_product_id:
            source = self.source_location_id or warehouse.lot_stock_id
            have = self.env['stock.quant'].sudo()._get_available_quantity(
                self.source_product_id, source, lot_id=self.source_lot_id or None, strict=False)
            if self.source_product_id.uom_id.compare(self.carats, have) > 0:
                raise UserError(_('En %(loc)s hay %(have).3f de %(product)s y quieres convertir %(ct).3f ct.',
                                  loc=source.display_name, have=max(have, 0), product=self.source_product_id.display_name,
                                  ct=self.carats))
            moves.insert(0, (self.source_product_id, self.source_lot_id, self.carats, source, conversion, 0.0))
        picking = Picking.create({
            'picking_type_id': warehouse.int_type_id.id, 'location_id': conversion.id,
            'location_dest_id': size.location_id.id, 'origin': self.name,
            'move_ids': [Command.create({
                'product_id': product.id, 'product_uom_qty': qty, 'product_uom': product.uom_id.id,
                'location_id': src.id, 'location_dest_id': dest.id, 'price_unit': price or 0.0,
            }) for product, _lot, qty, src, dest, price in moves],
        })
        picking.action_confirm()
        for move, (product, lot, qty, src, dest, _price) in zip(picking.move_ids.sorted('id'), moves):
            move.move_line_ids.unlink()
            move.write({'move_line_ids': [Command.create({
                'product_id': product.id, 'lot_id': lot.id if lot else False, 'quantity': qty,
                'product_uom_id': product.uom_id.id, 'picking_id': picking.id,
                'location_id': src.id, 'location_dest_id': dest.id})], 'picked': True})
        picking.with_context(skip_sms=True, cancel_backorder=True).button_validate()
        if picking.state != 'done':
            raise UserError(_('No se pudo registrar el movimiento %s; revísalo en Inventario.', picking.name))
        return picking
