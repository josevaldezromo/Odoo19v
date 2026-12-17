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

    @api.constrains('workshop_buffer_days', 'workshop_express_line_days', 'workshop_express_design_days')
    def _check_workshop_buffer_days(self):
        for company in self:
            if company.workshop_buffer_days < 0:
                raise ValidationError(_('Los días de colchón no pueden ser negativos.'))
            if company.workshop_express_line_days < 0 or company.workshop_express_design_days < 0:
                raise ValidationError(_('Los días para marcar exprés no pueden ser negativos.'))
