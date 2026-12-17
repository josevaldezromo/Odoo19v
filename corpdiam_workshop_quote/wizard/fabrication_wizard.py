# Desarrollado por Carolina Ruiz (Corpdiam).
import json
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from odoo.addons.corpdiam_folio.models.folio import MIN_PHOTOS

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
    preview = fields.Text(string='Así queda la descripción', compute='_compute_preview')
    capture_status = fields.Char(compute='_compute_capture_status')
    capture_ok = fields.Boolean(compute='_compute_capture_status')
    photos_needed = fields.Integer(compute='_compute_capture_status')

    @api.depends('product_tmpl_id')
    def _compute_line_ids(self):
        for wizard in self:
            commands = [Command.clear()]
            for attr_line in wizard.product_tmpl_id.attribute_line_ids.sorted(lambda l: (l.sequence, l.id)):
                values = attr_line.product_template_value_ids.filtered('ptav_active')
                if not values:
                    continue
                commands.append(Command.create({
                    'attribute_line_id': attr_line.id,
                    'value_id': values[:1].id,
                }))
            wizard.line_ids = commands

    @api.depends('product_tmpl_id', 'line_ids.value_id', 'line_ids.custom_value', 'notes')
    def _compute_preview(self):
        for wizard in self:
            if not wizard.product_tmpl_id:
                wizard.preview = False
                continue
            parts = [wizard.product_tmpl_id.display_name]
            for line in wizard.line_ids:
                if not line.value_id or (is_empty_value(line.value_id.name) and not line.custom_value):
                    continue
                text = line.value_id.name
                if line.value_id.is_custom and line.custom_value:
                    text = '%s: %s' % (text, line.custom_value)
                parts.append('%s: %s' % (line.attribute_line_id.attribute_id.name, text))
            if wizard.notes:
                parts += ['', wizard.notes.strip()]
            wizard.preview = '\n'.join(parts)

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

    @api.depends('notes', 'photo_ids', 'kind', 'company_id', 'entry_type', 'piece_type')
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
        for line in self.line_ids:
            attribute = line.attribute_line_id.attribute_id
            value = line.value_id
            if attribute.workshop_required and (not value or (is_empty_value(value.name) and not value.is_custom)):
                problems.append(_('%s: elige una opción (Taller la necesita).', attribute.name))
            elif value.is_custom and not (line.custom_value or '').strip():
                problems.append(_('%(attr)s: escribe el valor de «%(value)s».', attr=attribute.name, value=value.name))
            elif value.is_custom and attribute.workshop_numeric and parse_number(line.custom_value) is None:
                problems.append(_('%(attr)s: «%(text)s» no es un número. Escribe solo el número (por ejemplo 6.5 o 0.75).',
                                  attr=attribute.name, text=line.custom_value))
            elif value.is_custom and attribute.workshop_numeric:
                problem = attribute._workshop_number_problem(parse_number(line.custom_value))
                if problem:
                    problems.append(problem)
        return problems

    def _combination(self):
        self.ensure_one()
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
        })
        specs = clean_specs(sale_line.name)
        sale_line.name = specs
        if self.notes:
            sale_line.name = '%s\n\n%s' % (specs, self.notes.strip())
        if self.kind == 'fabrication':
            self.env['workshop.quote.request'].create({
                'sale_line_id': sale_line.id,
                'specs': specs,
                'notes': self.notes,
                'photo_ids': [Command.set(self.photo_ids.ids)],
                'is_express': self.is_express or self.express_by_date,
                'commitment_date': self.commitment_date,
                'entry_type': self.entry_type,
            })
        return {'type': 'ir.actions.act_window_close'}


class WorkshopFabricationWizardLine(models.TransientModel):
    _name = 'workshop.fabrication.wizard.line'
    _description = 'Opción de la fabricación'
    _order = 'sequence, id'

    wizard_id = fields.Many2one('workshop.fabrication.wizard', required=True, ondelete='cascade')
    attribute_line_id = fields.Many2one('product.template.attribute.line', required=True, ondelete='cascade')
    sequence = fields.Integer(related='attribute_line_id.sequence')
    attribute_name = fields.Char(related='attribute_line_id.attribute_id.name', string='Opción')
    value_id = fields.Many2one(
        'product.template.attribute.value', string='Elección',
        domain="[('attribute_line_id', '=', attribute_line_id), ('ptav_active', '=', True)]")
    is_custom = fields.Boolean(related='value_id.is_custom')
    custom_value = fields.Char(string='Especifica')
    options_json = fields.Char(compute='_compute_options_json')

    @api.depends('attribute_line_id')
    def _compute_options_json(self):
        for line in self:
            values = line.attribute_line_id.product_template_value_ids.filtered('ptav_active')
            with_image = set(values.with_context(bin_size=True).filtered('image').ids)
            options = [{'id': v.id, 'name': v.name, 'image': v.id in with_image, 'custom': v.is_custom}
                       for v in values]
            attribute = line.attribute_line_id.attribute_id
            line.options_json = json.dumps({'cards': len(options) <= CARDS_MAX, 'options': options,
                                            'required': attribute.workshop_required,
                                            'numeric': attribute.workshop_numeric,
                                            'hint': attribute._workshop_number_hint() if attribute.workshop_numeric else ''})
