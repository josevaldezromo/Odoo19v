# Desarrollado por Carolina Ruiz (Corpdiam).
import re

from odoo import _, api, models
from odoo.fields import Domain

# Forma del Catálogo (Vault) → corte de Taller.
SHAPE_TO_CUT = {
    'Round': 'round', 'Oval': 'oval', 'Emerald': 'emerald', 'Princess': 'princess', 'Cushion': 'cushion',
    'Pear': 'pear', 'Radiant': 'radiant', 'Marquise': 'marquise', 'Asscher': 'asscher', 'Heart': 'heart',
    'Baguette': 'baguette', 'Other': 'other',
}
ORIGIN_BY_KIND = {'diamond_nat': 'nat', 'diamond_lab': 'lab'}
ORIGIN_BY_STONE_TYPE = {'natural': 'nat', 'lab': 'lab'}


class StockLot(models.Model):
    _inherit = 'stock.lot'

    @api.model_create_multi
    def create(self, vals_list):
        lots = super().create(vals_list)
        lots.filtered(lambda lot: lot.gem_shape and not lot.stone_cut)._workshop_vault_sync_cut()
        return lots

    def write(self, vals):
        res = super().write(vals)
        if vals.get('gem_shape'):
            # La forma del Catálogo manda: si Raymundo/Corpdiam la corrigen, el corte la sigue.
            self._workshop_vault_sync_cut()
        return res

    def _workshop_vault_sync_cut(self):
        """Corte = forma del Catálogo, en las empresas con la función encendida (sin mensajes en el chat)."""
        by_cut = {}
        for lot in self.sudo():
            cut = SHAPE_TO_CUT.get(lot.gem_shape)
            company = lot.company_id or self.env.company
            if cut and lot.stone_cut != cut and company.workshop_vault_enabled:
                by_cut.setdefault(cut, []).append(lot.id)
        for cut, ids in by_cut.items():
            self.sudo().browse(ids).with_context(tracking_disable=True).write({'stone_cut': cut})

    def _workshop_vault_label(self, short=False):
        """La piedra como la anota Taller, con los datos del lote, separada por «|» (22-dic, para el sobre):
        short → «0.93 ct | 6.41 - 6.43 × 3.97 mm | diamante lab oval»; completo → además «| IGI 779662207 | G VS1».
        False si el lote no es del Catálogo o no tiene con qué armarlo."""
        self.ensure_one()
        lot = self.sudo()
        if not lot.is_gem_vault:
            return False
        kind = lot.gem_kind
        if kind == 'jewelry':
            return (lot.gem_subfamily or '').strip() or False
        origin = ORIGIN_BY_KIND.get(kind) or ORIGIN_BY_STONE_TYPE.get(lot.gem_jewelry_stone_type or '', '')
        shape = lot.gem_shape.lower() if lot.gem_shape and lot.gem_shape != 'Other' else ''
        carat = ('%.2f ct' % lot.gem_carat) if lot.gem_carat else ''
        if kind == 'melee':
            stone = re.sub(r'(?i)^\s*m[eé]l[eé]+\s*', '', lot.gem_subfamily or '').strip().lower()
            carat, name = '', ['meele', stone, origin, shape]    # la cantidad (ct) va aparte
        elif kind in ORIGIN_BY_KIND:
            name = ['diamante', origin, shape]
        else:
            name = [(lot.gem_subfamily or 'gema').strip().lower(), origin, shape]
        parts = [carat, lot._workshop_vault_measurements(), ' '.join(filter(None, name))]
        if not short:
            if lot.gem_cert_number:
                lab = lot.gem_lab if lot.gem_lab and lot.gem_lab != 'NONE' else ''
                parts.append(' '.join(filter(None, [lab, lot.gem_cert_number])))
            parts.append(' '.join(filter(None, [lot.gem_color, lot.gem_clarity])))
        return ' | '.join(filter(None, parts))

    def _workshop_vault_measurements(self):
        """Medidas como en el certificado: redondas «6.41 - 6.43 × 3.97 mm» (mínimo - máximo × profundidad), las
        demás «largo × ancho × profundidad mm». Vacío si el lote no las tiene."""
        self.ensure_one()
        length, width, depth = self.gem_length_mm, self.gem_width_mm, self.gem_depth_mm
        if not (length or width):
            return ''
        fmt = lambda n: '%.2f' % n
        if (self.gem_shape or '').lower() == 'round' and length and width:
            text = '%s - %s' % tuple(fmt(n) for n in sorted((length, width)))
        else:
            text = ' × '.join(fmt(n) for n in (length, width) if n)
        return '%s × %s mm' % (text, fmt(depth)) if depth else '%s mm' % text

    # ------------------------------------------------------------------ Catálogo: piedras de Taller
    @api.model
    def _workshop_vault_in_envelope_ids(self):
        """Piedras que ya entraron a un sobre de Taller y siguen ahí (o ya se usaron en la pieza)."""
        balances = self.env['folio.material.balance'].sudo().search([
            ('company_id', 'in', self.env.companies.ids), ('qty_in', '>', 0), ('lot_id', '>', 0)])
        return {b.lot_id for b in balances if b.product_id.uom_id.compare(b.qty_in, b.qty_returned) > 0}

    @api.model
    def get_gem_catalog_data(self, filters=None):
        """Una piedra que ya está en el sobre desaparece del Catálogo de las vendedoras (no se puede volver a
        vender); quien administra el Catálogo la sigue viendo como «En sobre de Taller». Mientras espera el
        sobre, la piedra apartada por una venta con pieza de Taller dice «Reservado para Taller»."""
        if not self.env.company.workshop_vault_enabled:
            return super().get_gem_catalog_data(filters)
        in_envelope = self._workshop_vault_in_envelope_ids()
        is_manager = self.env.user.has_group('corpdiam_gem_vault.group_gem_vault_manager')
        lots = self if is_manager or not in_envelope else self.with_context(
            workshop_vault_hide_lot_ids=tuple(in_envelope))
        res = super(StockLot, lots).get_gem_catalog_data(filters)
        items = res.get('items') or []
        ids = [item['id'] for item in items if item.get('state') == 'reserved']
        for_workshop = set()
        if ids:
            lines = self.env['sale.order.line'].sudo().search([
                ('gem_lot_id', 'in', ids), ('order_id.state', '=', 'sale'),
                ('order_id.workshop_request_ids', '!=', False)])
            for_workshop = set(lines.gem_lot_id.ids)
        for item in items:
            if item['id'] in in_envelope:
                item['state_label'] = _('En sobre de Taller')
            elif item['id'] in for_workshop:
                item['state_label'] = _('Reservado para Taller')
        return res

    @api.model
    def _search(self, domain, *args, **kwargs):
        hide = self.env.context.get('workshop_vault_hide_lot_ids')
        if hide:
            domain = Domain(domain) & Domain('id', 'not in', list(hide))
        return super()._search(domain, *args, **kwargs)
