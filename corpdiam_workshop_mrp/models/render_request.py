# Desarrollado por Carolina Ruiz (Corpdiam).
import base64

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.corpdiam_folio.models.image_tools import first_readable_image

REPORT = 'corpdiam_workshop_mrp.action_report_render_request'


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_render_designer_id = fields.Many2one(
        'res.partner', string='Diseñador de renders',
        help='A quien se le manda la «Solicitud de render» (fotos, descripción de la vendedora y piedras).')
    workshop_render_whatsapp_enabled = fields.Boolean(
        string='Mensaje de render para WhatsApp', default=True,
        help='En el folio, el texto listo para copiar al grupo «Renders» (folio, descripción, tipo y medidas de '
             'piedras), con el formato del SOP de Taller.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_render_designer_id = fields.Many2one(related='company_id.workshop_render_designer_id', readonly=False)
    workshop_render_whatsapp_enabled = fields.Boolean(related='company_id.workshop_render_whatsapp_enabled',
                                                      readonly=False)


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    approved_render_preview = fields.Image(related='approved_render_id.preview', string='Render aprobado')
    is_design_piece = fields.Boolean(compute='_compute_is_design_piece')

    def _compute_is_design_piece(self):
        for folio in self:
            request = folio.sudo()._workshop_request()
            folio.is_design_piece = bool(request) and request.piece_type == 'design'

    @api.depends('photo_ids', 'approved_render_id.image_ids')
    def _compute_cover_image(self):
        # Con render aprobado, la tarjeta enseña el render (así se ve cómo va a quedar la pieza).
        super()._compute_cover_image()
        for folio in self.filtered('approved_render_id'):
            image = first_readable_image(folio.sudo().approved_render_id.image_ids.filtered(
                lambda a: (a.mimetype or '').startswith('image/')))
            if image:
                folio.cover_image = image

    def _render_request_values(self):
        """Lo que el diseñador necesita: fotos, la descripción de la vendedora, las especificaciones y las
        piedras (las del sobre y las que anotó Taller al cotizar). Sin datos del cliente ni precios."""
        self.ensure_one()
        folio = self.sudo()
        request = folio._workshop_request()
        stones = [{'name': row._stone_label(), 'lot': row.lot_name or '',
                   'cut': dict(row._fields['stone_cut'].selection).get(row.stone_cut, '') if row.stone_cut else '',
                   'qty': row.qty_in, 'uom': row.uom_name or ''}
                  for row in folio._material_rows() if row.qty_in]
        photos = [p for p in folio.photo_ids.sorted('id') if (p.mimetype or '').startswith('image/')]
        return {
            'folio': folio,
            'seller': folio.seller_id.name or '',
            'notes': (request.notes or '').strip() if request else '',
            'specs': (request.specs or '').strip() if request else (folio.description or ''),
            'company_material': (request.company_material or '') if request else '',
            'stones': stones,
            'photos': [base64.b64encode(p.raw).decode() for p in photos if p.raw],
            'tags': ', '.join(folio.tag_ids.mapped('name')),
            'deadline': folio.planned_date_end or folio.commitment_date,
            'stone_types': folio.render_stone_types or '',
            'measures': folio.render_stone_ids,
        }

    def action_render_request(self):
        """Arma la solicitud en PDF y abre el correo al diseñador (también se puede descargar)."""
        self.ensure_one()
        if not self._is_workshop_side():
            raise UserError(_('La solicitud de render la manda Taller.'))
        if not self.photo_ids:
            raise UserError(_('El folio %s no tiene fotos: el diseñador las necesita.', self.code))
        self.action_render_fill_stones()
        pdf, _type = self.env['ir.actions.report'].sudo()._render_qweb_pdf(REPORT, self.ids)
        attachment = self.env['ir.attachment'].sudo().create({
            'name': _('Solicitud de render %s.pdf', self.code), 'raw': pdf, 'mimetype': 'application/pdf',
            'res_model': self._name, 'res_id': self.id})
        designer = self.env['res.company']._workshop_render_company().workshop_render_designer_id
        if not self.needs_render:
            self.sudo().needs_render = True
        return {
            'type': 'ir.actions.act_window',
            'name': _('Solicitud de render · %s', self.code),
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_model': self._name,
                'default_res_ids': self.ids,
                'default_composition_mode': 'comment',
                'default_message_type': 'comment',
                'default_partner_ids': designer.ids,
                'default_subject': _('Solicitud de render · folio %s', self.code),
                'default_body': _('<p>Hola, te mando la solicitud de render del folio <b>%(code)s</b>: fotos, '
                                  'descripción de la vendedora, especificaciones y piedras en el PDF adjunto.</p>'
                                  '<p>La necesitamos para el <b>%(date)s</b>.</p>',
                                  code=self.code,
                                  date=(self.planned_date_end or self.commitment_date or fields.Date.today()).strftime('%d/%m/%Y')),
                'default_attachment_ids': attachment.ids,
            },
        }


class ResCompanyRender(models.Model):
    _inherit = 'res.company'

    @api.model
    def _workshop_render_company(self):
        return self.sudo().search([('is_workshop_company', '=', True)], limit=1) or self.env.company
