from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    inventory_controls_company_ids = fields.Many2many(
        "res.company",
        relation="res_config_settings_inventory_controls_company_rel",
        column1="settings_id",
        column2="company_id",
        string="Empresas con Controles de Inventario activos",
        groups="base.group_system",
        domain=lambda self: [("id", "in", self.env.user.company_ids.ids)],
        default=lambda self: self._inventory_controls_available_companies().filtered("inventory_controls_enabled"),
    )
    inventory_controls_enabled = fields.Boolean(
        related="company_id.inventory_controls_enabled",
        readonly=False,
        groups="base.group_system",
    )
    inventory_delivery_controls_enabled = fields.Boolean(
        related="company_id.inventory_delivery_controls_enabled",
        readonly=False,
        groups="base.group_system",
    )
    inventory_consignment_enabled = fields.Boolean(
        related="company_id.inventory_consignment_enabled",
        readonly=False,
        groups="base.group_system",
    )
    inventory_consignment_default_days = fields.Integer(
        related="company_id.inventory_consignment_default_days",
        readonly=False,
        groups="base.group_system",
    )
    inventory_consignment_warning_days = fields.Integer(
        related="company_id.inventory_consignment_warning_days",
        readonly=False,
        groups="base.group_system",
    )
    inventory_negative_stock_alert = fields.Boolean(
        related="company_id.inventory_negative_stock_alert",
        readonly=False,
        groups="base.group_system",
    )
    inventory_consignment_notify_group_ids = fields.Many2many(
        related="company_id.inventory_consignment_notify_group_ids",
        readonly=False,
        groups="base.group_system",
    )
    inventory_consignment_notify_user_ids = fields.Many2many(
        related="company_id.inventory_consignment_notify_user_ids",
        readonly=False,
        groups="base.group_system",
    )
    inventory_negative_stock_notify_group_ids = fields.Many2many(
        related="company_id.inventory_negative_stock_notify_group_ids",
        readonly=False,
        groups="base.group_system",
    )
    inventory_negative_stock_notify_user_ids = fields.Many2many(
        related="company_id.inventory_negative_stock_notify_user_ids",
        readonly=False,
        groups="base.group_system",
    )
    inventory_negative_stock_mail_template_id = fields.Many2one(
        related="company_id.inventory_negative_stock_mail_template_id",
        readonly=False,
        groups="base.group_system",
    )

    @api.model
    def _inventory_controls_available_companies(self):
        return self.env.user.company_ids.sudo()

    @api.model
    def get_values(self):
        values = super().get_values()
        if self.env.is_admin():
            values["inventory_controls_company_ids"] = [
                (
                    6,
                    0,
                    self._inventory_controls_available_companies()
                    .filtered("inventory_controls_enabled")
                    .ids,
                )
            ]
        return values

    def set_values(self):
        self.ensure_one()
        if not self.env.is_admin():
            raise AccessError(_("Solo los administradores pueden modificar esta configuración."))
        available = self._inventory_controls_available_companies()
        selected = self.inventory_controls_company_ids.sudo()
        if selected - available:
            raise AccessError(_("Solo puedes configurar empresas asignadas a tu usuario."))
        res = super().set_values()
        (available - selected).filtered("inventory_controls_enabled").write(
            {"inventory_controls_enabled": False}
        )
        selected.filtered(lambda c: not c.inventory_controls_enabled).write(
            {"inventory_controls_enabled": True}
        )
        return res
