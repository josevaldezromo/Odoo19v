# Desarrollado por Carolina Ruiz (Corpdiam).
import re
import secrets
from urllib.parse import quote as url_quote

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from odoo.addons.corpdiam_workshop_quote.wizard.fabrication_wizard import is_empty_value, is_na_value, stone_slot

NUMBER = re.compile(r'\d+(?:[.,]\d+)?')


class FolioRenderStone(models.Model):
    """Medidas de una piedra para el diseñador (como en el grupo «Renders»: ROUND CENTRO Q= 6.20 MM F= 3.95 MM)."""
    _name = 'folio.render.stone'
    _description = 'Medida de piedra para render'
    _order = 'sequence, id'

    folio_id = fields.Many2one('folio.folio', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Piedra', required=True, help='Centro, Lateral 1, Lateral 2…')
    shape = fields.Char(string='Forma', help='Round, oval, pera, esmeralda…')
    q_mm = fields.Float(string='Q (mm)', digits=(5, 2))
    f_mm = fields.Float(string='F (mm)', digits=(5, 2))
    measurements = fields.Char(string='Medidas', help='Como en el certificado, por ejemplo 6.41 - 6.43 × 3.97 mm.')
    cert_url = fields.Char(string='Certificado (inclusiones)',
                           help='Liga al certificado de la piedra: ahí viene el mapa de inclusiones.')

    def _whatsapp_lines(self):
        self.ensure_one()
        title = ' '.join(p for p in (self.shape, self.name) if p).upper()
        lines = ['%s:' % title if (self.q_mm or self.f_mm or self.measurements or self.cert_url) else title]
        if self.q_mm:
            lines.append('Q= %s MM' % ('%.2f' % self.q_mm))
        if self.f_mm:
            lines.append('F= %s MM' % ('%.2f' % self.f_mm))
        if self.measurements:
            lines.append(_('Medidas: %s', self.measurements))
        if self.cert_url:
            lines.append(_('Inclusiones (certificado): %s', self.cert_url))
        return lines


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    render_whatsapp_enabled = fields.Boolean(compute='_compute_render_whatsapp_text')
    render_stone_types = fields.Char(string='Tipo de piedras',
                                     help='Por ejemplo: diamante natural centro, laterales LG round .50.')
    render_stone_ids = fields.One2many('folio.render.stone', 'folio_id', string='Medidas de piedras')
    render_whatsapp_text = fields.Text(string='Mensaje para el grupo «Renders»', compute='_compute_render_whatsapp_text')
    render_share_token = fields.Char(string='Clave de la liga del render', copy=False, readonly=True,
                                     groups='base.group_system',
                                     help='La liga para WhatsApp abre la solicitud de render solo con esta clave.')

    @api.depends('code', 'description', 'render_stone_types', 'render_stone_ids.name', 'render_stone_ids.shape',
                 'render_stone_ids.q_mm', 'render_stone_ids.f_mm', 'render_stone_ids.measurements',
                 'render_stone_ids.cert_url', 'photo_ids')
    def _compute_render_whatsapp_text(self):
        enabled = self._render_whatsapp_on()
        for folio in self:
            folio.render_whatsapp_enabled = enabled
            folio.render_whatsapp_text = folio._render_whatsapp_text() if enabled and folio.id else False

    def _render_whatsapp_text(self, link=None):
        """Formato del SOP: «Solicitud de render / Folio // Descripción / Tipo de piedras // Medidas // Fotos»."""
        self.ensure_one()
        folio = self.sudo()
        request = folio._workshop_request()
        description = ' '.join(((request.notes if request else '') or folio.description or '').split())
        types = folio.render_stone_types or ', '.join(
            {row.product_id.display_name for row in folio._material_rows() if row.qty_in})
        blocks = [_('Solicitud de Render %s', folio.code),
                  '%s // %s' % (folio.code, description or '—')]
        if types:
            blocks.append(_('Tipo de piedras: %s', types))
        blocks += ['\n'.join(stone._whatsapp_lines()) for stone in folio.render_stone_ids]
        photos = len(folio.photo_ids.filtered(lambda p: (p.mimetype or '').startswith('image/')))
        if link:
            blocks.append(_('Fotos de referencia (%(count)s) y detalle completo:\n%(link)s', count=photos, link=link))
        else:
            blocks.append(_('Fotos de referencia: %s (se mandan junto con este mensaje)', photos))
        return '\n\n'.join(blocks)

    # ------------------------------------------------------------------ medidas desde la venta
    def _render_stones_from_sale(self):
        """Corte y medida (mm) de cada diamante, tal como los capturó la vendedora en «+ Fabricación».
        «6.2 x 3.95» → Q 6.20 y F 3.95; un solo número → Q. Los diamantes en N/A no se toman."""
        self.ensure_one()
        request = self.sudo()._workshop_request()
        line = request.sale_line_id if request else False
        if not line:
            return []
        values = {}
        for ptav in line.product_id.product_template_attribute_value_ids | line.product_no_variant_attribute_value_ids:
            values[ptav.attribute_id] = ptav.name
        for custom in line.product_custom_attribute_value_ids.filtered('custom_value'):
            values[custom.custom_product_template_attribute_value_id.attribute_id] = custom.custom_value
        groups = {}
        for attribute, value in values.items():
            number, kind = stone_slot(attribute.name)
            if not number or kind not in ('cut', 'mm') or is_empty_value(value) or is_na_value(value):
                continue
            groups.setdefault(number, {})[kind] = value.strip()
        rows = []
        for number in sorted(groups):
            group = groups[number]
            sizes = [float(n.replace(',', '.')) for n in NUMBER.findall(group.get('mm', ''))][:2]
            if not group.get('cut') and not sizes:
                continue
            rows.append({
                'sequence': number * 10,
                'name': _('Centro') if number == 1 else _('Diamante %s', number),
                'shape': group.get('cut') or False,
                'q_mm': sizes[0] if sizes else 0.0,
                'f_mm': sizes[1] if len(sizes) > 1 else 0.0,
            })
        return rows

    def _render_vault_lots(self):
        """Piedras del Catálogo (Vault) de la pieza: las del sobre y las vendidas en la misma línea de la venta.
        Sin el Catálogo instalado, nada."""
        self.ensure_one()
        Lot = self.env['stock.lot'].sudo()
        if 'gem_length_mm' not in Lot._fields:
            return Lot
        lots = Lot.browse([row.lot_id for row in self._material_rows() if row.lot_id and row.qty_in]
                          if 'lot_id' in self.env['folio.material.balance']._fields else [])
        request = self.sudo()._workshop_request()
        line = request.sale_line_id if request else False
        if line and 'gem_lot_id' in line._fields and line.gem_lot_id:
            lots = line.gem_lot_id | lots
        return lots.exists().filtered(lambda lot: lot.gem_kind != 'jewelry' and (lot.gem_length_mm or lot.gem_cert_number
                                                                               or lot.gem_cert_url))

    @api.model
    def _vault_measurements(self, lot):
        """Medidas como en el certificado: redondas «6.41 - 6.43 × 3.97 mm» (mínimo - máximo × profundidad); las
        demás «largo × ancho × profundidad mm»."""
        length, width, depth = lot.gem_length_mm, lot.gem_width_mm, lot.gem_depth_mm
        if not (length or width):
            return False
        fmt = lambda n: '%.2f' % n
        if (lot.gem_shape or '').lower() == 'round' and length and width:
            low, high = sorted((length, width))
            text = '%s - %s' % (fmt(low), fmt(high))
        else:
            text = ' × '.join(fmt(n) for n in (length, width) if n)
        return '%s × %s mm' % (text, fmt(depth)) if depth else '%s mm' % text

    def _render_stones_from_vault(self):
        rows = []
        for lot in self._render_vault_lots():
            cert = lot._get_cert_verify_url() if hasattr(lot, '_get_cert_verify_url') else (lot.gem_cert_url or '')
            label = dict(lot._fields['gem_shape'].selection).get(lot.gem_shape) if lot.gem_shape else False
            rows.append({
                'shape': label or lot.gem_shape or False,
                'q_mm': max(lot.gem_length_mm, lot.gem_width_mm) if (lot.gem_shape or '').lower() == 'round'
                else lot.gem_length_mm,
                'f_mm': lot.gem_depth_mm,
                'measurements': self._vault_measurements(lot),
                'cert_url': cert or False,
            })
        return rows

    def _render_stones_default(self):
        """Lo que capturó la vendedora y, encima, lo de las piedras del Catálogo (la primera es el centro)."""
        self.ensure_one()
        rows = self._render_stones_from_sale()
        for index, vault in enumerate(self._render_stones_from_vault()):
            if index < len(rows):
                rows[index].update({k: v for k, v in vault.items() if v})
            else:
                rows.append(dict(vault, sequence=(index + 1) * 10,
                                 name=_('Centro') if index == 0 else _('Piedra %s', index + 1)))
        return rows

    def action_render_fill_stones(self):
        """Llena las medidas con lo que capturó la vendedora y las piedras del Catálogo (solo si no hay ninguna)."""
        for folio in self:
            if not folio.render_stone_ids:
                rows = folio._render_stones_default()
                if rows:
                    folio.sudo().render_stone_ids = [Command.create(row) for row in rows]
        return True

    # ------------------------------------------------------------------ WhatsApp al diseñador
    def _render_share_url(self):
        """Liga pública de la solicitud de render (PDF con fotos). La clave se crea la primera vez y no cambia."""
        self.ensure_one()
        folio = self.sudo()
        if not folio.render_share_token:
            folio.render_share_token = secrets.token_urlsafe(32)
        return '%s/render-taller/%s/%s' % (self.get_base_url(), self.id, folio.render_share_token)

    @api.model
    def _whatsapp_phone(self, partner):
        """Teléfono en formato de WhatsApp (solo dígitos; 10 dígitos de México → 52…)."""
        digits = re.sub(r'\D', '', (partner.phone or '') if partner else '')
        if len(digits) == 10:
            digits = '52' + digits
        return digits

    def _render_whatsapp_on(self):
        company = self.env['res.company']._workshop_render_company()
        Feature = self.env.get('corpdiam.feature')
        if Feature is not None:
            return Feature._is_on('workshop_render_whatsapp', company, self.env.user)
        return company.workshop_render_whatsapp_enabled

    def action_render_whatsapp(self):
        """Abre WhatsApp (al diseñador de Ajustes, o para elegir chat/grupo) con la solicitud y su liga."""
        self.ensure_one()
        if not self._is_workshop_side():
            raise UserError(_('La solicitud de render la manda Taller.'))
        if not self._render_whatsapp_on():
            raise UserError(_('El mensaje de render por WhatsApp está apagado para Taller.'))
        if not self.photo_ids:
            raise UserError(_('El folio %s no tiene fotos: el diseñador las necesita.', self.code))
        self.action_render_fill_stones()
        if not self.needs_render:
            self.sudo().needs_render = True
        text = self._render_whatsapp_text(link=self._render_share_url())
        designer = self.env['res.company']._workshop_render_company().workshop_render_designer_id
        phone = self._whatsapp_phone(designer)
        self.sudo().message_post(body=_('Taller mandó la solicitud de render por WhatsApp%s.',
                                        _(' a %s', designer.name) if phone else ''))
        url = ('https://wa.me/%s?text=%s' % (phone, url_quote(text)) if phone
               else 'https://api.whatsapp.com/send?text=%s' % url_quote(text))
        return {'type': 'ir.actions.act_url', 'target': 'new', 'url': url}
