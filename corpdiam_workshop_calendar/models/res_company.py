# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_calendar_enabled = fields.Boolean(
        string='Calendario de Taller con cupo', default=True,
        help='Cupo por día, planeación fija de la jefa de producción y plan por joyero. '
             'Apagado: las fechas se mueven libres como antes.')
    workshop_cap_fabrication = fields.Integer(string='Fabricaciones por día', default=7)
    workshop_cap_saturated = fields.Integer(string='Saturado desde', default=10)
    workshop_cap_service = fields.Integer(string='Servicios por día', default=5)
    workshop_lead_days_enabled = fields.Boolean(
        string='Fecha y taller según tipo de trabajo', default=True,
        help='Al autorizar una pieza se propone el taller del tipo de trabajo (por ejemplo, churumbelas a Reforma) '
             'y la meta interna a sus días de programación (Argolla 7, Churumbela 10…). Exprés no cambia.')

    @api.constrains('workshop_cap_fabrication', 'workshop_cap_saturated', 'workshop_cap_service')
    def _check_workshop_caps(self):
        for company in self:
            if min(company.workshop_cap_fabrication, company.workshop_cap_service) < 1:
                raise ValidationError(_('El cupo por día tiene que ser de al menos 1.'))
            if company.workshop_cap_saturated < company.workshop_cap_fabrication:
                raise ValidationError(_('«Saturado desde» no puede ser menor que el cupo de fabricaciones.'))

    @api.model
    def _workshop_calendar_company(self):
        """El cupo es de Taller (la empresa que fabrica), no de quien vendió."""
        return self.sudo().search([('is_workshop_company', '=', True)], limit=1) or self.env.company
