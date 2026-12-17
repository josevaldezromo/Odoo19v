from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class CorpdiamCommissionBracket(models.Model):
    _name = "corpdiam.commission.bracket"
    _description = "Tramo de Comisión por Margen"
    _order = "min_margin_pct, max_margin_pct, id"

    name = fields.Char(string="Nombre", required=True)
    company_ids = fields.Many2many(
        "res.company",
        relation="corpdiam_commission_bracket_company_rel",
        column1="bracket_id",
        column2="company_id",
        string="Empresas",
        required=True,
        default=lambda self: self.env.company,
    )
    job_id = fields.Many2one(
        "hr.job",
        string="Puesto de Trabajo",
        required=True,
        ondelete="restrict",
    )
    categ_id = fields.Many2one(
        "product.category",
        string="Categoría de Producto",
        required=True,
        ondelete="restrict",
    )
    min_margin_pct = fields.Float(
        string="Margen Mínimo (%)",
        required=True,
        digits=(16, 4),
        default=0.0,
    )
    max_margin_pct = fields.Float(
        string="Margen Máximo (%)",
        required=True,
        digits=(16, 4),
        default=100.0,
    )
    rate_pct = fields.Float(
        string="Tasa de Comisión (%)",
        required=True,
        digits=(16, 4),
        default=0.0,
    )
    active = fields.Boolean(string="Activo", default=True)

    @api.constrains("min_margin_pct", "max_margin_pct", "rate_pct")
    def _check_margins_and_rate(self):
        for rec in self:
            if rec.min_margin_pct > rec.max_margin_pct:
                raise ValidationError(
                    _("El margen mínimo (%.4f%%) no puede ser mayor al margen máximo (%.4f%%).")
                    % (rec.min_margin_pct, rec.max_margin_pct)
                )
            if rec.rate_pct < 0.0:
                raise ValidationError(_("La tasa de comisión no puede ser negativa."))

    @api.model
    def _find_matching_bracket(self, company, job, category, net_margin_pct):
        """Return the matching bracket for company × job × category × net margin %."""
        if not company or not job or not category:
            return self.browse()
        pct = round(net_margin_pct, 4)
        return self.sudo().search(
            [
                ("company_ids", "in", [company.id]),
                ("job_id", "=", job.id),
                ("categ_id", "=", category.id),
                ("min_margin_pct", "<=", pct),
                ("max_margin_pct", ">=", pct),
            ],
            order="min_margin_pct asc, id asc",
            limit=1,
        )
