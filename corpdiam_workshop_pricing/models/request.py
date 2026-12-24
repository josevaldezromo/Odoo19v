# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
import secrets
from urllib.parse import quote as url_quote

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools.image import image_process
from odoo.tools.misc import format_amount

from odoo.addons.corpdiam_folio.models.image_tools import is_readable_image

from odoo.addons.corpdiam_workshop_costing.models.cost_rule import WorkshopCostRule as WorkshopCostRuleBase

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
GROUP_WASTE = 'corpdiam_workshop_pricing.group_waste_edit'
# Lo que se captura en la hoja (solo Taller, solo mientras la solicitud espera precio).
SHEET_FIELDS = {'gold_weight', 'gold_waste_percent', 'gold_price', 'price_line_ids', 'profit_fixed', 'delivery_time'}
DEFAULT_WASTE = 10.0


def workshop_company(env):
    return env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    price_sheet_enabled = fields.Boolean(compute='_compute_price_sheet_enabled')
    price_sheet_used = fields.Boolean(compute='_compute_price_sheet_enabled')
    sheet_date = fields.Date(string='Fecha', compute='_compute_sheet_texts')
    sheet_policy = fields.Text(string='Políticas de cotización', compute='_compute_sheet_texts')
    sheet_validity = fields.Text(string='Vigencia y precio del oro', compute='_compute_sheet_texts')
    share_token = fields.Char(string='Clave de la liga', copy=False, readonly=True,
                              groups='corpdiam_sale_quote_validity.group_quote_price',
                              help='La liga para WhatsApp abre el PDF solo con esta clave.')
    delivery_time = fields.Char(string='Tiempo de entrega',
                                default=lambda self: workshop_company(self.env).workshop_quote_delivery_time)

    gold_weight = fields.Float(string='Peso (g)', digits=(12, 3), groups=GROUP_PRICE)
    gold_waste_percent = fields.Float(string='Merma %', digits=(5, 2), default=DEFAULT_WASTE, groups=GROUP_PRICE)
    gold_waste_qty = fields.Float(string='Merma (g)', digits=(12, 3), compute='_compute_prices', store=True,
                                  groups=GROUP_PRICE)
    gold_price = fields.Monetary(string='Oro ($/g)', groups=GROUP_PRICE,
                                 default=lambda self: workshop_company(self.env).workshop_gold_price)
    gold_amount = fields.Monetary(string='Oro de la pieza', compute='_compute_prices', store=True, groups=GROUP_PRICE)
    price_line_ids = fields.One2many('workshop.quote.price.line', 'request_id', string='Renglones', groups=GROUP_PRICE)
    sheet_cost_total = fields.Monetary(string='Total', compute='_compute_prices', store=True, groups=GROUP_PRICE)
    profit_fixed = fields.Monetary(string='Utilidad ($)', groups=GROUP_PRICE)
    can_edit_waste = fields.Boolean(compute='_compute_can_edit_waste')
    gold_calc_text = fields.Char(string='Cuenta del oro', compute='_compute_gold_calc_text', groups=GROUP_PRICE)
    final_profit_fixed = fields.Monetary(string='Utilidad real ($)', groups=GROUP_PRICE)

    def _compute_price_sheet_enabled(self):
        enabled = bool(workshop_company(self.env).workshop_price_sheet_enabled)
        for request in self:
            request.price_sheet_enabled = enabled
            request.price_sheet_used = enabled and bool(request.sudo().price_line_ids)

    @api.depends_context('uid')
    def _compute_can_edit_waste(self):
        self.can_edit_waste = self._can_edit_waste()

    def _can_edit_waste(self):
        return self.env.su or self.env.user.has_group(GROUP_WASTE)

    @api.depends('gold_weight', 'gold_waste_percent', 'gold_waste_qty', 'gold_price', 'gold_amount', 'currency_id')
    def _compute_gold_calc_text(self):
        """La cuenta del oro a la vista: «4.100 g + 10 % de merma (0.410 g) = 4.510 g × $1,760.00 = $7,937.60»."""
        for request in self:
            if not request.gold_weight:
                request.gold_calc_text = False
                continue
            grams = request.gold_weight + request.gold_waste_qty
            request.gold_calc_text = _(
                '%(weight).3f g + %(pct)g %% de merma (%(waste).3f g) = %(grams).3f g × %(price)s = %(amount)s',
                weight=request.gold_weight, pct=request.gold_waste_percent, waste=request.gold_waste_qty,
                grams=grams, price=format_amount(self.env, request.gold_price, request.currency_id),
                amount=format_amount(self.env, request.gold_amount, request.currency_id))

    @api.depends('quoted_date')
    def _compute_sheet_texts(self):
        taller = workshop_company(self.env)
        today = fields.Date.context_today(self)
        for request in self:
            request.sheet_date = fields.Date.context_today(request, request.quoted_date) if request.quoted_date else today
            request.sheet_policy = taller.workshop_quote_policy
            request.sheet_validity = taller.workshop_quote_validity

    def _uses_sheet(self):
        self.ensure_one()
        return bool(self.price_line_ids) or bool(self.gold_weight)

    @api.depends('gold_weight', 'gold_waste_percent', 'gold_price', 'price_line_ids.amount', 'profit_fixed',
                 'final_profit_fixed')
    def _compute_prices(self):
        super()._compute_prices()
        for request in self:
            request.gold_waste_qty = request.gold_weight * (request.gold_waste_percent or 0.0) / 100.0
            request.gold_amount = (request.gold_weight + request.gold_waste_qty) * request.gold_price
            if not request._uses_sheet():
                request.sheet_cost_total = 0.0
                continue
            labor = sum(request.price_line_ids.filtered(lambda l: l.role == 'labor').mapped('amount'))
            charges = sum(request.price_line_ids.filtered(lambda l: l.role != 'labor').mapped('amount'))
            # Materiales de Taller = los renglones de material que haya + oro de la hoja + los cargos fijos.
            request.materials_total += request.gold_amount + charges
            request.sheet_cost_total = request.materials_total + labor
            request.profit_amount = request.profit_fixed
            request.workshop_price = request.sheet_cost_total + request.profit_fixed
            if request.final_profit_fixed:
                final_base = request.final_materials_total + request.final_labor_cost
                request.final_profit_amount = request.final_profit_fixed
                request.final_price = final_base + request.final_profit_fixed
                request.final_difference = request.final_price - request.workshop_price

    # ------------------------------------------------------------------ renglones precargados
    def _ensure_price_sheet(self):
        """Agrega los renglones fijos que falten, con su precio estándar (solo a lo que no tiene precio)."""
        concepts = self.env['workshop.price.concept'].sudo().search([])
        if not concepts or not workshop_company(self.env).workshop_price_sheet_enabled:
            return
        Line = self.env['workshop.quote.price.line'].sudo()
        for request in self.sudo().filtered(lambda r: r.state in ('draft', 'requested')):
            have = request.price_line_ids.concept_id
            text = ' '.join(filter(None, [request.product_tmpl_id.name, request.specs, request.notes]))
            missing = concepts - have
            if missing:
                Line.create([dict(c._line_values(text), request_id=request.id) for c in missing])

    @api.model_create_multi
    def create(self, vals_list):
        requests = super().create(vals_list)
        requests._ensure_price_sheet()
        requests.sudo()._sync_sheet()
        return requests

    def write(self, vals):
        sheet = set(vals) & SHEET_FIELDS
        if sheet and not self.env.su:
            if not self._is_pricer():
                raise UserError(_('El precio de Taller solo lo captura Taller.'))
            if self.filtered(lambda r: r.state not in ('requested', 'quoted')):
                raise UserError(_('Solo se cotiza una solicitud que está «Por cotizar» o «Cotizada».'))
        if 'gold_waste_percent' in vals and not self._can_edit_waste() \
                and not self.env.context.get('workshop_copy_base') \
                and self.filtered(lambda r: r.gold_waste_percent != vals['gold_waste_percent']):
            raise UserError(_('La merma va en %s %% y solo la cambia la Dra. (Cotiza y cambia la merma).', DEFAULT_WASTE))
        if 'final_profit_fixed' in vals and not self.env.su:
            if not self._is_pricer():
                raise UserError(_('El costo real solo lo captura Taller.'))
            if self.filtered(lambda r: r.state != 'accepted'):
                raise UserError(_('El costo real se captura mientras la pieza está en Taller.'))
        res = super().write(vals)
        if sheet:
            self.sudo()._sync_sheet()
        if vals.get('gold_price') and not self.env.context.get('workshop_no_gold_memory'):
            # El último precio del oro que usa Taller es el que sale precargado en la siguiente.
            workshop_company(self.env).write({'workshop_gold_price': vals['gold_price'],
                                              'workshop_gold_price_date': fields.Date.context_today(self)})
        return res

    def _sync_sheet(self):
        """La mano de obra de la hoja pasa al campo de siempre (lo usan el costo real y el costeo)."""
        for request in self.filtered(lambda r: r.price_line_ids):
            labor = sum(request.price_line_ids.filtered(lambda l: l.role == 'labor').mapped('amount'))
            if request.labor_cost != labor:
                super(WorkshopQuoteRequest, request).write({'labor_cost': labor})

    def _start_final_cost(self):
        """El costo real arranca con la hoja: oro (con su merma) y cada cargo como renglón; utilidad igual."""
        starting = self.sudo().filtered(lambda r: not r.final_cost_line_ids and r._uses_sheet())
        res = super()._start_final_cost()
        for request in starting:
            lines = []
            if request.gold_weight:
                lines.append(Command.create({'phase': 'final', 'sequence': 1, 'kind': 'gold',
                                             'description': _('Oro (hoja de cotización)'),
                                             'quantity': request.gold_weight, 'uom': 'g',
                                             'waste_percent': request.gold_waste_percent,
                                             'unit_cost': request.gold_price, 'supplied_by_company': False}))
            for line in request.price_line_ids.filtered(lambda l: l.role != 'labor' and l.amount):
                lines.append(Command.create({'phase': 'final', 'sequence': 50 + line.sequence, 'kind': 'other',
                                             'description': line.name, 'quantity': 1, 'uom': 'pz',
                                             'waste_percent': 0.0, 'unit_cost': line.amount,
                                             'supplied_by_company': False}))
            request.write({'final_cost_line_ids': lines, 'final_profit_fixed': request.profit_fixed})
        return res

    def _copy_base_price_values(self):
        """Recotización: también los gramos, la merma, los renglones, la utilidad y las leyendas de la hoja
        anterior. El precio del oro NO se copia: queda el de hoy."""
        values = super()._copy_base_price_values()
        base = self.base_request_id.sudo()
        if not base._uses_sheet():
            return values
        values.update({'gold_weight': base.gold_weight, 'profit_fixed': base.profit_fixed,
                       'legend_extra': base.legend_extra})
        if base.gold_waste_percent != self.gold_waste_percent:
            values['gold_waste_percent'] = base.gold_waste_percent
        old_rows = {l.concept_id: l for l in base.price_line_ids}
        values['price_line_ids'] = [
            (1, line.id, {'quantity': old_rows[line.concept_id].quantity, 'rate': old_rows[line.concept_id].rate,
                          'amount': old_rows[line.concept_id].amount})
            for line in self.price_line_ids if line.concept_id in old_rows]
        old_legends = {l.legend_id: l.choice for l in base.legend_line_ids}
        values['legend_line_ids'] = [(1, line.id, {'choice': old_legends.get(line.legend_id)})
                                     for line in self.legend_line_ids if line.legend_id in old_legends]
        return values

    def action_copy_base_price(self):
        # La merma de la hoja anterior se respeta aunque quien copia no pueda cambiar la merma.
        if self._is_pricer():
            return super(WorkshopQuoteRequest, self.with_context(workshop_copy_base=True)).action_copy_base_price()
        return super().action_copy_base_price()

    # ------------------------------------------------------------------ cotización impresa
    def _sheet_photos(self, limit=3):
        """Hasta 3 fotos legibles de la pieza (base64, reducidas) para la cotización impresa."""
        self.ensure_one()
        photos = []
        for attachment in self.sudo().photo_ids.with_context(bin_size=False).sorted('id'):
            if len(photos) >= limit:
                break
            if not attachment.raw or not is_readable_image(attachment.raw):
                continue
            try:
                photos.append(base64.b64encode(image_process(attachment.raw, size=(700, 700))))
            except Exception:  # noqa: BLE001 — una foto rara no rompe el PDF
                continue
        return photos

    def _sheet_spec_rows(self):
        """Especificaciones en renglones (etiqueta, valor); las líneas sin «:» van sin etiqueta."""
        self.ensure_one()
        rows = []
        title = (self.product_tmpl_id.name or '').strip().lower()
        for line in (self.specs or '').splitlines():
            line = line.strip(' -•\t')
            if not line or (title and line.lower().startswith(title)):
                continue  # el nombre de la pieza ya va de título
            label, sep, value = line.partition(':')
            rows.append((label.strip(), value.strip()) if sep and value.strip() else ('', line))
        return rows

    def _sheet_legends(self):
        """[('yes'|'no', texto)] para los chips de «Incluye / No incluye»."""
        self.ensure_one()
        chips = []
        for choice, label in (('yes', _('Incluye')), ('no', _('No incluye'))):
            names = [n.lower() for n in self.legend_line_ids.sorted('sequence').filtered(
                lambda l: l.choice == choice).mapped('name')]
            if names:
                chips.append((choice, '%s %s' % (label, ', '.join(names))))
        return chips

    def _sheet_valid_until_text(self):
        """«19/12/2026 14:04» en la hora de la vendedora (o de México): el PDF se arma también sin sesión."""
        self.ensure_one()
        if not self.quote_valid_until:
            return ''
        tz = self.user_id.tz or self.env.user.tz or 'America/Mexico_City'
        local = fields.Datetime.context_timestamp(self.with_context(tz=tz), self.quote_valid_until)
        return local.strftime('%d/%m/%Y %H:%M')

    def _sheet_company(self):
        return self.sudo().company_id

    def _share_url(self):
        """Liga pública del PDF (con su clave). La clave se crea la primera vez y no cambia."""
        self.ensure_one()
        if not self.sudo().share_token:
            self.sudo().share_token = secrets.token_urlsafe(32)
        return '%s/cotizacion-taller/%s/%s' % (self.get_base_url(), self.id, self.sudo().share_token)

    def action_send_whatsapp(self):
        """Abre WhatsApp con el mensaje listo y la liga del PDF; quien envía elige el contacto."""
        self.ensure_one()
        if not self._is_pricer():
            raise UserError(_('La cotización la manda Taller.'))
        if self.workshop_price <= 0:
            raise UserError(_('Primero pon el precio de la cotización.'))
        currency = self.currency_id or self._sheet_company().currency_id
        parts = [_('Cotización %s', self.quote_number or self.name)]
        if self.product_tmpl_id:
            parts.append(self.product_tmpl_id.name)
        parts.append(format_amount(self.env, self.workshop_price, currency))
        text = ' · '.join(parts)
        if self.quote_valid_until:
            text += '\n' + _('Válida hasta el %s', self._sheet_valid_until_text())
        text += '\n' + self._share_url()
        self.message_post(body=_('Taller compartió la cotización por WhatsApp.'))
        return {'type': 'ir.actions.act_url', 'target': 'new',
                'url': 'https://api.whatsapp.com/send?text=%s' % url_quote(text)}

    def action_print_price_sheet(self):
        return self.env.ref('corpdiam_workshop_pricing.action_report_workshop_quote_sheet').report_action(self, config=False)


class WorkshopCostRule(models.Model):
    _inherit = 'workshop.cost.rule'

    @staticmethod
    def _gold_weight(folio, request):
        """Sin peso final registrado, el costeo toma el peso de la hoja de cotización."""
        if not folio.gold_weight_final and request.sudo().gold_weight:
            return request.sudo().gold_weight
        return WorkshopCostRuleBase._gold_weight(folio, request)

