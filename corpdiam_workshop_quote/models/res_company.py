# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = 'res.company'

    is_workshop_company = fields.Boolean(
        string='Es el Taller',
        help='Empresa que fabrica: al autorizar una pieza vendida, crea su orden de venta a la '
             'empresa que vendió (y la regla entre empresas crea la compra).')

    # Interruptores por empresa (Ajustes > Taller). Encendidos de entrada = como funciona hoy.
    workshop_quote_enabled = fields.Boolean(
        string='Cotizar fabricaciones con Taller', default=True,
        help='Botones «+ Fabricación», «+ Servicio» y «Solicitar cotización a Taller» en las cotizaciones de '
             'esta empresa. Apagado: vuelve el botón «SdC Taller» y la venta funciona como antes.')
    workshop_buffer_days = fields.Integer(
        string='Días de colchón', default=2,
        help='Al autorizar una pieza, la meta interna de Taller es la fecha compromiso menos estos días. '
             'Quien planea la puede mover (por ejemplo, adelantar piezas para un vaciado).')
    workshop_buffer_skip_sunday = fields.Boolean(
        string='La meta interna no cae en domingo', default=True,
        help='Si compromiso − colchón cae en domingo, la meta interna se adelanta al sábado.')
    workshop_express_line_days = fields.Integer(
        string='Exprés en piezas de línea', default=5,
        help='Una pieza de línea pedida para dentro de menos de estos días hábiles (sin fin de semana) '
             'se marca exprés sola. 0 = no marcar.')
    workshop_express_design_days = fields.Integer(
        string='Exprés en diseño / render', default=10,
        help='Una pieza de diseño pedida para dentro de menos de estos días hábiles (2 semanas = 10) '
             'se marca exprés sola. 0 = no marcar.')
    workshop_line_direct_no_photos = fields.Boolean(
        string='Línea vendida directo: sin fotos', default=True,
        help='Una pieza de línea (del catálogo) vendida directo pasa a Taller solo con la descripción. '
             'Diseño, render y piezas fuera del catálogo siguen pidiendo 3 fotos distintas.')
    workshop_service_folio_enabled = fields.Boolean(
        string='Folio automático para servicios', default=True,
        help='Al confirmar la venta, cada «+ Servicio» crea su folio (tipo Servicio). Taller le pone fecha.')
    workshop_material_review_enabled = fields.Boolean(
        string='Revisión de material antes de Taller', default=True,
        help='Al confirmar la venta, la encargada revisa las piedras, arma el sobre y libera la pieza. '
             'Apagado: la pieza pasa directo a Taller para que la autorice.')
    workshop_sibling_folio_enabled = fields.Boolean(
        string='Piezas de la misma venta con folio continuo', default=True,
        help='Si una venta lleva varias fabricaciones (p. ej. argollas de matrimonio), la primera lleva el '
             'folio y las demás lo continúan: D00223, D00223.1, D00223.2. Van juntas y salen juntas.')

    # Número de cotización por empresa (minuta con la Dra., 18-dic): «DIDIAMANT-89». No es el folio:
    # el folio (T00017) se asigna solo si la cotización se vende; la que no se vende se queda con su número.
    workshop_quote_number_enabled = fields.Boolean(
        string='Número de cotización por empresa', default=False,
        help='Cada pieza que se manda a cotizar con Taller recibe un número consecutivo de esta empresa '
             '(por ejemplo DIDIAMANT-89). Apagado: solo lleva el número interno de solicitud (SOL-…).')
    workshop_quote_prefix = fields.Char(
        string='Prefijo del número', help='Por ejemplo «CORPDIAM» → CORPDIAM-89. Vacío: el nombre de la empresa.')
    workshop_quote_sequence_id = fields.Many2one('ir.sequence', string='Consecutivo de cotizaciones',
                                                 readonly=True, copy=False)
    workshop_quote_next_number = fields.Integer(
        string='Siguiente número', compute='_compute_workshop_quote_next_number',
        inverse='_inverse_workshop_quote_next_number',
        help='Para seguir la numeración que ya llevan (por ejemplo, del Excel).')

    def _workshop_quote_sequence(self):
        self.ensure_one()
        if not self.workshop_quote_sequence_id:
            self.sudo().workshop_quote_sequence_id = self.env['ir.sequence'].sudo().create({
                'name': _('Cotizaciones a Taller · %s', self.name), 'code': 'workshop.quote.number',
                'company_id': self.id, 'padding': 0, 'number_next': 1, 'implementation': 'no_gap'})
        return self.sudo().workshop_quote_sequence_id

    def _workshop_next_quote_number(self):
        self.ensure_one()
        prefix = (self.workshop_quote_prefix or self.name or '').strip().upper()
        return '%s-%s' % (prefix, self._workshop_quote_sequence().next_by_id())

    def _compute_workshop_quote_next_number(self):
        for company in self:
            company.workshop_quote_next_number = company.sudo().workshop_quote_sequence_id.number_next_actual or 1

    def _inverse_workshop_quote_next_number(self):
        for company in self:
            if company.workshop_quote_next_number < 1:
                raise ValidationError(_('El siguiente número de cotización empieza en 1.'))
            company._workshop_quote_sequence().number_next_actual = company.workshop_quote_next_number

    @api.constrains('workshop_buffer_days', 'workshop_express_line_days', 'workshop_express_design_days')
    def _check_workshop_buffer_days(self):
        for company in self:
            if company.workshop_buffer_days < 0:
                raise ValidationError(_('Los días de colchón no pueden ser negativos.'))
            if company.workshop_express_line_days < 0 or company.workshop_express_design_days < 0:
                raise ValidationError(_('Los días para marcar exprés no pueden ser negativos.'))
