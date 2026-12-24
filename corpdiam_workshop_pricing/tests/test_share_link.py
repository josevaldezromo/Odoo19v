# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestShareLink(HttpCase):
    """La liga de WhatsApp abre la cotización solo con la clave completa."""

    def test_link_needs_the_right_token(self):
        company = self.env['res.company'].create({'name': 'Didi liga', 'folio_prefix': 'DL'})
        partner = self.env['res.partner'].create({'name': 'Clienta liga'})
        product = self.env['product.product'].create({'name': 'Argolla liga', 'sale_ok': True})
        order = self.env['sale.order'].with_company(company).create({
            'partner_id': partner.id, 'company_id': company.id,
            'order_line': [(0, 0, {'product_id': product.id, 'product_uom_qty': 1})]})
        request = self.env['workshop.quote.request'].create({
            'sale_line_id': order.order_line.id, 'notes': 'Argolla', 'state': 'requested'})
        url = request._share_url()
        path = url[url.index('/cotizacion-taller/'):]
        self.assertEqual(self.url_open(path).status_code, 200)
        self.assertEqual(self.url_open(path[:-3] + 'xyz').status_code, 404)
        self.assertEqual(self.url_open('/cotizacion-taller/%s/' % request.id + 'a' * 43).status_code, 404)
