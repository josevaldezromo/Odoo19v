# Desarrollado por Carolina Ruiz (Corpdiam).
import re

from odoo import _, api, fields, models

NUMBER = re.compile(r'^\s*(\d+(?:[.,]\d+)?)\s*(mm|ct|ctw|cm|g)?\s*$', re.IGNORECASE)
# Primera marca por nombre (Taller la ajusta en cada opción).
REQUIRED_WORDS = ('ancho', 'talla', 'tipo de metal', 'color de oro')
NUMERIC_WORDS = ('ancho', 'talla', 'tamaño de diamante', 'tamaño de piedra', 'grosor', ' ct', 'largo')
SKIP_WORDS = ('no usar', 'no hacer caso')


def fmt_number(value):
    """6.0 → '6'; 6.25 → '6.25'."""
    return ('%.3f' % value).rstrip('0').rstrip('.')


def parse_number(text):
    """«6,5» → '6.5'; «2.3 mm» → '2.3'. None si no es un número."""
    match = NUMBER.match(text or '')
    return match.group(1).replace(',', '.') if match else None


class ProductAttribute(models.Model):
    _inherit = 'product.attribute'

    workshop_required = fields.Boolean(
        string='Obligatoria para Taller',
        help='La vendedora no puede dejarla en «----»: Taller la necesita (por ejemplo, el ancho de una argolla).')
    workshop_numeric = fields.Boolean(
        string='Solo números',
        help='Si la vendedora escribe un valor propio («Otro», «Personalizado»), tiene que ser un número '
             '(talla 6.5, 0.75 ct, 2.3 mm), no texto libre.')

    workshop_num_step = fields.Float(
        string='De cuánto en cuánto', digits=(4, 3),
        help='Para «Solo números»: el valor tiene que ir en estos pasos. Talla: 0.25 (6, 6.25, 6.5, 6.75). '
             'Vacío: cualquier número.')
    workshop_num_min = fields.Float(string='Desde', digits=(6, 3), help='Número más chico que se acepta. Vacío: sin límite.')
    workshop_num_max = fields.Float(string='Hasta', digits=(6, 3), help='Número más grande que se acepta. Vacío: sin límite.')

    def _workshop_number_problem(self, number):
        """Texto del problema si el número no va en los pasos o se sale del rango; si no, False."""
        self.ensure_one()
        value = float(number)
        if self.workshop_num_min and value < self.workshop_num_min or self.workshop_num_max and value > self.workshop_num_max:
            return _('%(attr)s: va de %(min)s a %(max)s.', attr=self.name,
                     min=fmt_number(self.workshop_num_min) if self.workshop_num_min else '0',
                     max=fmt_number(self.workshop_num_max) if self.workshop_num_max else '…')
        step = self.workshop_num_step
        if step and abs(value / step - round(value / step)) > 1e-6:
            examples = ', '.join(fmt_number(int(value) + step * i) for i in range(4))
            return _('%(attr)s: va de %(step)s en %(step)s (por ejemplo %(examples)s).', attr=self.name,
                     step=fmt_number(step), examples=examples)
        return False

    def _workshop_number_hint(self):
        self.ensure_one()
        parts = []
        if self.workshop_num_min or self.workshop_num_max:
            parts.append(_('de %(min)s a %(max)s', min=fmt_number(self.workshop_num_min or 0),
                           max=fmt_number(self.workshop_num_max) if self.workshop_num_max else '…'))
        if self.workshop_num_step:
            parts.append(_('de %(step)s en %(step)s', step=fmt_number(self.workshop_num_step)))
        return ', '.join(parts)

    @api.model
    def _classify_workshop_steps(self):
        """Una sola vez: la talla va de .25 en .25, de 3 a 13 (Taller lo ajusta en la opción)."""
        if self.search_count([('workshop_num_step', '>', 0)]):
            return
        for attribute in self.with_context(lang='es_MX').search([('workshop_numeric', '=', True)]):
            if 'talla' in (attribute.name or '').lower():
                attribute.write({'workshop_num_step': 0.25, 'workshop_num_min': 3, 'workshop_num_max': 13})

    @api.model
    def _classify_workshop_attributes(self):
        """Una sola vez: si nadie ha marcado opciones, marca por nombre las de siempre."""
        if self.search_count(['|', ('workshop_required', '=', True), ('workshop_numeric', '=', True)]):
            return
        for attribute in self.with_context(lang='es_MX').search([]):
            name = ' %s' % (attribute.name or '').lower()
            if any(word in name for word in SKIP_WORDS):
                continue
            attribute.write({
                'workshop_required': any(word in name for word in REQUIRED_WORDS),
                'workshop_numeric': any(word in name for word in NUMERIC_WORDS),
            })


# Opciones que solo se preguntan si se pidió su opción «madre» (22-dic): sin pavé no hay montado ni meleés del
# pavé; sin halo no hay meleés del halo. Primera marca por nombre; Taller la ajusta en cada opción.
PARENT_RULES = [
    (r'^pave$', r'^tipo de montado$|me+l+e+s? (para|del|de) pave'),
    (r'^halo$', r'me+l+e+s? (para|del|de) halo'),
]


class ProductAttributeParent(models.Model):
    _inherit = 'product.attribute'

    workshop_parent_id = fields.Many2one(
        'product.attribute', string='Solo se pregunta si se pidió', ondelete='set null',
        help='En «+ Fabricación» esta opción aparece (justo debajo) solo si en esa otra opción se eligió algo; si '
             'quedó en N/A, «No aplica» o vacía, no se pregunta. Por ejemplo, «Tipo de meleés para pavé» solo si '
             'se pidió «Pavé».')

    @api.model
    def _classify_workshop_parents(self):
        """Una sola vez: si nadie ha marcado opciones «madre», marca por nombre las de pavé y halo."""
        if self.search_count([('workshop_parent_id', '!=', False)]):
            return
        self.search([])._classify_workshop_parents_among()

    def _classify_workshop_parents_among(self):
        """Marca la «madre» por nombre entre estas opciones (sin madre clara, no se adivina)."""
        from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text
        names = {attribute: normalize_text(attribute.with_context(lang='es_MX').name) for attribute in self}
        for parent_pattern, child_pattern in PARENT_RULES:
            parents = [a for a, name in names.items() if re.search(parent_pattern, name)]
            if len(parents) != 1:
                continue
            for attribute, name in names.items():
                if attribute != parents[0] and re.search(child_pattern, name):
                    attribute.workshop_parent_id = parents[0]


# Ayuda de cada opción para la vendedora (minuta con la Dra.): qué es una boquilla cintillo, una canasta…
HELP_IN_NAME_MIN = 15  # «Montado Canal: Piedras colocadas en un canal continuo…» ya trae la explicación


class ProductAttributeHelp(models.Model):
    _inherit = 'product.attribute'

    workshop_help = fields.Text(string='Qué es (ayuda para la vendedora)', translate=False,
                                help='Sale debajo del nombre de la opción en «+ Fabricación».')


class ProductAttributeValueHelp(models.Model):
    _inherit = 'product.attribute.value'

    workshop_help = fields.Text(string='Qué significa', translate=False,
                                help='Sale al pasar el mouse sobre la opción en «+ Fabricación» y debajo, al elegirla.')
    workshop_engraving = fields.Boolean(
        string='Pide datos del grabado',
        help='Al elegirla, la vendedora tiene que escribir el texto, elegir la tipografía y subir el archivo con '
             'el mensaje y una imagen de referencia (por ejemplo, «Grabado Laser»).')

    def _workshop_label_help(self):
        """(nombre corto, ayuda). Si no tiene ayuda y el nombre ya trae la explicación después de «:»,
        se separa para que la tarjeta muestre solo el nombre."""
        self.ensure_one()
        name = self.name or ''
        if self.workshop_help:
            return name, self.workshop_help
        label, sep, rest = name.partition(':')
        if sep and not self.is_custom and len(rest.strip()) >= HELP_IN_NAME_MIN:
            return label.strip(), rest.strip()
        return name, ''

    @api.model
    def _classify_workshop_engraving(self):
        """Una sola vez: «Grabado Laser» pide los datos del grabado (Taller lo ajusta en la opción)."""
        if self.search_count([('workshop_engraving', '=', True)]):
            return
        for value in self.with_context(lang='es_MX').search([]):
            attribute = (value.attribute_id.name or '').lower()
            if 'grabado' in attribute and 'laser' in (value.name or '').lower().replace('á', 'a'):
                value.workshop_engraving = True


class WorkshopEngravingFont(models.Model):
    """Tipografías del grabado láser. La vendedora elige de la lista; si la suya no está, la escribe y
    queda en la lista para las siguientes."""
    _name = 'workshop.engraving.font'
    _description = 'Tipografía de grabado'
    _order = 'sequence, name'

    name = fields.Char(string='Tipografía', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _name_uniq = models.UniqueIndex('(lower(name))', 'Esa tipografía ya está en la lista.')

    @api.model
    def name_create(self, name):
        same = self.with_context(active_test=False).search([('name', '=ilike', (name or '').strip())], limit=1)
        if same:
            if not same.active:
                same.sudo().active = True
            return same.id, same.display_name
        return super().name_create((name or '').strip())
