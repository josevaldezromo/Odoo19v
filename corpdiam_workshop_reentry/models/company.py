# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, fields, models

# Plantilla de servicio: sin validación de diseño, render, resina ni casteo.
SERVICE_TEMPLATE = [('VAL', None), ('FRF', 'FMS'), ('AMS', 'ARF'), ('ROD', None), ('QC', None), ('DRA', None),
                    ('ADM', None), ('LPE', None)]
# En una reentrada no se vuelve a cobrar la pieza: oro, merma y render son de piezas nuevas.
NEW_PIECE_SOURCES = ('gold', 'waste', 'renders', 'extra_renders')


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_reentry_enabled = fields.Boolean(
        string='Reentradas desde Ventas', default=True,
        help='La vendedora pide la reentrada de una pieza entregada (cambio del cliente o garantía) y sigue el '
             'camino de Taller. Apagado: las reentradas solo las registra Taller en el folio, como antes.')
    workshop_service_template_bom_id = fields.Many2one(
        'mrp.bom', string='Plantilla de servicio (reentradas)',
        help='Estaciones de una reentrada cuando el servicio no tiene plantilla propia.')

    def _workshop_reentry_setup(self):
        for company in self.sudo():
            company._workshop_mrp_setup()
            if not company.workshop_service_template_bom_id:
                centers = {c.workshop_station_code: c for c in self.env['mrp.workcenter'].sudo().search(
                    [('company_id', '=', company.id), ('workshop_station_code', '!=', False)])}
                company.workshop_service_template_bom_id = company._workshop_create_template(
                    _('Plantilla de servicio'), centers, SERVICE_TEMPLATE)
            self.env['workshop.cost.rule'].sudo().search([
                ('company_id', '=', company.id), ('quantity_source', 'in', NEW_PIECE_SOURCES),
                ('applies_to', '=', 'all')]).write({'applies_to': 'new'})
        return True
