# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

MONTHS = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre',
          'Octubre', 'Noviembre', 'Diciembre']


class CrmMktMonth(models.Model):
    """Lo que no sale de los contactos: la inversión en pauta del mes y, para los meses que se
    llevaban en HubSpot/Excel, las cifras de los resúmenes (ventas, cierres, calificados).
    Si una cifra del resumen queda en cero, el tablero usa la que sale de los contactos."""
    _name = 'crm.mkt.month'
    _description = 'Resultados de Marketing por mes'
    _order = 'month desc, company_id'
    _rec_name = 'name'

    company_id = fields.Many2one('res.company', string='Empresa', required=True, default=lambda s: s.env.company,
                                 index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    month = fields.Date(string='Mes', required=True, default=lambda s: fields.Date.context_today(s).replace(day=1),
                        help='Cualquier día del mes; se guarda como el día 1.')
    name = fields.Char(string='Periodo', compute='_compute_name', store=True)
    ad_spend = fields.Monetary(string='Inversión en pauta', help='Sin el fee de la agencia.')
    agency_fee = fields.Monetary(string='Fee de agencia')
    reported_sales = fields.Monetary(string='Ventas reportadas',
                                     help='Del resumen del mes. Vacío: se suma el monto de los cierres de los contactos.')
    reported_closings = fields.Integer(string='Cierres reportados',
                                       help='Del resumen del mes. Vacío: se cuentan los contactos cerrados.')
    reported_qualified = fields.Integer(string='Leads calificados',
                                        help='Del resumen del mes. Vacío: contactos con el budget mínimo de la empresa.')
    note = fields.Text(string='Notas')

    _company_month_unique = models.Constraint('unique(company_id, month)', 'Ese mes ya está capturado para esa empresa.')

    @api.depends('month')
    def _compute_name(self):
        for rec in self:
            rec.name = '%s %s' % (MONTHS[rec.month.month - 1], rec.month.year) if rec.month else False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('month'):
                vals['month'] = fields.Date.to_date(vals['month']).replace(day=1)
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('month'):
            vals['month'] = fields.Date.to_date(vals['month']).replace(day=1)
        return super().write(vals)

    @api.constrains('ad_spend', 'agency_fee', 'reported_sales', 'reported_closings', 'reported_qualified')
    def _check_positive(self):
        for rec in self:
            if min(rec.ad_spend, rec.agency_fee, rec.reported_sales, rec.reported_closings, rec.reported_qualified) < 0:
                raise ValidationError(_('Las cifras del mes no pueden ser negativas.'))
