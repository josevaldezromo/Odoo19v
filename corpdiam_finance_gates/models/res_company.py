from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


CATEGORY_SPECS = {
    "purchase": (
        "finance_purchase_approval_category_id",
        "Autorización de compra con pago confirmado",
        "Autorización automática de Finanzas cuando el pago alcanza el umbral configurado para compra.",
    ),
    "delivery": (
        "finance_delivery_approval_category_id",
        "Autorización de entrega con pago confirmado",
        "Autorización automática de Finanzas cuando el pago alcanza el umbral configurado para entrega.",
    ),
    "delivery_unpaid": (
        "finance_delivery_unpaid_approval_category_id",
        "Autorización de entrega sin pago completo",
        "Excepción de Finanzas para liberar entrega sin pago completo.",
    ),
    "reapproval": (
        "finance_po_reapproval_category_id",
        "Re-aprobación de compra",
        "Re-aprobación de Finanzas por cambio de producto, cantidad o costo después de confirmar OC.",
    ),
}

ROLE_CONFIG = {
    "finance": (
        "finance_notification_user_ids",
        "finance_notification_group_ids",
        "finance_gates_notify_payments",
    ),
    "purchase": (
        "finance_purchase_user_ids",
        "finance_purchase_group_ids",
        None,
    ),
    "inventory": (
        "finance_inventory_user_ids",
        "finance_inventory_group_ids",
        None,
    ),
    "verifier": (
        "finance_receipt_verifier_user_ids",
        "finance_receipt_verifier_group_ids",
        "finance_gates_verify_receipts",
    ),
    "approver": (
        "finance_approval_approver_user_ids",
        "finance_approval_approver_group_ids",
        None,
    ),
}


class ResCompany(models.Model):
    _inherit = "res.company"

    finance_gates_enabled = fields.Boolean(
        string="Habilitar Compuertas Financieras y Notificaciones",
        groups="base.group_system",
        default=False,
        help="Activa las compuertas financieras de compra/entrega, re-aprobación de OC y notificaciones de pago para esta empresa.",
    )
    finance_gate_purchase_pct = fields.Float(
        string="Umbral % pago para Compra",
        groups="base.group_system",
        default=70.0,
        help="Porcentaje acumulado de pago requerido en la venta para solicitar autorización de compra.",
    )
    finance_gate_delivery_stock_pct = fields.Float(
        string="Umbral % pago para Entrega (Stock)",
        groups="base.group_system",
        default=70.0,
        help="Porcentaje acumulado de pago requerido para solicitar autorización de entrega de productos en stock.",
    )
    finance_gate_delivery_purchased_pct = fields.Float(
        string="Umbral % pago para Entrega (Comprados)",
        groups="base.group_system",
        default=100.0,
        help="Porcentaje acumulado de pago requerido para solicitar autorización de entrega de productos por comprar.",
    )
    finance_gate_cost_tolerance_pct = fields.Float(
        string="Tolerancia % cambio de costo en OC",
        groups="base.group_system",
        default=0.0,
        help="Porcentaje de tolerancia permitido en el total de una OC confirmada antes de pedir re-aprobación.",
    )

    finance_block_unapproved_po = fields.Boolean(
        string="Bloqueo estricto de OC sin autorización",
        groups="base.group_system",
        default=False,
        help="Si está activo, impide confirmar/aprobar OC vinculadas a ventas sin autorización de compra de Finanzas.",
    )
    finance_block_unapproved_delivery = fields.Boolean(
        string="Bloqueo estricto de Entregas sin autorización",
        groups="base.group_system",
        default=True,
        help="Si está activo, impide validar entregas vinculadas a ventas sin autorización de entrega de Finanzas.",
    )
    finance_auto_approve_po = fields.Boolean(
        string="Aprobar automáticamente OC autorizadas",
        groups="base.group_system",
        default=True,
        help="Aprueba automáticamente las OC en espera cuando todas sus ventas ligadas tienen Compra autorizada.",
    )
    finance_detect_po_cost_change = fields.Boolean(
        string="Detectar cambio de costo en OC confirmada",
        groups="base.group_system",
        default=False,
        help="Guarda el total/detalle aprobado de la OC y crea solicitud de re-aprobación si cambian líneas o costo.",
    )
    finance_realtime_notifications_enabled = fields.Boolean(
        string="Alertas instantáneas en pantalla y bandeja superior (Systray)",
        groups="base.group_system",
        default=True,
        help="Envía notificaciones en tiempo real (bus.bus), botones de 1 clic en Conversaciones y habilita la bandeja rápida en la barra superior para aprobadores.",
    )
    finance_auto_authorize_on_payment = fields.Boolean(
        string="Auto-autorizar compra/entrega al confirmarse el pago",
        groups="base.group_system",
        default=False,
        help="Si está activo, al alcanzarse el umbral de pago (70%/100%) la compuerta se aprueba automáticamente (guardando auditoría), dejando aprobación manual solo para excepciones y cambios de costo.",
    )
    finance_auto_authorize_only_paid = fields.Boolean(
        string="Auto-autorizar solo con pago totalmente conciliado (Pagado)",
        groups="base.group_system",
        default=False,
        help="Si está activo junto con auto-autorización, solo libera automáticamente cuando la factura está en estado Pagado o el monto conciliado en contabilidad cubre el umbral.",
    )

    finance_request_payment_receipt = fields.Boolean(
        string="Solicitar comprobante en pagos de cliente",
        groups="base.group_system",
        default=True,
        help="Crea actividad para anexar comprobante y actividad de verificación al usuario verificador configurado.",
    )
    finance_notify_customer_payment = fields.Boolean(
        string="Notificar por correo al cliente al confirmar pago",
        groups="base.group_system",
        default=True,
        help="Envía confirmación por correo al cliente y vendedor con el avance pagado y saldo pendiente.",
    )
    finance_notify_applied_payment = fields.Boolean(
        string="Notificar pago aplicado en Venta y Pago",
        groups="base.group_system",
        default=True,
        help="Publica el % pagado y restante en el chatter de la orden de venta y del pago notificando a los destinatarios.",
    )
    finance_notify_vendor_payment = fields.Boolean(
        string="Notificar a Compras al pagar factura de proveedor",
        groups="base.group_system",
        default=True,
        help="Publica en la OC ligada y notifica al comprador y grupo de Compras cuando se paga una factura de proveedor.",
    )

    # Destinatarios configurables (sin correos hardcodeados)
    finance_notification_group_ids = fields.Many2many(
        "res.groups",
        relation="res_company_fg_fin_group_rel",
        column1="company_id",
        column2="group_id",
        string="Grupos de Finanzas a notificar",
        groups="base.group_system",
    )
    finance_notification_user_ids = fields.Many2many(
        "res.users",
        relation="res_company_fg_fin_user_rel",
        column1="company_id",
        column2="user_id",
        string="Usuarios de Finanzas a notificar",
        groups="base.group_system",
        domain="[('share', '=', False)]",
    )
    finance_purchase_group_ids = fields.Many2many(
        "res.groups",
        relation="res_company_fg_pur_group_rel",
        column1="company_id",
        column2="group_id",
        string="Grupos de Compras a notificar",
        groups="base.group_system",
    )
    finance_purchase_user_ids = fields.Many2many(
        "res.users",
        relation="res_company_fg_pur_user_rel",
        column1="company_id",
        column2="user_id",
        string="Usuarios de Compras a notificar",
        groups="base.group_system",
        domain="[('share', '=', False)]",
    )
    finance_inventory_group_ids = fields.Many2many(
        "res.groups",
        relation="res_company_fg_inv_group_rel",
        column1="company_id",
        column2="group_id",
        string="Grupos de Inventario a notificar",
        groups="base.group_system",
    )
    finance_inventory_user_ids = fields.Many2many(
        "res.users",
        relation="res_company_fg_inv_user_rel",
        column1="company_id",
        column2="user_id",
        string="Usuarios de Inventario a notificar",
        groups="base.group_system",
        domain="[('share', '=', False)]",
    )
    finance_receipt_verifier_group_ids = fields.Many2many(
        "res.groups",
        relation="res_company_fg_ver_group_rel",
        column1="company_id",
        column2="group_id",
        string="Grupos verificadores de comprobante",
        groups="base.group_system",
    )
    finance_receipt_verifier_user_ids = fields.Many2many(
        "res.users",
        relation="res_company_fg_ver_user_rel",
        column1="company_id",
        column2="user_id",
        string="Usuarios verificadores de comprobante",
        groups="base.group_system",
        domain="[('share', '=', False)]",
    )
    finance_approval_approver_group_ids = fields.Many2many(
        "res.groups",
        relation="res_company_fg_app_group_rel",
        column1="company_id",
        column2="group_id",
        string="Grupos aprobadores por defecto",
        groups="base.group_system",
    )
    finance_approval_approver_user_ids = fields.Many2many(
        "res.users",
        relation="res_company_fg_app_user_rel",
        column1="company_id",
        column2="user_id",
        string="Usuarios aprobadores por defecto",
        groups="base.group_system",
        domain="[('share', '=', False)]",
    )

    finance_payment_mail_template_id = fields.Many2one(
        "mail.template",
        string="Plantilla de confirmación de pago al cliente",
        groups="base.group_system",
        domain="[('model', '=', 'account.payment')]",
        default=lambda self: self.env.ref(
            "corpdiam_finance_gates.mail_template_payment_confirmation",
            raise_if_not_found=False,
        ),
    )
    finance_purchase_approval_category_id = fields.Many2one(
        "approval.category",
        string="Categoría: Autorización de compra",
        groups="base.group_system",
        domain="[('company_id', '=', id)]",
    )
    finance_delivery_approval_category_id = fields.Many2one(
        "approval.category",
        string="Categoría: Autorización de entrega",
        groups="base.group_system",
        domain="[('company_id', '=', id)]",
    )
    finance_delivery_unpaid_approval_category_id = fields.Many2one(
        "approval.category",
        string="Categoría: Entrega sin pago completo",
        groups="base.group_system",
        domain="[('company_id', '=', id)]",
    )
    finance_po_reapproval_category_id = fields.Many2one(
        "approval.category",
        string="Categoría: Re-aprobación de compra",
        groups="base.group_system",
        domain="[('company_id', '=', id)]",
    )

    @api.constrains(
        "finance_gate_purchase_pct",
        "finance_gate_delivery_stock_pct",
        "finance_gate_delivery_purchased_pct",
        "finance_gate_cost_tolerance_pct",
    )
    def _check_finance_gate_thresholds(self):
        for company in self:
            for field_name in (
                "finance_gate_purchase_pct",
                "finance_gate_delivery_stock_pct",
                "finance_gate_delivery_purchased_pct",
            ):
                val = company[field_name]
                if val < 0.0 or val > 100.0:
                    raise ValidationError(
                        _("Los umbrales de porcentaje de compuertas financieras deben estar entre 0 y 100.")
                    )
            if company.finance_gate_cost_tolerance_pct < 0.0:
                raise ValidationError(_("La tolerancia de cambio de costo no puede ser negativa."))

    def _get_finance_gate_users(self, role):
        """Resolve active internal users configured for a given notification/approval role."""
        self.ensure_one()
        spec = ROLE_CONFIG.get(role)
        if not spec:
            return self.env["res.users"]
        user_field, group_field, user_flag = spec
        company_su = self.sudo()
        users = company_su[user_field].filtered(lambda u: u.active and not u.share)
        groups = company_su[group_field]
        if groups:
            # Filter group members who have access to this company to avoid leaking cross-company alerts.
            group_users = groups.mapped("user_ids").filtered(
                lambda u: u.active and not u.share and self.id in u.company_ids.ids
            )
            users |= group_users
        if user_flag:
            flag_users = self.env["res.users"].sudo().search([
                ("active", "=", True),
                ("share", "=", False),
                (user_flag, "=", True),
                ("company_ids", "in", [self.id]),
            ])
            users |= flag_users
        if role == "approver" and not users:
            # Fallback to finance notification users or explicit finance approvers in this company.
            users = self._get_finance_gate_users("finance")
            if not users:
                grp_app = self.env.ref(
                    "corpdiam_finance_gates.group_finance_gates_approver",
                    raise_if_not_found=False,
                )
                if grp_app:
                    users = grp_app.sudo().user_ids.filtered(
                        lambda u: u.active and not u.share and self.id in u.company_ids.ids
                    )
        return users.filtered(lambda u: u.active and not u.share)

    def _get_finance_gate_recipients(self, role):
        """Return res.partner recordset for a configured role."""
        self.ensure_one()
        return self._get_finance_gate_users(role).mapped("partner_id")

    def _get_finance_approval_category(self, gate_kind, create_if_missing=False):
        """Return approval.category for gate_kind, matching by config, name, or optional creation."""
        self.ensure_one()
        if gate_kind not in CATEGORY_SPECS:
            return self.env["approval.category"]
        field_name, default_name, description = CATEGORY_SPECS[gate_kind]
        company_su = self.sudo()
        cat = company_su[field_name]
        if cat and cat.company_id == self:
            return cat
        ApprovalCategory = self.env["approval.category"].sudo()
        cat = ApprovalCategory.search(
            [("name", "=", default_name), ("company_id", "=", self.id)],
            limit=1,
        )
        if not cat and create_if_missing:
            approvers = self._get_finance_gate_users("approver")
            approver_cmds = [
                (0, 0, {"user_id": u.id, "required": False, "sequence": 10 + idx})
                for idx, u in enumerate(approvers)
            ]
            cat = ApprovalCategory.create({
                "name": default_name,
                "description": description,
                "company_id": self.id,
                "has_product": "optional",
                "approval_minimum": 1,
                "approver_ids": approver_cmds,
            })
        if cat and company_su[field_name] != cat:
            company_su.write({field_name: cat.id})
        return cat

    def write(self, vals):
        prev_enabled = {c.id: c.finance_gates_enabled for c in self} if "finance_gates_enabled" in vals else {}
        res = super().write(vals)
        if vals.get("finance_gates_enabled"):
            newly_enabled = self.filtered(lambda c: c.finance_gates_enabled and not prev_enabled.get(c.id))
            if newly_enabled:
                newly_enabled.action_ensure_finance_approval_categories()
        return res

    def action_ensure_finance_approval_categories(self):
        """Provision or link the 4 approval categories for the selected company."""
        for company in self:
            for gate_kind in CATEGORY_SPECS:
                company._get_finance_approval_category(gate_kind, create_if_missing=True)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Categorías de Aprobación listas"),
                "message": _("Se verificaron y vincularon las categorías de compuertas financieras para %s.")
                % ", ".join(self.mapped("name")),
                "type": "success",
                "sticky": False,
            },
        }
