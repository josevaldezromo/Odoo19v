# Desarrollado por Carolina Ruiz (Corpdiam).
import re
import unicodedata

from odoo import _, api, fields, models


def normalize_text(text):
    """'Fabricación ANILLO Moño, Oro Rosa 14K(Brazo)' -> 'fabricacion anillo mono oro rosa 14k brazo'.

    Sin acentos, en minúsculas y solo palabras (letras y números) separadas por un
    espacio, para comparar por palabra completa sin importar puntuación.
    """
    text = unicodedata.normalize('NFKD', text or '')
    text = ''.join(c for c in text if not unicodedata.combining(c)).lower()
    return ' '.join(re.findall(r'[a-z0-9]+', text))


# «Opción: valor» con un valor que no dice nada (la opción no aplica a la pieza).
NOT_APPLY = {'', 'na', 'n a', 'no aplica', 'no', 'ninguno', 'ninguna', 'no tiene', 'sin', 'otro', 'otra'}


def tag_text(text):
    """Texto en el que se buscan las etiquetas. En los renglones «Opción: valor» (las opciones que
    la vendedora eligió) solo cuenta el valor: «Ancho Argollas: N/A» no hace Argolla, y
    «Tipo de Montado: Montado compartido» sí hace Montado compartido."""
    parts = []
    for line in (text or '').splitlines():
        label, sep, value = line.partition(':')
        if sep and len(label) <= 60:
            if normalize_text(value) in NOT_APPLY or not normalize_text(value).strip('- '):
                continue
            line = value
        parts.append(line)
    return '\n'.join(parts)


# Opciones que no aportan nada en el resumen de una línea (además de las que no aplican).
SUMMARY_SKIP = NOT_APPLY | {'predeterminada', 'predeterminado', 'estandar', 'normal', 'segun diseno'}
SUMMARY_SEP = ' // '
# Palabras que no cuentan al ver si un renglón ya está dicho.
SUMMARY_FILLER = {'de', 'del', 'la', 'el', 'los', 'las', 'con', 'y', 'en', 'tipo'}


def compact_description(text):
    """Descripción en una línea, como la escribe Taller en el Drive:
    «Fabricación de Anillo Solitario (N/A)\nTalla: 7\nTIPO DE METAL: Oro Amarillo 14K\n\nNotas…»
    -> «Anillo Solitario // Talla 7 // Oro Amarillo 14K // Notas…».

    Se quitan las opciones que no aplican (N/A, No tiene, Predeterminada), «Fabricación de», los
    renglones repetidos y las etiquetas de opción; la etiqueta solo se deja cuando el valor es un
    número suelto («Talla 7», «Ancho de Brazo 1.6 mm»)."""
    parts, seen = [], set()

    def add(piece):
        piece = re.sub(r'\s+', ' ', piece or '').strip(' .;,-/')
        words = set(normalize_text(piece).split()) - SUMMARY_FILLER
        # Renglón que ya está dicho («Anillo tipo solitario» después de «Anillo Solitario»).
        if not words or len(words & seen) * 2 > len(words) or words <= seen:
            return
        seen.update(words)
        parts.append(piece)

    for line in (text or '').splitlines():
        line = line.strip()
        label, sep, value = line.partition(':')
        if sep and 0 < len(label) <= 60 and value.strip():
            value = re.sub(r':\s*:', ':', value.strip())
            if normalize_text(value) in SUMMARY_SKIP:
                continue
            label_words = set(normalize_text(label).split())
            if re.match(r'^[\d.,]', value) and not label_words & set(normalize_text(value).split()):
                value = '%s %s' % (label.strip().capitalize(), value)
            add(value)
            continue
        line = re.sub(r'^(fabricaci[oó]n|servicio)(\s+de)?\s+', '', line, flags=re.IGNORECASE)
        line = re.sub(r'\s*\(\s*((n/?a|no aplica)\s*,?\s*)*\)\s*', ' ', line, flags=re.IGNORECASE)
        add(line)
    return SUMMARY_SEP.join(parts)


class FolioTag(models.Model):
    _name = 'folio.tag'
    _description = 'Etiqueta de folio'
    _order = 'category, name'

    _name_category_uniq = models.Constraint(
        'UNIQUE(name, category)',
        'Ya existe una etiqueta con ese nombre en esa categoría.',
    )

    name = fields.Char(string='Etiqueta', required=True)
    category = fields.Selection(
        [('piece', 'Tipo de pieza'), ('metal', 'Metal'), ('karat', 'Quilataje'),
         ('stone', 'Piedra'), ('cut', 'Corte'), ('size', 'Talla'), ('style', 'Estilo'), ('other', 'Otro')],
        string='Categoría', required=True, default='other',
    )
    color = fields.Integer(string='Color')
    rule_ids = fields.One2many('folio.tag.rule', 'tag_id', string='Palabras que la activan')

    @api.model
    def _get_or_create(self, name, category):
        """Etiqueta por nombre y categoría (sin importar mayúsculas ni acentos); la crea si falta."""
        name = (name or '').strip()
        if not name:
            return self.browse()
        Tag = self.sudo()
        wanted = normalize_text(name)
        for tag in Tag.search([('category', '=', category)]):
            if normalize_text(tag.name) == wanted:
                return tag
        return Tag.create({'name': name, 'category': category})

    @api.depends('name', 'category')
    def _compute_display_name(self):
        for tag in self:
            tag.display_name = tag.name

    def action_recompute_auto_tags(self):
        """Recalcula las etiquetas automáticas de TODOS los folios (tras cambiar reglas).
        Las etiquetas manuales no se tocan."""
        self.env['folio.tag'].check_access('write')
        folios = self.env['folio.folio'].sudo().with_context(active_test=False).search([])
        folios._compute_auto_tag_ids()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('Etiquetas automáticas recalculadas en %s folios.', len(folios)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }


class FolioTagRule(models.Model):
    _name = 'folio.tag.rule'
    _description = 'Regla de etiqueta automática'
    _rec_name = 'keywords'

    tag_id = fields.Many2one('folio.tag', string='Etiqueta', required=True, ondelete='cascade', index=True)
    keywords = fields.Char(
        string='Palabras', required=True,
        help='Separadas por coma. Se comparan sin acentos, sin importar mayúsculas y por '
             'palabra completa. Ejemplo: arete, aretes, arracada, arracadas. '
             'También sirven frases: oro blanco.',
    )

    def _normalized_keywords(self):
        self.ensure_one()
        return [kw for kw in (normalize_text(part) for part in (self.keywords or '').split(',')) if kw]

    @api.model
    def _match_tags(self, text):
        """Etiquetas cuyas reglas aparecen (palabra o frase completa) en `text`."""
        haystack = ' %s ' % normalize_text(tag_text(text))
        tags = self.env['folio.tag']
        if not haystack.strip():
            return tags
        for rule in self.sudo().search([]):
            if any(' %s ' % kw in haystack for kw in rule._normalized_keywords()):
                tags |= rule.tag_id
        return tags
