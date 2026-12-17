# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup

from odoo import _, api, fields, models, tools
from odoo.exceptions import UserError
from odoo.fields import Command

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
# Lo que pasa con el material que está «En Taller».
KINDS = [
    ('deliver', 'Entrega a Taller (sobre)'),
    ('extra', 'Material adicional (pedido por Taller)'),
    ('used', 'Usado en la pieza'),
    ('return', 'Sobrante devuelto'),
    ('lost', 'Se perdió / se rompió'),
]
OUT_KINDS = ('used', 'return', 'lost')
# Corte de la piedra (lo que le importa a Taller para trabajarla).
STONE_CUTS = [
    ('round', 'Redondo (Round)'), ('oval', 'Oval'), ('princess', 'Princesa (Princess)'),
    ('cushion', 'Cojín (Cushion)'), ('elongated_cushion', 'Cojín alargado (Elongated Cushion)'),
    ('emerald', 'Esmeralda (Emerald)'), ('asscher', 'Asscher'), ('radiant', 'Radiante (Radiant)'),
    ('pear', 'Pera (Pear)'), ('marquise', 'Marquesa (Marquise)'), ('heart', 'Corazón (Heart)'),
    ('baguette', 'Baguette'), ('other', 'Otro'),
]


class ProductCategory(models.Model):
    _inherit = 'product.category'

    workshop_requires_serial_cut = fields.Boolean(
        string='Piedra certificada (pide serie y corte)',
        help='Diamantes con certificado: para entregarlos a Taller en el sobre se pide su número de '
             'serie y su corte. Melees y gemas van por cantidad.')


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _workshop_needs_serial_cut(self):
        """¿Para meterla al sobre se pide su número de serie y su corte? (lo extiende el puente con Vault)"""
        self.ensure_one()
        return bool(self.categ_id.workshop_requires_serial_cut)


class StockLot(models.Model):
    _inherit = 'stock.lot'

    stone_cut = fields.Selection(STONE_CUTS, string='Corte', tracking=True,
                                 help='Corte de la piedra. Taller lo necesita para trabajarla.')


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_location_id = fields.Many2one(
        'stock.location', string='Ubicación «En Taller»', readonly=True,
        help='El material de la empresa que tiene Taller para fabricar. Sigue siendo de la empresa: '
             'pasarlo aquí no cambia su costo.')
    workshop_used_location_id = fields.Many2one(
        'stock.location', string='Ubicación «Montado en piezas»', readonly=True,
        help='A donde sale el material que Taller montó en la pieza.')
    workshop_lost_location_id = fields.Many2one(
        'stock.location', string='Ubicación «Perdido en Taller»', readonly=True)
    workshop_picking_type_id = fields.Many2one(
        'stock.picking.type', string='Operación «Material a Taller»', readonly=True,
        help='Traslado interno con el que se entrega el sobre a Taller (Inventario > Operaciones > '
             'Traslados > Interno).')
    workshop_material_user_id = fields.Many2one(
        'res.users', string='Encargada del material',
        help='Quien entrega el sobre a Taller (compras). Recibe el aviso y la actividad cuando se '
             'confirma una venta o Taller pide más material. Si está vacío, se avisa a la vendedora.')
    workshop_supplier_company_id = fields.Many2one(
        'res.company', string='Pide las piedras que faltan a',
        help='Empresa del grupo que compra las piedras que no hay en existencia (por ejemplo CORPDIAM). '
             'La encargada del material le hace una solicitud de compra desde la pieza.')

    def _workshop_material_setup(self, strict=True):
        """Crea (una sola vez) las ubicaciones y la operación del material en Taller."""
        Location = self.env['stock.location'].sudo()
        for company in self.sudo():
            if company.is_workshop_company:
                continue
            if (company.workshop_location_id and company.workshop_used_location_id
                    and company.workshop_lost_location_id and company.workshop_picking_type_id):
                continue
            warehouse = self.env['stock.warehouse'].sudo().search(
                [('company_id', '=', company.id)], order='sequence, id', limit=1)
            if not warehouse:
                if strict:
                    raise UserError(_('La empresa %s no tiene almacén en Inventario; créalo para poder '
                                      'entregar material a Taller.', company.name))
                continue
            vals = {}
            if not company.workshop_location_id:
                vals['workshop_location_id'] = Location.create({
                    'name': _('En Taller'), 'usage': 'internal', 'company_id': company.id,
                    'location_id': warehouse.view_location_id.id}).id
            if not company.workshop_used_location_id:
                vals['workshop_used_location_id'] = Location.create({
                    'name': _('Montado en piezas (Taller)'), 'usage': 'production', 'company_id': company.id}).id
            if not company.workshop_lost_location_id:
                vals['workshop_lost_location_id'] = Location.create({
                    'name': _('Perdido en Taller'), 'usage': 'inventory', 'company_id': company.id}).id
            if not company.workshop_picking_type_id:
                vals['workshop_picking_type_id'] = self.env['stock.picking.type'].sudo().create({
                    'name': _('Material a Taller'), 'code': 'internal', 'sequence_code': 'MAT',
                    'warehouse_id': warehouse.id, 'company_id': company.id,
                    'default_location_src_id': warehouse.lot_stock_id.id,
                    'default_location_dest_id': vals.get('workshop_location_id', company.workshop_location_id.id),
                }).id
            company.write(vals)
        return True

    def _workshop_stock_location(self):
        self.ensure_one()
        return self.workshop_picking_type_id.sudo().default_location_src_id or self.env['stock.warehouse'].sudo().search(
            [('company_id', '=', self.id)], limit=1).lot_stock_id


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    folio_id = fields.Many2one('folio.folio', string='Folio', index=True, copy=False,
                               help='Pieza para la que se entrega (o regresa) este material.')
    workshop_kind = fields.Selection(KINDS, string='Material de Taller', copy=False)
    workshop_note = fields.Text(string='Justificación', copy=False,
                                help='Por qué Taller pidió más material o qué pasó con el que falta.')

    def _action_done(self):
        self._check_workshop_stones()
        res = super()._action_done()
        self.filtered(lambda p: p.folio_id and p.state == 'done')._workshop_after_done()
        return res

    def _check_workshop_stones(self):
        """Diamantes certificados en el sobre: cada uno con número de serie y corte."""
        for picking in self.filtered(lambda p: p.folio_id and p.workshop_kind in ('deliver', 'extra')):
            missing = []
            for ml in picking.move_line_ids.filtered(
                    lambda l: l.quantity and l.product_id.with_company(picking.company_id)._workshop_needs_serial_cut()):
                if not ml.lot_id:
                    missing.append(_('• %s: falta el número de serie', ml.product_id.display_name))
                elif not ml.lot_id.stone_cut:
                    missing.append(_('• %(product)s (S/N %(lot)s): falta el corte',
                                     product=ml.product_id.display_name, lot=ml.lot_id.name))
            if missing:
                raise UserError(_('Para entregar el sobre del folio %(code)s falta:\n%(lines)s\n\nUsa «Registrar '
                                  'piedras del sobre» en la pieza, o pon el corte en el número de serie.',
                                  code=picking.folio_id.code, lines='\n'.join(missing)))

    def _workshop_lines_text(self):
        self.ensure_one()
        return '\n'.join(
            '• %g %s %s%s' % (ml.quantity, ml.product_uom_id.name, ml.product_id.display_name,
                              (' (S/N %s)' % ml.lot_id.name) if ml.lot_id else '')
            for ml in self.sudo().move_line_ids)

    def _workshop_after_done(self):
        """Queda en el chat del folio y avisa a quien le toca (campanita)."""
        for picking in self.sudo():
            folio = picking.folio_id
            company = picking.company_id
            incoming = picking.location_dest_id == company.workshop_location_id
            kind = picking.workshop_kind or ('deliver' if incoming else False)
            if not kind and picking.location_id == company.workshop_location_id:
                usage = picking.location_dest_id.usage
                kind = 'used' if usage == 'production' else 'return' if usage == 'internal' else 'lost'
            label = dict(KINDS).get(kind) or _('Material')
            body = Markup('<b>%s</b> · %s<br/>%s') % (label, picking.name, picking._workshop_lines_text())
            if picking.workshop_note:
                body += Markup('<br/>%s %s') % (_('Justificación:'), picking.workshop_note)
            folio.message_post(body=body)
            request = folio._workshop_request()
            if not request:
                continue
            if incoming:
                partners = request._workshop_partners()
            elif kind == 'return':
                partners = request._material_partners()
            else:
                partners = self.env['res.partner']
            if partners:
                request._post_notice(body, partners)


class FolioMaterialBalance(models.Model):
    """Lo que la empresa entregó a Taller para un folio y qué pasó con ello, por producto y
    número de serie. Sale de los traslados de Inventario hechos («Material a Taller»)."""
    _name = 'folio.material.balance'
    _description = 'Material de la empresa en Taller'
    _auto = False
    _order = 'product_id, lot_name'
    _depends = {
        'stock.move.line': ['state', 'quantity_product_uom', 'location_id', 'location_dest_id',
                            'product_id', 'lot_id', 'picking_id'],
        'stock.picking': ['folio_id', 'company_id'],
        'res.company': ['workshop_location_id'],
        'stock.lot': ['name', 'stone_cut'],
    }

    folio_id = fields.Many2one('folio.folio', string='Folio', readonly=True)
    company_id = fields.Many2one('res.company', string='Empresa', readonly=True)
    product_id = fields.Many2one('product.product', string='Material', readonly=True)
    lot_id = fields.Integer(readonly=True)
    lot_name = fields.Char(string='Nº de serie / lote', readonly=True)
    stone_cut = fields.Selection(STONE_CUTS, string='Corte', readonly=True)
    uom_name = fields.Char(string='Unidad', readonly=True)
    qty_in = fields.Float(string='Entregado', readonly=True, digits='Product Unit')
    qty_used = fields.Float(string='Usado', readonly=True, digits='Product Unit')
    qty_returned = fields.Float(string='Devuelto', readonly=True, digits='Product Unit')
    qty_lost = fields.Float(string='Perdido', readonly=True, digits='Product Unit')
    qty_at_workshop = fields.Float(string='En Taller', readonly=True, digits='Product Unit')

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW folio_material_balance AS (
                SELECT MIN(ml.id) AS id,
                       p.folio_id, p.company_id, ml.product_id, ml.lot_id,
                       lot.name AS lot_name, lot.stone_cut,
                       COALESCE(uom.name->>'es_MX', uom.name->>'en_US') AS uom_name,
                       SUM(CASE WHEN ml.location_dest_id = c.workshop_location_id
                                THEN ml.quantity_product_uom ELSE 0 END) AS qty_in,
                       SUM(CASE WHEN ml.location_id = c.workshop_location_id AND dest.usage = 'production'
                                THEN ml.quantity_product_uom ELSE 0 END) AS qty_used,
                       SUM(CASE WHEN ml.location_id = c.workshop_location_id AND dest.usage = 'internal'
                                THEN ml.quantity_product_uom ELSE 0 END) AS qty_returned,
                       SUM(CASE WHEN ml.location_id = c.workshop_location_id
                                     AND dest.usage NOT IN ('production', 'internal')
                                THEN ml.quantity_product_uom ELSE 0 END) AS qty_lost,
                       SUM(CASE WHEN ml.location_dest_id = c.workshop_location_id THEN ml.quantity_product_uom
                                ELSE -ml.quantity_product_uom END) AS qty_at_workshop
                  FROM stock_move_line ml
                  JOIN stock_picking p ON p.id = ml.picking_id
                  JOIN res_company c ON c.id = p.company_id
                  JOIN stock_location dest ON dest.id = ml.location_dest_id
                  JOIN product_product pp ON pp.id = ml.product_id
                  JOIN product_template pt ON pt.id = pp.product_tmpl_id
                  JOIN uom_uom uom ON uom.id = pt.uom_id
             LEFT JOIN stock_lot lot ON lot.id = ml.lot_id
                 WHERE ml.state = 'done' AND p.folio_id IS NOT NULL
                   AND c.workshop_location_id IN (ml.location_id, ml.location_dest_id)
                 GROUP BY p.folio_id, p.company_id, ml.product_id, ml.lot_id, lot.name, lot.stone_cut, uom.name
            )""")

    def _stone_label(self, short=False):
        """Cómo se llama la piedra en el sobre, la etiqueta y el render. short: como la anota Taller
        («0.25 meele lab»). El puente con Vault la arma con los datos del lote."""
        self.ensure_one()
        if short:
            from .workshop_quote_request import _stone_short
            return _stone_short(self.product_id)
        return self.product_id.display_name

    def _items(self):
        """[(producto, lote, cantidad en Taller)] de estos renglones."""
        lots = self.env['stock.lot'].sudo()
        return [(row.product_id, lots.browse(row.lot_id), row.qty_at_workshop)
                for row in self if row.qty_at_workshop > 0]

    def action_used(self):
        """Un clic: todo lo que queda en Taller de este renglón se montó en la pieza."""
        self.ensure_one()
        self.folio_id._workshop_material_move('used', self.folio_id._material_rows().filtered(lambda r: r.id == self.id)._items())
        return True

    def action_open_other(self):
        """Devolver el sobrante, usar solo una parte o reportar lo que se perdió."""
        self.ensure_one()
        self.folio_id._check_workshop_material_user()
        return {
            'type': 'ir.actions.act_window',
            'name': _('%(product)s · folio %(code)s', product=self.product_id.display_name, code=self.folio_id.code),
            'res_model': 'workshop.material.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_folio_id': self.folio_id.id, 'default_mode': 'return',
                'default_product_id': self.product_id.id, 'default_lot_ref': self.lot_id,
                'default_lot_name': self.lot_name, 'default_max_quantity': self.qty_at_workshop,
                'default_quantity': self.qty_at_workshop,
            },
        }


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    workshop_material_ids = fields.One2many('folio.material.balance', 'folio_id', string='Material en Inventario')
    workshop_material_picking_ids = fields.One2many('stock.picking', 'folio_id', string='Traslados de material',
                                                    groups='stock.group_stock_user')
    workshop_material_picking_count = fields.Integer(compute='_compute_workshop_material')
    workshop_material_open = fields.Boolean(
        string='Material en Taller', compute='_compute_workshop_material',
        help='Taller todavía tiene material de la empresa de esta pieza.')
    workshop_material_pending = fields.Text(string='Material por entregar', compute='_compute_workshop_material')
    workshop_material_summary = fields.Text(string='Resumen del material', compute='_compute_workshop_material')

    def _material_pickings(self):
        return self.env['stock.picking'].sudo().search([('folio_id', 'in', self.ids)])

    def _material_rows(self):
        """Renglones al día (es una vista de SQL: se vuelve a leer aunque ya estuviera en memoria)."""
        Balance = self.env['folio.material.balance'].sudo()
        self.env.flush_all()
        Balance.invalidate_model()
        return Balance.search([('folio_id', 'in', self.ids)])

    def _compute_workshop_material(self):
        pickings = self._material_pickings()
        balances = self._material_rows()
        for folio in self:
            mine = pickings.filtered(lambda p: p.folio_id == folio)
            pending = mine.filtered(lambda p: p.state not in ('done', 'cancel'))
            rows = balances.filtered(lambda b: b.folio_id == folio)
            folio.workshop_material_picking_count = len(mine)
            folio.workshop_material_pending = '\n'.join(
                '• %s · %s · %s' % (p.name, dict(KINDS).get(p.workshop_kind, self.env._('Material')),
                                    dict(p._fields['state']._description_selection(self.env))[p.state])
                for p in pending) or False
            folio.workshop_material_open = any(r.qty_at_workshop > 0 for r in rows)
            folio.workshop_material_summary = '\n'.join(
                self.env._('%(product)s%(lot)s: entregado %(given)g · usado %(used)g · devuelto %(back)g · '
                  'perdido %(lost)g → en Taller %(left)g', product=r._stone_label(),
                  lot=(' (S/N %s)' % r.lot_name) if r.lot_name else '', given=r.qty_in, used=r.qty_used,
                  back=r.qty_returned, lost=r.qty_lost, left=r.qty_at_workshop)
                for r in rows) or False

    def _check_workshop_material_user(self):
        if not (self.env.su or self._is_workshop_side()):
            raise UserError(_('Solo Taller registra lo que pasa con el material.'))

    def _workshop_material_move(self, kind, items, note=False):
        """Traslado interno ya validado desde «En Taller»: usado (a «Montado en piezas»), sobrante
        devuelto (a Existencias) o perdido. items = [(producto, lote, cantidad)]."""
        self.ensure_one()
        self._check_workshop_material_user()
        items = [item for item in items if item[2] > 0]
        if not items:
            raise UserError(_('No hay material de este folio en Taller.'))
        if kind == 'lost' and not (note or '').strip():
            raise UserError(_('Escribe qué pasó con el material que se perdió o se rompió.'))
        company = self.company_id.sudo()
        company._workshop_material_setup()
        available = {(r.product_id.id, r.lot_id): r.qty_at_workshop for r in self._material_rows()}
        for product, lot, qty in items:
            have = available.get((product.id, lot.id), 0.0)
            if product.uom_id.compare(qty, have) > 0:
                raise UserError(_('Del folio %(code)s solo hay %(have)g de %(product)s en Taller (pediste %(qty)g).',
                                  code=self.code, have=have, product=product.display_name, qty=qty))
        source = company.workshop_location_id
        dest = {'used': company.workshop_used_location_id, 'return': company._workshop_stock_location(),
                'lost': company.workshop_lost_location_id}[kind]
        return self._workshop_done_picking(kind, source, dest, items, note)

    def _workshop_envelope_move(self, items, note=False):
        """La encargada entrega piedras en el sobre: Existencias → «En Taller», ya validado.
        items = [(producto, lote, cantidad)]. Revisa que estén en Existencias de la empresa."""
        self.ensure_one()
        items = [item for item in items if item[2] > 0]
        if not items:
            raise UserError(_('Agrega al menos una piedra con su cantidad.'))
        company = self.company_id.sudo()
        company._workshop_material_setup()
        source = company._workshop_stock_location()
        Quant = self.env['stock.quant'].sudo()
        problems = []
        for product, lot, qty in items:
            have = Quant._get_available_quantity(product, source, lot_id=lot or None, strict=False)
            if product.uom_id.compare(qty, have) > 0:
                problems.append(_('• %(product)s%(lot)s: hay %(have)g en Existencias y se necesitan %(qty)g',
                                  product=product.display_name, lot=(' (S/N %s)' % lot.name) if lot else '',
                                  have=max(have, 0), qty=qty))
        if problems:
            raise UserError(_('No alcanza en Existencias de %(company)s:\n%(lines)s\n\nSi no la tienen, usa '
                              '«Pedir a Corpdiam».', company=company.name, lines='\n'.join(problems)))
        return self._workshop_done_picking('deliver', source, company.workshop_location_id, items, note)

    def _workshop_done_picking(self, kind, source, dest, items, note=False):
        """Traslado «Material a Taller» creado y validado de una vez, con sus números de serie."""
        self.ensure_one()
        company = self.company_id.sudo()
        Picking = self.env['stock.picking'].sudo().with_company(company).with_context(
            allowed_company_ids=company.ids)
        picking = Picking.create({
            'picking_type_id': company.workshop_picking_type_id.id,
            'location_id': source.id, 'location_dest_id': dest.id,
            'folio_id': self.id, 'workshop_kind': kind, 'workshop_note': note or False,
            'origin': ' / '.join(filter(None, [self.code, self.sale_order_name])),
            'move_ids': [Command.create({
                'product_id': product.id, 'product_uom_qty': qty, 'product_uom': product.uom_id.id,
                'location_id': source.id, 'location_dest_id': dest.id,
            }) for product, _lot, qty in items],
        })
        picking.action_confirm()
        for move, (product, lot, qty) in zip(picking.move_ids.sorted('id'), items):
            move.move_line_ids.unlink()
            move.write({'move_line_ids': [Command.create({
                'product_id': product.id, 'lot_id': lot.id or False, 'quantity': qty,
                'product_uom_id': product.uom_id.id, 'picking_id': picking.id,
                'location_id': source.id, 'location_dest_id': dest.id,
            })], 'picked': True})
        picking.with_context(skip_sms=True, cancel_backorder=True).button_validate()
        if picking.state != 'done':
            raise UserError(_('No se pudo registrar el traslado %s; revisa el material en Inventario.', picking.name))
        return picking

    def action_workshop_material_all_used(self):
        """Botón del folio: todo lo que sigue en Taller se montó en la pieza."""
        self.ensure_one()
        self._workshop_material_move('used', self._material_rows()._items())
        return True

    def action_workshop_material_request(self):
        """Taller pide más material a la empresa, con su justificación."""
        self.ensure_one()
        self._check_workshop_material_user()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Pedir más material · %s', self.code),
            'res_model': 'workshop.material.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_folio_id': self.id, 'default_mode': 'request', 'default_quantity': 1},
        }

    def action_view_workshop_material_pickings(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('stock.action_picking_tree_all')
        action.update(domain=[('folio_id', '=', self.id)], context={'default_folio_id': self.id})
        return action
