# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models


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

    def _whatsapp_lines(self):
        self.ensure_one()
        title = ' '.join(p for p in (self.shape, self.name) if p).upper()
        lines = ['%s:' % title]
        if self.q_mm:
            lines.append('Q= %s MM' % ('%.2f' % self.q_mm))
        if self.f_mm:
            lines.append('F= %s MM' % ('%.2f' % self.f_mm))
        return lines


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    render_whatsapp_enabled = fields.Boolean(compute='_compute_render_whatsapp_text')
    render_stone_types = fields.Char(string='Tipo de piedras',
                                     help='Por ejemplo: diamante natural centro, laterales LG round .50.')
    render_stone_ids = fields.One2many('folio.render.stone', 'folio_id', string='Medidas de piedras')
    render_whatsapp_text = fields.Text(string='Mensaje para el grupo «Renders»', compute='_compute_render_whatsapp_text')

    @api.depends('code', 'description', 'render_stone_types', 'render_stone_ids.name', 'render_stone_ids.shape',
                 'render_stone_ids.q_mm', 'render_stone_ids.f_mm', 'photo_ids')
    def _compute_render_whatsapp_text(self):
        enabled = self.env['res.company']._workshop_render_company().workshop_render_whatsapp_enabled
        for folio in self:
            folio.render_whatsapp_enabled = enabled
            folio.render_whatsapp_text = folio._render_whatsapp_text() if enabled and folio.id else False

    def _render_whatsapp_text(self):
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
        blocks.append(_('Fotos de referencia: %s (se mandan junto con este mensaje)', photos))
        return '\n\n'.join(blocks)
