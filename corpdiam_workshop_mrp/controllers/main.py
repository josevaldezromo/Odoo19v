# Desarrollado por Carolina Ruiz (Corpdiam).
"""Liga de la solicitud de render para el diseñador por WhatsApp: abre el PDF (fotos, descripción, piedras;
sin cliente ni precios) sin iniciar sesión, solo con la liga completa. Sin la clave correcta responde «no existe»."""
from odoo import http
from odoo.http import request
from odoo.tools import consteq

REPORT = 'corpdiam_workshop_mrp.action_report_render_request'


class RenderRequestShare(http.Controller):

    @http.route('/render-taller/<int:folio_id>/<string:token>', type='http', auth='public',
                methods=['GET'], sitemap=False)
    def render_request_pdf(self, folio_id, token, **kwargs):
        folio = request.env['folio.folio'].sudo().browse(folio_id).exists()
        if not folio or not folio.render_share_token or not consteq(folio.render_share_token, token):
            raise request.not_found()
        pdf, _type = request.env['ir.actions.report'].sudo()._render_qweb_pdf(REPORT, folio.ids)
        return request.make_response(pdf, headers=[
            ('Content-Type', 'application/pdf'),
            ('Content-Length', len(pdf)),
            ('Content-Disposition', http.content_disposition('Render %s.pdf' % folio.code, disposition_type='inline')),
            ('X-Robots-Tag', 'noindex'),
        ])
