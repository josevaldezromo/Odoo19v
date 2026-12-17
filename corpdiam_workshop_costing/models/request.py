# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_amount

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    costing_date = fields.Datetime(string='Costeo calculado el', readonly=True, copy=False, groups=GROUP_PRICE)
    costing_by = fields.Many2one('res.users', string='Calculó el costeo', readonly=True, copy=False, groups=GROUP_PRICE)
    costing_summary = fields.Html(string='Costeo', compute='_compute_costing', sanitize=False, groups=GROUP_PRICE)
    costing_total = fields.Monetary(string='Total del costeo', compute='_compute_costing', groups=GROUP_PRICE)
    costing_difference = fields.Monetary(string='Contra lo cotizado', compute='_compute_costing', groups=GROUP_PRICE)
    costing_enabled = fields.Boolean(compute='_compute_costing_enabled')
    # Lo que más se reajusta en el costeo: se cambia aquí y se actualiza solo en la venta de Taller.
    costing_labor = fields.Monetary(string='Mano de obra (costeo)', copy=False, groups=GROUP_PRICE,
                                    help='Precio de «Costos-Mano de Obra» en la venta de Taller.')
    costing_profit = fields.Monetary(string='Utilidad (costeo)', copy=False, groups=GROUP_PRICE,
                                     help='Precio del concepto de utilidad en la venta de Taller.')
    costing_profit_percent = fields.Float(string='Utilidad sobre el costo', compute='_compute_costing',
                                          digits=(5, 1), groups=GROUP_PRICE)

    def _compute_costing_enabled(self):
        taller = self.env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)
        for request in self:
            request.costing_enabled = bool(taller.workshop_costing_enabled)

    @api.depends('workshop_order_id.order_line.price_subtotal', 'costing_date', 'workshop_price', 'costing_labor',
                 'costing_profit')
    def _compute_costing(self):
        for request in self:
            order = request.sudo().workshop_order_id
            lines = order.order_line.filtered(lambda l: not l.display_type and (l.workshop_cost_rule_id or l.price_unit))
            request.costing_total = order.amount_untaxed if request.costing_date else 0.0
            request.costing_difference = (request.costing_total - request.workshop_price) if request.costing_date else 0.0
            profit = sum(lines.filtered(lambda l: l.workshop_cost_rule_id.price_source == 'profit').mapped('price_subtotal'))
            base = request.costing_total - profit
            request.costing_profit_percent = (profit * 100.0 / base) if request.costing_date and base else 0.0
            if not request.costing_date or not lines:
                request.costing_summary = False
                continue
            rows = Markup('').join(
                Markup('<tr><td>%s</td><td class="text-end">%s %s</td><td class="text-end">%s</td>'
                       '<td class="text-end fw-bold">%s</td></tr>') % (
                    line.product_id.display_name, '%g' % line.product_uom_qty, line.product_uom_id.name or '',
                    format_amount(self.env, line.price_unit, order.currency_id),
                    format_amount(self.env, line.price_subtotal, order.currency_id))
                for line in lines)
            request.costing_summary = Markup(
                '<table class="table table-sm o_workshop_costing"><thead><tr><th>%s</th><th class="text-end">%s</th>'
                '<th class="text-end">%s</th><th class="text-end">%s</th></tr></thead><tbody>%s</tbody>'
                '<tfoot><tr class="fs-5"><td colspan="3" class="text-end">%s</td><td class="text-end fw-bold">%s</td></tr>'
                '</tfoot></table>') % (
                _('Concepto'), _('Cantidad'), _('Precio'), _('Importe'), rows, _('Total sin impuestos'),
                escape(format_amount(self.env, order.amount_untaxed, order.currency_id)))

    # ------------------------------------------------------------------ costeo
    def _workshop_compute_costing(self, raise_errors=False):
        """Llena la venta de Taller con los «Costos-*» que aplican (reglas de la empresa Taller).
        Reemplaza solo los renglones automáticos: lo que Taller agregó a mano se queda."""
        for request in self.sudo():
            folio = request.folio_id
            order = request.workshop_order_id or request._create_workshop_order()
            if not order or order.state not in ('draft', 'sent'):
                if raise_errors:
                    raise UserError(_('La venta de Taller de %s ya está confirmada: el costeo ya no se recalcula.',
                                      request.name))
                continue
            order = order._workshop_env()
            rules = self.env['workshop.cost.rule'].sudo().search([('company_id', '=', order.company_id.id)])
            if not rules:
                if raise_errors:
                    raise UserError(_('No hay reglas de costeo para %s (Folios > Configuración > Reglas de costeo).',
                                      order.company_id.name))
                continue
            if not request.costing_labor:
                request.costing_labor = request.final_labor_cost or request.labor_cost
            if not request.costing_profit:
                request.costing_profit = request.final_profit_amount or request.profit_amount
            order.order_line.filtered('workshop_cost_rule_id').unlink()
            # La pieza queda como primer renglón (descripción), sin precio: lo cobran los costos.
            order.order_line.filtered(lambda l: l.product_id == request.sale_line_id.product_id and not l.display_type
                                      ).write({'price_unit': 0.0})
            values = list(filter(None, (rule._order_line_values(folio, request, order) for rule in rules)))
            order.write({'order_line': [fields.Command.create(vals) for vals in values]})
            request.write({'costing_date': fields.Datetime.now(), 'costing_by': self.env.user.id})
            total = format_amount(self.env, order.amount_untaxed, order.currency_id)
            body = _('Costeo de %(piece)s (folio %(code)s) en la venta de Taller %(order)s: %(total)s. '
                     'Revísalo y ajústalo en la venta antes de «Check Admin».',
                     piece=request.product_tmpl_id.name, code=folio.code, order=order.name, total=total)
            request._post_notice(body, request._workshop_partners())
        return True

    def write(self, vals):
        adjusted = {'costing_labor', 'costing_profit'} & set(vals)
        if adjusted and not self.env.su:
            if not self._is_pricer():
                raise UserError(_('El costeo solo lo ajusta Taller.'))
            if self.filtered(lambda r: r.state != 'accepted'):
                raise UserError(_('El costeo se ajusta mientras la pieza está en Taller.'))
        res = super().write(vals)
        if adjusted:
            self.filtered(lambda r: r.sudo().costing_date)._workshop_apply_adjustments()
        return res

    def _workshop_apply_adjustments(self):
        """Mano de obra y utilidad del costeo → sus renglones en la venta de Taller (si no hay, se agregan)."""
        for request in self.sudo():
            order = request.workshop_order_id
            if not order or order.state not in ('draft', 'sent'):
                raise UserError(_('La venta de Taller de %s ya está confirmada: ajusta el precio con Administración.',
                                  request.name))
            order = order._workshop_env()
            rules = self.env['workshop.cost.rule'].sudo().search([('company_id', '=', order.company_id.id),
                                                                  ('price_source', 'in', ('labor', 'profit'))])
            for rule in rules:
                price = request.costing_labor if rule.price_source == 'labor' else request.costing_profit
                line = order.order_line.filtered(lambda l: l.workshop_cost_rule_id == rule)
                if line and price:
                    line.write({'price_unit': price})
                elif line:
                    line.unlink()
                elif price > 0:
                    values = rule._order_line_values(request.folio_id, request, order)
                    if values:
                        order.write({'order_line': [fields.Command.create(values)]})
            order.message_post(body=_('Taller ajustó el costeo: mano de obra %(labor)s, utilidad %(profit)s.',
                                      labor=format_amount(self.env, request.costing_labor, order.currency_id),
                                      profit=format_amount(self.env, request.costing_profit, order.currency_id)))

    def action_compute_costing(self):
        if not self._is_pricer():
            raise UserError(_('Solo Taller calcula el costeo.'))
        if not self.env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1).workshop_costing_enabled:
            raise UserError(_('El costeo automático está apagado para Taller (Ajustes > Taller).'))
        for request in self:
            if request.state != 'accepted':
                raise UserError(_('El costeo se calcula con la pieza en Taller (%s).', request.name))
        self._workshop_compute_costing(raise_errors=True)
        return True

    def _workshop_needs_costing(self):
        """Check Admin pide el costeo (no aplica a lo que Taller no cobra)."""
        self.ensure_one()
        return not self._workshop_free_of_charge()

    # ------------------------------------------------------------------ cierre (reemplaza el costo real)
    def _workshop_close_amount(self, order):
        if self.costing_enabled and self.sudo().costing_date and order:
            return order.amount_untaxed
        return super()._workshop_close_amount(order)

    def _workshop_apply_close(self, order):
        if self.costing_enabled and self.sudo().costing_date:
            return  # los precios ya están en la venta de Taller
        return super()._workshop_apply_close(order)

    def _workshop_close_differs(self, order):
        if self.costing_enabled and self.sudo().costing_date:
            return False
        return super()._workshop_close_differs(order)


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    # ------------------------------------------------------------------ avisos de los checks
    def _workshop_notify_checks(self, done_feedback=False):
        """La pieza llegó a un check con firmantes (Check Dra, Check Admin…): cada quien que lo
        firma recibe una actividad «Firmar …» (el reloj de arriba en Odoo). Cuando la pieza deja
        ese check (firmado o regresado a Taller), la actividad se marca hecha."""
        prefix = _('Firmar «')
        for folio in self.sudo():
            current = folio._workshop_current_workorder()
            center = current.workcenter_id if current and current.station_kind == 'quality' else False
            wanted = (prefix + center.name + '»') if center and center.workshop_signer_ids else False
            open_checks = folio.activity_ids.filtered(lambda a: (a.summary or '').startswith(prefix))
            stale = open_checks.filtered(lambda a: a.summary != wanted)
            if stale:
                stale.action_feedback(feedback=done_feedback or _('La pieza ya no está en ese check.'))
            if wanted:
                have = open_checks.filtered(lambda a: a.summary == wanted).user_id
                for user in center.workshop_signer_ids - have:
                    folio.activity_schedule(
                        'mail.mail_activity_data_todo', summary=wanted, user_id=user.id,
                        date_deadline=fields.Date.context_today(folio.with_context(tz=user.tz or 'America/Mexico_City')),
                        note=_('El folio %(code)s está listo para «%(check)s». Ábrelo y pulsa «Pasa: firmar check» '
                               'o «No pasa: regresar a Taller».', code=folio.code, check=center.name))

    current_station_kind = fields.Char(compute='_compute_current_check')
    current_rework_reason = fields.Text(string='Retrabajo', compute='_compute_current_check')

    @api.depends('production_id.workorder_ids.state')
    def _compute_current_check(self):
        for folio in self:
            current = folio.sudo()._workshop_current_workorder()
            folio.current_station_kind = current.station_kind or False
            folio.current_rework_reason = current.workshop_rework_reason or False

    def action_open_costing(self):
        """Taller abre el costeo de la pieza (en su solicitud)."""
        self.ensure_one()
        self._check_station_user()
        request = self._workshop_request()
        if not request:
            raise UserError(_('El folio %s no viene de una cotización a Taller.', self.code))
        return {'type': 'ir.actions.act_window', 'res_model': 'workshop.quote.request', 'res_id': request.id,
                'view_mode': 'form', 'name': _('Costeo · %s', self.code)}

    def action_station_finish(self):
        """En un check no hay que «Empezar»: «Pasa: firmar check» firma de una vez. Antes de
        empezarla se valida quién firma (y el costeo), para no dejarla empezada si no puede."""
        self.ensure_one()
        current = self.sudo()._workshop_current_workorder()
        if current and current.station_kind == 'quality' and current.state == 'ready':
            self._check_station_user()
            current._workshop_check_finish()
            self.action_station_start()
        return super().action_station_finish()

    def action_quality_reject(self):
        """El check no pasa: la pieza regresa a una estación con el motivo."""
        self.ensure_one()
        self._check_station_user()
        current = self.sudo()._workshop_current_workorder()
        if not current or current.station_kind != 'quality':
            raise UserError(_('Solo se regresa una pieza desde un check de calidad.'))
        return {'type': 'ir.actions.act_window', 'name': _('Regresar a Taller · %s', self.code),
                'res_model': 'workshop.quality.reject.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_folio_id': self.id}}
