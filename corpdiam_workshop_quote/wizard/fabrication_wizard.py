# Desarrollado por Carolina Ruiz (Corpdiam).
import json
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools.mimetypes import guess_mimetype

from odoo.addons.corpdiam_folio.models.folio import MIN_PHOTOS

from odoo.addons.corpdiam_folio.models.image_tools import is_readable_image

from ..models.photo_check import distinct_photo_count
from ..models.product_attribute import parse_number
from ..models.workshop_rules import express_limit, is_express_by_date

CARDS_MAX = 10  # con más opciones se muestra una lista desplegable
EMPTY_VALUE = re.compile(r'^[\s\-"\'.]*$')


def is_empty_value(text):
    """Los productos traen opciones de relleno ('----', '" "', vacío) como primera opción."""
    return bool(EMPTY_VALUE.match(text or ''))


def clean_specs(text):
    """Quita las líneas «Opción: ----» de la descripción: no dicen nada a Taller."""
    lines = []
    for line in (text or '').splitlines():
        label, sep, value = line.partition(':')
        if sep and is_empty_value(value):
            continue
        lines.append(line)
    return '\n'.join(lines)


# Orden de la descripción para Taller (minuta con la Dra., 18-dic): fabricación, tipo de pieza, talla,
# metal, piedras (corte, tamaño y medidas en mm), medidas de la argolla, boquilla y uñas, lo demás y el
# grabado al final. Se decide por el nombre de la opción; dentro de cada grupo queda como venía.
SPEC_ORDER = [
    (8, r'grabado'),  # primero, para que «Estilo de grabado» no caiga en «estilo»
    (1, r'tipo de (pieza|anillo)|categor|estilo|descripci'),
    (2, r'^talla'),
    (3, r'metal|kilat'),
    (4.6, r'serie|certificado'),                      # piedras: corte, luego tamaño, luego número de serie
    (4.3, r'tamano|\bct\b|\bmm\b|mel+e|cantidad'),
    (4, r'corte|shape|forma|piedra|diamante|gema|halo|pave|cobertura|montado'),
    (5, r'ancho|grosor|alto|brazo|argolla|banda|largo|longitud|medida'),
    (6, r'boquilla|\bunas?\b'),
]
SPEC_OTHER = 7


def _spec_rank(label):
    from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text
    text = normalize_text(label)
    for rank, pattern in SPEC_ORDER:
        if re.search(pattern, text):
            return rank
    return SPEC_OTHER


def order_specs(text):
    """Acomoda las opciones de la descripción en el orden de importancia de Taller. Las líneas sin
    «Opción: valor» (el nombre de la fabricación y su descripción) quedan arriba."""
    lines = (text or '').splitlines()
    head, options = [], []
    for index, line in enumerate(lines):
        label, sep, _value = line.partition(':')
        if sep and label.strip():
            options.append((_spec_rank(label), index, line))
        else:
            head.append(line)
    return '\n'.join(head + [line for _rank, _index, line in sorted(options)])


# Cotización para el cliente (22-dic, la usuaria): la misma descripción pero compacta, en pocos renglones:
#   Anillo  |  Diseño  |  Talla 7.25  |  Oro Blanco 14K
#   Diamante: Cushion  |  2.02 ct  |  IGI 816619009 LG
#   Pavé: Medio Brazo  |  Meeles: Oval  |  0.04 ct
#   Ancho de Brazo: 1.6 mm  |  Tipo Uña: Boleadas
# Taller sigue recibiendo la descripción con una opción por renglón (specs de la solicitud).
MEELES = re.compile(r'me+l+e+s?')
STONE_ROW = re.compile(r'^(diamante|piedra)( \d+)?$')
BARE_NUMBER = re.compile(r'^\d*\.?\d+$')


def _meeles_size(value):
    value = value.strip()
    if BARE_NUMBER.match(value):
        return '%s ct' % ('0' + value if value.startswith('.') else value)
    return value


def client_specs(text):
    """Convierte la descripción para Taller (una «Opción: valor» por renglón) en la versión compacta del cliente.
    Los renglones sin «Opción:» (el nombre de la pieza y la descripción libre) se quedan como vienen."""
    from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text
    head, main, stones, groups, details, tail = [], [], [], {}, [], []
    order = []   # pavé / halo en el orden en que salen
    for line in (text or '').splitlines():
        label, sep, value = line.partition(':')
        label, value = label.strip(), value.strip()
        if not (sep and label and value):
            (tail if main or stones or details else head).append(line)
            continue
        key = normalize_text(label)
        rank = _spec_rank(label)
        if rank == 8:                       # grabado: al final, como viene
            tail.insert(0, line.strip())
        elif STONE_ROW.match(key):          # «Diamante 1: Pear  |  3.3 ct  |  …» ya viene compacto
            stones.append(line.strip())
        elif MEELES.search(key):
            group = 'halo' if 'halo' in key else 'pave' if 'pave' in key else ''
            entry = groups.setdefault(group, {'title': '', 'value': '', 'meeles': [None, None], 'extra': []})
            if group and group not in order:
                order.append(group)
            if re.search(r'tamano|\bct\b|\bmm\b', key):
                entry['meeles'][1] = _meeles_size(value)
            else:
                entry['meeles'][0] = value
        elif key in ('pave', 'halo'):
            entry = groups.setdefault(key, {'title': '', 'value': '', 'meeles': [None, None], 'extra': []})
            entry.update(title=label, value=value)
            if key not in order:
                order.append(key)
        elif 'montado' in key:              # el montado es del pavé (depende de él en el formulario)
            groups.setdefault('pave', {'title': '', 'value': '', 'meeles': [None, None], 'extra': []})
            groups['pave']['extra'].append('Montado %s' % value)
            if 'pave' not in order:
                order.append('pave')
        elif rank in (1, 3):
            main.append(value)
        elif rank == 2:
            main.append('%s %s' % (label.capitalize() if label.isupper() else label, value))
        else:
            details.append('%s: %s' % (label.capitalize() if label.isupper() else label, value))
    rows = []
    if main:
        rows.append(SEP.join(main))
    rows += stones
    for group in order + ([''] if '' in groups else []):
        entry = groups[group]
        meeles = SEP.join(filter(None, entry['meeles']))
        parts = (['%s: %s' % (entry['title'], entry['value'])] if entry['title'] else []) + entry['extra']
        if meeles:
            parts.append('Meeles: %s' % meeles)
        if parts:
            rows.append(SEP.join(parts))
    if details:
        rows.append(SEP.join(details))
    return '\n'.join(head + rows + tail)


# Piedras (19-dic, la usuaria): las opciones de cada diamante (corte, tamaño, número de serie, medida) van juntas;
# si el diamante 2 no va (N/A), no se pregunta lo demás del 2 ni nada del 3.
NA_VALUE = re.compile(r'^(n a|na|no aplica|ningun[oa]?|no lleva)$')
STONE_KINDS = [
    ('serial', r'numero de serie|certificad'),
    ('mm', r'(diamante|piedra).*\bmm\b|medida.*(diamante|piedra)'),
    ('size', r'tamano de (diamante|piedra)|(diamante|piedra).*\bct\b'),
    ('cut', r'corte.*(diamante|piedra)'),
]
STONE_ORDER = {'cut': 0, 'size': 1, 'serial': 2, 'mm': 3}
SEP = '  |  '


def is_na_value(text):
    from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text
    return bool(NA_VALUE.match(normalize_text(text)))


def stone_slot(attribute_name):
    """('Cortes Diamante 2') -> (2, 'cut'); ('Tamaño de diamante ct') -> (1, 'size'); lo demás -> (0, None)."""
    from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text
    text = normalize_text(attribute_name)
    for kind, pattern in STONE_KINDS:
        if re.search(pattern, text):
            number = re.search(r'(\d+)$', text)
            return (int(number.group(1)) if number else 1), kind
    return 0, None


# Dentro del bloque «Diamante 2» basta el nombre corto de la opción.
def not_chosen(line):
    """La opción quedó sin elegir: N/A, «No aplica», «----» o vacía (sin valor propio escrito)."""
    value = line.value_id
    return not value or (not (line.custom_value or '').strip()
                         and (is_na_value(value.name) or (is_empty_value(value.name) and not value.is_custom)))


ARM_WIDTH = re.compile(r'^(ancho|grosor) de (brazo|argolla)')


def form_order(attr_lines):
    """Orden del formulario (22-dic): como viene en el producto, pero lo que depende de otra opción va justo debajo
    de ella, y el ancho del brazo va antes de las opciones que abren más preguntas (pavé, halo)."""
    from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text
    lines = list(attr_lines.sorted(lambda l: (l.sequence, l.id)))
    present = {line.attribute_id for line in lines}
    is_child = lambda l: l.attribute_id.workshop_parent_id in present and l.attribute_id.workshop_parent_id != l.attribute_id
    parents = {l.attribute_id.workshop_parent_id for l in lines if is_child(l)}
    top = [l for l in lines if not is_child(l)]
    first_parent = next((i for i, l in enumerate(top) if l.attribute_id in parents), None)
    if first_parent is not None:
        widths = [l for l in top[first_parent:] if ARM_WIDTH.search(normalize_text(l.attribute_id.name))]
        top = [l for l in top if l not in widths]
        top[first_parent:first_parent] = widths
    ordered, placed = [], set()

    def place(line):
        if line.id in placed:
            return
        placed.add(line.id)
        ordered.append(line)
        for child in lines:
            if is_child(child) and child.attribute_id.workshop_parent_id == line.attribute_id:
                place(child)
    for line in top:
        place(line)
    for line in lines:   # hijos de una madre que se repite o en ciclo: al final, como venían
        place(line)
    return ordered


STONE_SHORT = {'cut': 'Corte', 'size': 'Tamaño (ct)', 'serial': 'Número de serie', 'mm': 'Medida (mm)'}


class WorkshopFabricationWizard(models.TransientModel):
    """«+ Fabricación» / «+ Servicio» en la cotización: se elige la pieza, sus opciones en
    tarjetas con imagen (los atributos del producto) y se arma la descripción sola.
    En fabricación también se capturan la descripción de la vendedora y las fotos, que van
    en la solicitud a Taller."""
    _name = 'workshop.fabrication.wizard'
    _description = 'Agregar fabricación o servicio'

    order_id = fields.Many2one('sale.order', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='order_id.company_id')
    description_min = fields.Integer(compute='_compute_description_min')
    kind = fields.Selection([('fabrication', 'Fabricación'), ('service', 'Servicio')],
                            required=True, default='fabrication')
    product_tmpl_id = fields.Many2one(
        'product.template', string='¿Qué se va a hacer?',
        domain="[('workshop_kind', '=', kind), ('sale_ok', '=', True), "
               "('company_id', 'in', [company_id, False])]")
    product_image = fields.Image(related='product_tmpl_id.image_512')
    line_ids = fields.One2many('workshop.fabrication.wizard.line', 'wizard_id', string='Opciones',
                               compute='_compute_line_ids', store=True, readonly=False)
    notes = fields.Text(string='Descripción de la vendedora',
                        help='Lo que pide el cliente con tus palabras: piedra, medidas, detalles, referencias.')
    photo_ids = fields.Many2many('ir.attachment', 'workshop_fab_wizard_photo_rel', 'wizard_id',
                                 'attachment_id', string='Fotos')
    entry_type = fields.Selection(
        [('quote', 'Sí, que Taller cotice (prospecto)'), ('direct', 'No, ya está vendida: fabricar ya (venta directa)')],
        string='Tipo de entrada', default='quote', required=True)
    is_express = fields.Boolean(string='Exprés', help='Urgente: va primero.')
    commitment_date = fields.Date(string='Fecha que pide el cliente')
    piece_type = fields.Selection(related='product_tmpl_id.workshop_piece_type')
    express_by_date = fields.Boolean(compute='_compute_express_by_date')
    express_hint = fields.Char(compute='_compute_express_by_date')
    # Grabado láser (minuta con la Dra.): texto, tipografía, archivo con el mensaje e imagen de referencia.
    engraving_needed = fields.Boolean(compute='_compute_engraving_needed')
    engraving_text = fields.Char(string='Texto a grabar')
    engraving_font_id = fields.Many2one('workshop.engraving.font', string='Tipografía',
                                        help='Si no está en la lista, escríbela y pulsa «Crear»: queda para las siguientes.')
    engraving_file_ids = fields.Many2many('ir.attachment', 'workshop_fab_wizard_engraving_file_rel', 'wizard_id',
                                          'attachment_id', string='Archivo con el mensaje')
    engraving_reference_ids = fields.Many2many('ir.attachment', 'workshop_fab_wizard_engraving_ref_rel', 'wizard_id',
                                               'attachment_id', string='Imagen de referencia')
    preview = fields.Text(string='Así queda la descripción', compute='_compute_preview')
    capture_status = fields.Char(compute='_compute_capture_status')
    capture_ok = fields.Boolean(compute='_compute_capture_status')
    photos_needed = fields.Integer(compute='_compute_capture_status')

    @api.depends('product_tmpl_id')
    def _compute_line_ids(self):
        for wizard in self:
            commands = [Command.clear()]
            attr_lines = wizard.product_tmpl_id.attribute_line_ids.filtered(
                lambda l: l.product_template_value_ids.filtered('ptav_active'))
            for position, attr_line in enumerate(form_order(attr_lines)):
                commands.append(Command.create({
                    'attribute_line_id': attr_line.id,
                    'value_id': attr_line.product_template_value_ids.filtered('ptav_active')[:1].id,
                    'sequence': position,
                }))
            wizard.line_ids = commands

    @api.depends('line_ids.value_id')
    def _compute_engraving_needed(self):
        for wizard in self:
            wizard.engraving_needed = any(wizard._engraving_lines().mapped('value_id.product_attribute_value_id.workshop_engraving'))

    def _engraving_lines(self):
        return self.line_ids.filtered(lambda l: l.value_id.product_attribute_value_id.workshop_engraving)

    def _engraving_style_line(self):
        return self.line_ids.filtered(lambda l: 'estilo de grabado' in (l.attribute_line_id.attribute_id.name or '').lower())[:1]

    def _engraving_problems(self):
        """Grabado láser: todo es obligatorio. El archivo del mensaje puede ser imagen o PDF; la referencia, imagen."""
        self.ensure_one()
        if not self.engraving_needed:
            return []
        problems = []
        if not (self.engraving_text or '').strip():
            problems.append(_('Grabado: escribe el texto que se va a grabar.'))
        if not self.engraving_font_id:
            problems.append(_('Grabado: elige la tipografía (si no está, escríbela y pulsa «Crear»).'))
        if not self.engraving_file_ids:
            problems.append(_('Grabado: sube el archivo con el mensaje a grabar.'))
        if not self.engraving_reference_ids:
            problems.append(_('Grabado: sube una imagen de referencia.'))
        for attachment in self.engraving_file_ids.sudo().with_context(bin_size=False):
            kind = guess_mimetype(attachment.raw or b'')
            if not (kind == 'application/pdf' or (kind.startswith('image/') and is_readable_image(attachment.raw))):
                problems.append(_('Grabado: «%s» no es una imagen ni un PDF.', attachment.name))
        for attachment in self.engraving_reference_ids.sudo().with_context(bin_size=False):
            if not is_readable_image(attachment.raw):
                problems.append(_('Grabado: «%s» no es una imagen (JPG o PNG).', attachment.name))
        return problems

    def _apply_engraving_to_options(self):
        """El texto va como valor del grabado y la tipografía como «Estilo de grabado», para que salgan en la
        descripción de la pieza."""
        self.ensure_one()
        if not self.engraving_needed:
            return
        for line in self._engraving_lines().filtered(lambda l: l.value_id.is_custom):
            line.custom_value = (self.engraving_text or '').strip()
        style = self._engraving_style_line()
        custom = style.attribute_line_id.product_template_value_ids.filtered(lambda v: v.is_custom and v.ptav_active)[:1]
        if style and custom and self.engraving_font_id:
            style.write({'value_id': custom.id, 'custom_value': self.engraving_font_id.name})

    @api.depends('product_tmpl_id', 'line_ids.value_id', 'line_ids.custom_value', 'notes', 'engraving_text',
                 'engraving_font_id')
    def _compute_preview(self):
        for wizard in self:
            if not wizard.product_tmpl_id:
                wizard.preview = False
                continue
            parts = wizard._build_specs().splitlines()
            if wizard.notes:
                parts += ['', wizard.notes.strip()]
            wizard.preview = '\n'.join(parts)

    # ------------------------------------------------------------------ opciones que no se preguntan
    def _hidden_lines(self):
        """Lo que no se pregunta: lo de los diamantes que no van y lo que depende de una opción «madre» que quedó
        en N/A o vacía (sin pavé no hay montado ni meleés del pavé). En cadena: si se esconde la madre, también lo
        que cuelga de ella."""
        self.ensure_one()
        hidden = self._stone_hidden_lines()
        by_attribute = {}
        for line in self.line_ids:
            by_attribute.setdefault(line.attribute_line_id.attribute_id, line)
        changed = True
        while changed:
            changed = False
            for line in self.line_ids - hidden:
                parent = by_attribute.get(line.attribute_line_id.attribute_id.workshop_parent_id)
                if parent and parent != line and (parent in hidden or not_chosen(parent)):
                    hidden |= line
                    changed = True
        return hidden

    # ------------------------------------------------------------------ piedras y descripción
    def _stone_hidden_lines(self):
        """Opciones de piedra que no se preguntan: si el corte o el tamaño del diamante N está en N/A, se queda
        visible esa opción (para poder cambiarla) y se esconden las demás del N y todas las de los siguientes."""
        self.ensure_one()
        slots = {line: stone_slot(line.attribute_line_id.attribute_id.name) for line in self.line_ids}
        stones = {line: slot for line, slot in slots.items() if slot[0]}
        for number in sorted({slot[0] for slot in stones.values()}):
            group = [line for line, slot in stones.items() if slot[0] == number]
            off = [line for line in group if stones[line][1] in ('cut', 'size') and line.value_id
                   and not line.custom_value and is_na_value(line.value_id.name)]
            if off:
                keep = off[0]
                return self.env['workshop.fabrication.wizard.line'].concat(*[
                    line for line, slot in stones.items() if slot[0] > number or (slot[0] == number and line != keep)])
        return self.env['workshop.fabrication.wizard.line']

    def _apply_stone_visibility(self):
        """Las opciones escondidas quedan en N/A (o vacías) para la venta: no se piden ni salen en la descripción."""
        self.ensure_one()
        for line in self._hidden_lines():
            values = line.attribute_line_id.product_template_value_ids.filtered('ptav_active')
            empty = values.filtered(lambda v: is_na_value(v.name))[:1] or values.filtered(
                lambda v: is_empty_value(v.name) and not v.is_custom)[:1]
            if empty:
                line.write({'value_id': empty.id, 'custom_value': False})

    def _build_specs(self):
        """Descripción para Taller, corta (19-dic): un renglón por diamante («Diamante 1: Pear  |  3.3 ct  |
        1234892 GIA  |  5 mm»), uno para el grabado («Grabado láser: texto  |  tipografía») y sin N/A ni «----»."""
        self.ensure_one()
        hidden = self._hidden_lines()
        rows, stones = [], {}
        engraving_style = self._engraving_style_line()
        for index, line in enumerate(self.line_ids):
            value, custom = line.value_id, (line.custom_value or '').strip()
            if line in hidden or not value:
                continue
            if self.engraving_needed and (line == engraving_style
                                          or value.product_attribute_value_id.workshop_engraving):
                continue
            if not custom and (is_empty_value(value.name) or is_na_value(value.name) or value.is_custom):
                continue   # «----», N/A y «Personalizado» sin capturar no dicen nada a Taller
            label = line.attribute_line_id.attribute_id.name
            number, kind = stone_slot(label)
            if number:
                if kind == 'size':
                    text = '%s ct' % custom if custom else value.name
                elif kind == 'serial':
                    text = custom if custom and is_empty_value(value.name) else (
                        '%s %s' % (custom, value.name) if custom and value.name.lower() != 'otro' else
                        custom or (_('Sin número de serie') if value.name.lower() == 'no tiene' else value.name))
                elif kind == 'mm':
                    text = custom or value.name
                    text = text if 'mm' in text.lower() else '%s mm' % text
                else:
                    text = custom or value.name
                stones.setdefault(number, {'index': index, 'parts': [], 'stone': 'piedra' in label.lower()})
                stones[number]['parts'].append((STONE_ORDER.get(kind, 9), index, text))
                continue
            rows.append((_spec_rank(label), index, '%s: %s' % (label, custom if value.is_custom and custom
                                                                 else value.name)))
        several = len(stones) > 1
        for number, stone in stones.items():
            name = _('Piedra') if stone['stone'] else _('Diamante')
            title = '%s %s' % (name, number) if several else name
            rows.append((4, stone['index'], '%s: %s' % (title, SEP.join(p[2] for p in sorted(stone['parts'])))))
        if self.engraving_needed:
            parts = list(filter(None, [(self.engraving_text or '').strip(), self.engraving_font_id.name]))
            rows.append((8, 999, '%s: %s' % (_('Grabado láser'), SEP.join(parts) or _('(falta el texto)'))))
        return '\n'.join([self.product_tmpl_id.name] + [row[2] for row in sorted(rows)])

    @api.depends('commitment_date', 'piece_type', 'company_id', 'kind')
    def _compute_express_by_date(self):
        today = fields.Date.context_today(self)
        for wizard in self:
            express = wizard.kind == 'fabrication' and is_express_by_date(
                wizard.company_id, wizard.piece_type, wizard.commitment_date, today)
            wizard.express_by_date = express
            if express:
                limit = express_limit(wizard.company_id, wizard.piece_type)
                kind = _('diseño / render') if wizard.piece_type == 'design' else _('línea')
                wizard.express_hint = _('Por la fecha es EXPRÉS: en %(kind)s, menos de %(days)s días hábiles. '
                                        'Taller tiene que aceptar la fecha.', kind=kind, days=limit)
            else:
                wizard.express_hint = False

    def _required_photos(self):
        self.ensure_one()
        if self.entry_type == 'direct' and self.piece_type == 'line' \
                and self.company_id.sudo().workshop_line_direct_no_photos:
            return 0
        return MIN_PHOTOS

    @api.depends('kind', 'company_id')
    def _compute_description_min(self):
        # Solo las fabricaciones piden un mínimo de caracteres; los servicios no.
        for wizard in self:
            wizard.description_min = (wizard.company_id.sudo().folio_min_description_length
                                      if wizard.kind == 'fabrication' else 0)

    @api.depends('notes', 'photo_ids', 'kind', 'company_id', 'entry_type', 'piece_type', 'engraving_needed',
                 'engraving_text', 'engraving_font_id', 'engraving_file_ids', 'engraving_reference_ids')
    def _compute_capture_status(self):
        for wizard in self:
            wizard.photos_needed = wizard._required_photos() if wizard.kind == 'fabrication' else 0
            if wizard.kind != 'fabrication':
                wizard.capture_status, wizard.capture_ok = False, True
                continue
            minimum = wizard.company_id.sudo().folio_min_description_length
            length = len((wizard.notes or '').strip())
            need = wizard._required_photos()
            photos, repeated = distinct_photo_count(wizard.photo_ids) if need else (0, [])
            missing = []
            if length < minimum:
                missing.append(_('faltan %s caracteres en la descripción', minimum - length))
            if repeated:
                missing.append(_('hay fotos repetidas (sube ángulos distintos)'))
            if photos < need:
                missing.append(_('faltan %s fotos distintas', need - photos))
            if wizard.engraving_needed and not ((wizard.engraving_text or '').strip() and wizard.engraving_font_id
                                                and wizard.engraving_file_ids and wizard.engraving_reference_ids):
                missing.append(_('faltan datos del grabado'))
            wizard.capture_ok = not missing
            if wizard.entry_type == 'direct':
                wizard.capture_status = (_('Antes de confirmar la venta: %s.', ', '.join(missing)) if missing
                                         else _('Lista: pasa a Taller al confirmar la venta.') if need
                                         else _('Pieza de línea: basta la descripción (sin fotos). '
                                                'Pasa a Taller al confirmar la venta.'))
            else:
                wizard.capture_status = (_('Para pedir precio a Taller: %s.', ', '.join(missing)) if missing
                                         else _('Lista para pedir precio a Taller.'))

    # ------------------------------------------------------------------ crear la línea
    def _options_problems(self):
        """Opciones obligatorias en «----» y valores propios que deben ser números."""
        self.ensure_one()
        problems = []
        for line in self.line_ids - self._hidden_lines():
            attribute = line.attribute_line_id.attribute_id
            value = line.value_id
            if attribute.workshop_required and (not value or (is_empty_value(value.name) and not value.is_custom)):
                problems.append(_('%s: elige una opción (Taller la necesita).', attribute.name))
            elif value.is_custom and not (line.custom_value or '').strip() \
                    and not value.product_attribute_value_id.workshop_engraving:
                problems.append(_('%(attr)s: escribe el valor de «%(value)s».', attr=attribute.name, value=value.name))
            elif value.is_custom and attribute.workshop_numeric and parse_number(line.custom_value) is None:
                problems.append(_('%(attr)s: «%(text)s» no es un número. Escribe solo el número (por ejemplo 6.5 o 0.75).',
                                  attr=attribute.name, text=line.custom_value))
            elif value.is_custom and attribute.workshop_numeric:
                problem = attribute._workshop_number_problem(parse_number(line.custom_value))
                if problem:
                    problems.append(problem)
        return problems + self._engraving_problems()

    def _combination(self):
        self.ensure_one()
        self._apply_stone_visibility()
        self._apply_engraving_to_options()
        missing = self.line_ids.filtered(lambda l: not l.value_id)
        if missing:
            raise UserError(_('Elige una opción en: %s.',
                              ', '.join(missing.attribute_line_id.attribute_id.mapped('name'))))
        problems = self._options_problems()
        if problems:
            raise UserError(_('Antes de agregar la pieza:\n%s', '\n'.join('• ' + p for p in problems)))
        for line in self.line_ids.filtered(lambda l: l.value_id.is_custom and l.custom_value
                                           and l.attribute_line_id.attribute_id.workshop_numeric):
            line.custom_value = parse_number(line.custom_value)
        combination = self.line_ids.value_id
        if not self.product_tmpl_id._is_combination_possible(combination):
            raise UserError(_('Esa combinación de opciones no está disponible para %s. '
                              'Cambia alguna opción.', self.product_tmpl_id.display_name))
        return combination

    def action_add(self):
        self.ensure_one()
        if not self.product_tmpl_id:
            raise UserError(_('Elige qué se va a hacer.'))
        order = self.order_id
        if order.state not in ('draft', 'sent'):
            raise UserError(_('Solo se agregan piezas a una cotización que no se ha confirmado.'))
        combination = self._combination()
        variant = self.product_tmpl_id._create_product_variant(combination)
        if not variant:
            raise UserError(_('No se pudo preparar %s con esas opciones.', self.product_tmpl_id.display_name))
        no_variant = combination.filtered(lambda v: v.attribute_id.create_variant == 'no_variant')
        customs = [Command.create({'custom_product_template_attribute_value_id': line.value_id.id,
                                   'custom_value': line.custom_value})
                   for line in self.line_ids if line.value_id.is_custom and line.custom_value]
        sale_line = self.env['sale.order.line'].create({
            'order_id': order.id,
            'product_id': variant.id,
            'product_uom_qty': 1,
            'product_no_variant_attribute_value_ids': [Command.set(no_variant.ids)],
            'product_custom_attribute_value_ids': customs,
            # Fabricación: el precio lo pone Taller (y luego la vendedora para su cliente), no la lista ni los
            # cargos extra de las opciones (por ejemplo, oro blanco).
            **({'price_unit': 0} if self.kind == 'fabrication' else {}),
        })
        specs = self._build_specs()
        # El cliente ve la versión compacta (cotización, portal); Taller la detallada (specs de la solicitud).
        sale_line.name = client_specs(specs)
        if self.notes:
            sale_line.name = '%s\n\n%s' % (sale_line.name, self.notes.strip())
        if self.kind == 'fabrication':
            request = self.env['workshop.quote.request'].create({
                'sale_line_id': sale_line.id,
                'specs': specs,
                'notes': self.notes,
                'photo_ids': [Command.set(self.photo_ids.ids)],
                'is_express': self.is_express or self.express_by_date,
                'commitment_date': self.commitment_date,
                'entry_type': self.entry_type,
                **self._engraving_request_values(),
            })
            # «Sí, que Taller cotice» y completa: se manda sola a Taller (22-dic). Si le falta algo, queda en
            # borrador con el aviso «Por enviar a Taller» y el botón «Solicitar cotización a Taller».
            if self.entry_type == 'quote' and not self.env.context.get('workshop_external_quote') \
                    and not request._get_capture_missing():
                request.action_send_to_workshop()
        return {'type': 'ir.actions.act_window_close'}

    def _engraving_request_values(self):
        self.ensure_one()
        if not self.engraving_needed:
            return {}
        return {
            'engraving_text': (self.engraving_text or '').strip(),
            'engraving_font_id': self.engraving_font_id.id,
            'engraving_file_ids': [Command.set(self.engraving_file_ids.ids)],
            'engraving_reference_ids': [Command.set(self.engraving_reference_ids.ids)],
        }


class WorkshopFabricationWizardLine(models.TransientModel):
    _name = 'workshop.fabrication.wizard.line'
    _description = 'Opción de la fabricación'
    _order = 'sequence, id'

    wizard_id = fields.Many2one('workshop.fabrication.wizard', required=True, ondelete='cascade')
    attribute_line_id = fields.Many2one('product.template.attribute.line', required=True, ondelete='cascade')
    sequence = fields.Integer(help='Orden en el formulario (ver form_order).')
    attribute_name = fields.Char(related='attribute_line_id.attribute_id.name', string='Opción')
    value_id = fields.Many2one(
        'product.template.attribute.value', string='Elección',
        domain="[('attribute_line_id', '=', attribute_line_id), ('ptav_active', '=', True)]")
    is_custom = fields.Boolean(related='value_id.is_custom')
    custom_value = fields.Char(string='Especifica')
    options_json = fields.Char(compute='_compute_options_json')
    stone_hidden = fields.Boolean(compute='_compute_stone_hidden')

    @api.depends('wizard_id.line_ids.value_id', 'wizard_id.line_ids.custom_value')
    def _compute_stone_hidden(self):
        hidden = self.browse()
        for wizard in self.wizard_id:
            hidden |= wizard._hidden_lines()
        for line in self:
            line.stone_hidden = line in hidden

    @api.depends('attribute_line_id')
    def _compute_options_json(self):
        for line in self:
            values = line.attribute_line_id.product_template_value_ids.filtered('ptav_active')
            with_image = set(values.with_context(bin_size=True).filtered('image').ids)
            options = []
            for v in values:
                label, help_text = v.product_attribute_value_id._workshop_label_help()
                options.append({'id': v.id, 'name': v.name, 'label': label, 'help': help_text,
                                'image': v.id in with_image, 'custom': v.is_custom,
                                'engraving': v.product_attribute_value_id.workshop_engraving})
            attribute = line.attribute_line_id.attribute_id
            number, kind = stone_slot(attribute.name)
            line.options_json = json.dumps({'stone': number, 'stone_kind': kind,
                                            'stone_label': 'Piedra' if 'piedra' in (attribute.name or '').lower() else 'Diamante',
                                            'short': STONE_SHORT.get(kind, attribute.name),
                                            'engraving_row': 'grabado' in (attribute.name or '').lower(),'cards': len(options) <= CARDS_MAX, 'options': options,
                                            'help': attribute.workshop_help or '',
                                            'engraving_style': 'estilo de grabado' in (attribute.name or '').lower(),
                                            'required': attribute.workshop_required,
                                            'numeric': attribute.workshop_numeric,
                                            'hint': attribute._workshop_number_hint() if attribute.workshop_numeric else ''})
