# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

import pytz

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools.misc import format_amount, format_datetime

OPEN_STATES = ('draft', 'sent')
FALLBACK_TZ = 'America/Mexico_City'
GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
SOON_HOURS = 6


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    price_start_date = fields.Datetime(
        string='Precio calculado el', copy=False, readonly=True, default=lambda self: fields.Datetime.now(),
        help='Desde aquí corre la vigencia: al crear la cotización, al enviarla por primera vez '
             'y al actualizar precios.')
    quote_sent_date = fields.Datetime(string='Enviada el', copy=False, readonly=True)
    price_valid_until = fields.Datetime(
        string='Precio válido hasta', compute='_compute_price_valid_until', store=True, copy=False)
    price_expired = fields.Boolean(string='Precio vencido', compute='_compute_price_expired',
                                   search='_search_price_expired')
    price_expires_soon = fields.Boolean(string='Vence en 6 h', compute='_compute_price_expired',
                                        search='_search_price_expires_soon')
    price_validity_applies = fields.Boolean(compute='_compute_price_expired',
                                            search='_search_price_validity_applies')
    can_adjust_price = fields.Boolean(compute='_compute_can_adjust_price')
    price_override_by = fields.Many2one('res.users', string='Precio vencido autorizado por',
                                        copy=False, readonly=True)
    price_override_date = fields.Datetime(string='Autorizado el', copy=False, readonly=True)
    quote_legend_text = fields.Text(string='Leyenda', compute='_compute_quote_legend_text')

    # ------------------------------------------------------------------ cálculo
    @api.depends('price_start_date', 'company_id.quote_validity_hours')
    def _compute_price_valid_until(self):
        for order in self:
            hours = order.company_id.quote_validity_hours
            order.price_valid_until = (order.price_start_date + timedelta(hours=hours)
                                       if hours > 0 and order.price_start_date else False)

    def _price_validity_applies(self):
        """No aplica a pedidos creados por Odoo entre empresas (intercompañía), a empresas
        con 0 horas, ni a una cotización que todavía no tiene ninguna pieza con precio."""
        self.ensure_one()
        if self.company_id.quote_validity_hours <= 0 or not self.price_valid_until:
            return False
        if not self.order_line.filtered(lambda l: not l.display_type and l.price_unit > 0):
            return False
        if 'auto_purchase_order_id' in self._fields and self.sudo().auto_purchase_order_id:
            return False
        return True

    @api.depends_context('uid')
    @api.depends('state', 'price_valid_until', 'price_override_by', 'order_line.price_unit')
    def _compute_price_expired(self):
        now = fields.Datetime.now()
        soon = now + timedelta(hours=SOON_HOURS)
        for order in self:
            applies = order.state in OPEN_STATES and order._price_validity_applies()
            order.price_validity_applies = applies
            order.price_expired = bool(applies and order.price_valid_until < now and not order.price_override_by)
            order.price_expires_soon = bool(applies and now <= order.price_valid_until < soon)

    @api.depends_context('uid')
    def _compute_can_adjust_price(self):
        self.can_adjust_price = self.env.user.has_group(GROUP_PRICE)

    # Búsquedas (lo mismo que los cálculos de arriba, para filtrar la lista «Precios por revisar»)
    def _domain_validity_applies(self):
        domain = (Domain('state', 'in', OPEN_STATES) & Domain('price_valid_until', '!=', False)
                  & Domain('company_id.quote_validity_hours', '>', 0)
                  & Domain('order_line', 'any', [('display_type', '=', False), ('price_unit', '>', 0)]))
        if 'auto_purchase_order_id' in self._fields:
            domain &= Domain('auto_purchase_order_id', '=', False)
        return domain

    def _search_bool(self, operator, value, domain):
        if operator not in ('in', 'not in'):
            return NotImplemented
        positive = (True in value) == (operator == 'in')
        return domain if positive else ~domain

    def _search_price_validity_applies(self, operator, value):
        return self._search_bool(operator, value, self._domain_validity_applies())

    def _search_price_expired(self, operator, value):
        domain = (self._domain_validity_applies() & Domain('price_valid_until', '<', fields.Datetime.now())
                  & Domain('price_override_by', '=', False))
        return self._search_bool(operator, value, domain)

    def _search_price_expires_soon(self, operator, value):
        now = fields.Datetime.now()
        domain = (self._domain_validity_applies() & Domain('price_valid_until', '>=', now)
                  & Domain('price_valid_until', '<', now + timedelta(hours=SOON_HOURS)))
        return self._search_bool(operator, value, domain)

    def _order_tz(self):
        return self.user_id.tz or self.env.user.tz or self.company_id.partner_id.tz or FALLBACK_TZ

    def _format_valid_until(self):
        self.ensure_one()
        if not self.price_valid_until:
            return ''
        return format_datetime(self.env, self.price_valid_until, tz=self._order_tz(),
                               dt_format='dd/MM/yyyy HH:mm') + ' h'

    @api.depends('price_valid_until', 'company_id.quote_validity_legend', 'company_id.quote_validity_hours')
    def _compute_quote_legend_text(self):
        for order in self:
            legend = order.company_id.quote_validity_legend or ''
            if not legend or not order.price_valid_until:
                order.quote_legend_text = False
                continue
            order.quote_legend_text = legend.replace(
                '{horas}', str(order.company_id.quote_validity_hours)).replace(
                '{vence}', order._format_valid_until())

    def _sync_validity_date(self):
        """La fecha estándar de vencimiento de Odoo (la que usa el portal) sigue a la nuestra."""
        for order in self.filtered('price_valid_until'):
            local = pytz.utc.localize(order.price_valid_until).astimezone(pytz.timezone(order._order_tz()))
            order.validity_date = local.date()

    # ------------------------------------------------------------------ ORM
    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._sync_validity_date()
        return orders

    def write(self, vals):
        first_send = self.browse()
        if vals.get('state') == 'sent':
            first_send = self.filtered(lambda o: o.state == 'draft' and not o.quote_sent_date)
        res = super().write(vals)
        if first_send:
            now = fields.Datetime.now()
            first_send.write({'quote_sent_date': now, 'price_start_date': now})
        if 'price_start_date' in vals:
            self._sync_validity_date()
        return res

    # ------------------------------------------------------------------ candado
    def _confirmation_error_message(self):
        error = super()._confirmation_error_message()
        if error or self.env.context.get('skip_price_validity'):
            return error
        if self.price_expired:
            return _(
                'El precio de la cotización %(order)s venció el %(until)s (vigencia de %(hours)s horas '
                'por el precio del oro y del diamante).\n\n'
                'Taller debe revisarlo (Cotizaciones y precios > Precios por vencer; la cotización ya '
                'aparece ahí) y darle una vigencia nueva, o autorizar el precio vencido.',
                order=self.name, until=self._format_valid_until(), hours=self.company_id.quote_validity_hours)
        return False

    # ------------------------------------------------------------------ botones
    def _check_price_rights(self):
        if not (self.env.su or self.env.user.has_group(GROUP_PRICE)):
            raise UserError(_('Solo quien ajusta los precios (Taller o un administrador) puede '
                              'renovar o autorizar el precio de una cotización.'))

    def _check_open(self):
        if self.filtered(lambda o: o.state not in OPEN_STATES):
            raise UserError(_('Solo se recotiza una cotización que no se ha confirmado.'))

    def _restart_price_validity(self, message):
        for order in self:
            order.write({'price_start_date': fields.Datetime.now(),
                         'price_override_by': False, 'price_override_date': False})
            order.message_post(body=message % {'until': order._format_valid_until(),
                                               'user': self.env.user.name})

    def action_open_price_review(self):
        """Abre la cotización en la pantalla sencilla de «Ajustar precios»."""
        self.ensure_one()
        self._check_price_rights()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Ajustar precios'),
            'res_model': 'sale.order',
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(self.env.ref('corpdiam_sale_quote_validity.sale_order_view_form_price_review').id, 'form')],
            'target': 'current',
        }

    def action_save_reviewed_price(self):
        """Los precios escritos (o revisados) se quedan como están y empieza una vigencia nueva."""
        self._check_price_rights()
        self._check_open()
        self._restart_price_validity(_('Precios revisados por %(user)s. Nueva vigencia hasta el %(until)s.'))
        return True

    def action_renew_quote_price(self):
        """Recalcula con la lista de precios de Odoo (reemplaza los precios escritos a mano)."""
        self._check_price_rights()
        self._check_open()
        for order in self:
            order.action_update_prices()
        self._restart_price_validity(_('Precios recalculados con la lista de precios por %(user)s. '
                                       'Nueva vigencia hasta el %(until)s.'))
        return True

    def action_authorize_expired_price(self):
        self._check_price_rights()
        for order in self.filtered('price_expired'):
            order.write({'price_override_by': self.env.user.id, 'price_override_date': fields.Datetime.now()})
            order.message_post(body=_(
                'Precio vencido autorizado por %(user)s (venció el %(until)s).',
                user=self.env.user.name, until=order._format_valid_until()))
        return True


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def write(self, vals):
        """Cada cambio de precio en una cotización abierta queda en su historial."""
        if 'price_unit' not in vals:
            return super().write(vals)
        old = {line.id: line.price_unit for line in self}
        res = super().write(vals)
        changes = {}
        for line in self.filtered(lambda l: not l.display_type and l.order_id.state in OPEN_STATES):
            if line.currency_id.compare_amounts(old[line.id], line.price_unit):
                changes.setdefault(line.order_id, []).append(Markup('<li>%s: %s → <b>%s</b></li>') % (
                    line.product_id.display_name or line.name,
                    format_amount(self.env, old[line.id], line.currency_id),
                    format_amount(self.env, line.price_unit, line.currency_id)))
        for order, items in changes.items():
            order.message_post(body=Markup('%s<ul>%s</ul>') % (
                _('%s cambió precios:', self.env.user.name), Markup().join(items)))
        return res
