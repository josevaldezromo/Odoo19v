from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    workshop_flow_company_ids = fields.Many2many(
        "res.company",
        relation="res_config_settings_workshop_flow_company_rel",
        column1="settings_id",
        column2="company_id",
        string="Empresas con Flujo Taller activo",
        groups="base.group_system",
        domain=lambda self: [("id", "in", self.env.user.company_ids.ids)],
        default=lambda self: self._workshop_available_companies().filtered("workshop_flow_enabled"),
    )
    workshop_flow_enabled = fields.Boolean(
        related="company_id.workshop_flow_enabled",
        readonly=False,
        groups="base.group_system",
    )
    workshop_partner_id = fields.Many2one(
        related="company_id.workshop_partner_id",
        readonly=False,
        groups="base.group_system",
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )
    workshop_notify_insufficient_stock = fields.Boolean(
        related="company_id.workshop_notify_insufficient_stock",
        readonly=False,
        groups="base.group_system",
    )
    workshop_task_inactivity_days = fields.Integer(
        related="company_id.workshop_task_inactivity_days",
        readonly=False,
        groups="base.group_system",
    )
    workshop_task_inactivity_cutoff = fields.Datetime(
        related="company_id.workshop_task_inactivity_cutoff",
        readonly=False,
        groups="base.group_system",
    )
    workshop_auto_advance_project = fields.Boolean(
        related="company_id.workshop_auto_advance_project",
        readonly=False,
        groups="base.group_system",
    )
    workshop_master_delivery_stage_name = fields.Char(
        related="company_id.workshop_master_delivery_stage_name",
        readonly=False,
        groups="base.group_system",
    )
    workshop_project_planning_stage_name = fields.Char(
        related="company_id.workshop_project_planning_stage_name",
        readonly=False,
        groups="base.group_system",
    )
    workshop_project_costing_stage_name = fields.Char(
        related="company_id.workshop_project_costing_stage_name",
        readonly=False,
        groups="base.group_system",
    )
    workshop_sale_sequence_prefix = fields.Char(
        related="company_id.workshop_sale_sequence_prefix",
        readonly=False,
        groups="base.group_system",
    )
    workshop_sale_sequence_padding = fields.Integer(
        related="company_id.workshop_sale_sequence_padding",
        readonly=False,
        groups="base.group_system",
    )
    workshop_sale_sequence_next = fields.Integer(
        related="company_id.workshop_sale_sequence_next",
        readonly=False,
        groups="base.group_system",
    )
    workshop_sale_sequence_id = fields.Many2one(
        related="company_id.workshop_sale_sequence_id",
        readonly=False,
        groups="base.group_system",
        domain="[('code', '=', 'sale.order'), ('company_id', '=', company_id)]",
    )

    @api.model
    def _workshop_available_companies(self):
        return self.env.user.company_ids.sudo()

    @api.model
    def get_values(self):
        values = super().get_values()
        if self.env.is_admin():
            values["workshop_flow_company_ids"] = [
                (6, 0, self._workshop_available_companies().filtered("workshop_flow_enabled").ids)
            ]
        return values

    def set_values(self):
        self.ensure_one()
        if not self.env.is_admin():
            raise AccessError(_("Solo los administradores pueden modificar esta configuración."))
        available = self._workshop_available_companies()
        selected = self.workshop_flow_company_ids.sudo()
        if selected - available:
            raise AccessError(_("Solo puedes configurar empresas asignadas a tu usuario."))
        res = super().set_values()
        (available - selected).filtered("workshop_flow_enabled").write({"workshop_flow_enabled": False})
        selected.filtered(lambda c: not c.workshop_flow_enabled).write({"workshop_flow_enabled": True})
        return res

    def action_ensure_workshop_sale_sequence(self):
        self.ensure_one()
        return self.company_id.action_ensure_workshop_sale_sequence()

    def action_open_workshop_stage_notify(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Notificaciones por Etapa de Proyecto (Taller)"),
            "res_model": "corpdiam.workshop.stage.notify",
            "view_mode": "list,form",
            "domain": [("company_id", "=", self.company_id.id)],
            "context": {"default_company_id": self.company_id.id},
        }
