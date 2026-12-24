# Desarrollado por Carolina Ruiz (Corpdiam).
# Histórico de Taller como el Excel: las columnas que Taller usa (render, foto, folio, semana de
# programación, fechas, empresa, taller, categoría, descripción compacta, talla, color, estatus,
# ingreso, entrega y costo) y, si se eligen, las de costo (oro, platinado, utilidad, comentarios).
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.corpdiam_workshop_quote.models.folio import MONTHS_UPPER

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
# Pieza con diamante certificado que hay que revisar (columna «Check diamante» del Excel).
CERT_WORDS = re.compile(r'\b(gia|igi|hrd|certificad[oa]s?|cert)\b', re.IGNORECASE)
# Columnas que se pueden agregar al imprimir: (campo del asistente, campo del folio, encabezado, es costo).
OPTIONAL_COLUMNS = [
    ('show_gold_weight', 'history_gold_weight', 'Gr. oro', True),
    ('show_gold_price', 'history_gold_price', 'Precio oro', True),
    ('show_gold_amount', 'history_gold_amount', 'Oro total', True),
    ('show_plating', 'history_plating', 'Platinado', True),
    ('show_cost_total', 'history_cost_total', 'Costo total', True),
    ('show_profit', 'history_profit', 'Utilidad', True),
    ('show_comments', 'history_comments', 'Comentarios', False),
]


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    history_render = fields.Boolean(string='Render', compute='_compute_history')
    history_week = fields.Char(string='Programación', compute='_compute_history',
                               help='Semana del año de la meta interna (como «SEM 49» en el Excel).')
    history_category = fields.Char(string='Categoría', compute='_compute_history')
    # Casilla de Taller (TRUE/FALSE en el Excel). Se prende sola si la pieza lleva un diamante con número
    # de serie o certificado (GIA, IGI…); Taller la puede cambiar.
    history_diamond_check = fields.Boolean(
        string='Check diamante', compute='_compute_diamond_check', store=True, readonly=False, tracking=True,
        help='La pieza lleva un diamante con número de serie o certificado (GIA, IGI…) que hay que revisar.')
    history_bte = fields.Char(string='Bte', compute='_compute_history',
                              help='Brillantes: cuántos meleés se colocan (p. ej. 12 en una churumbela).')
    history_metal = fields.Char(string='Color', compute='_compute_history')
    history_entry_date = fields.Date(string='Fecha de ingreso', compute='_compute_history',
                                     help='Cuando Taller autorizó la entrada (si no, cuando nació el folio).')
    history_entry_month = fields.Char(string='Mes de ingreso', compute='_compute_history')
    history_comments = fields.Char(string='Comentarios', compute='_compute_history')
    # Costos: solo quien pone precios en Taller.
    history_cost_total = fields.Float(string='Costo total', compute='_compute_history_costs', digits=(12, 2),
                                      groups=GROUP_PRICE, help='Costo real si ya se cerró; si no, el precio de Taller.')
    history_gold_weight = fields.Float(string='Gr. oro', compute='_compute_history_costs', digits=(12, 2),
                                       groups=GROUP_PRICE)
    history_gold_price = fields.Float(string='Precio oro', compute='_compute_history_costs', digits=(12, 2),
                                      groups=GROUP_PRICE)
    history_gold_amount = fields.Float(string='Oro total', compute='_compute_history_costs', digits=(12, 2),
                                       groups=GROUP_PRICE)
    history_plating = fields.Float(string='Platinado', compute='_compute_history_costs', digits=(12, 2),
                                   groups=GROUP_PRICE)
    history_profit = fields.Float(string='Utilidad', compute='_compute_history_costs', digits=(12, 2),
                                  groups=GROUP_PRICE)

    def _compute_history(self):
        has_note = 'calendar_note' in self._fields
        for folio in self:
            if not folio.id:
                folio.update({name: False for name in ('history_render', 'history_week', 'history_category', 'history_bte',
                                                        'history_metal', 'history_entry_date', 'history_entry_month',
                                                        'history_comments')})
                continue
            sudo = folio.sudo()
            request = sudo._workshop_request() if sudo.quote_request_ids else sudo.quote_request_ids
            folio.history_render = bool(sudo.needs_render or sudo.render_ids)
            day = sudo.planned_date_end
            folio.history_week = 'SEM %d' % day.isocalendar()[1] if day else False
            folio.history_category = _('Servicio') if sudo.work_kind == 'service' else (sudo.piece_type or False)
            folio.history_bte = folio._history_bte(request)
            metal = sudo.tag_ids.filtered(lambda t: t.category == 'metal').sorted('name').mapped('name')
            karat = sudo.tag_ids.filtered(lambda t: t.category == 'karat').sorted('name').mapped('name')
            folio.history_metal = ' '.join(metal + karat) or False
            accepted = request.accepted_date if request else False
            entry = fields.Date.context_today(folio, accepted or sudo.create_date) if (accepted or sudo.create_date) else False
            folio.history_entry_date = entry
            folio.history_entry_month = MONTHS_UPPER[entry.month - 1] if entry else False
            folio.history_comments = sudo.calendar_note if has_note else False

    @api.depends('description', 'quote_request_ids.notes', 'workshop_material_picking_ids.state',
                 'workshop_material_picking_ids.move_line_ids.lot_id')
    def _compute_diamond_check(self):
        for folio in self:
            sudo = folio.sudo()
            text = ' '.join(filter(None, [sudo.description] + sudo.quote_request_ids.mapped('notes')))
            pickings = sudo.workshop_material_picking_ids.filtered(lambda p: p.state == 'done')
            folio.history_diamond_check = bool(CERT_WORDS.search(text) or pickings.move_line_ids.lot_id)

    def _history_bte(self, request):
        """Meleés que se colocan: los del renglón «montado de meleés» de la hoja de Taller; si no hay,
        los meleés que entraron en el sobre. Servicios y piezas sin meleés: N/A."""
        self.ensure_one()
        count = 0
        if request:
            melee = self.env.ref('corpdiam_workshop_pricing.concept_melee', raise_if_not_found=False)
            count = sum(request.sudo().price_line_ids.filtered(lambda l: l.concept_id == melee).mapped('quantity'))
        if not count:
            count = sum(r.qty_in for r in self.sudo()._material_rows()
                        if re.search(r'm[eé]l[eé]+', (r.product_id.name or '').lower()))
        return ('%g' % count) if count else 'N/A'

    def _compute_history_costs(self):
        for folio in self:
            request = folio.sudo()._workshop_request() if folio.sudo().quote_request_ids else False
            if not request:
                folio.update({'history_cost_total': 0.0, 'history_gold_weight': folio.sudo().gold_weight_final,
                              'history_gold_price': 0.0, 'history_gold_amount': 0.0, 'history_plating': 0.0,
                              'history_profit': 0.0})
                continue
            closed = request.state == 'closed' and request.final_price
            folio.history_cost_total = request.final_price if closed else request.workshop_price
            folio.history_gold_weight = folio.sudo().gold_weight_final or request.gold_weight
            folio.history_gold_price = request.gold_price
            folio.history_gold_amount = request.gold_amount
            folio.history_plating = sum(request.price_line_ids.filtered(
                lambda l: 'platin' in (l.name or '').lower()).mapped('amount'))
            folio.history_profit = request.final_profit_amount if closed else request.profit_amount


class FolioHistoryPrintWizard(models.TransientModel):
    """Imprimir el histórico de los folios elegidos, con las columnas de costo que se quieran agregar."""
    _name = 'folio.history.print.wizard'
    _description = 'Imprimir histórico de Taller'

    folio_ids = fields.Many2many('folio.folio', string='Folios')
    folio_count = fields.Integer(compute='_compute_folio_count')
    can_see_costs = fields.Boolean(compute='_compute_folio_count')
    show_photo = fields.Boolean(string='Foto', default=True)
    show_gold_weight = fields.Boolean(string='Gr. (oro)')
    show_gold_price = fields.Boolean(string='Precio del oro')
    show_gold_amount = fields.Boolean(string='Oro total')
    show_plating = fields.Boolean(string='Platinado')
    show_cost_total = fields.Boolean(string='Costo total', default=lambda self: self.env.user.has_group(GROUP_PRICE))
    show_profit = fields.Boolean(string='Utilidad')
    show_comments = fields.Boolean(string='Comentarios')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get('active_model') == 'folio.folio' and self.env.context.get('active_ids'):
            res['folio_ids'] = [fields.Command.set(self.env.context['active_ids'])]
        return res

    def _compute_folio_count(self):
        can = self.env.user.has_group(GROUP_PRICE)
        for wizard in self:
            wizard.folio_count = len(wizard.folio_ids)
            wizard.can_see_costs = can

    def _columns(self):
        """Columnas opcionales elegidas: [(campo del folio, encabezado, es dinero)]. Las de costo
        solo salen para quien pone precios en Taller."""
        self.ensure_one()
        can = self.env.user.has_group(GROUP_PRICE)
        return [(field, label, is_cost and field != 'history_gold_weight')
                for flag, field, label, is_cost in OPTIONAL_COLUMNS
                if self[flag] and (can or not is_cost)]

    def action_print(self):
        self.ensure_one()
        company = self.env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1) or self.env.company
        if not company.workshop_history_print_enabled:
            raise UserError(_('La impresión del histórico está apagada en Ajustes > Taller.'))
        if not self.folio_ids:
            raise UserError(_('Elige los folios en la lista y luego «Imprimir histórico».'))
        return self.env.ref('corpdiam_workshop_pricing.action_report_folio_history_workshop').report_action(self, config=False)
