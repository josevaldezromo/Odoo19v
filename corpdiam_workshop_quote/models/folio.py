# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
MONTHS_UPPER = ['ENERO', 'FEBRERO', 'MARZO', 'ABRIL', 'MAYO', 'JUNIO', 'JULIO', 'AGOSTO', 'SEPTIEMBRE',
                'OCTUBRE', 'NOVIEMBRE', 'DICIEMBRE']


class FolioFolio(models.Model):
    """Folios que nacen de una venta: la vendedora solo los consulta; los trabaja Taller."""
    _inherit = 'folio.folio'

    quote_request_ids = fields.One2many('workshop.quote.request', 'folio_id', string='Solicitud a Taller')
    entry_type = fields.Selection(
        [('quote', 'Cotización'), ('direct', 'Venta directa')], string='Tipo de entrada', readonly=True,
        tracking=True, help='Cómo entró la pieza a Taller: cotizada antes de vender o venta directa (sin cotizar).')
    client_date = fields.Date(string='Fecha que pide el cliente', readonly=True, tracking=True,
                              help='La que capturó la vendedora. Taller promete la «Fecha compromiso».')
    # Tres fechas (minuta 3-dic): el cliente pide el 8, Taller se compromete al 12 y se pone de meta
    # interna el 10 (compromiso − colchón de la empresa, ajustable al planear).
    planned_date_end = fields.Date(string='Meta interna (termina)')
    sale_order_name = fields.Char(string='Venta', compute='_compute_sale_order_name')
    service_line_id = fields.Many2one('sale.order.line', string='Línea del servicio', readonly=True, copy=False,
                                      index='btree_not_null')
    # Para comunicarse: quién vendió la pieza, junto al folio (Taller no necesita abrir la venta).
    seller_id = fields.Many2one('res.users', string='Vendedora', compute='_compute_seller_id', store=True,
                                index=True)
    # Venta confirmada y sobre liberado: falta que Producción autorice la entrada (taller y fechas).
    entry_pending = fields.Boolean(string='Por autorizar entrada', compute='_compute_entry_pending',
                                   search='_search_entry_pending')
    # Lo que hoy se imprime en el sobre y va en la columna «Descripción» del Excel de Taller:
    # «<descripción de la vendedora> pv $33,150 mxn / PARA EL 07 DE ENERO // VENDEDORA: Nombre».
    compact_description = fields.Char(string='Descripción compacta', compute='_compute_compact_description')

    def _compute_compact_description(self):
        for folio in self:
            folio.compact_description = folio._compact_text(with_price=True) or False

    def _compact_text(self, with_price=True):
        """Descripción compacta. Con precio para el histórico de Taller; sin precio para la etiqueta
        del sobre (el precio de venta no va en la etiqueta)."""
        self.ensure_one()
        sudo = self.sudo()
        request = sudo._workshop_request() if sudo.quote_request_ids else False
        text = ' '.join(((request and request.notes) or sudo.description or '').split())
        # pv = precio de venta de Taller a la empresa (no el precio al cliente final).
        price = with_price and request and (request.final_price if request.state == 'closed' and request.final_price
                                            else request.workshop_price)
        if price:
            text = '%s pv $%s %s' % (text, '{:,.0f}'.format(price) if price == int(price) else '{:,.2f}'.format(price),
                                     (request.currency_id.name or 'MXN').lower())
        day = sudo.client_date or sudo.commitment_date
        if day:
            text = ' / '.join(filter(None, [text, 'PARA EL %02d DE %s' % (day.day, MONTHS_UPPER[day.month - 1])]))
        if sudo.seller_id:
            text = '%s // VENDEDORA: %s' % (text, sudo.seller_id.name)
        return text

    def _client_name(self):
        """Clienta final (solo para la etiqueta del sobre: material y certificados). Taller no la usa:
        su cliente es la empresa que vende."""
        self.ensure_one()
        sudo = self.sudo()
        request = sudo._workshop_request() if sudo.quote_request_ids else False
        order = (request and request.sale_order_id) or sudo.service_line_id.order_id
        return order.partner_id.name or ''

    def _compute_entry_pending(self):
        pending = set(self.env['workshop.quote.request'].sudo().search(
            [('folio_id', 'in', self.ids), ('state', '=', 'won')]).folio_id.ids)
        for folio in self:
            folio.entry_pending = folio.id in pending

    def _search_entry_pending(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise UserError(_('Búsqueda no soportada.'))
        ids = self.env['workshop.quote.request'].sudo().search([('state', '=', 'won')]).folio_id.ids
        positive = (operator == '=') == value
        return [('id', 'in' if positive else 'not in', ids)]

    def action_authorize_entry(self):
        """Desde el folio: autorizar la entrada a Taller (taller, fechas y recepción del sobre)."""
        self.ensure_one()
        request = self.sudo().quote_request_ids.filtered(lambda r: r.state == 'won').sorted('id', reverse=True)[:1]
        if not request:
            raise UserError(_('El folio %s no está esperando autorización de entrada.', self.code))
        return request.with_env(self.env).action_open_accept()

    def _workshop_request(self):
        """La solicitud con la que se trabaja el folio ahora: la abierta más reciente (una reentrada
        agrega otra solicitud al mismo folio); si todas están cerradas, la última."""
        self.ensure_one()
        requests = self.sudo().quote_request_ids.sorted('id', reverse=True)
        return requests.filtered(lambda r: r.state not in ('closed', 'cancel', 'lost'))[:1] or requests[:1]

    @api.depends('quote_request_ids.user_id', 'service_line_id.order_id.user_id')
    def _compute_seller_id(self):
        for folio in self:
            sudo = folio.sudo()
            folio.seller_id = sudo.quote_request_ids.sorted('id', reverse=True)[:1].user_id \
                or sudo.service_line_id.order_id.user_id

    def _required_photos(self):
        request = self._workshop_request()
        if request and not request._required_photos():
            return 0
        return super()._required_photos()

    def _compute_sale_order_name(self):
        for folio in self:
            folio.sale_order_name = ', '.join(folio.sudo().quote_request_ids.mapped('sale_order_name')) \
                or folio.sudo().service_line_id.order_id.name or False

    def _is_workshop_side(self):
        return self._is_folio_taller() or self.env.user.has_group(GROUP_PRICE)

    @api.depends_context('uid')
    @api.depends('stage_id')
    def _compute_user_permissions(self):
        super()._compute_user_permissions()
        if not self._is_workshop_side():
            for folio in self.filtered(lambda f: f.sudo().quote_request_ids or f.sudo().service_line_id):
                folio.can_edit_description = False

    def write(self, vals):
        if not self.env.su and not self._is_workshop_side():
            from_sale = self.filtered(lambda f: f.sudo().quote_request_ids or f.sudo().service_line_id)
            if from_sale:
                raise UserError(_(
                    'El folio %(code)s se creó solo desde la venta %(order)s y lo trabaja Taller; '
                    'aquí solo se consulta.\nSi hay un cambio, escríbelo en el chat del folio o '
                    'pide al administrador que lo corrija.',
                    code=from_sale[0].code, order=from_sale[0].sale_order_name))
        return super().write(vals)
