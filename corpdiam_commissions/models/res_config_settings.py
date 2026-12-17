from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    commissions_company_ids = fields.Many2many(
        "res.company",
        relation="res_config_settings_commissions_company_rel",
        column1="settings_id",
        column2="company_id",
        string="Empresas con Motor de Comisiones activo",
        groups="base.group_system",
        domain=lambda self: [("id", "in", self.env.user.company_ids.ids)],
        default=lambda self: self._commissions_available_companies().filtered("commissions_enabled"),
    )
    commissions_enabled = fields.Boolean(
        related="company_id.commissions_enabled",
        readonly=False,
        groups="base.group_system",
    )
    commissions_bank_tax_rate = fields.Float(
        related="company_id.commissions_bank_tax_rate",
        readonly=False,
        groups="base.group_system",
    )

    @api.model
    def _commissions_available_companies(self):
        return self.env.user.company_ids.sudo()

    @api.model
    def get_values(self):
        values = super().get_values()
        if self.env.is_admin():
            values["commissions_company_ids"] = [
                (6, 0, self._commissions_available_companies().filtered("commissions_enabled").ids)
            ]
        return values

    def set_values(self):
        self.ensure_one()
        if not self.env.is_admin():
            raise AccessError(_("Solo los administradores pueden modificar esta configuración."))
        available = self._commissions_available_companies()
        selected = self.commissions_company_ids.sudo()
        if selected - available:
            raise AccessError(_("Solo puedes configurar empresas asignadas a tu usuario."))
        res = super().set_values()
        (available - selected).filtered("commissions_enabled").write({"commissions_enabled": False})
        selected.filtered(lambda c: not c.commissions_enabled).write({"commissions_enabled": True})
        return res
