# Desarrollado por Carolina Ruiz (Corpdiam).
"""Talla, piedra y corte del folio: salen de las opciones que la vendedora eligió en la venta
(atributos del producto) y del corte de las piedras que entraron al sobre. Se guardan como
etiquetas del folio, así se filtran en Folios y en el Catálogo de diseños."""
from odoo import models

from odoo.addons.corpdiam_folio.models.folio import size_tag_name
from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text

from ..wizard.fabrication_wizard import is_empty_value
from .stock_material import STONE_CUTS

# Valores que no dicen nada.
SKIP_VALUES = {'', 'na', 'n a', 'otro', 'otra', 'ninguno', 'ninguna', 'combinado', 'no aplica'}
# Corte en español (como lo dice Taller), venga en inglés o en español.
CUT_NAMES = {
    'round': 'Redondo', 'redondo': 'Redondo', 'oval': 'Oval', 'princess': 'Princesa', 'princesa': 'Princesa',
    'cushion': 'Cojín', 'cojin': 'Cojín', 'elongated cushion': 'Cojín alargado', 'cojin alargado': 'Cojín alargado',
    'emerald': 'Esmeralda', 'esmeralda': 'Esmeralda', 'asscher': 'Asscher', 'radiant': 'Radiante',
    'radiante': 'Radiante', 'pear': 'Pera', 'pera': 'Pera', 'marquise': 'Marquesa', 'marquesa': 'Marquesa',
    'heart': 'Corazón', 'corazon': 'Corazón', 'baguette': 'Baguette',
}
CUT_BY_KEY = {key: CUT_NAMES.get(normalize_text(label.split('(')[-1].rstrip(')')), label)
              for key, label in STONE_CUTS if key != 'other'}
STONE_NAMES = {
    'nat': 'Diamante natural', 'diamante natural': 'Diamante natural', 'diamantes nat': 'Diamante natural',
    'diamantes naturales': 'Diamante natural',
    'lab': 'Diamante de laboratorio', 'diamante lab': 'Diamante de laboratorio',
    'diamantes lab': 'Diamante de laboratorio', 'diamante de laboratorio': 'Diamante de laboratorio',
    'gemas de color': 'Gema de color', 'ruby': 'Rubí', 'rubi': 'Rubí', 'ruby lab': 'Rubí de laboratorio',
    'esmeralda lab': 'Esmeralda de laboratorio', 'zafiro lab': 'Zafiro de laboratorio',
    'aguamarinas': 'Aguamarina',
}


def attribute_kind(name):
    """Qué dice una opción del producto: 'size', 'stone', 'cut' o None, por su nombre."""
    name = normalize_text(name)
    if name.startswith('talla') and 'actual' not in name:
        return 'size'           # «Talla», «Talla (Nueva)» (en un cambio de talla manda la nueva)
    if 'corte' in name or name.startswith('cortes'):
        return 'cut'            # «Cortes Diamante 1», «Corte de piedras Churumbela»
    if name in ('tipo de piedra', 'gemas', 'stone type'):
        return 'stone'
    return None


def tag_names(kind, value):
    """Nombres de etiqueta para un valor elegido. «Round/Marquise» da dos cortes."""
    if is_empty_value(value) or normalize_text(value) in SKIP_VALUES:
        return []
    if kind == 'size':
        return [size_tag_name(value)]
    if kind == 'cut':
        parts = [normalize_text(p) for p in value.split('/')]
        return [CUT_NAMES.get(p, p.capitalize()) for p in parts if p and p not in SKIP_VALUES]
    key = normalize_text(value)
    return [STONE_NAMES.get(key, value.strip())]


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    def _workshop_spec_values(self):
        """[(categoría, nombre)] de las ventas del folio y de su sobre."""
        self.ensure_one()
        found = []
        sizes = []
        lines = self.sudo().quote_request_ids.sorted('id').sale_line_id | self.sudo().service_line_id
        for line in lines:
            if not line:
                continue
            values = line.product_id.product_template_attribute_value_ids | line.product_no_variant_attribute_value_ids
            customs = {c.custom_product_template_attribute_value_id: c.custom_value
                       for c in line.product_custom_attribute_value_ids if c.custom_value}
            request_sizes = []
            for value in values:
                kind = attribute_kind(value.attribute_id.with_context(lang='es_MX').name) or \
                    attribute_kind(value.attribute_id.with_context(lang='en_US').name)
                if not kind:
                    continue
                text = customs.get(value) or value.name
                names = tag_names(kind, text)
                if kind == 'size':
                    request_sizes += names
                else:
                    found += [(kind, name) for name in names]
            sizes = request_sizes or sizes   # la talla de la venta más reciente (p. ej. un cambio de talla)
        found += [('size', name) for name in sizes]
        found += [('cut', CUT_BY_KEY[row.stone_cut]) for row in self._material_rows()
                  if row.folio_id == self and row.stone_cut in CUT_BY_KEY]
        return list(dict.fromkeys(found))

    def _workshop_refresh_spec_tags(self):
        Tag = self.env['folio.tag']
        for folio in self.sudo():
            tags = Tag
            for category, name in folio._workshop_spec_values():
                tags |= Tag._get_or_create(name, category)
            if tags != folio.spec_tag_ids:
                folio.spec_tag_ids = tags
