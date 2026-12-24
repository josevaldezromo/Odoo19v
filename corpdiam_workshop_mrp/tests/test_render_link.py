# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestRenderLink(HttpCase):
    """La liga de render por WhatsApp abre la solicitud solo con la clave completa."""

    def test_link_needs_the_right_token(self):
        company = self.env['res.company'].create({'name': 'Didi render liga', 'folio_prefix': 'RL'})
        folio = self.env['folio.folio'].create({'company_id': company.id, 'description': 'Anillo de prueba'})
        url = folio._render_share_url()
        path = url[url.index('/render-taller/'):]
        self.assertEqual(self.url_open(path).status_code, 200)
        self.assertEqual(self.url_open(path[:-3] + 'xyz').status_code, 404)
        self.assertEqual(self.url_open('/render-taller/%s/' % folio.id + 'a' * 43).status_code, 404)
