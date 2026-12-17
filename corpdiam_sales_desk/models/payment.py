# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

GROUP_CONFIRM = 'corpdiam_sales_desk.group_desk_payment_confirm'
METHODS = [('transfer', 'Transferencia'), ('cash', 'Efectivo'), ('card', 'Tarjeta'), ('deposit', 'Depósito'),
           ('other', 'Otro')]


class SalesDeskPayment(models.Model):
    """Un pago de la clienta con su comprobante. Solo registro: no se conecta a bancos. Finanzas (Alberto) lo
    confirma; confirmarlo ES la autorización (no hay un paso aparte)."""
    _name = 'sales.desk.payment'
    _description = 'Pago de la venta (comprobante)'
    _inherit = ['mail.thread']
    _order = 'state_sequence, date desc, id desc'

    order_id = fields.Many2one('sale.order', string='Venta', required=True, ondelete='cascade', index=True)
    partner_id = fields.Many2one(related='order_id.partner_id', string='Cliente', store=True)
    seller_id = fields.Many2one(related='order_id.user_id', string='Vendedora', store=True)
    company_id = fields.Many2one(related='order_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='order_id.currency_id')
    order_amount = fields.Monetary(related='order_id.amount_total', string='Total de la venta')
    amount = fields.Monetary(string='Monto', required=True, tracking=True)
    date = fields.Date(string='Fecha del pago', required=True, default=fields.Date.context_today)
    method = fields.Selection(METHODS, string='Forma de pago', required=True, default='transfer')
    proof = fields.Binary(string='Comprobante', attachment=True, required=True)
    proof_name = fields.Char(string='Archivo')
    note = fields.Char(string='Referencia / nota')
    state = fields.Selection([('pending', 'Por confirmar'), ('confirmed', 'Confirmado'), ('rejected', 'Rechazado')],
                             string='Estado', default='pending', required=True, readonly=True, tracking=True,
                             index=True)
    state_sequence = fields.Integer(compute='_compute_state_sequence', store=True)
    confirmed_by_id = fields.Many2one('res.users', string='Confirmó', readonly=True, copy=False)
    confirmed_date = fields.Datetime(string='Confirmado el', readonly=True, copy=False)
    reject_reason = fields.Char(string='Motivo del rechazo', readonly=True, copy=False)
    created_by_id = fields.Many2one('res.users', string='Lo subió', default=lambda self: self.env.user, readonly=True)
    order_paid_percent = fields.Float(related='order_id.desk_paid_percent', string='% pagado (confirmado)')

    @api.depends('state')
    def _compute_state_sequence(self):
        order = {'pending': 0, 'rejected': 1, 'confirmed': 2}
        for payment in self:
            payment.state_sequence = order.get(payment.state, 9)

    @api.depends('order_id', 'amount')
    def _compute_display_name(self):
        for payment in self:
            payment.display_name = '%s · %s' % (payment.order_id.name or '', payment.currency_id.format(payment.amount)
                                                if payment.currency_id else payment.amount)

    @api.model_create_multi
    def create(self, vals_list):
        payments = super().create(vals_list)
        for payment in payments:
            if payment.amount <= 0:
                raise UserError(_('El monto del pago tiene que ser mayor a cero.'))
        payments.order_id._desk_notify_confirmers(payments)
        return payments

    def write(self, vals):
        if set(vals) & {'amount', 'proof', 'date', 'method'} and self.filtered(lambda p: p.state == 'confirmed') \
                and not self.env.su:
            raise UserError(_('Un pago confirmado ya no se cambia. Si hay un error, que Finanzas lo rechace y súbelo otra vez.'))
        return super().write(vals)

    def _check_confirmer(self):
        if not (self.env.su or self.env.user.has_group(GROUP_CONFIRM)):
            raise UserError(_('Solo Finanzas (quien confirma pagos) confirma o rechaza pagos.'))

    def _check_not_own_sale(self):
        """Quien vende no confirma su propio pago."""
        own = self.filtered(lambda p: p.seller_id == self.env.user or p.created_by_id == self.env.user)
        if own and not self.env.su:
            raise UserError(_('No puedes confirmar el pago de una venta tuya (%s). Lo confirma otra persona de Finanzas.',
                              ', '.join(own.order_id.mapped('name'))))

    def action_confirm(self):
        """Confirmar = autorizar. Uno o varios de un jalón (desde la lista)."""
        self._check_confirmer()
        payments = self.filtered(lambda p: p.state == 'pending')
        payments._check_not_own_sale()
        payments.sudo().write({'state': 'confirmed', 'confirmed_by_id': self.env.uid,
                               'confirmed_date': fields.Datetime.now()})
        for order in payments.order_id:
            mine = payments.filtered(lambda p: p.order_id == order)
            order._desk_after_payment_confirmed(mine)
        return True

    def action_reject(self):
        self._check_confirmer()
        return {
            'type': 'ir.actions.act_window', 'name': _('Rechazar pago'), 'res_model': 'sales.desk.payment.reject',
            'view_mode': 'form', 'target': 'new', 'context': {'default_payment_ids': self.ids},
        }

    def _reject(self, reason):
        self._check_confirmer()
        if not (reason or '').strip():
            raise UserError(_('Escribe por qué se rechaza (la vendedora lo ve).'))
        payments = self.filtered(lambda p: p.state == 'pending')
        payments.sudo().write({'state': 'rejected', 'reject_reason': reason, 'confirmed_by_id': self.env.uid,
                               'confirmed_date': fields.Datetime.now()})
        for payment in payments:
            body = Markup('<b>%s</b> %s · %s<br/>%s') % (_('Pago rechazado:'), payment.order_id.name,
                                                          payment.currency_id.format(payment.amount), reason)
            payment.order_id.sudo().message_post(body=body, partner_ids=payment.seller_id.partner_id.ids,
                                                 subtype_xmlid='mail.mt_note')
        payments.order_id._desk_refresh_stage()
        return True
