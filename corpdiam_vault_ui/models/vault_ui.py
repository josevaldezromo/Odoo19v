# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
import binascii

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain


class ResCompany(models.Model):
    _inherit = 'res.company'

    vault_ui_enabled = fields.Boolean(
        string='Catálogo con diseño nuevo',
        help='El Catálogo se acomoda a laptop, monitor y celular: filtros plegados, más piezas por fila, '
             'botones más claros. Apagado, se ve como siempre.')
    vault_quick_photo_enabled = fields.Boolean(
        string='Foto rápida en el Catálogo',
        help='Inventario y Logística ven «Agregar foto» en las piezas que no tienen y un botón «Sin foto» para '
             'ver solo esas. La foto se toma con el celular o se sube desde la computadora.')


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _vault_ui_on(self):
        self.ensure_one()
        company = self.env.company
        if not company.vault_ui_enabled:
            return False
        return self._corpdiam_feature_on('vault_ui', company)

    def _vault_quick_photo_on(self):
        """Foto rápida: empresa encendida, la persona en la función y con permiso de Inventario y Logística."""
        self.ensure_one()
        company = self.env.company
        if not company.vault_quick_photo_enabled:
            return False
        if not self.has_group('corpdiam_gem_vault.group_gem_vault_manager'):
            return False
        return self._corpdiam_feature_on('vault_quick_photo', company)


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        info = super().session_info()
        user = self.env.user
        if user and user._is_internal():
            info['corpdiam_vault_ui'] = user._vault_ui_on()
            info['corpdiam_vault_quick_photo'] = user._vault_quick_photo_on()
        return info


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    vault_ui_enabled = fields.Boolean(related='company_id.vault_ui_enabled', readonly=False)
    vault_quick_photo_enabled = fields.Boolean(related='company_id.vault_quick_photo_enabled', readonly=False)


class StockLot(models.Model):
    _inherit = 'stock.lot'

    NO_PHOTO = [('gem_image', '=', False), ('gem_image_url', '=', False)]

    @api.model
    def _search(self, domain, *args, **kwargs):
        # «Sin foto» del Catálogo: el filtro viaja en el contexto porque la búsqueda del Catálogo es de Vault.
        if self.env.context.get('cd_missing_photo'):
            domain = Domain(domain) & Domain(self.NO_PHOTO)
        return super()._search(domain, *args, **kwargs)

    @api.model
    def get_gem_catalog_data(self, filters=None):
        filters = dict(filters or {})
        missing = filters.pop('cd_missing_photo', False)
        lots = self
        if missing and self.env.user._vault_quick_photo_on():
            lots = self.with_context(cd_missing_photo=True)
        return super(StockLot, lots).get_gem_catalog_data(filters)

    @api.model
    def cd_missing_photo_count(self, filters=None):
        """Cuántas piezas de lo que se está viendo (categoría, estado, búsqueda) no tienen foto."""
        if not self.env.user._vault_quick_photo_on():
            return 0
        filters = dict(filters or {}, offset=0, limit=20)
        filters.pop('cd_missing_photo', None)
        data = super(StockLot, self.with_context(cd_missing_photo=True)).get_gem_catalog_data(filters)
        return int(data.get('total_matching') or 0)

    def cd_set_quick_photo(self, image):
        """«Agregar foto» desde la tarjeta del Catálogo. Recibe la foto en base64 (o como data URL)."""
        self.ensure_one()
        if not self.env.user._vault_quick_photo_on():
            raise UserError(_('La foto rápida no está encendida para ti. Pídela a quien administra el Catálogo.'))
        self.check_access('read')  # solo piezas de sus empresas
        if not self.is_gem_vault:
            raise UserError(_('Esta pieza no es del Catálogo de gemas.'))
        data = (image or '').split(',', 1)[-1].strip()
        try:
            if not data or not base64.b64decode(data, validate=True):
                raise ValueError
        except (ValueError, binascii.Error):
            raise UserError(_('No se pudo leer la foto. Intenta con otra (JPG o PNG).')) from None
        had_photo = bool(self.gem_image)
        self.sudo().write({'gem_image': data})  # el permiso ya se revisó arriba (Inventario y Logística)
        self.sudo().message_post(
            body=_('Foto cambiada desde el Catálogo.') if had_photo else _('Foto agregada desde el Catálogo.'),
            author_id=self.env.user.partner_id.id)
        return {'image_url': '/web/image/stock.lot/%s/gem_image?unique=%s' % (
            self.id, fields.Datetime.to_string(self.sudo().write_date).replace(' ', '_'))}

    @api.model
    def search_gem_catalog_partners(self, query=''):
        """Carrito → «Cliente»: solo clientes; sin usuarios internos (vendedoras, Taller…), sin las empresas del grupo
        y sin proveedores (salvo que también hayan comprado)."""
        if not self.env.user._vault_ui_on():
            return super().search_gem_catalog_partners(query)
        Partner = self.env['res.partner']
        internal = self.env['res.users'].sudo().with_context(active_test=False).search(
            [('share', '=', False)]).partner_id
        companies = self.env['res.company'].sudo().search([]).partner_id
        domain = [('active', '=', True), ('id', 'not in', (internal | companies).ids),
                  '|', ('customer_rank', '>', 0), ('supplier_rank', '=', 0)]  # proveedores que no compran: fuera
        q = (query or '').strip()
        if q:
            domain += ['|', '|', ('name', 'ilike', q), ('email', 'ilike', q), ('phone', 'ilike', q)]
        partners = Partner.search(domain, order='customer_rank desc, name asc', limit=15)
        return [{'id': p.id, 'name': p.display_name, 'phone': p.phone or '', 'email': p.email or ''}
                for p in partners]
