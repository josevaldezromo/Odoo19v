from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    finance_gates_enabled = fields.Boolean(
        compute="_compute_finance_gates_enabled",
    )
    finance_partner_exempt = fields.Boolean(
        string="Cliente exento de compuertas",
        compute="_compute_finance_delivery_context",
    )
    finance_sale_currency_id = fields.Many2one(
        related="sale_id.currency_id",
        readonly=True,
    )
    finance_sale_paid_pct = fields.Float(
        string="% Pagado (Venta)",
        compute="_compute_finance_delivery_context",
        digits=(5, 1),
    )
    finance_sale_remaining_amount = fields.Monetary(
        string="Saldo pendiente (Venta)",
        compute="_compute_finance_delivery_context",
        currency_field="finance_sale_currency_id",
    )
    finance_delivery_authorized = fields.Boolean(
        string="Entrega autorizada por Finanzas",
        default=False,
        copy=False,
        tracking=True,
        help="Autorización financiera requerida para validar entregas de salida ligadas a ventas.",
    )
    finance_delivery_blocked_alert = fields.Boolean(
        string="En espera de autorización de Finanzas",
        compute="_compute_finance_delivery_blocked_alert",
    )
    finance_pending_approval_id = fields.Many2one(
        "approval.request",
        string="Solicitud financiera pendiente",
        compute="_compute_finance_pending_approval",
    )
    finance_has_pending_approval = fields.Boolean(
        string="Tiene solicitud en Aprobaciones",
        compute="_compute_finance_pending_approval",
    )

    def _compute_finance_gates_enabled(self):
        for picking in self:
            picking.finance_gates_enabled = bool(picking.company_id.sudo().finance_gates_enabled)

    @api.depends("sale_id", "sale_id.partner_id.commercial_partner_id.finance_gates_exempt", "sale_id.invoice_ids.amount_residual", "sale_id.invoice_ids.state")
    def _compute_finance_delivery_context(self):
        for picking in self:
            if picking.sale_id:
                so_su = picking.sale_id.sudo()
                picking.finance_partner_exempt = so_su._is_partner_finance_exempt()
                _paid, _total, pct, rem = so_su._get_finance_payment_summary()
                picking.finance_sale_paid_pct = pct
                picking.finance_sale_remaining_amount = rem
            else:
                picking.finance_partner_exempt = False
                picking.finance_sale_paid_pct = 0.0
                picking.finance_sale_remaining_amount = 0.0

    @api.depends(
        "company_id.finance_gates_enabled",
        "picking_type_code",
        "state",
        "sale_id",
        "sale_id.finance_delivery_authorized",
        "sale_id.partner_id.commercial_partner_id.finance_gates_exempt",
        "finance_delivery_authorized",
    )
    def _compute_finance_delivery_blocked_alert(self):
        for picking in self:
            sale_su = picking.sale_id.sudo() if picking.sale_id else False
            exempt = bool(sale_su and sale_su._is_partner_finance_exempt())
            picking.finance_delivery_blocked_alert = bool(
                picking.company_id.sudo().finance_gates_enabled
                and picking.picking_type_code == "outgoing"
                and sale_su
                and picking.state not in ("done", "cancel")
                and not exempt
                and not picking.finance_delivery_authorized
                and not sale_su.finance_delivery_authorized
            )

    @api.depends("sale_id", "sale_id.finance_approval_request_ids.request_status", "sale_id.finance_approval_request_ids.finance_picking_id")
    def _compute_finance_pending_approval(self):
        ApprovalRequest = self.env["approval.request"].sudo()
        for picking in self:
            if not picking.sale_id or picking.picking_type_code != "outgoing" or picking.state in ("done", "cancel"):
                picking.finance_pending_approval_id = False
                picking.finance_has_pending_approval = False
                continue
            pending = ApprovalRequest.search(
                [
                    ("finance_sale_order_id", "=", picking.sale_id.id),
                    ("request_status", "in", ("new", "pending")),
                    "|",
                    ("finance_picking_id", "=", picking.id),
                    "&",
                    ("finance_picking_id", "=", False),
                    ("finance_gate_type", "in", ("delivery_stock", "delivery_purchased", "delivery_exception")),
                ],
                order="id desc",
                limit=1,
            )
            picking.finance_pending_approval_id = pending
            picking.finance_has_pending_approval = bool(pending)

    @api.model_create_multi
    def create(self, vals_list):
        pickings = super().create(vals_list)
        for picking in pickings:
            if (
                picking.company_id.sudo().finance_gates_enabled
                and picking.picking_type_code == "outgoing"
                and picking.sale_id
            ):
                so_su = picking.sale_id.sudo()
                if so_su.finance_delivery_authorized or so_su._is_partner_finance_exempt():
                    picking.sudo().write({"finance_delivery_authorized": True})
                else:
                    picking.message_post(
                        body=_(
                            "Entrega en espera de autorización de Finanzas (requiere pago confirmado o "
                            "solicitud de excepción mediante el botón «Solicitar Excepción a Finanzas»)."
                        )
                    )
        return pickings

    def _check_finance_delivery_authorization(self):
        """Enforce or warn on outgoing delivery validation when Finance has not authorized delivery."""
        if self.env.context.get("finance_delivery_checked"):
            return
        for picking in self:
            company_su = picking.company_id.sudo()
            if not company_su.finance_gates_enabled:
                continue
            if picking.picking_type_code != "outgoing" or not picking.sale_id:
                continue
            so_su = picking.sale_id.sudo()
            if so_su._is_partner_finance_exempt():
                if not picking.finance_delivery_authorized:
                    picking.sudo().write({"finance_delivery_authorized": True})
                continue
            if picking.finance_delivery_authorized or so_su.finance_delivery_authorized:
                continue
            if company_su.finance_block_unapproved_delivery and not self.env.user.sudo().finance_gates_bypass_delivery_block:
                _paid, _total, pct, rem = so_su._get_finance_payment_summary()
                pending = picking.finance_pending_approval_id
                if pending:
                    hint = _(
                        "Ya existe la solicitud pendiente «%s» en Aprobaciones; puedes usar el botón «Recordar a Finanzas»."
                    ) % pending.name
                else:
                    hint = _(
                        "Usa el botón «Solicitar Excepción a Finanzas» en la barra superior para enviarla de inmediato a Aprobaciones."
                    )
                raise UserError(
                    _(
                        "Entrega bloqueada: Finanzas no ha autorizado la entrega de %(pk)s "
                        "(orden %(so)s · Pagado: %(pct).1f%% · Saldo pendiente: $%(rem)s %(curr)s).\n%(hint)s"
                    )
                    % {
                        "pk": picking.name,
                        "so": so_su.name,
                        "pct": pct,
                        "rem": f"{rem:,.2f}",
                        "curr": so_su.currency_id.name,
                        "hint": hint,
                    }
                )
            picking.message_post(
                body=_(
                    "Advertencia: entrega %s validada sin autorización previa de Finanzas (orden %s)."
                )
                % (picking.name, so_su.name)
            )

    def button_validate(self):
        self._check_finance_delivery_authorization()
        return super(StockPicking, self.with_context(finance_delivery_checked=True)).button_validate()

    def _action_done(self):
        self._check_finance_delivery_authorization()
        return super(StockPicking, self.with_context(finance_delivery_checked=True))._action_done()

    def write(self, vals):
        if vals.get("state") == "done":
            self.filtered(lambda p: p.state != "done")._check_finance_delivery_authorization()
        return super().write(vals)

    def action_open_finance_exception_wizard(self):
        """Open intuitive 1-click wizard for Warehouse/Sales to request delivery exception."""
        self.ensure_one()
        if not self.sale_id:
            raise UserError(_("Esta entrega no está vinculada a una orden de venta."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Solicitar Excepción de Entrega a Finanzas"),
            "res_model": "corpdiam.finance.exception.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_gate_type": "delivery_exception",
                "default_sale_order_id": self.sale_id.id,
                "default_picking_id": self.id,
                "default_single_picking_only": True,
            },
        }

    def action_finance_remind_approvers(self):
        """Send realtime reminder to Finance approvers for pending approval on this picking."""
        self.ensure_one()
        pending = self.finance_pending_approval_id
        if not pending:
            return self.action_open_finance_exception_wizard()
        pending.sudo()._notify_finance_approvers_realtime(
            title=_("Recordatorio entrega %s (%s)") % (self.name, self.sale_id.name),
            message=_("%s solicitó revisar la aprobación pendiente «%s» para liberar la entrega %s.")
            % (self.env.user.name, pending.name, self.name),
            notif_type="warning",
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Recordatorio enviado"),
                "message": _("Se envió un aviso en tiempo real a Finanzas sobre %s.") % self.name,
                "type": "info",
                "sticky": False,
            },
        }

    def action_view_finance_pending_approval(self):
        self.ensure_one()
        req = self.finance_pending_approval_id
        if not req:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": _("Aprobación Financiera"),
            "res_model": "approval.request",
            "view_mode": "form",
            "res_id": req.id,
            "target": "current",
        }

    def action_finance_quick_approve_single_picking(self):
        """Approve ONLY this specific transfer (ideal for partial deliveries) without opening the full sale order."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden autorizar entregas."))

        pending_single = self.env["approval.request"].sudo().search(
            [
                ("finance_picking_id", "=", self.id),
                ("request_status", "in", ("new", "pending")),
            ],
            limit=1,
        )
        if pending_single:
            pending_single.action_finance_quick_approve()
        else:
            self.sudo().write({"finance_delivery_authorized": True})
            self.sudo().message_post(
                body=_("Entrega puntual %s autorizada por Finanzas (%s).") % (self.name, self.env.user.name),
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )
            if self.sale_id:
                self.sale_id.sudo().message_post(
                    body=_("Finanzas autorizó únicamente la entrega puntual %s (%s).")
                    % (self.name, self.env.user.name),
                    subtype_xmlid="mail.mt_comment",
                    message_type="comment",
                )
            # Refresh Systray counters for all Finance approvers.
            self.env["approval.request"].sudo()._broadcast_company_finance_update(self.company_id)

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Entrega puntual autorizada"),
                "message": _("La entrega %s quedó liberada para validación.") % self.name,
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def action_finance_quick_approve_delivery(self):
        """Approve Finance delivery gate in 1 click directly from the blocked Transfer."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden autorizar entregas."))
        if self.sale_id:
            self.sale_id.action_finance_quick_approve_delivery()
        else:
            self.sudo().write({"finance_delivery_authorized": True})
            self.sudo().message_post(
                body=_("Entrega autorizada directamente por Finanzas (%s).") % self.env.user.name
            )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Entrega autorizada"),
                "message": _("La entrega %s quedó liberada para validación.") % self.name,
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }
