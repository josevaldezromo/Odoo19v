# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .payment import GROUP_CONFIRM

ORDER_TYPES = [
    ('inventory', 'Inventario'),
    ('purchase', 'Pedido'),
    ('fabrication', 'Fabricación'),
    ('service', 'Servicio o mantenimiento'),
    ('followup', 'Seguimiento'),  # TODO: ruta por definir con Ventas; por ahora solo registro.
]
WORKSHOP_TYPES = ('fabrication', 'service')
STAGES = [
    ('quote', 'Cotización'),
    ('new', 'Venta nueva'),
    ('payment', 'Pago por confirmar'),
    ('released', 'Pago liberado'),
    ('in_transit', 'Pieza solicitada o en camino'),
    ('ready', 'Listo para entrega'),
    ('delivered', 'Entregado'),
]
# Avisos a la vendedora (campanita) al llegar a estas etapas.
NOTIFY_STAGES = {
    'released': 'Pago liberado: tu venta ya se mandó a %(route)s.',
    'ready': 'Listo para entrega: la pieza de %(client)s ya se puede entregar.',
    'delivered': 'Entregada: %(client)s ya tiene su pieza.',
}
# Compuertas de Finanzas que ya existen (automatizaciones de Studio en producción): si están, confirmar pagos aquí
# las abre igual que una autorización de Finanzas (un solo candado). Estos campos no se renombran ni se borran.
# Hay dos versiones de la compuerta: la de Studio (lab y producción actual) y el módulo corpdiam_finance_gates de
# Raymundo (staging). Se abre la que exista, y solo si la empresa tiene encendido «Confirmar pagos autoriza en Finanzas».
PURCHASE_OK_FIELDS = ('x_studio_compra_autorizada', 'finance_purchase_authorized')
DELIVERY_OK_FIELDS = ('x_studio_entrega_autorizada', 'finance_delivery_authorized')
DELIVER_TODO = 'Entregar a la clienta'
ROUTE_LABELS = {'inventory': 'Almacén (stock)', 'purchase': 'Compras', 'fabrication': 'Taller',
                'service': 'Taller', 'followup': 'seguimiento'}


def desk_schedule_activity(records):
    """El «Tarea / Reunión» de HubSpot: el programador de actividades de Odoo sobre el registro."""
    records.ensure_one()
    return {'type': 'ir.actions.act_window', 'name': _('Programar actividad'), 'res_model': 'mail.activity.schedule',
            'view_mode': 'form', 'target': 'new',
            'context': {'active_model': records._name, 'active_ids': records.ids, 'active_id': records.id}}


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    desk_enabled = fields.Boolean(related='company_id.desk_enabled')
    desk_order_type = fields.Selection(ORDER_TYPES, string='Tipo de pedido', tracking=True,
                                       help='Decide la ruta: Inventario (stock), Pedido (Compras), Fabricación o Servicio '
                                            '(Taller). Seguimiento: solo registro por ahora.')
    desk_sale_type_id = fields.Many2one('crm.mkt.option', string='Tipo de venta', domain=[('kind', '=', 'sale_type')],
                                        tracking=True)
    desk_piece_id = fields.Many2one('crm.mkt.option', string='Pieza de interés o servicio',
                                    domain=[('kind', '=', 'piece')], tracking=True)
    desk_folio_id = fields.Many2one('folio.folio', string='Número de folio', copy=False, tracking=True,
                                    help='Folio de la pieza de stock o folio operativo. Si la venta va a Taller, sus '
                                         'folios salen solos en la tarjeta «Folios».')
    desk_extra_folio = fields.Char(string='Folio adicional')
    desk_karat = fields.Selection([('10k', '10 k'), ('14k', '14 k'), ('18k', '18 k'), ('silver', 'Plata'),
                                   ('platinum', 'Platino'), ('na', 'N/A')], string='Kilataje')
    desk_metal_color = fields.Selection([('yellow', 'Amarillo'), ('white', 'Blanco'), ('rose', 'Rosa'),
                                         ('two_tone', 'Dos tonos'), ('na', 'N/A')], string='Metal o color de oro')
    desk_finger_size = fields.Char(string='Número de dedo')
    desk_folios_label = fields.Text(string='Folios', compute='_compute_desk_folios')
    desk_maker = fields.Char(string='Fabricante', compute='_compute_desk_folios',
                             help='El taller que fabrica (sale del folio de Taller).')
    desk_offer_description = fields.Char(string='Descripción de la oferta',
                                         help='Como en HubSpot (por ejemplo «T2070.82»).')  # TODO: confirmar qué es
    desk_direct_sale = fields.Boolean(
        string='Venta directa', copy=False,
        help='Se registró como venta («Vender» o «Convertir en venta»). Sin esto, mientras no se confirme ni tenga '
             'pagos, es una cotización.')
    desk_title = fields.Char(string='Negocio', compute='_compute_desk_title')
    desk_stage = fields.Selection(STAGES, string='Etapa', readonly=True, copy=False, tracking=True, index=True,
                                  group_expand='_read_group_desk_stage',
                                  help='Se mueve sola: pagos confirmados, Compras, Taller, Valeria y la entrega.')
    desk_payment_ids = fields.One2many('sales.desk.payment', 'order_id', string='Pagos')
    desk_partner_phone = fields.Char(related='partner_id.phone', string='Teléfono')
    desk_partner_email = fields.Char(related='partner_id.email', string='Correo')
    desk_payment_count = fields.Integer(string='Pagos', compute='_compute_desk_payment_count')
    desk_line_count = fields.Integer(string='Piezas', compute='_compute_desk_payment_count')
    desk_paid_confirmed = fields.Monetary(string='Pagado (confirmado)', compute='_compute_desk_paid')
    desk_paid_pending = fields.Monetary(string='Por confirmar', compute='_compute_desk_paid')
    desk_paid_percent = fields.Float(string='% pagado', compute='_compute_desk_paid')
    desk_balance = fields.Monetary(string='Saldo', compute='_compute_desk_paid')
    desk_released_date = fields.Datetime(string='Pago liberado el', readonly=True, copy=False, tracking=True)
    desk_promise_days = fields.Integer(string='Días prometidos a la clienta',
                                       help='El tiempo comprometido empieza a contar cuando se libera el pago.')
    desk_promise_date = fields.Date(string='Fecha prometida', compute='_compute_desk_promise_date', store=True)
    desk_purchase_order_id = fields.Many2one('purchase.order', string='Solicitud de compra', readonly=True, copy=False,
                                             groups='purchase.group_purchase_user')
    desk_purchase_requested = fields.Boolean(string='Pedido a Compras', readonly=True, copy=False)
    desk_delivered_date = fields.Date(string='Entregado el', readonly=True, copy=False)
    desk_delivered_by_id = fields.Many2one('res.users', string='Entregó', readonly=True, copy=False)
    desk_delivery_proof = fields.Binary(string='Comprobante de entrega', attachment=True, readonly=True, copy=False)
    desk_delivery_proof_name = fields.Char(readonly=True, copy=False)
    desk_can_deliver = fields.Boolean(compute='_compute_desk_can_deliver')
    desk_month = fields.Char(string='Mes', compute='_compute_desk_month', store=True)

    def _read_group_desk_stage(self, values, domain):
        return [key for key, _label in STAGES]

    @api.depends('partner_id', 'desk_piece_id')
    def _compute_desk_title(self):
        for order in self:
            order.desk_title = ' - '.join(filter(None, [order.partner_id.name, order.desk_piece_id.name]))

    @api.depends('date_order')
    def _compute_desk_month(self):
        for order in self:
            order.desk_month = order.date_order.strftime('%Y-%m') if order.date_order else False

    @api.depends('desk_payment_ids.state', 'desk_payment_ids.amount', 'amount_total')
    def _compute_desk_paid(self):
        for order in self:
            payments = order.sudo().desk_payment_ids
            confirmed = sum(payments.filtered(lambda p: p.state == 'confirmed').mapped('amount'))
            order.desk_paid_confirmed = confirmed
            order.desk_paid_pending = sum(payments.filtered(lambda p: p.state == 'pending').mapped('amount'))
            order.desk_paid_percent = (confirmed * 100 / order.amount_total) if order.amount_total else 0.0
            order.desk_balance = order.amount_total - confirmed

    @api.depends('desk_folio_id', 'workshop_request_ids.folio_id')
    def _compute_desk_folios(self):
        for order in self:
            # Con sudo: los folios de Taller pueden ser de otra empresa; la vendedora solo ve el texto.
            folios = (order.sudo().desk_folio_id | order.sudo().workshop_request_ids.folio_id)
            order.desk_folios_label = '\n'.join(
                ' · '.join(filter(None, [f.code, f.stage_id.name, f.workshop_id.name])) for f in folios) or False
            order.desk_maker = ', '.join(dict.fromkeys(folios.workshop_id.mapped('name'))) or False

    @api.depends('desk_payment_ids', 'order_line')
    def _compute_desk_payment_count(self):
        for order in self:
            order.desk_payment_count = len(order.desk_payment_ids)
            order.desk_line_count = len(order.order_line.filtered(lambda l: not l.display_type))

    @api.depends('desk_released_date', 'desk_promise_days')
    def _compute_desk_promise_date(self):
        for order in self:
            order.desk_promise_date = (order.desk_released_date.date() + timedelta(days=order.desk_promise_days)
                                       if order.desk_released_date and order.desk_promise_days else False)

    @api.depends_context('uid')
    @api.depends('desk_stage', 'user_id')
    def _compute_desk_can_deliver(self):
        manager = self.env.user.has_group('sales_team.group_sale_manager')
        scope = self.env['res.users']._desk_seller_scope()
        for order in self:
            mine = manager or scope is None or order.user_id in scope
            order.desk_can_deliver = mine and order.desk_stage == 'ready' and order._desk_stock_pickings()

    # ------------------------------------------------------------------ etapa
    def _desk_is_released(self):
        self.ensure_one()
        return bool(self.desk_released_date) or (self.state == 'sale' and not self.amount_total)

    def _desk_stock_pickings(self):
        self.ensure_one()
        return self.sudo().picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing' and p.state != 'cancel')

    def _desk_workshop_requests(self):
        self.ensure_one()
        return self.sudo().workshop_request_ids.filtered(lambda r: r.state not in ('lost', 'cancel'))

    def _desk_stage_value(self):
        """La etapa sale de los hechos (pagos, compras, Taller, Valeria, entregas), no se escribe a mano."""
        self.ensure_one()
        order = self.sudo()
        if not order.company_id.desk_enabled or order.state == 'cancel':
            return order.desk_stage
        if order.state in ('draft', 'sent') and not order.desk_direct_sale and not order.desk_payment_ids:
            return 'quote'
        pickings = order._desk_stock_pickings()
        requests = order._desk_workshop_requests()
        delivered_states = ('delivered', 'envelope_back')
        pieces_delivered = (not pickings or all(p.state == 'done' for p in pickings)) and \
            (not requests or all(r.handoff_state in delivered_states for r in requests))
        if order.desk_delivered_date or (order.state == 'sale' and (pickings or requests) and pieces_delivered):
            return 'delivered'
        if not order._desk_is_released():
            return 'payment' if order.desk_payment_ids.filtered(lambda p: p.state == 'pending') else 'new'
        pieces_ready = (not pickings or all(p.state in ('assigned', 'done') for p in pickings)) and \
            (not requests or all(r.handoff_state in ('ready',) + delivered_states for r in requests))
        if (pickings or requests) and pieces_ready:
            return 'ready'
        if pickings or requests or order.desk_purchase_requested:
            return 'in_transit'
        return 'released'

    def _desk_active(self):
        """«Mis ventas» encendido en la empresa de la venta y, si está en piloto, la vendedora está en el piloto
        (las ventas de las demás siguen como antes: sin etapas ni avisos)."""
        self.ensure_one()
        if not self.company_id.desk_enabled:
            return False
        if not self.user_id:
            return self.env['corpdiam.feature']._is_on('sales_desk', self.company_id)
        return self.user_id._corpdiam_feature_on('sales_desk', self.company_id)

    def _desk_refresh_stage(self):
        for order in self.sudo().filtered(lambda o: o._desk_active()):
            new = order._desk_stage_value()
            if new and new != order.desk_stage:
                order.desk_stage = new
                order._desk_notify_stage(new)

    def _desk_notify_stage(self, stage):
        self.ensure_one()
        text = NOTIFY_STAGES.get(stage)
        if not text or not self.user_id:
            return
        body = Markup('<b>%s</b>') % (text % {'route': ROUTE_LABELS.get(self.desk_order_type, _('su área')),
                                             'client': self.partner_id.name})
        self.sudo().message_post(body=body, partner_ids=(self.user_id.partner_id - self.env.user.partner_id).ids,
                                 subtype_xmlid='mail.mt_note')
        # «Listo para entrega» también queda en sus pendientes (y se marca hecho al entregar).
        if stage == 'ready':
            self.sudo().activity_schedule('mail.mail_activity_data_todo', user_id=self.user_id.id,
                                          summary=DELIVER_TODO, note=body)
        elif stage == 'delivered':
            self.sudo().activity_ids.filtered(lambda a: a.summary == DELIVER_TODO).action_feedback(
                feedback=_('Entregada.'))

    @api.model
    def _cron_desk_refresh_stages(self):
        """Respaldo: por si una reserva o una recepción cambió sin pasar por los avisos."""
        self.search([('desk_stage', 'not in', (False, 'delivered')), ('state', '!=', 'cancel')])._desk_refresh_stage()
        return True

    @api.model_create_multi
    def create(self, vals_list):
        # Toda orden de una empresa con «Mis ventas» entra al tablero (aunque la haga una gerente desde Ventas).
        orders = super().create(vals_list)
        orders._desk_refresh_stage()
        return orders

    def action_confirm(self):
        res = super().action_confirm()
        self._desk_refresh_stage()
        return res

    def _action_cancel(self):
        res = super()._action_cancel()
        self._desk_refresh_stage()
        return res

    # ------------------------------------------------------------------ pagos
    def _desk_confirmers(self):
        self.ensure_one()
        group = self.env.ref(GROUP_CONFIRM)
        return group.sudo().user_ids.filtered(lambda u: u.active and not u.share and self.company_id in u.company_ids)

    def _desk_notify_confirmers(self, payments):
        """Llega a la campanita de Finanzas; la confirmación es en «Pagos por confirmar» (varios de un jalón)."""
        for order in self.sudo():
            mine = payments.filtered(lambda p: p.order_id == order)
            if not mine:
                continue
            partners = order._desk_confirmers().partner_id - self.env.user.partner_id
            body = Markup('<b>%s</b> %s · %s') % (_('Pago por confirmar:'), order.name,
                                                   ', '.join(order.currency_id.format(p.amount) for p in mine))
            order.message_post(body=body, partner_ids=partners.ids, subtype_xmlid='mail.mt_note')
        self._desk_refresh_stage()

    def _desk_after_payment_confirmed(self, payments):
        self.ensure_one()
        order = self.sudo()
        order.invalidate_recordset(['desk_paid_confirmed', 'desk_paid_percent', 'desk_paid_pending', 'desk_balance'])
        if not order.desk_released_date and order.state in ('draft', 'sent', 'sale') and order.amount_total \
                and order.desk_paid_percent + 1e-6 >= order.company_id.desk_release_percent:
            order._desk_release()
        if order.company_id.desk_finance_gate_sync:
            order._desk_sync_finance_gates()
        order._desk_refresh_stage()

    def _desk_sync_finance_gates(self):
        """Mismas reglas que la compuerta de Finanzas: compra con el % de la empresa (70); entrega con ese % si es de
        stock y con el 100 % si la pieza se compra o se fabrica."""
        self.ensure_one()
        order = self.sudo()
        percent = order.desk_paid_percent + 1e-6
        threshold = order.company_id.desk_release_percent
        vals = {}
        delivery_ok = percent >= 100 or (percent >= threshold and order.desk_order_type == 'inventory')
        for names, ok in ((PURCHASE_OK_FIELDS, percent >= threshold), (DELIVERY_OK_FIELDS, delivery_ok)):
            for name in names:
                if ok and name in order._fields and not order[name]:
                    vals[name] = True
        if vals:
            order.write(vals)
            what = ' y '.join(filter(None, [_('la compra') if set(vals) & set(PURCHASE_OK_FIELDS) else '',
                                            _('la entrega') if set(vals) & set(DELIVERY_OK_FIELDS) else '']))
            order.message_post(body=_('Finanzas autorizó %(what)s al confirmar pagos (%(pct).0f%% pagado, confirmó %(user)s).',
                                      what=what, pct=order.desk_paid_percent, user=self.env.user.name),
                               subtype_xmlid='mail.mt_note')

    def _desk_release(self):
        """Pago liberado: corre el tiempo prometido y la venta se va sola al área que le toca."""
        self.ensure_one()
        order = self.sudo()
        order.desk_released_date = fields.Datetime.now()
        if order.state in ('draft', 'sent') and order.desk_order_type not in WORKSHOP_TYPES:
            order.with_context(skip_price_validity=True).action_confirm()
        if order.desk_order_type == 'inventory':
            moves = order._desk_stock_pickings().move_ids.filtered(
                lambda m: m.state in ('confirmed', 'partially_available', 'waiting'))
            if moves:
                moves._action_assign()
        elif order.desk_order_type == 'purchase':
            order._desk_request_purchase()

    def _desk_request_purchase(self):
        """Pedido: solicitud de compra (borrador) para Compras (Andrea). La vendedora no ve Compras."""
        self.ensure_one()
        order = self.sudo()
        company = order.company_id
        lines = order.order_line.filtered(lambda l: not l.display_type and l.product_id and l.product_id.type != 'service')
        buyer = company.desk_purchase_user_id
        purchase = self.env['purchase.order']
        if lines and company.desk_purchase_partner_id:
            purchase = self.env['purchase.order'].sudo().with_company(company).create({
                'partner_id': company.desk_purchase_partner_id.id, 'company_id': company.id, 'origin': order.name,
                'user_id': buyer.id or False,
                'order_line': [Command.create({'product_id': line.product_id.id, 'product_qty': line.product_uom_qty,
                                               'name': line.name}) for line in lines],
            })
            order.desk_purchase_order_id = purchase
        order.desk_purchase_requested = True
        note = _('Pedido de la clienta %(client)s (venta %(order)s, vendedora %(seller)s): compra la pieza.%(extra)s',
                 client=order.partner_id.name, order=order.name, seller=order.user_id.name or '-',
                 extra=(' ' + _('Solicitud %s en borrador.', purchase.name)) if purchase else
                 (' ' + _('Configura el proveedor por omisión en Ajustes para que nazca la solicitud.')))
        if buyer:
            (purchase or order).activity_schedule('mail.mail_activity_data_todo', user_id=buyer.id,
                                                  summary=_('Comprar pedido %s', order.name), note=note)
        return purchase

    # ------------------------------------------------------------------ entrega (stock y pedidos)
    def action_desk_deliver(self):
        self.ensure_one()
        if not self.desk_can_deliver:
            raise UserError(_('La venta %s todavía no está «Listo para entrega».', self.name))
        return {'type': 'ir.actions.act_window', 'name': _('Entregar a la clienta · %s', self.name),
                'res_model': 'sales.desk.delivery', 'view_mode': 'form', 'target': 'new',
                'context': {'default_order_id': self.id}}

    def _desk_deliver(self, vals):
        self.ensure_one()
        if not self.desk_can_deliver:
            raise UserError(_('La venta %s todavía no está «Listo para entrega».', self.name))
        if not vals.get('desk_delivery_proof'):
            raise UserError(_('Sube el comprobante de la entrega (foto o PDF).'))
        order = self.sudo()
        for picking in order._desk_stock_pickings().filtered(lambda p: p.state == 'assigned'):
            for move in picking.move_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
                move.quantity = move.product_uom_qty
                move.picked = True
            picking.with_context(skip_sms=True, cancel_backorder=True, skip_backorder=True).button_validate()
        order.write(dict(vals, desk_delivered_date=vals.get('desk_delivered_date') or fields.Date.context_today(self),
                         desk_delivered_by_id=self.env.uid))
        order._desk_refresh_stage()

    # ------------------------------------------------------------------ cotización → venta
    def action_desk_convert_to_sale(self):
        """La cotización pasa a venta: se confirma (si no es de Taller, que se confirma al aceptar su cotización) y se
        pide el pago con comprobante. La vigencia del precio aplica igual que en Ventas."""
        self.ensure_one()
        if self.state not in ('draft', 'sent'):
            raise UserError(_('%s ya es una venta.', self.name))
        self.sudo().desk_direct_sale = True
        if self.desk_order_type not in WORKSHOP_TYPES:
            self.action_confirm()
        self._desk_refresh_stage()
        return self.action_desk_add_payment()

    def action_desk_send_quote(self):
        self.ensure_one()
        return self.action_quotation_send()

    def action_desk_open(self):
        """Abre la venta en la ficha estilo HubSpot (desde las tarjetas de la clienta)."""
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': self.id, 'view_mode': 'form',
                'views': [(self.env.ref('corpdiam_sales_desk.sale_order_view_form_desk').id, 'form')]}

    def action_desk_schedule_activity(self):
        return desk_schedule_activity(self)

    def action_desk_add_payment(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Registrar pago · %s', self.name),
                'res_model': 'sales.desk.payment', 'view_mode': 'form', 'target': 'new',
                'views': [(self.env.ref('corpdiam_sales_desk.sales_desk_payment_view_form_quick').id, 'form')],
                'context': {'default_order_id': self.id, 'default_amount': max(self.desk_balance, 0)}}


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _action_done(self):
        res = super()._action_done()
        self.sale_id._desk_refresh_stage()
        return res

    def action_assign(self):
        res = super().action_assign()
        self.sale_id._desk_refresh_stage()
        return res


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    def action_desk_open_piece(self):
        """Desde la venta: la ficha de la pieza como en «Mis piezas» (avance, fotos y «Pedir reentrada»)."""
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form',
                'views': [(self.env.ref('corpdiam_workshop_quote.workshop_quote_request_view_form_seller').id, 'form')]}

    def write(self, vals):
        res = super().write(vals)
        if {'handoff_state', 'state'} & set(vals):
            self.sale_order_id._desk_refresh_stage()
        return res


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    desk_sale_order_ids = fields.One2many('sale.order', 'desk_purchase_order_id', string='Venta del pedido')
