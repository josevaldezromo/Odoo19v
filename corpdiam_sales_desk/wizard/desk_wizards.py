# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, fields, models
from odoo.exceptions import UserError

from ..models.payment import METHODS


class SalesDeskDelivery(models.TransientModel):
    """La vendedora entregó la venta (stock o pedido): comprobante y, si cobró, el pago para que lo confirme Finanzas."""
    _name = 'sales.desk.delivery'
    _description = 'Entrega de la venta'

    order_id = fields.Many2one('sale.order', required=True, readonly=True)
    currency_id = fields.Many2one(related='order_id.currency_id')
    balance = fields.Monetary(related='order_id.desk_balance', string='Saldo')
    delivered_date = fields.Date(string='Fecha de entrega', required=True, default=fields.Date.context_today)
    proof = fields.Binary(string='Comprobante de entrega (foto o PDF)', required=True)
    proof_name = fields.Char()
    pay_amount = fields.Monetary(string='Cobré al entregar')
    pay_method = fields.Selection(METHODS, string='Forma de pago', default='cash')
    pay_proof = fields.Binary(string='Comprobante del pago')
    pay_proof_name = fields.Char()

    def action_confirm(self):
        self.ensure_one()
        if self.pay_amount and not self.pay_proof:
            raise UserError(_('Sube el comprobante del pago que cobraste.'))
        if self.pay_amount:
            self.env['sales.desk.payment'].create({
                'order_id': self.order_id.id, 'amount': self.pay_amount, 'method': self.pay_method,
                'proof': self.pay_proof, 'proof_name': self.pay_proof_name or _('liquidación'),
                'note': _('Liquidación al entregar')})
        self.order_id._desk_deliver({'desk_delivered_date': self.delivered_date, 'desk_delivery_proof': self.proof,
                                     'desk_delivery_proof_name': self.proof_name or _('entrega')})
        return {'type': 'ir.actions.act_window_close'}


class SalesDeskPaymentReject(models.TransientModel):
    _name = 'sales.desk.payment.reject'
    _description = 'Rechazar pago'

    payment_ids = fields.Many2many('sales.desk.payment', string='Pagos', readonly=True)
    reason = fields.Char(string='Motivo', required=True, help='La vendedora lo ve en su venta.')

    def action_reject(self):
        self.ensure_one()
        self.payment_ids._reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
