from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    finance_gates_company_ids = fields.Many2many(
        "res.company",
        relation="res_config_settings_finance_gates_company_rel",
        column1="settings_id",
        column2="company_id",
        string="Empresas con Compuertas Financieras activas",
        groups="base.group_system",
        domain=lambda self: [("id", "in", self.env.user.company_ids.ids)],
        default=lambda self: self._finance_gates_available_companies().filtered("finance_gates_enabled"),
    )
    finance_gates_enabled = fields.Boolean(
        related="company_id.finance_gates_enabled",
        readonly=False,
        groups="base.group_system",
    )
    finance_gate_purchase_pct = fields.Float(
        related="company_id.finance_gate_purchase_pct",
        readonly=False,
        groups="base.group_system",
    )
    finance_gate_delivery_stock_pct = fields.Float(
        related="company_id.finance_gate_delivery_stock_pct",
        readonly=False,
        groups="base.group_system",
    )
    finance_gate_delivery_purchased_pct = fields.Float(
        related="company_id.finance_gate_delivery_purchased_pct",
        readonly=False,
        groups="base.group_system",
    )
    finance_gate_cost_tolerance_pct = fields.Float(
        related="company_id.finance_gate_cost_tolerance_pct",
        readonly=False,
        groups="base.group_system",
    )
    finance_block_unapproved_po = fields.Boolean(
        related="company_id.finance_block_unapproved_po",
        readonly=False,
        groups="base.group_system",
    )
    finance_block_unapproved_delivery = fields.Boolean(
        related="company_id.finance_block_unapproved_delivery",
        readonly=False,
        groups="base.group_system",
    )
    finance_auto_approve_po = fields.Boolean(
        related="company_id.finance_auto_approve_po",
        readonly=False,
        groups="base.group_system",
    )
    finance_detect_po_cost_change = fields.Boolean(
        related="company_id.finance_detect_po_cost_change",
        readonly=False,
        groups="base.group_system",
    )
    finance_realtime_notifications_enabled = fields.Boolean(
        related="company_id.finance_realtime_notifications_enabled",
        readonly=False,
        groups="base.group_system",
    )
    finance_auto_authorize_on_payment = fields.Boolean(
        related="company_id.finance_auto_authorize_on_payment",
        readonly=False,
        groups="base.group_system",
    )
    finance_auto_authorize_only_paid = fields.Boolean(
        related="company_id.finance_auto_authorize_only_paid",
        readonly=False,
        groups="base.group_system",
    )
    finance_request_payment_receipt = fields.Boolean(
        related="company_id.finance_request_payment_receipt",
        readonly=False,
        groups="base.group_system",
    )
    finance_notify_customer_payment = fields.Boolean(
        related="company_id.finance_notify_customer_payment",
        readonly=False,
        groups="base.group_system",
    )
    finance_notify_applied_payment = fields.Boolean(
        related="company_id.finance_notify_applied_payment",
        readonly=False,
        groups="base.group_system",
    )
    finance_notify_vendor_payment = fields.Boolean(
        related="company_id.finance_notify_vendor_payment",
        readonly=False,
        groups="base.group_system",
    )
    finance_notification_group_ids = fields.Many2many(
        related="company_id.finance_notification_group_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_notification_user_ids = fields.Many2many(
        related="company_id.finance_notification_user_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_purchase_group_ids = fields.Many2many(
        related="company_id.finance_purchase_group_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_purchase_user_ids = fields.Many2many(
        related="company_id.finance_purchase_user_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_inventory_group_ids = fields.Many2many(
        related="company_id.finance_inventory_group_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_inventory_user_ids = fields.Many2many(
        related="company_id.finance_inventory_user_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_receipt_verifier_group_ids = fields.Many2many(
        related="company_id.finance_receipt_verifier_group_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_receipt_verifier_user_ids = fields.Many2many(
        related="company_id.finance_receipt_verifier_user_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_approval_approver_group_ids = fields.Many2many(
        related="company_id.finance_approval_approver_group_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_approval_approver_user_ids = fields.Many2many(
        related="company_id.finance_approval_approver_user_ids",
        readonly=False,
        groups="base.group_system",
    )
    finance_payment_mail_template_id = fields.Many2one(
        related="company_id.finance_payment_mail_template_id",
        readonly=False,
        groups="base.group_system",
    )
    finance_purchase_approval_category_id = fields.Many2one(
        related="company_id.finance_purchase_approval_category_id",
        readonly=False,
        groups="base.group_system",
        domain="[('company_id', '=', company_id)]",
    )
    finance_delivery_approval_category_id = fields.Many2one(
        related="company_id.finance_delivery_approval_category_id",
        readonly=False,
        groups="base.group_system",
        domain="[('company_id', '=', company_id)]",
    )
    finance_delivery_unpaid_approval_category_id = fields.Many2one(
        related="company_id.finance_delivery_unpaid_approval_category_id",
        readonly=False,
        groups="base.group_system",
        domain="[('company_id', '=', company_id)]",
    )
    finance_po_reapproval_category_id = fields.Many2one(
        related="company_id.finance_po_reapproval_category_id",
        readonly=False,
        groups="base.group_system",
        domain="[('company_id', '=', company_id)]",
    )

    @api.model
    def _finance_gates_available_companies(self):
        return self.env.user.company_ids.sudo()

    @api.model
    def get_values(self):
        values = super().get_values()
        if self.env.is_admin():
            values["finance_gates_company_ids"] = [
                (6, 0, self._finance_gates_available_companies().filtered("finance_gates_enabled").ids)
            ]
        return values

    def set_values(self):
        self.ensure_one()
        if not self.env.is_admin():
            raise AccessError(_("Solo los administradores pueden modificar esta configuración."))
        available = self._finance_gates_available_companies()
        selected = self.finance_gates_company_ids.sudo()
        if selected - available:
            raise AccessError(_("Solo puedes configurar empresas asignadas a tu usuario."))
        res = super().set_values()
        (available - selected).filtered("finance_gates_enabled").write({"finance_gates_enabled": False})
        selected.filtered(lambda c: not c.finance_gates_enabled).write({"finance_gates_enabled": True})
        return res

    def action_ensure_finance_approval_categories(self):
        self.ensure_one()
        return self.company_id.action_ensure_finance_approval_categories()
