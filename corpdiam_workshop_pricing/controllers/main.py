# Desarrollado por Carolina Ruiz (Corpdiam).
"""Liga de la cotización de Taller para mandarla por WhatsApp: abre el PDF sin iniciar sesión, solo con la liga
completa (lleva una clave larga e imposible de adivinar). Sin la clave correcta responde «no existe»."""
from odoo import http
from odoo.http import request
from odoo.tools import consteq


class WorkshopQuoteShare(http.Controller):

    @http.route('/cotizacion-taller/<int:request_id>/<string:token>', type='http', auth='public',
                methods=['GET'], sitemap=False)
    def workshop_quote_pdf(self, request_id, token, **kwargs):
        quote = request.env['workshop.quote.request'].sudo().browse(request_id).exists()
        if not quote or not quote.share_token or not consteq(quote.share_token, token):
            raise request.not_found()
        pdf, _type = request.env['ir.actions.report'].sudo()._render_qweb_pdf(
            'corpdiam_workshop_pricing.action_report_workshop_quote_sheet', quote.ids)
        filename = 'Cotizacion %s.pdf' % (quote.quote_number or quote.name)
        return request.make_response(pdf, headers=[
            ('Content-Type', 'application/pdf'),
            ('Content-Length', len(pdf)),
            ('Content-Disposition', http.content_disposition(filename, disposition_type='inline')),
            ('X-Robots-Tag', 'noindex'),
        ])
