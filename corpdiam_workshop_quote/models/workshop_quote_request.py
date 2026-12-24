# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
import re
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.tools.mimetypes import guess_mimetype
from odoo.tools.misc import format_amount

from odoo.addons.corpdiam_folio.models.folio import MIN_PHOTOS

from .photo_check import distinct_photo_count, same_photo_message
from .workshop_rules import is_express_by_date
from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text
from odoo.addons.corpdiam_folio.models.image_tools import (
    UNREADABLE_PHOTO_MSG, first_readable_image, is_readable_image)

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
GROUP_MATERIAL = 'corpdiam_workshop_quote.group_workshop_material'
GROUP_FOLIO_TALLER = 'corpdiam_folio.group_folio_taller'
# Precios y costos de Taller: todos los usuarios internos menos «No ve precios ni costos de Taller» (Valeria).
SEE_COSTS = 'base.group_user,!corpdiam_workshop_quote.group_workshop_hide_costs'
SELLER_FIELDS = {'notes', 'photo_ids', 'is_express', 'commitment_date', 'engraving_text', 'engraving_font_id',
                 'engraving_file_ids', 'engraving_reference_ids'}
PRICE_FIELDS = {'cost_line_ids', 'labor_cost', 'profit_percent', 'price_note'}
FINAL_FIELDS = {'final_cost_line_ids', 'final_labor_cost', 'final_profit_percent', 'final_note'}
SIMILAR_LIMIT = 8
SIMILAR_CANDIDATES = 400
# Cómo entra la pieza a Taller (la minuta del 3-dic separa cotización, venta directa y render).
ENTRY_TYPES = [('quote', 'Cotización'), ('direct', 'Venta directa')]
# Cómo va la cotización de Taller (tablero «Cotizaciones» por empresa, minuta con la Dra. del 18-dic).
QUOTE_STATUS = [('waiting', 'Por cotizar'), ('valid', 'Vigente'), ('expired', 'Vencida'),
                ('sold', 'Vendida'), ('lost', 'No se vendió')]
SOLD_STATES = ('material', 'won', 'accepted', 'closed')

# Merma estándar del metal: lo que se pierde al fundir, limar, lijar y pulir. Se puede
# cambiar en cada renglón; pendiente de validar con Taller.
METAL_KINDS = ('gold', 'platinum')
METAL_WASTE_PERCENT = 10.0
# Las piedras las entrega la empresa que vendió (el sobre): se anotan pero Taller no las cobra.
STONE_KINDS = ('diamond', 'melee', 'gem')


def _stone_short(product):
    """Piedra como la anota Taller: «0.25 meele lab», «1.00 ct diamante nat». Si el nombre del
    producto no dice tamaño y tipo de piedra, queda el nombre tal cual."""
    name = product.name or ''
    text = ('%s %s' % (name, product.categ_id.complete_name or '')).lower()
    size = re.search(r'(\d+(?:[.,]\d+)?)\s*(ct|cts|mm)\b', name.lower()) or re.search(r'(?<![\d.])(\d*[.,]\d+)(?![\d.])', name)
    kind = 'meele' if re.search(r'm[eé]l[eé]+', text) else 'diamante' if 'diamant' in text else ''
    # El nombre manda sobre la categoría («Melee Round NAT» puede estar en «Melees Lab»).
    origin = next((o for source in (name.lower(), text) for o in ('lab', 'nat') if re.search(r'\b' + o, source)), '')
    if not (size and kind):
        return name
    size_text = size.group(1).replace(',', '.') + ((' ' + size.group(2)) if size.lastindex and size.lastindex > 1 else '')
    return ' '.join(filter(None, [size_text, kind, origin]))


class WorkshopQuoteRequest(models.Model):
    """Solicitud de cotización de una pieza a Taller (una por pieza, como el folio).

    La vendedora la arma desde «+ Fabricación» en su cotización (especificaciones, su
    descripción y fotos) y la envía. Taller la ve en «Cotizaciones y precios», busca trabajos
    similares, desglosa el costo (materiales en existencia + fabricación) y envía el precio,
    que entra a la línea de la cotización con una vigencia nueva.
    No lleva datos del cliente final.
    """
    _name = 'workshop.quote.request'
    _description = 'Solicitud de cotización a Taller'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'is_express desc, requested_date asc, id desc'
    _rec_names_search = ['name', 'quote_number', 'sale_order_name']

    name = fields.Char(string='Solicitud', required=True, readonly=True, copy=False, default='/')
    quote_number = fields.Char(
        string='Nº de cotización', readonly=True, copy=False, index=True, tracking=True,
        help='Número de la empresa que cotiza (DIDIAMANT-89), se asigna al pedir precio a Taller. No es el '
             'folio: el folio se asigna solo si la pieza se vende.')
    company_color = fields.Integer(related='company_id.color', string='Color de la empresa')
    quote_valid_until = fields.Datetime(
        string='Precio vigente hasta', compute='_compute_quote_valid_until', store=True, copy=False,
        help='El precio de Taller vale unas horas por el precio del oro (24 h de entrada, Ajustes > Ventas).')
    quote_status = fields.Selection(QUOTE_STATUS, string='Cotización', compute='_compute_quote_status',
                                    search='_search_quote_status')
    sale_line_id = fields.Many2one('sale.order.line', string='Línea de la cotización', required=True,
                                   ondelete='cascade', index=True, readonly=True)
    sale_order_id = fields.Many2one(related='sale_line_id.order_id', store=True, index=True)
    sale_order_name = fields.Char(string='Cotización', related='sale_line_id.order_id.name', store=True)
    company_id = fields.Many2one(related='sale_line_id.order_id.company_id', store=True, string='Empresa')
    user_id = fields.Many2one(related='sale_line_id.order_id.user_id', store=True, string='Vendedora')
    currency_id = fields.Many2one(related='sale_line_id.order_id.currency_id', store=True)
    product_tmpl_id = fields.Many2one(related='sale_line_id.product_template_id', store=True, string='Fabricación')
    product_image = fields.Image(related='product_tmpl_id.image_256', string='Imagen del producto')
    specs = fields.Text(string='Especificaciones', readonly=True,
                        help='Lo que se eligió en «+ Fabricación».')
    notes = fields.Text(string='Descripción de la vendedora', tracking=True)
    notes_length = fields.Integer(compute='_compute_capture_status')
    description_min = fields.Integer(related='company_id.folio_min_description_length',
                                     string='Mínimo de caracteres')
    capture_missing = fields.Text(string='Falta', compute='_compute_capture_status')
    photo_ids = fields.Many2many('ir.attachment', 'workshop_quote_request_photo_rel', 'request_id',
                                 'attachment_id', string='Fotos', copy=False)
    engraving_text = fields.Char(string='Texto a grabar', tracking=True)
    engraving_font_id = fields.Many2one('workshop.engraving.font', string='Tipografía del grabado', tracking=True)
    engraving_file_ids = fields.Many2many('ir.attachment', 'workshop_quote_request_engraving_file_rel', 'request_id',
                                          'attachment_id', string='Archivo con el mensaje', copy=False)
    engraving_reference_ids = fields.Many2many('ir.attachment', 'workshop_quote_request_engraving_ref_rel',
                                               'request_id', 'attachment_id', string='Imagen de referencia del grabado',
                                               copy=False)
    photo_count = fields.Integer(string='Nº de fotos distintas', compute='_compute_photo_count')
    photo_repeated = fields.Char(string='Fotos repetidas', compute='_compute_photo_count')
    cover_image = fields.Image(string='Foto', compute='_compute_cover_image', max_width=512, max_height=512)
    tag_ids = fields.Many2many('folio.tag', 'workshop_quote_request_tag_rel', 'request_id', 'tag_id',
                               string='Etiquetas', compute='_compute_tag_ids', store=True)
    entry_type = fields.Selection(
        ENTRY_TYPES, string='Tipo de entrada', default='quote', required=True, readonly=True, tracking=True,
        help='Cotización: Taller pone su precio antes de vender. Venta directa: ya está vendida y se fabrica '
             'sin cotizar; Taller pone su costo al final.')
    piece_type = fields.Selection(related='product_tmpl_id.workshop_piece_type', store=True,
                                  string='Tipo de pieza')
    required_photos = fields.Integer(string='Fotos que pide', compute='_compute_capture_status')
    is_express = fields.Boolean(string='Exprés', tracking=True, help='Urgente: va primero (no importa el tipo de entrada).')
    commitment_date = fields.Date(string='Fecha de entrega', tracking=True,
                                  help='La que pide el cliente (la captura la vendedora). Al autorizar, Taller la '
                                       'cambia por su fecha compromiso; la del cliente queda en el folio.')
    state = fields.Selection(
        [('draft', 'En captura'), ('requested', 'Por cotizar'), ('quoted', 'Cotizada'),
         ('material', 'Revisión de material'), ('won', 'Pendiente de autorizar (Taller)'), ('accepted', 'En Taller'), ('closed', 'Costo cerrado'), ('lost', 'No se vendió'),
         ('cancel', 'Cancelada')],
        string='Estado', default='draft', required=True, readonly=True, tracking=True, copy=False,
        group_expand='_read_group_states')
    requested_date = fields.Datetime(string='Solicitada el', readonly=True, copy=False)
    quoted_date = fields.Datetime(string='Cotizada el', readonly=True, copy=False)
    quoted_by = fields.Many2one('res.users', string='Cotizó', readonly=True, copy=False)

    # Precio de Taller: su oro (con merma) + mano de obra + utilidad. Las piedras de la empresa
    # se anotan (para saber qué debe entregar) pero no se cobran.
    cost_line_ids = fields.One2many('workshop.quote.cost.line', 'request_id', string='Detalle de materiales',
                                    domain=[('phase', '=', 'quote')], copy=True, groups=SEE_COSTS)
    materials_total = fields.Monetary(string='Materiales de Taller', compute='_compute_prices', store=True, groups=SEE_COSTS)
    labor_cost = fields.Monetary(string='Fabricación (mano de obra)', groups=SEE_COSTS)
    profit_percent = fields.Float(string='Utilidad %', digits=(5, 2),
                                  help='Se calcula sobre materiales de Taller + mano de obra.', groups=SEE_COSTS)
    profit_amount = fields.Monetary(string='Utilidad', compute='_compute_prices', store=True, groups=SEE_COSTS)
    workshop_price = fields.Monetary(string='Precio de Taller', compute='_compute_prices', store=True,
                                     tracking=True, groups=SEE_COSTS)
    company_material = fields.Text(string='Material que entrega la empresa', compute='_compute_prices',
                                   store=True)

    # Costo real: se cierra al entregar la pieza (después de Calidad); con él se confirma la
    # venta de Taller y la compra de la empresa pasa a Administración.
    final_cost_line_ids = fields.One2many('workshop.quote.cost.line', 'request_id', string='Materiales reales',
                                          domain=[('phase', '=', 'final')], groups=SEE_COSTS)
    final_materials_total = fields.Monetary(string='Materiales de Taller (real)', compute='_compute_prices', store=True, groups=SEE_COSTS)
    final_labor_cost = fields.Monetary(string='Mano de obra (real)', groups=SEE_COSTS)
    final_profit_percent = fields.Float(string='Utilidad % (real)', digits=(5, 2), groups=SEE_COSTS)
    final_profit_amount = fields.Monetary(string='Utilidad (real)', compute='_compute_prices', store=True, groups=SEE_COSTS)
    final_price = fields.Monetary(string='Costo final de Taller', compute='_compute_prices', store=True, tracking=True, groups=SEE_COSTS)
    final_difference = fields.Monetary(string='Diferencia contra lo cotizado', compute='_compute_prices', store=True, groups=SEE_COSTS)
    final_note = fields.Text(string='Nota del cierre', groups=SEE_COSTS)
    closed_date = fields.Datetime(string='Costo cerrado el', readonly=True, copy=False)
    closed_by = fields.Many2one('res.users', string='Cerró el costo', readonly=True, copy=False)
    folio_is_final = fields.Boolean(related='folio_id.is_final_stage')
    price_note = fields.Text(string='Nota de Taller',
                             help='Por ejemplo: precio del oro y del diamante con que se cotizó.', groups=SEE_COSTS)
    similar_ids = fields.One2many('workshop.similar.work', 'request_id', string='Trabajos similares')
    can_price = fields.Boolean(compute='_compute_can_price')
    can_authorize_entry = fields.Boolean(compute='_compute_can_price')

    # Venta confirmada: la encargada del material revisa las piedras, arma el sobre y la libera.
    material_note = fields.Text(string='Piedras por llegar', tracking=True,
                                help='Lo que todavía no entra al sobre (por ejemplo, una piedra que viene en camino).')
    material_checked_by = fields.Many2one('res.users', string='Revisó el material', readonly=True, copy=False)
    material_checked_date = fields.Datetime(string='Material revisado el', readonly=True, copy=False)
    can_review_material = fields.Boolean(compute='_compute_can_review_material')
    folio_material_ids = fields.One2many(related='folio_id.workshop_material_ids', string='Piedras en el sobre')

    # Venta confirmada: folio automático y aceptación de Taller (no espera el pago del cliente).
    folio_id = fields.Many2one('folio.folio', string='Folio', readonly=True, copy=False, index=True)
    folio_code = fields.Char(related='folio_id.code', string='Nº de folio')
    folio_stage_id = fields.Many2one(related='folio_id.stage_id', string='Etapa del folio')
    accepted_date = fields.Datetime(string='Aceptada el', readonly=True, copy=False)
    accepted_by = fields.Many2one('res.users', string='Autorizó', readonly=True, copy=False)
    workshop_order_id = fields.Many2one('sale.order', string='Venta de Taller', readonly=True, copy=False,
                                        help='Orden de venta de Taller a la empresa que vendió (al autorizar).')
    workshop_order_name = fields.Char(related='workshop_order_id.name', string='Nº de venta de Taller')

    # ------------------------------------------------------------------ cálculos
    def _read_group_states(self, states, domain):
        if self.env.context.get('workshop_pieces_board'):
            # «Piezas en Taller»: lo que ya entró con su sobre (la revisión de material es de Valeria).
            return ['won', 'accepted']
        return ['requested', 'quoted', 'material', 'won', 'accepted']

    @api.depends('quote_number', 'name')
    @api.depends_context('requote_label')
    def _compute_display_name(self):
        long_label = self.env.context.get('requote_label')
        for request in self:
            label = request.quote_number or request.name
            if long_label:
                # En «Recotizar»: número · pieza · venta, para reconocerla sin abrirla.
                label = ' · '.join(filter(None, [label, request.sudo().product_tmpl_id.name, request.sale_order_name]))
            request.display_name = label

    @api.depends('quoted_date', 'company_id.quote_validity_hours')
    def _compute_quote_valid_until(self):
        for request in self:
            hours = request.company_id.quote_validity_hours
            request.quote_valid_until = (request.quoted_date + timedelta(hours=hours)
                                         if request.quoted_date and hours > 0 else False)

    @api.depends('state', 'quote_valid_until')
    def _compute_quote_status(self):
        now = fields.Datetime.now()
        for request in self:
            if request.state == 'requested':
                status = 'waiting'
            elif request.state == 'quoted':
                status = 'expired' if request.quote_valid_until and request.quote_valid_until < now else 'valid'
            elif request.state in SOLD_STATES:
                status = 'sold'
            elif request.state in ('lost', 'cancel'):
                status = 'lost'
            else:
                status = False
            request.quote_status = status

    def _search_quote_status(self, operator, value):
        if operator not in ('in', 'not in'):
            return NotImplemented
        now = fields.Datetime.now()
        expired = Domain('quote_valid_until', '!=', False) & Domain('quote_valid_until', '<', now)
        by_status = {
            'waiting': Domain('state', '=', 'requested'),
            'valid': Domain('state', '=', 'quoted') & ~expired,
            'expired': Domain('state', '=', 'quoted') & expired,
            'sold': Domain('state', 'in', SOLD_STATES),
            'lost': Domain('state', 'in', ('lost', 'cancel')),
        }
        domain = Domain.OR([by_status[v] for v in value if v in by_status]) if value else Domain.FALSE
        return domain if operator == 'in' else ~domain

    @api.depends_context('uid')
    def _compute_can_review_material(self):
        allowed = self._is_material_reviewer()
        for request in self:
            request.can_review_material = allowed

    def _is_material_reviewer(self):
        return self.env.su or self.env.user.has_group(GROUP_MATERIAL) or self.env.user.has_group('base.group_system')

    @api.depends('photo_ids')
    def _compute_photo_count(self):
        for request in self:
            request.photo_count, repeated = distinct_photo_count(request.photo_ids)
            request.photo_repeated = same_photo_message(self.env, repeated) if repeated else False

    @api.depends('photo_ids')
    def _compute_cover_image(self):
        for request in self:
            request.cover_image = first_readable_image(request.photo_ids.sudo())

    @api.depends('notes', 'photo_ids', 'company_id', 'entry_type', 'piece_type')
    def _compute_capture_status(self):
        for request in self:
            request.required_photos = request._required_photos()
            request.notes_length = len((request.notes or '').strip())
            request.capture_missing = '\n'.join(request._get_capture_missing()) or False

    @api.depends('specs', 'notes', 'product_tmpl_id')
    def _compute_tag_ids(self):
        Rule = self.env['folio.tag.rule']
        for request in self:
            request.tag_ids = Rule._match_tags(request._search_text())

    @api.depends('cost_line_ids.subtotal', 'cost_line_ids.supplied_by_company', 'cost_line_ids.quantity',
                 'cost_line_ids.description', 'labor_cost', 'profit_percent',
                 'final_cost_line_ids.subtotal', 'final_labor_cost', 'final_profit_percent')
    def _compute_prices(self):
        for request in self:
            quote = request.cost_line_ids.filtered(lambda l: l.phase == 'quote')
            final = request.final_cost_line_ids.filtered(lambda l: l.phase == 'final')
            request.materials_total = sum(quote.mapped('subtotal'))
            base = request.materials_total + request.labor_cost
            request.profit_amount = base * (request.profit_percent or 0.0) / 100.0
            request.workshop_price = base + request.profit_amount
            request.final_materials_total = sum(final.mapped('subtotal'))
            final_base = request.final_materials_total + request.final_labor_cost
            request.final_profit_amount = final_base * (request.final_profit_percent or 0.0) / 100.0
            request.final_price = final_base + request.final_profit_amount
            request.final_difference = request.final_price - request.workshop_price if final or request.final_labor_cost else 0.0
            request.company_material = '\n'.join(
                '• %g %s%s' % (line.quantity, line._kind_label(), (' · %s' % line.description) if line.description else '')
                for line in quote.filtered('supplied_by_company')) or False

    @api.depends_context('uid')
    def _compute_can_price(self):
        self.can_price = self.env.user.has_group(GROUP_PRICE)
        self.can_authorize_entry = self._can_authorize_entry()

    def _search_text(self):
        self.ensure_one()
        return ' '.join(filter(None, [self.product_tmpl_id.sudo().name, self.specs, self.notes]))

    def _get_capture_missing(self):
        self.ensure_one()
        missing = []
        minimum = self.company_id.sudo().folio_min_description_length
        length = len((self.notes or '').strip())
        if length < minimum:
            missing.append(_('Descripción: tiene %(have)s caracteres y se necesitan al menos %(need)s '
                             '(faltan %(left)s).', have=length, need=minimum, left=minimum - length))
        if self.engraving_text or self.engraving_font_id or self.engraving_file_ids or self.engraving_reference_ids:
            if not (self.engraving_text and self.engraving_font_id and self.engraving_file_ids
                    and self.engraving_reference_ids):
                missing.append(_('Grabado: faltan el texto, la tipografía, el archivo con el mensaje o la imagen '
                                 'de referencia.'))
        need = self._required_photos()
        if not need:
            return missing
        distinct, repeated = distinct_photo_count(self.photo_ids)
        if repeated:
            missing.append(same_photo_message(self.env, repeated))
        if distinct < need:
            missing.append(_('Fotos: tiene %(have)s distintas y se necesitan al menos %(need)s (faltan %(left)s).',
                             have=distinct, need=need, left=need - distinct))
        return missing

    def _required_photos(self):
        """Una pieza de línea vendida directo pasa solo con la descripción; diseño, render, piezas
        fuera de catálogo y cotizaciones piden 3 fotos distintas (3 ángulos)."""
        self.ensure_one()
        if self.entry_type == 'direct' and self.piece_type == 'line' \
                and self.company_id.sudo().workshop_line_direct_no_photos:
            return 0
        return MIN_PHOTOS

    def _apply_express_by_date(self):
        """Exprés por fecha (regla de Taller): línea con menos de 5 días hábiles, diseño con menos
        de 2 semanas hábiles. Solo marca; nunca desmarca lo que alguien marcó a mano."""
        today = fields.Date.context_today(self)
        for request in self.filtered(lambda r: not r.is_express and r.commitment_date and r.state == 'draft'):
            if is_express_by_date(request.company_id, request.piece_type, request.commitment_date, today):
                request.is_express = True

    @api.constrains('photo_ids')
    def _check_photos(self):
        for request in self:
            for photo in request.photo_ids.sudo().with_context(bin_size=False):
                real_type = guess_mimetype(photo.raw or b'')
                if not (photo.mimetype or '').startswith('image/') or not real_type.startswith('image/'):
                    raise ValidationError(_('«%s» no es una imagen. En Fotos solo se suben imágenes '
                                            '(por ejemplo JPG o PNG).', photo.name))
                if not is_readable_image(photo.raw):
                    raise ValidationError(_(UNREADABLE_PHOTO_MSG, photo.name))

    # ------------------------------------------------------------------ ORM
    def _is_pricer(self):
        return self.env.su or self.env.user.has_group(GROUP_PRICE)

    def _can_authorize_entry(self):
        """La entrada a Taller (taller + fechas) la autoriza Producción: Anahí y Karen (Folios:
        taller) o quien cotiza. El precio sigue siendo solo de quien cotiza."""
        return self._is_pricer() or self.env.user.has_group(GROUP_FOLIO_TALLER)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('workshop.quote.request') or '/'
        requests = super().create(vals_list)
        requests._link_photos()
        requests._apply_express_by_date()
        return requests

    def write(self, vals):
        if not self._is_pricer():
            if set(vals) & PRICE_FIELDS:
                raise UserError(_('El precio de Taller solo lo captura Taller.'))
            if set(vals) & SELLER_FIELDS and self.filtered(lambda r: r.state != 'draft'):
                raise UserError(_('La solicitud ya se envió a Taller y no se puede cambiar. '
                                  'Si hay un cambio, avisa a Taller por el chat de la solicitud.'))
        if set(vals) & PRICE_FIELDS and self.filtered(lambda r: r.state not in ('requested', 'quoted')):
            raise UserError(_('Solo se cotiza una solicitud que está «Por cotizar» o «Cotizada».'))
        if set(vals) & FINAL_FIELDS:
            if not self._is_pricer():
                raise UserError(_('El costo real solo lo captura Taller.'))
            if self.filtered(lambda r: r.state != 'accepted'):
                raise UserError(_('El costo real se captura mientras la pieza está en Taller.'))
        res = super().write(vals)
        if {'photo_ids', 'engraving_file_ids', 'engraving_reference_ids'} & set(vals):
            self._link_photos()
        if 'commitment_date' in vals:
            self._apply_express_by_date()
        return res

    def _link_photos(self):
        """Las fotos recién subidas llegan sin documento; se le asignan a la solicitud."""
        for request in self:
            files = request.photo_ids | request.engraving_file_ids | request.engraving_reference_ids
            orphans = files.sudo().filtered(
                lambda a: not a.res_field and (a.res_model == 'workshop.fabrication.wizard'
                                               or (not a.res_id and a.res_model in (False, self._name))))
            if orphans:
                orphans.write({'res_model': self._name, 'res_id': request.id})

    # ------------------------------------------------------------------ avisos
    def _workshop_partners(self):
        group = self.env.ref(GROUP_PRICE)
        return group.sudo().user_ids.filtered(lambda u: u.active and not u.share).partner_id

    def _entry_partners(self):
        """A quién se avisa que una pieza espera «Autorizar entrada» (el calendario agrega a planeación)."""
        return self._workshop_partners()

    def _seller_partners(self):
        return self.sudo().user_id.partner_id

    def _notify_get_recipients(self, message, msg_vals=False, **kwargs):
        # Los avisos de Taller y Ventas llegan a la campanita de Odoo, no al correo, aunque la
        # persona tenga «por correo» en sus preferencias (solo usuarios internos).
        recipients = super()._notify_get_recipients(message, msg_vals=msg_vals, **kwargs)
        for data in recipients:
            if data.get('uid') and not data.get('ushare'):
                data['notif'] = 'inbox'
        return recipients

    def _post_notice(self, body, partners, only_them=False):
        """Queda en el chat de la solicitud y llega a la campanita (bandeja de Conversaciones)
        de cada persona; quien hizo el cambio no se avisa a sí misma. Con only_them, solo a esas
        personas (no a todos los que siguen la solicitud)."""
        me = self.env.user.partner_id
        for request in self:
            request.sudo().message_post(
                body=body, partner_ids=(partners - me).ids, author_id=me.id, message_type='comment',
                subtype_xmlid='mail.mt_note' if only_them else 'mail.mt_comment')

    # ------------------------------------------------------------------ flujo

    def action_open_capture(self):
        """Ventana «Completa tu pieza»: descripción para Taller (con contador) y fotos."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Completa tu pieza para Taller'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(self.env.ref('corpdiam_workshop_quote.workshop_quote_request_view_form_capture').id, 'form')],
            'target': 'new',
        }

    def _next_incomplete(self):
        """Siguiente pieza de la misma venta que aún no tiene descripción o fotos suficientes."""
        self.ensure_one()
        return self.sale_order_id.workshop_request_ids.filtered(
            lambda r: r.state == 'draft' and r != self and r._get_capture_missing())[:1]

    def action_capture_save(self):
        self.ensure_one()
        following = self._next_incomplete()
        return following.action_open_capture() if following else {'type': 'ir.actions.act_window_close'}

    def action_capture_send(self):
        """Guarda y pide el precio de esta pieza; si otra pieza de la venta está incompleta, la abre."""
        self.ensure_one()
        if self.entry_type == 'quote':
            self.action_send_to_workshop()
        return self.action_capture_save()

    def action_send_to_workshop(self):
        """La vendedora envía la solicitud a Taller (desde la cotización o desde la solicitud)."""
        problems = []
        for request in self:
            if request.state != 'draft' or request.entry_type != 'quote':
                continue
            missing = request._get_capture_missing()
            if missing:
                problems.append('%s (%s):\n%s' % (request.name, request.product_tmpl_id.sudo().name,
                                                  '\n'.join('• ' + m for m in missing)))
        if problems:
            raise UserError(_('Todavía no se puede pedir el precio a Taller. Falta:\n\n%s',
                              '\n\n'.join(problems)))
        to_send = self.filtered(lambda r: r.state == 'draft' and r.entry_type == 'quote')
        if not to_send:
            if self.filtered(lambda r: r.state == 'draft' and r.entry_type == 'direct'):
                raise UserError(_('Es venta directa: no se cotiza. Pasa a Taller sola al confirmar la venta.'))
            raise UserError(_('No hay piezas por enviar a Taller.'))
        to_send.write({'state': 'requested', 'requested_date': fields.Datetime.now()})
        to_send._assign_quote_number()
        to_send._find_similar()
        partners = self._workshop_partners()
        for request in to_send:
            request._post_notice(_('%(company)s pide precio para %(piece)s (venta %(order)s, cotización %(number)s).',
                                   company=request.sudo().company_id.name, order=request.sale_order_name,
                                   piece=request.product_tmpl_id.sudo().name, number=request.display_name), partners)
            request.sale_order_id.sudo().message_post(body=_(
                'Se pidió el precio de %(piece)s a Taller (cotización %(request)s).',
                piece=request.product_tmpl_id.sudo().name, request=request.display_name))
        return True

    def _assign_quote_number(self):
        """Número consecutivo de la empresa que cotiza (si lo tiene encendido en Ajustes > Taller)."""
        for request in self.sudo().filtered(lambda r: not r.quote_number).sorted('id'):
            company = request.company_id
            if company.workshop_quote_number_enabled:
                request.quote_number = company._workshop_next_quote_number()

    def action_send_price(self):
        """Taller envía su precio: es lo que Taller le cobra a la empresa. Queda en la línea de la
        cotización como «Precio de Taller» (y como costo para el margen) y empieza la vigencia; la
        vendedora pone el precio para su cliente."""
        if not self._is_pricer():
            raise UserError(_('Solo Taller envía precios.'))
        for request in self:
            if request.state not in ('requested', 'quoted'):
                raise UserError(_('La solicitud %s no está esperando precio.', request.name))
            if request.workshop_price <= 0:
                raise UserError(_('Captura el precio de %s: materiales y fabricación.', request.name))
            order = request.sale_order_id.sudo()
            if order.state not in ('draft', 'sent'):
                raise UserError(_('La cotización %s ya no está abierta.', order.name))
            line_vals = {'workshop_cost': request.workshop_price}
            if request.state == 'requested':
                # Primer precio de Taller: el precio al cliente queda en blanco (no el de lista) para
                # que la vendedora lo ponga con «Poner precio para mi cliente».
                line_vals['price_unit'] = 0
            if 'purchase_price' in request.sale_line_id._fields:
                line_vals['purchase_price'] = request.workshop_price
            request.sale_line_id.sudo().write(line_vals)
            request.write({'state': 'quoted', 'quoted_date': fields.Datetime.now(),
                           'quoted_by': self.env.user.id})
            order.write({'price_start_date': fields.Datetime.now(),
                         'price_override_by': False, 'price_override_date': False})
            price = request._format_price()
            extra = request.sudo()._price_notice_extra()
            notice = _('Taller cotizó %(piece)s en %(price)s (venta %(order)s): es lo que Taller le cobra '
                       'a %(company)s. Abre tu cotización y pulsa «Poner precio para mi cliente». '
                       'Precio del oro vigente hasta el %(until)s.', piece=request.product_tmpl_id.sudo().name,
                       price=price, order=request.sale_order_name, company=request.sudo().company_id.name,
                       until=order._format_valid_until())
            request._post_notice('%s\n%s' % (notice, extra) if extra else notice, request._seller_partners())
            order.message_post(
                body=Markup('%s<br/>%s') % (
                    _('Taller cotizó %(piece)s en %(price)s (%(request)s), precio de Taller a la empresa. '
                      'Precio vigente hasta el %(until)s.',
                      piece=request.product_tmpl_id.sudo().name, price=price, request=request.display_name,
                      until=order._format_valid_until()),
                    '\n'.join(filter(None, [request.sudo()._price_notice_extra(), request.price_note]))),
                author_id=self.env.user.partner_id.id)
        return True

    def _price_notice_extra(self):
        """Texto que acompaña al precio de Taller (la hoja de cotización agrega sus leyendas)."""
        self.ensure_one()
        return ''

    def _format_price(self):
        self.ensure_one()
        price = self.sudo().workshop_price   # también en avisos que dispara quien no ve costos
        if self.entry_type == 'direct' and not price:
            return _('sin cotizar (venta directa: Taller pone su costo al final)')
        return format_amount(self.env, price, self.currency_id)

    def _folio_description(self):
        self.ensure_one()
        return '\n\n'.join(filter(None, [(self.specs or '').strip(), (self.notes or '').strip()]))

    def _create_folios(self):
        """Venta confirmada: la información pasa sola al folio (empresa que vendió = prefijo),
        con la descripción y una copia de las fotos. Queda en la primera etapa hasta que Taller
        la acepte y le ponga taller y fechas."""
        Folio = self.env['folio.folio'].sudo()
        for request in self.sudo().filtered(lambda r: not r.folio_id).sorted(lambda r: (r.sale_line_id.sequence, r.sale_line_id.id)):
            # Piezas hermanas: la segunda fabricación de la misma venta continúa el folio de la primera.
            base = request.company_id.workshop_sibling_folio_enabled and request.sudo().search([
                ('sale_order_id', '=', request.sale_order_id.id), ('folio_id', '!=', False),
                ('folio_id.set_parent_id', '=', False), ('id', '!=', request.id)], order='id', limit=1).folio_id
            photos = self.env['ir.attachment']
            for photo in request.photo_ids.sorted('id'):
                photos |= photo.copy({'res_model': 'folio.folio', 'res_id': 0, 'res_field': False})
            folio = Folio.create({
                'company_id': request.company_id.id,
                'description': request._folio_description(),
                'photo_ids': [Command.set(photos.ids)],
                'is_express': request.is_express,
                'commitment_date': request.commitment_date,
                'client_date': request.commitment_date,
                'entry_type': request.entry_type,
                'set_parent_id': base.id if base else False,
            })
            request.folio_id = folio
            folio._workshop_refresh_spec_tags()
            folio.message_post(body=_('Folio creado automáticamente al confirmarse la venta %(order)s '
                                      '(solicitud %(request)s).', order=request.sale_order_name,
                                      request=request.name))
            if request.engraving_text:
                files = self.env['ir.attachment']
                for attachment in (request.engraving_file_ids | request.engraving_reference_ids).sorted('id'):
                    files |= attachment.copy({'res_model': 'folio.folio', 'res_id': folio.id, 'res_field': False})
                folio.message_post(
                    body=_('Grabado láser: «%(text)s» · tipografía %(font)s. Adjuntos: el archivo con el mensaje y la '
                           'imagen de referencia.', text=request.engraving_text, font=request.engraving_font_id.name),
                    attachment_ids=files.ids)

    def _on_sale_confirmed(self):
        """Desde action_confirm de la venta: folio automático y la pieza pasa a la revisión de
        material (la encargada revisa piedras, arma el sobre y la libera a Taller). Si la empresa
        no usa la revisión de material (Ajustes > Taller), la pieza pasa directo a Taller."""
        direct = self.filtered(lambda r: not r.company_id.sudo().workshop_material_review_enabled)
        review = self - direct
        self.sudo().write({'state': 'material'})
        self._create_folios()
        if direct:
            direct.sudo().write({'state': 'won'})
            for request in direct:
                body = _('Venta confirmada: %(company)s vendió %(piece)s (venta %(order)s, folio %(folio)s); precio de '
                         'Taller %(price)s. Falta «Autorizar entrada y poner fechas» (en el folio).',
                         company=request.sudo().company_id.name, piece=request.product_tmpl_id.sudo().name,
                         order=request.sale_order_name, folio=request.folio_id.code, price=request._format_price())
                request._post_notice(body, request._entry_partners() | request._seller_partners())
                # El folio lo ve también quien arma sobres: sin precio de Taller.
                request.folio_id.sudo().message_post(body=_(
                    'Venta confirmada: %(company)s vendió %(piece)s (venta %(order)s). Falta «Autorizar entrada y '
                    'poner fechas».', company=request.sudo().company_id.name,
                    piece=request.product_tmpl_id.sudo().name, order=request.sale_order_name))
        for request in review:
            body = _('Venta confirmada: %(company)s vendió %(piece)s (venta %(order)s, folio %(folio)s). '
                     'Revisa qué piedras lleva, arma el sobre y pulsa «Liberar a Taller».',
                     company=request.sudo().company_id.name, piece=request.product_tmpl_id.sudo().name,
                     order=request.sale_order_name, folio=request.folio_id.code)
            if request.company_material:
                body = '%s\n%s\n%s' % (body, _('Piedras que pide la cotización:'), request.company_material)
                request.folio_id.sudo().message_post(body=_('Material que debe entregar %(company)s:\n%(lines)s',
                                                            company=request.sudo().company_id.name,
                                                            lines=request.company_material))
            manager = request._material_manager()
            if manager:
                request.sudo().activity_schedule(
                    'mail.mail_activity_data_todo', user_id=manager.id,
                    summary=_('Revisar material · folio %s', request.folio_id.code), note=body)
            request._post_notice(body, request._material_partners(), only_them=True)

    def _material_manager(self):
        """La encargada del material de la empresa (si no hay, la vendedora)."""
        self.ensure_one()
        return self.sudo().company_id.workshop_material_user_id or self.sudo().user_id

    def _material_partners(self):
        """Quien revisa y entrega el material: la encargada de la empresa y quienes tienen
        «Revisa material para Taller» en esa empresa (si no hay nadie, la vendedora)."""
        partners = self.env['res.partner']
        team = self.env.ref(GROUP_MATERIAL).sudo().user_ids.filtered(lambda u: u.active and not u.share)
        for request in self.sudo():
            mine = request.company_id.workshop_material_user_id.partner_id
            mine |= team.filtered(lambda u: request.company_id in u.company_ids).partner_id
            partners |= mine or request.user_id.partner_id
        return partners

    def _check_material_reviewer(self):
        if not self._is_material_reviewer():
            raise UserError(_('Solo la encargada del material (Revisa material para Taller) puede hacer esto.'))

    def action_release_to_workshop(self):
        """La encargada revisó el material: la pieza pasa a Taller para que la autorice y le
        ponga fechas. Puede liberarse con piedras por llegar (quedan anotadas)."""
        self._check_material_reviewer()
        for request in self:
            if request.state != 'material':
                raise UserError(_('La pieza %s no está en revisión de material.', request.name))
            request.sudo().write({'state': 'won', 'material_checked_by': self.env.user.id,
                                  'material_checked_date': fields.Datetime.now()})
            request.sudo().activity_ids.filtered(
                lambda a: a.activity_type_id == self.env.ref('mail.mail_activity_data_todo')).action_feedback(
                feedback=_('Material revisado y liberado a Taller.'))
            folio = request.folio_id.sudo()
            folio._workshop_refresh_spec_tags()
            rows = folio._material_rows()
            envelope = '\n'.join('• %g %s %s%s' % (r.qty_in, r.uom_name or '', r.product_id.display_name,
                                                   (' (S/N %s)' % r.lot_name) if r.lot_name else '')
                                  for r in rows if r.qty_in) or _('(sin piedras de la empresa)')
            body = _('%(company)s liberó %(piece)s a Taller (venta %(order)s, folio %(folio)s); precio de Taller '
                     '%(price)s. Falta «Autorizar entrada y poner fechas» (en el folio).\nSobre:\n%(envelope)s',
                     company=request.sudo().company_id.name, piece=request.product_tmpl_id.sudo().name,
                     order=request.sale_order_name, folio=folio.code, price=request._format_price(),
                     envelope=envelope)
            folio_body = _('%(company)s liberó %(piece)s a Taller (venta %(order)s). Falta «Autorizar entrada y poner '
                           'fechas».\nSobre:\n%(envelope)s', company=request.sudo().company_id.name,
                           piece=request.product_tmpl_id.sudo().name, order=request.sale_order_name,
                           envelope=envelope)
            if request.material_note:
                body = '%s\n%s %s' % (body, _('Por llegar:'), request.material_note)
                folio_body = '%s\n%s %s' % (folio_body, _('Por llegar:'), request.material_note)
            request._post_notice(body, request._entry_partners() | request._seller_partners())
            # El folio lo ve también quien arma sobres: sin precio de Taller.
            folio.message_post(body=folio_body, author_id=self.env.user.partner_id.id)
        return True

    def action_open_envelope(self):
        """Registrar las piedras que entran al sobre (con número de serie y corte)."""
        self.ensure_one()
        self._check_material_reviewer()
        if self.state not in ('material', 'won', 'accepted'):
            raise UserError(_('El sobre se arma cuando la venta ya se confirmó.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Piedras del sobre · folio %s', self.folio_id.code),
            'res_model': 'workshop.envelope.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def action_open_stone_purchase(self):
        """No hay la piedra: solicitud de compra a la empresa del grupo que compra (Corpdiam)."""
        self.ensure_one()
        self._check_material_reviewer()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Pedir piedras · folio %s', self.folio_id.code),
            'res_model': 'workshop.stone.purchase.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def _envelope_url(self):
        """El QR del sobre abre el folio (cuando estén los teléfonos de Taller, abrirá su página)."""
        self.ensure_one()
        base = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        return '%s/odoo/action-corpdiam_folio.folio_folio_action/%s' % (base, self.folio_id.id)

    def _envelope_qr(self):
        """PNG del QR en base64 (va dentro del PDF, no depende de otra petición)."""
        self.ensure_one()
        png = self.env['ir.actions.report'].barcode('QR', self._envelope_url(), width=220, height=220)
        return base64.b64encode(png).decode()

    def _envelope_stones(self):
        """Piedras del sobre para imprimir: [(producto, serie, corte, cantidad, unidad)]."""
        self.ensure_one()
        cuts = dict(self.env['stock.lot']._fields['stone_cut']._description_selection(self.env))
        return [(r._stone_label(), r.lot_name or '', cuts.get(r.stone_cut, ''), r.qty_in, r.uom_name or '')
                for r in self.folio_id.sudo()._material_rows() if r.qty_in]

    def action_print_envelope(self):
        """Sin botón (la reemplazó la etiqueta 10 × 5); se conserva para que las bases con la vista
        anterior actualicen sin error."""
        return self.action_print_envelope_label()

    def action_print_envelope_label(self):
        self.ensure_one()
        if not self.folio_id:
            raise UserError(_('La etiqueta se imprime cuando la pieza ya tiene folio.'))
        return self.env.ref('corpdiam_workshop_quote.action_report_workshop_envelope_label').report_action(self, config=False)

    def _label_values(self):
        """Lo que va en la etiqueta de 10 × 5 cm del sobre: folio, descripción compacta (con la vendedora),
        piedras como las anota Taller («1 - 0.25 meele lab») y lo que falta por llegar.
        Sin precio de venta ni nombre de la clienta (minuta con la Dra., 18-dic: se habla por folio)."""
        self.ensure_one()
        folio = self.folio_id.sudo()
        description = folio._compact_text(with_price=False)
        if len(description) > 300:
            description = description[:297].rstrip() + '…'
        stones = []
        for row in folio._material_rows().filtered('qty_in'):
            label = row._stone_label(short=True)   # «2.02 ct | 8.10 × 6.90 × 4.50 mm | diamante lab cushion»
            serial = ' | S/N %s' % row.lot_name if row.lot_name and row.lot_name not in label else ''
            stones.append('%g - %s%s' % (row.qty_in, label, serial))
        return {
            'folio': folio.code or self.name,
            'description': description,
            'stones': stones,
            'missing': ' '.join((self.material_note or '').split()),
            'express': self.is_express,
        }

    def action_open_accept(self):
        """Producción autoriza la entrada de la pieza: taller de trabajo, fechas y, si el sobre ya
        llegó, la recepción (un solo paso; antes eran autorizar, trasladar y confirmar recepción)."""
        self.ensure_one()
        if not self._can_authorize_entry():
            raise UserError(_('Solo Taller autoriza la entrada de las piezas.'))
        if self.state != 'won':
            raise UserError(_('Solo se autoriza una pieza con la venta confirmada y el material liberado.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Autorizar entrada · %s', self.folio_id.code or self.sale_order_name),
            'res_model': 'workshop.accept.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def _create_workshop_order(self):
        """Al autorizar: cotización de Taller a la empresa que vendió, al precio de Taller.
        Se queda como cotización hasta cerrar el costo real (pieza entregada); al confirmarse,
        la regla entre empresas crea sola la compra en esa empresa. Sin proyecto ni tareas:
        el avance se sigue en el folio."""
        self.ensure_one()
        if self.workshop_order_id:
            return self.workshop_order_id
        taller = self.env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)
        if not taller:
            raise UserError(_('Falta indicar cuál empresa es el Taller: en la ficha de la empresa, '
                              'pestaña Taller, marca «Es el Taller».'))
        if taller == self.company_id:
            return self.env['sale.order']
        line = self.sale_line_id.sudo()
        Order = self.env['sale.order'].sudo().with_company(taller).with_context(
            allowed_company_ids=taller.ids, skip_price_validity=True)
        order = Order.create({
            'company_id': taller.id,
            'partner_id': self.company_id.partner_id.id,
            'user_id': self.env.user.id,
            'client_order_ref': '%s / %s' % (self.sale_order_name, self.folio_id.code or self.name),
            'origin': self.sale_order_name,
            'order_line': [Command.create({
                'product_id': line.product_id.id,
                'name': line.name,
                'product_uom_qty': line.product_uom_qty,
                'price_unit': self.workshop_price,
                'workshop_no_project': True,
            })],
        })
        self.sudo().workshop_order_id = order
        return order

    def _start_final_cost(self):
        """El costo real arranca con lo cotizado; Taller lo ajusta con lo que de verdad se usó."""
        for request in self.sudo().filtered(lambda r: not r.final_cost_line_ids):
            request.write({
                'final_cost_line_ids': [Command.create({
                    'phase': 'final', 'sequence': line.sequence, 'kind': line.kind,
                    'description': line.description, 'quantity': line.quantity, 'uom': line.uom,
                    'waste_percent': line.waste_percent, 'unit_cost': line.unit_cost,
                    'supplied_by_company': line.supplied_by_company,
                }) for line in request.cost_line_ids],
                'final_labor_cost': request.labor_cost,
                'final_profit_percent': request.profit_percent,
            })

    def action_close_cost(self):
        """Pieza entregada: Taller cierra el costo real; se confirma la venta de Taller (y la
        regla entre empresas crea la compra en la empresa) para que Administración la pague."""
        if not self._is_pricer():
            raise UserError(_('Solo Taller cierra el costo.'))
        for request in self:
            if request.state != 'accepted':
                raise UserError(_('La pieza %s no está en Taller.', request.name))
            folio = request.folio_id.sudo()
            if not folio.is_final_stage:
                raise UserError(_('El costo se cierra cuando la pieza ya pasó Calidad y se entregó: '
                                  'el folio %(code)s está en «%(stage)s».', code=folio.code, stage=folio.stage_id.name))
            folio.invalidate_recordset(['workshop_material_pending', 'workshop_material_open',
                                        'workshop_material_summary', 'workshop_material_ids'])
            if folio.workshop_material_pending:
                raise UserError(_('Hay material del folio %(code)s pedido y todavía sin entregar. La encargada lo '
                                  'entrega y valida, o lo cancela si ya no se necesita:\n\n%(pending)s',
                                  code=folio.code, pending=folio.workshop_material_pending))
            if folio.workshop_material_open:
                raise UserError(_('Antes de cerrar el costo, cuadra el material de la empresa en el folio %(code)s '
                                  '(pestaña Material): «Usado en la pieza», devolver el sobrante o lo que se '
                                  'perdió.\n\n%(summary)s',
                                  code=folio.code, summary=folio.workshop_material_summary))
            order = request.workshop_order_id.sudo() or request._create_workshop_order()
            amount = request._workshop_close_amount(order)
            if amount <= 0 and not request._workshop_free_of_charge():
                raise UserError(_('Captura el costo real de %s.', request.name))
            waiting_approval = False
            if order:
                order = order._workshop_env()
                if order.state in ('draft', 'sent'):
                    request._workshop_apply_close(order)
                    waiting_approval = order._workshop_needs_approval()
                    if waiting_approval:
                        if order.approval_state != 'pending':
                            order.action_request_approval()
                    else:
                        order.action_confirm()
                        order._workshop_after_close_confirm()
                elif request._workshop_close_differs(order):
                    order.message_post(body=_('Costo real cerrado en %s: la venta ya estaba confirmada, '
                                              'revisa el precio con Administración.',
                                              format_amount(self.env, amount, request.currency_id)))
            request.sudo().write({'state': 'closed', 'closed_date': fields.Datetime.now(),
                                  'closed_by': self.env.user.id})
            price = format_amount(self.env, amount, request.currency_id)
            if waiting_approval:
                body = _('Taller cerró el costo de %(piece)s (folio %(folio)s): %(price)s. La venta de Taller '
                         '%(order)s espera la autorización del supervisor; al aprobarse se confirma sola y la '
                         'compra queda en %(company)s para Administración.',
                         piece=request.product_tmpl_id.sudo().name, folio=folio.code, price=price,
                         order=order.name, company=request.sudo().company_id.name)
            elif not order:
                # Sin venta entre empresas (la venta ya es de Taller, o Taller no cobra la pieza).
                body = request._workshop_close_body_no_order(folio, price)
            else:
                body = _('Taller cerró el costo de %(piece)s (folio %(folio)s): %(price)s. Venta de Taller %(order)s '
                         'confirmada; la compra queda en %(company)s para Administración.',
                         piece=request.product_tmpl_id.sudo().name, folio=folio.code, price=price,
                         order=order.name or '—', company=request.sudo().company_id.name)
            request._post_notice(body, request._entry_partners() | request._seller_partners())
            # El folio lo ve también quien arma sobres: sin el costo.
            folio.message_post(body=_('Taller cerró el costo real de %(piece)s (folio %(folio)s).',
                                      piece=request.product_tmpl_id.sudo().name, folio=folio.code),
                               author_id=self.env.user.partner_id.id)
        return True

    def _workshop_close_body_no_order(self, folio, price):
        """Aviso del cierre cuando no hay venta de Taller a otra empresa."""
        self.ensure_one()
        return _('Taller cerró el costo real de %(piece)s (folio %(folio)s): %(price)s.',
                 piece=self.product_tmpl_id.sudo().name, folio=folio.code, price=price)

    # Puntos de extensión del cierre (el costeo con productos «Costos-*» los reemplaza).
    def _workshop_free_of_charge(self):
        """Pieza que Taller no cobra (por ejemplo, una reentrada por garantía)."""
        return False

    def _workshop_close_amount(self, order):
        return self.final_price

    def _workshop_apply_close(self, order):
        order.order_line[:1].write({'price_unit': self.final_price})

    def _workshop_close_differs(self, order):
        return bool(order.currency_id.compare_amounts(order.order_line[:1].price_unit, self.final_price))

    def action_open_workshop_order(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order',
                'res_id': self.workshop_order_id.id, 'view_mode': 'form'}

    def action_open_folio(self):
        self.ensure_one()
        view = self.env.ref('corpdiam_workshop_quote.folio_folio_view_form_readonly')
        return {
            'type': 'ir.actions.act_window', 'res_model': 'folio.folio', 'res_id': self.folio_id.id,
            'view_mode': 'form',
            'views': [(False if self._is_pricer() else view.id, 'form')],
        }

    def action_find_similar(self):
        """Botón de Taller: vuelve a buscar trabajos similares."""
        if not self._is_pricer():
            raise UserError(_('Solo Taller busca trabajos similares.'))
        return self._find_similar()

    def _find_similar(self):
        """Busca piezas ya vendidas parecidas (mismas etiquetas y mismo tipo de fabricación)
        y guarda una copia con su precio, foto y descripción para consultarla aquí. Corre como
        superusuario: compara con ventas de todas las empresas del grupo; quien la llama ya revisó
        que puede (Taller con su botón, o la vendedora al enviar su propia solicitud)."""
        Similar = self.env['workshop.similar.work'].sudo()
        for request in self:
            request.sudo().similar_ids.unlink()
            Similar.create(request.sudo()._similar_values())
        return True

    def _tag_matcher(self):
        """Las reglas de etiquetas se leen una vez y se comparan muchas descripciones."""
        rules = [(rule.tag_id.id, [' %s ' % kw for kw in rule._normalized_keywords()])
                 for rule in self.env['folio.tag.rule'].sudo().search([])]

        def match(text):
            haystack = ' %s ' % normalize_text(text)
            return {tag_id for tag_id, kws in rules if any(kw in haystack for kw in kws)}
        return match

    def _similar_values(self):
        self.ensure_one()
        match = self._tag_matcher()
        my_tags = set(self.tag_ids.ids)
        lines = self.env['sale.order.line'].search([
            ('id', '!=', self.sale_line_id.id),
            ('order_id.state', '=', 'sale'), ('display_type', '=', False), ('price_unit', '>', 0),
            ('product_template_id.workshop_kind', '=', 'fabrication'),
        ], order='id desc', limit=SIMILAR_CANDIDATES)
        scored = []
        for line in lines:
            tags = match(' '.join(filter(None, [line.product_template_id.name, line.name])))
            score = len(my_tags & tags) * 2
            if line.product_template_id == self.product_tmpl_id:
                score += 3
            if score:
                scored.append((score, line.id, line, list(tags)))
        scored.sort(key=lambda s: (-s[0], -s[1]))
        values = []
        for score, _lid, line, tags in scored[:SIMILAR_LIMIT]:
            order = line.order_id
            values.append({
                'request_id': self.id,
                'score': score,
                'source': order.name,
                'company_id': order.company_id.id,
                'date': order.date_order and order.date_order.date(),
                'product_name': line.product_template_id.name,
                'description': line.name,
                'price': line.price_unit,
                'workshop_price': line.workshop_cost,
                'currency_id': line.currency_id.id,
                'image': self._order_photo(order) or line.product_template_id.image_256,
                'tag_ids': [(6, 0, tags)],
            })
        return values

    def _order_photo(self, order):
        photos = self.env['ir.attachment'].search([
            ('res_model', '=', 'sale.order'), ('res_id', '=', order.id),
            ('mimetype', 'like', 'image/'), ('res_field', '=', False)], order='id', limit=10)
        return first_readable_image(photos)

    def action_cancel(self):
        self.check_access('write')
        return self._workshop_cancel()

    def _workshop_cancel(self):
        """Cancela las solicitudes que todavía no entran a Taller (la venta se canceló)."""
        self.filtered(lambda r: r.state not in ('material', 'won', 'accepted', 'cancel')).sudo().write({'state': 'cancel'})
        return True

    def action_open_sale_order(self):
        """Para la vendedora: regresar a su cotización."""
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order',
                'res_id': self.sale_order_id.id, 'view_mode': 'form'}


class WorkshopQuoteCostLine(models.Model):
    _name = 'workshop.quote.cost.line'
    _description = 'Material en el precio de Taller'
    _order = 'sequence, id'

    request_id = fields.Many2one('workshop.quote.request', required=True, ondelete='cascade', index=True)
    phase = fields.Selection([('quote', 'Cotización'), ('final', 'Costo real')], default='quote', required=True)
    sequence = fields.Integer(default=10)
    kind = fields.Selection(
        [('gold', 'Oro'), ('platinum', 'Platino'), ('diamond', 'Diamante'), ('melee', 'Melees'),
         ('gem', 'Gema'), ('other', 'Otro')],
        string='Material', required=True, default='gold')
    description = fields.Char(string='Detalle', help='Por ejemplo: oro blanco 14K, diamante oval 1 ct.')
    quantity = fields.Float(string='Cantidad', default=1.0, digits=(12, 3))
    uom = fields.Char(string='Unidad', default='g', help='g, ct, pz…')
    waste_percent = fields.Float(
        string='Merma %', compute='_compute_waste_percent', store=True, readonly=False, precompute=True,
        digits=(5, 2), help='Lo que se pierde al fundir, limar, lijar y pulir. En oro y platino '
                           'se pone 10% de entrada; cámbialo si esta pieza lleva otra.')
    waste_qty = fields.Float(string='Merma', compute='_compute_subtotal', store=True, digits=(12, 3))
    charged_qty = fields.Float(string='Cantidad a cobrar', compute='_compute_subtotal', store=True,
                               digits=(12, 3), help='Cantidad de la pieza + merma.')
    supplied_by_company = fields.Boolean(
        string='Lo entrega la empresa', compute='_compute_supplied_by_company', store=True, readonly=False,
        precompute=True, help='Diamantes, melees y gemas los entrega la empresa en el sobre: se anotan '
                              'para saber qué debe entregar, pero Taller no los cobra.')
    unit_cost = fields.Monetary(string='Costo unitario', help='Lo que le costó a Taller (en existencia).')
    currency_id = fields.Many2one(related='request_id.currency_id')
    subtotal = fields.Monetary(string='Importe', compute='_compute_subtotal', store=True)

    @api.depends('kind')
    def _compute_supplied_by_company(self):
        for line in self:
            line.supplied_by_company = line.kind in STONE_KINDS

    def _kind_label(self):
        return dict(self._fields['kind']._description_selection(self.env))[self.kind]

    @api.depends('kind')
    def _compute_waste_percent(self):
        for line in self:
            line.waste_percent = METAL_WASTE_PERCENT if line.kind in METAL_KINDS else 0.0

    @api.depends('quantity', 'waste_percent', 'unit_cost', 'supplied_by_company')
    def _compute_subtotal(self):
        for line in self:
            line.waste_qty = line.quantity * (line.waste_percent or 0.0) / 100.0
            line.charged_qty = line.quantity + line.waste_qty
            line.subtotal = 0.0 if line.supplied_by_company else line.charged_qty * line.unit_cost


class WorkshopSimilarWork(models.Model):
    """Copia de una pieza ya vendida, para consultarla sin abrir la venta de otra empresa."""
    _name = 'workshop.similar.work'
    _description = 'Trabajo similar'
    _order = 'score desc, date desc, id'

    request_id = fields.Many2one('workshop.quote.request', required=True, ondelete='cascade', index=True)
    score = fields.Integer(string='Parecido')
    source = fields.Char(string='Venta')
    company_id = fields.Many2one('res.company', string='Empresa')
    date = fields.Date(string='Fecha')
    product_name = fields.Char(string='Pieza')
    description = fields.Text(string='Descripción')
    price = fields.Monetary(string='Precio al cliente')
    workshop_price = fields.Monetary(string='Precio de Taller', groups=SEE_COSTS)
    currency_id = fields.Many2one('res.currency')
    image = fields.Image(string='Foto', max_width=256, max_height=256)
    tag_ids = fields.Many2many('folio.tag', 'workshop_similar_work_tag_rel', 'work_id', 'tag_id',
                               string='Etiquetas')
