# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class CrmMktTier(models.Model):
    """Rango de budget → clasificación del lead (Basic, Premium, VIP…)."""
    _name = 'crm.mkt.tier'
    _description = 'Clasificación por budget'
    _order = 'amount_min, id'

    name = fields.Char(string='Clasificación', required=True)
    amount_min = fields.Float(string='Desde ($)', required=True, default=0.0,
                              help='Budget mínimo (incluido).')
    amount_max = fields.Float(string='Hasta ($)', default=0.0,
                              help='Budget máximo (sin incluir). Vacío o 0: sin límite.')
    color = fields.Integer(string='Color')
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Empresa',
                                 help='Vacío: aplica a todas las empresas.')
    range_label = fields.Char(string='Rango', compute='_compute_range_label')

    @api.depends('amount_min', 'amount_max')
    def _compute_range_label(self):
        for tier in self:
            low = '{:,.0f}'.format(tier.amount_min)
            tier.range_label = (_('$%(low)s o más', low=low) if not tier.amount_max else
                                _('$%(low)s a $%(high)s', low=low, high='{:,.0f}'.format(tier.amount_max)))

    @api.constrains('amount_min', 'amount_max', 'company_id', 'active')
    def _check_ranges(self):
        for tier in self:
            if tier.amount_min < 0 or (tier.amount_max and tier.amount_max <= tier.amount_min):
                raise ValidationError(_('«%s»: el «Hasta» debe ser mayor que el «Desde».', tier.name))
            high = tier.amount_max or float('inf')
            for other in self.search([('id', '!=', tier.id), ('company_id', '=', tier.company_id.id)]):
                if tier.amount_min < (other.amount_max or float('inf')) and other.amount_min < high:
                    raise ValidationError(_('«%(a)s» y «%(b)s» se enciman. Ajusta los rangos.',
                                            a=tier.name, b=other.name))

    @api.model
    def _tier_for(self, amount, company):
        if not amount or amount <= 0:
            return self.browse()
        tiers = self.search([('company_id', 'in', (company.id, False))])
        # Primero los rangos de la empresa; si no hay ninguno que aplique, los generales.
        for group in (tiers.filtered('company_id'), tiers.filtered(lambda t: not t.company_id)):
            for tier in group:
                if tier.amount_min <= amount and (not tier.amount_max or amount < tier.amount_max):
                    return tier
        return self.browse()

    # Al cambiar un rango, los leads se reclasifican solos.
    def _reclassify_leads(self):
        leads = self.env['crm.lead'].with_context(active_test=False).search([('mkt_budget', '>', 0)])
        self.env.add_to_compute(self.env['crm.lead']._fields['mkt_tier_id'], leads)

    @api.model_create_multi
    def create(self, vals_list):
        tiers = super().create(vals_list)
        tiers._reclassify_leads()
        return tiers

    def write(self, vals):
        res = super().write(vals)
        self._reclassify_leads()
        return res

    def unlink(self):
        res = super().unlink()
        self.env['crm.mkt.tier']._reclassify_leads()
        return res
