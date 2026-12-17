from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    purchase_crm_tracking_company_ids = fields.Many2many(
        "res.company",
        relation="res_config_settings_purchase_crm_tracking_rel",
        column1="settings_id",
        column2="company_id",
        string="Empresas con Seguimiento Compras/CRM activo",
        groups="base.group_system",
        domain=lambda self: [("id", "in", self.env.user.company_ids.ids)],
        default=lambda self: self._pct_available_companies().filtered("purchase_crm_tracking_enabled"),
    )
    purchase_crm_tracking_enabled = fields.Boolean(
        related="company_id.purchase_crm_tracking_enabled",
        readonly=False,
        groups="base.group_system",
    )
    crm_followup_days = fields.Integer(
        related="company_id.crm_followup_days",
        readonly=False,
        groups="base.group_system",
    )
    crm_followup_stage_name = fields.Char(
        related="company_id.crm_followup_stage_name",
        readonly=False,
        groups="base.group_system",
    )
    crm_hold_stage_name = fields.Char(
        related="company_id.crm_hold_stage_name",
        readonly=False,
        groups="base.group_system",
    )
    crm_hold_purchase_user_id = fields.Many2one(
        related="company_id.crm_hold_purchase_user_id",
        readonly=False,
        groups="base.group_system",
    )
    crm_hold_inventory_user_id = fields.Many2one(
        related="company_id.crm_hold_inventory_user_id",
        readonly=False,
        groups="base.group_system",
    )
    purchase_hold_cutoff_note = fields.Char(
        related="company_id.purchase_hold_cutoff_note",
        readonly=False,
        groups="base.group_system",
    )

    @api.model
    def _pct_available_companies(self):
        return self.env.user.company_ids.sudo()

    @api.model
    def get_values(self):
        values = super().get_values()
        if self.env.is_admin():
            values["purchase_crm_tracking_company_ids"] = [
                (
                    6,
                    0,
                    self._pct_available_companies()
                    .filtered("purchase_crm_tracking_enabled")
                    .ids,
                )
            ]
        return values

    def set_values(self):
        self.ensure_one()
        if not self.env.is_admin():
            raise AccessError(_("Solo los administradores pueden modificar esta configuración."))
        available = self._pct_available_companies()
        selected = self.purchase_crm_tracking_company_ids.sudo()
        if selected - available:
            raise AccessError(_("Solo puedes configurar empresas asignadas a tu usuario."))
        res = super().set_values()
        (available - selected).filtered("purchase_crm_tracking_enabled").write(
            {"purchase_crm_tracking_enabled": False}
        )
        selected.filtered(lambda c: not c.purchase_crm_tracking_enabled).write(
            {"purchase_crm_tracking_enabled": True}
        )
        return res
