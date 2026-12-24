# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from odoo.addons.corpdiam_sales_desk.models.sale_order import WORKSHOP_TYPES
from odoo.addons.corpdiam_sales_desk.wizard.quick_sale import _partner_domain
from odoo.addons.corpdiam_workshop_quote.wizard.fabrication_wizard import stone_slot

SELLABLE = ('available', 'memo')


class ResCompany(models.Model):
    _inherit = 'res.company'

    sales_vault_enabled = fields.Boolean(
        string='Catálogo en Mis ventas',
        help='«Crear venta» del carrito del Catálogo abre «Nueva venta» ya llena, y en «Nueva venta» se eligen '
             'piedras y joyas por folio o certificado. Apagado, el carrito trabaja como antes.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sales_vault_enabled = fields.Boolean(related='company_id.sales_vault_enabled', readonly=False)


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _sales_vault_on(self, company=None):
        """Mis ventas y el puente encendidos en la empresa, y la persona en las dos funciones (si van en piloto)."""
        self.ensure_one()
        company = company or self.env.company
        return bool(company.desk_enabled and company.sales_vault_enabled
                    and self._corpdiam_feature_on('sales_desk', company)
                    and self._corpdiam_feature_on('sales_vault', company))


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        info = super().session_info()
        user = self.env.user
        if user and user._is_internal():
            info['corpdiam_sales_vault_company_ids'] = user.company_ids.filtered(
                lambda c: user._sales_vault_on(c)).ids
        return info


class SalesDeskQuickSale(models.TransientModel):
    _inherit = 'sales.desk.quick.sale'

    cd_vault_on = fields.Boolean(compute='_compute_cd_vault_on')

    @api.depends('company_id')
    def _compute_cd_vault_on(self):
        for wizard in self:
            wizard.cd_vault_on = self.env.user._sales_vault_on(wizard.company_id or self.env.company)

    @api.model
    def cd_from_catalog_cart(self, lot_entries, partner_id=False, company_id=False, note=''):
        """Carrito del Catálogo → «Nueva venta» ya llena (piezas, precios del carrito y clienta si la eligió)."""
        company = self.env.company
        if company_id and int(company_id) in self.env.companies.ids:
            company = self.env['res.company'].browse(int(company_id))
        if not self.env.user._sales_vault_on(company):
            raise UserError(_('«Catálogo en Mis ventas» no está encendido para ti en %s.', company.name))
        lines = []
        for entry in lot_entries or []:
            lot = self.env['stock.lot'].browse(int(entry.get('lot_id') or 0)).exists()
            if not lot or not lot.is_gem_vault:
                continue
            if lot.company_id and lot.company_id != company:
                raise UserError(_('La pieza %(lot)s es de %(other)s. Cambia de empresa arriba a la derecha para '
                                  'venderla.', lot=lot.name, other=lot.company_id.name))
            info = lot.sudo()  # descripción y precio de venta del Catálogo (la vendedora ya los ve en la tarjeta)
            price = entry.get('price_unit')
            qty = float(entry.get('qty') or 1.0) if lot.gem_kind == 'melee' else 1.0
            lines.append(Command.create({
                'gem_lot_id': lot.id, 'product_id': lot.product_id.id, 'name': info.get_vault_line_description(),
                'quantity': qty,
                'price_unit': float(price) if price not in (None, '', False) else info._get_effective_sale_price(),
            }))
        if not lines:
            raise UserError(_('Agrega al menos una pieza del Catálogo al carrito.'))
        Wizard = self.with_company(company)
        vals = {'company_id': company.id, 'line_ids': lines, 'note': (note or '').strip() or False}
        partner = self.env['res.partner'].browse(int(partner_id or 0)).exists()
        if partner:
            # Si es clienta de otra vendedora, solo se pone el teléfono: «Nueva venta» avisa de quién es.
            mine = self.env['res.partner'].search(_partner_domain(Wizard) + [('id', '=', partner.id)], limit=1)
            vals.update({'partner_id': partner.id} if mine else {'phone_search': partner.phone or False})
        wizard = Wizard.create(vals)
        return {
            'type': 'ir.actions.act_window', 'name': _('Nueva venta'), 'res_model': 'sales.desk.quick.sale',
            'res_id': wizard.id, 'view_mode': 'form', 'target': 'new',
            'views': [(self.env.ref('corpdiam_sales_desk.sales_desk_quick_sale_view_form').id, 'form')],
            'context': {'dialog_size': 'large'},
        }

    def action_save(self):
        self.ensure_one()
        self._cd_check_vault_lines()
        res = super().action_save()
        # Fabricación o Servicio vendidos: la venta no se confirma hasta que Taller cotiza, pero sus piedras del
        # Catálogo ya son de la clienta y quedan apartadas (una cotización no aparta, como en Inventario).
        if self.order_type in WORKSHOP_TYPES and self.mode == 'sale' and self.cd_vault_on:
            order_id = ((res or {}).get('context') or {}).get('default_order_id')
            if order_id:
                self.env['sale.order'].browse(order_id)._cd_reserve_vault_lots()
        return res

    def _cd_check_vault_lines(self):
        """Avisos claros antes de que la venta llegue a las reglas del Catálogo."""
        if not self.cd_vault_on:
            return
        workshop = self.order_type in WORKSHOP_TYPES
        seen = self.env['stock.lot']
        for line in self.line_ids:
            lot = line.gem_lot_id
            if not lot:
                if line.product_id.is_gem_vault_master:
                    raise UserError(_('«%s» es del Catálogo: elige la pieza en «Del Catálogo» (folio o certificado).',
                                      line.product_id.display_name))
                continue
            if lot in seen:
                raise UserError(_('La pieza %s está dos veces.', lot.name))
            seen |= lot
            info = lot.sudo()
            if info.company_id and info.company_id != self.company_id:
                raise UserError(_('La pieza %(lot)s es de %(other)s, no de %(company)s.', lot=lot.name,
                                  other=info.company_id.name, company=self.company_id.name))
            if info.gem_state == 'sold':
                raise UserError(_('La pieza %s ya se vendió.', lot.name))
            if info.gem_kind != 'melee' and info.gem_state not in SELLABLE:
                raise UserError(_('La pieza %(lot)s no está disponible (%(state)s%(order)s).', lot=lot.name,
                                  state=dict(info._fields['gem_state'].selection).get(info.gem_state),
                                  order=(' en ' + info.gem_reserved_sale_id.name) if info.gem_reserved_sale_id else ''))
            if self.mode == 'sale' and not workshop and line.price_unit <= 0:
                raise UserError(_('Escribe el precio de %s: en el Catálogo está «Por cotizar».', lot.name))


class SalesDeskQuickSaleLine(models.TransientModel):
    _inherit = 'sales.desk.quick.sale.line'

    company_id = fields.Many2one(related='wizard_id.company_id')
    gem_lot_id = fields.Many2one(
        'stock.lot', string='Del Catálogo',
        domain="[('is_gem_vault', '=', True), ('gem_state', 'in', ('available', 'memo')), "
               "('company_id', '=', company_id)]",
        help='Piedra o joya del Catálogo: búscala por folio o certificado.')
    gem_image = fields.Binary(related='gem_lot_id.gem_image', string='Foto')

    @api.onchange('gem_lot_id')
    def _onchange_gem_lot_id(self):
        lot = self.gem_lot_id
        if lot:
            info = lot.sudo()
            self.product_id = lot.product_id
            self.name = info.get_vault_line_description()
            self.price_unit = info._get_effective_sale_price()
            if lot.gem_kind != 'melee':
                self.quantity = 1.0

    @api.onchange('product_id')
    def _onchange_product(self):
        # Con pieza del Catálogo, la descripción y el precio son los de la pieza, no los del producto maestro.
        if self.gem_lot_id and self.product_id == self.gem_lot_id.product_id:
            return
        if self.gem_lot_id:
            self.gem_lot_id = False
        return super()._onchange_product()

    def _order_line_vals(self):
        if self.gem_lot_id and self.product_id != self.gem_lot_id.product_id:
            self.product_id = self.gem_lot_id.product_id
        vals = super()._order_line_vals()
        if self.gem_lot_id:
            vals.update({'gem_lot_id': self.gem_lot_id.id, 'product_id': self.gem_lot_id.product_id.id})
            if self.gem_lot_id.gem_kind != 'melee':
                vals['product_uom_qty'] = 1.0
        return vals


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    cd_can_go_workshop = fields.Boolean(compute='_compute_cd_can_go_workshop')

    @api.depends('state', 'desk_order_type', 'company_id', 'picking_ids.state', 'invoice_ids.state')
    def _compute_cd_can_go_workshop(self):
        for order in self:
            order.cd_can_go_workshop = bool(
                order.state == 'sale' and order.desk_order_type == 'inventory'
                and order.company_id.workshop_quote_enabled and self.env.user._sales_vault_on(order.company_id)
                and not order.sudo().picking_ids.filtered(lambda p: p.state == 'done')
                and not order.sudo().invoice_ids.filtered(lambda m: m.state == 'posted'))

    def _cd_reserve_vault_lots(self):
        """Aparta para esta venta las piezas únicas del Catálogo de sus renglones (como hace el Catálogo al vender)."""
        for order in self.sudo():
            for lot in order.order_line.gem_lot_id.filtered(lambda l: l.gem_kind != 'melee'):
                if lot.gem_reserved_sale_id == order and lot.gem_state == 'reserved':
                    continue
                if lot.gem_state == 'sold':
                    raise UserError(_('La pieza %s ya se vendió.', lot.name))
                if lot.gem_reserved_sale_id and lot.gem_state in ('reserved', 'hold'):
                    raise UserError(_('La pieza %(lot)s está apartada en %(order)s.', lot=lot.name,
                                      order=lot.gem_reserved_sale_id.name))
                if lot.gem_state not in SELLABLE:
                    raise UserError(_('La pieza %(lot)s no está disponible (%(state)s).', lot=lot.name,
                                      state=dict(lot._fields['gem_state'].selection).get(lot.gem_state)))
                lot.write({'gem_state': 'reserved', 'gem_reserved_sale_id': order.id})

    def action_desk_convert_to_sale(self):
        res = super().action_desk_convert_to_sale()
        # Cotización de Taller convertida en venta: sus piedras quedan apartadas aunque falte el precio de Taller.
        for order in self.filtered(lambda o: o.desk_order_type in WORKSHOP_TYPES and o.state in ('draft', 'sent')):
            if self.env.user._sales_vault_on(order.company_id):
                order._cd_reserve_vault_lots()
        return res

    def action_cd_go_workshop(self):
        """Venta de Inventario que al final se monta en una pieza: pasa a Fabricación sin soltar sus piezas.
        Los pagos se quedan. Solo mientras no se haya entregado ni facturado nada."""
        self.ensure_one()
        if not self.cd_can_go_workshop:
            raise UserError(_('%s ya no se puede llevar a Taller: solo ventas de Inventario que no se han entregado '
                              'ni facturado.', self.name))
        scope = self.env['res.users']._desk_seller_scope()
        if scope is not None and self.user_id not in scope:
            raise UserError(_('Solo la vendedora de %s o la gerente pueden llevarla a Taller.', self.name))
        order = self.sudo()
        lots = order.order_line.gem_lot_id.filtered(
            lambda l: l.gem_kind != 'melee' and l.gem_reserved_sale_id == order)
        order.with_context(disable_cancel_warning=True)._action_cancel()  # el Catálogo suelta las piezas…
        order.action_draft()
        order.write({'desk_order_type': 'fabrication', 'desk_direct_sale': True})
        for lot in lots:  # …y aquí se vuelven a apartar para la misma venta.
            if lot.gem_state in SELLABLE and not lot.gem_reserved_sale_id:
                lot.write({'gem_state': 'reserved', 'gem_reserved_sale_id': order.id})
                lot.message_post(body=_('Sigue apartada para %s: la venta pasó a Taller.', order.name))
        order.message_post(body=_('Se llevó a Taller: la venta de Inventario pasa a Fabricación. Las piezas siguen '
                                  'apartadas y los pagos se quedan.'), subtype_xmlid='mail.mt_note')
        order._desk_refresh_stage()
        return self._open_fabrication_wizard('fabrication')


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    cd_gem_image = fields.Binary(related='gem_lot_id.gem_image', string='Foto de la pieza')
    cd_vault_label = fields.Char(string='Pieza del Catálogo', compute='_compute_cd_vault_label')

    @api.depends('gem_lot_id', 'name')
    def _compute_cd_vault_label(self):
        """Lo que identifica la pieza en la tarjeta «Piezas»: folio, forma, quilates, color, claridad y certificado."""
        for line in self:
            lot = line.gem_lot_id.sudo()
            if not lot:
                line.cd_vault_label = False
                continue
            shape = dict(lot._fields['gem_shape'].selection).get(lot.gem_shape) if lot.gem_shape else False
            # El laboratorio trae GIA por omisión: solo cuenta si hay número de certificado.
            cert = lot.gem_cert_number and ' '.join(filter(None, [
                lot.gem_lab if lot.gem_lab not in (False, 'NONE') else '', lot.gem_cert_number]))
            parts = [lot.name, shape, lot.gem_carat and '%.2f ct' % lot.gem_carat,
                     lot.gem_color and _('Color %s', lot.gem_color),
                     lot.gem_clarity and _('Claridad %s', lot.gem_clarity), cert]
            label = ' · '.join(str(p) for p in parts if p)
            if label == lot.name:  # joyas: lo que diga su descripción después del producto
                extra = (line.name or '').split('\n', 1)[1:]
                label = ' · '.join([lot.name] + [x.strip() for x in extra if x.strip()])
            line.cd_vault_label = label


class WorkshopFabricationWizard(models.TransientModel):
    _inherit = 'workshop.fabrication.wizard'

    cd_stone_line_id = fields.Many2one('sale.order.line', compute='_compute_cd_stone_line_id')
    cd_stone_label = fields.Char(related='cd_stone_line_id.cd_vault_label', string='Piedra del pedido')

    @api.depends('order_id', 'kind')
    def _compute_cd_stone_line_id(self):
        """La piedra principal del pedido: la primera pieza única del Catálogo (diamante o gema, no melee ni joya)."""
        for wizard in self:
            line = self.env['sale.order.line']
            if wizard.kind == 'fabrication' and wizard.order_id and \
                    self.env.user._sales_vault_on(wizard.order_id.company_id):
                line = wizard.order_id.order_line.filtered(
                    lambda l: l.gem_lot_id and l.gem_lot_id.sudo().gem_kind not in ('melee', 'jewelry'))[:1]
            wizard.cd_stone_line_id = line

    @api.depends('product_tmpl_id')
    def _compute_line_ids(self):
        super()._compute_line_ids()
        for wizard in self:
            lot = wizard.cd_stone_line_id.gem_lot_id.sudo()
            if lot:
                wizard._cd_prefill_stone(lot)

    def _cd_prefill_stone(self, lot):
        """Corte, quilates y número de serie salen de la piedra del Catálogo (se pueden cambiar)."""
        cert = lot.gem_cert_number
        lab = lot.gem_lab if lot.gem_lab not in (False, 'NONE') else ''
        for line in self.line_ids:
            # La piedra del pedido es el diamante 1: no se copia al 2 ni al 3.
            if stone_slot(line.attribute_line_id.attribute_id.name)[0] > 1:
                continue
            name = (line.attribute_line_id.attribute_id.name or '').strip().lower()
            values = line.attribute_line_id.product_template_value_ids.filtered('ptav_active')
            by_name = {(v.name or '').strip().lower(): v for v in values}
            if name.startswith('cortes diamante') and lot.gem_shape:
                value = by_name.get(lot.gem_shape.lower())
                other = by_name.get('other') or by_name.get('otro')
                if value:
                    line.value_id = value
                elif other:
                    line.update({'value_id': other.id, 'custom_value': lot.gem_shape})
            elif name.startswith('tamaño de diamante') and lot.gem_carat:
                custom = values.filtered('is_custom')[:1]
                if custom:
                    line.update({'value_id': custom.id, 'custom_value': '%.2f' % lot.gem_carat})
            elif name.startswith('número de serie'):
                if cert and lab == 'GIA':
                    key, text = 'gia', cert
                elif lot.gem_kind == 'diamond_lab':
                    key, text = 'lg', ' '.join(filter(None, [lab, cert])) if cert else lot.name
                elif cert:
                    key, text = 'otro', ' '.join(filter(None, [lab, cert]))
                else:
                    continue
                value = by_name.get(key)
                if value:
                    line.update({'value_id': value.id, 'custom_value': text if value.is_custom else False})
