import json
from markupsafe import Markup, escape
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


COST_WATCH_FIELDS = {
    "product_id",
    "product_qty",
    "product_uom_qty",
    "price_unit",
    "tax_ids",
    "taxes_id",
    "discount",
    "display_type",
}


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    finance_gates_enabled = fields.Boolean(
        compute="_compute_finance_gates_enabled",
    )

    def _compute_finance_gates_enabled(self):
        for order in self:
            order.finance_gates_enabled = bool(order.company_id.sudo().finance_gates_enabled)
    finance_origin_sale_order_id = fields.Many2one(
        "sale.order",
        string="Orden de Venta de Origen",
        copy=False,
        index=True,
        tracking=True,
        help="Orden de venta origen ligada a esta orden de compra para validación de compuerta financiera.",
    )
    finance_approved_total = fields.Monetary(
        string="Total aprobado por Finanzas",
        currency_field="currency_id",
        copy=False,
        tracking=True,
    )
    finance_approved_detail = fields.Text(
        string="Detalle aprobado por Finanzas",
        copy=False,
    )
    finance_reapproval_ids = fields.One2many(
        "approval.request",
        "finance_purchase_order_id",
        string="Re-aprobaciones de Compra",
    )
    finance_reapproval_count = fields.Integer(
        string="Re-aprobaciones",
        compute="_compute_finance_reapproval_metrics",
    )
    finance_reapproval_pending = fields.Boolean(
        string="Re-aprobación pendiente",
        compute="_compute_finance_reapproval_metrics",
    )
    finance_purchase_authorized_ok = fields.Boolean(
        string="Compra autorizada (Finanzas)",
        compute="_compute_finance_authorization_status",
    )
    finance_missing_auth_sales = fields.Char(
        string="Ventas pendientes de autorización",
        compute="_compute_finance_authorization_status",
    )
    finance_missing_has_pending_approval = fields.Boolean(
        string="Solicitud de compra pendiente",
        compute="_compute_finance_authorization_status",
    )

    @api.depends("finance_reapproval_ids.request_status")
    def _compute_finance_reapproval_metrics(self):
        for order in self:
            reqs = order.sudo().finance_reapproval_ids
            order.finance_reapproval_count = len(reqs)
            order.finance_reapproval_pending = bool(
                reqs.filtered(lambda r: r.request_status in ("new", "pending"))
            )

    @api.depends(
        "finance_origin_sale_order_id",
        "finance_origin_sale_order_id.finance_purchase_authorized",
        "origin",
        "order_line.sale_line_id.order_id.finance_purchase_authorized",
    )
    def _compute_finance_authorization_status(self):
        ApprovalRequest = self.env["approval.request"].sudo()
        for order in self:
            if not order.company_id.sudo().finance_gates_enabled:
                order.finance_purchase_authorized_ok = True
                order.finance_missing_auth_sales = False
                order.finance_missing_has_pending_approval = False
                continue
            missing = order._get_missing_finance_authorizations()
            order.finance_purchase_authorized_ok = not bool(missing)
            order.finance_missing_auth_sales = ", ".join(missing.mapped("name")) if missing else False
            if missing:
                order.finance_missing_has_pending_approval = bool(
                    ApprovalRequest.search(
                        [
                            ("finance_sale_order_id", "in", missing.ids),
                            ("finance_gate_type", "=", "purchase"),
                            ("request_status", "in", ("new", "pending")),
                        ],
                        limit=1,
                    )
                )
            else:
                order.finance_missing_has_pending_approval = False

    def _get_linked_sale_orders(self):
        """Resolve all sale.order records associated with this purchase order."""
        self.ensure_one()
        po_su = self.sudo()
        SaleOrder = self.env["sale.order"].sudo()
        linked = po_su.finance_origin_sale_order_id | po_su._get_sale_orders()
        linked |= SaleOrder.search([("finance_generated_purchase_id", "=", po_su.id)])
        if "x_studio_orden_de_venta_de_origen" in po_su._fields and po_su["x_studio_orden_de_venta_de_origen"]:
            linked |= po_su["x_studio_orden_de_venta_de_origen"]
        if po_su.origin:
            tokens = [tok.strip() for tok in po_su.origin.replace(",", " ").split() if tok.strip()]
            if tokens:
                same_company_sos = SaleOrder.search([
                    ("name", "in", tokens),
                    ("company_id", "=", po_su.company_id.id),
                ])
                linked |= same_company_sos
                remaining_tokens = [t for t in tokens if t not in set(same_company_sos.mapped("name"))]
                if remaining_tokens:
                    # Only bind cross-company by origin name if the SO name is unambiguous.
                    for tok in remaining_tokens:
                        matches = SaleOrder.search([("name", "=", tok)])
                        if len(matches) == 1:
                            linked |= matches
        return linked

    def _get_missing_finance_authorizations(self):
        """Return linked sale orders that require Finance purchase authorization and don't have it yet."""
        self.ensure_one()
        company_su = self.company_id.sudo()
        if not company_su.finance_gates_enabled or not company_su.finance_block_unapproved_po:
            return self.env["sale.order"]
        linked = self._get_linked_sale_orders()
        if not linked:
            return self.env["sale.order"]
        return linked.filtered(
            lambda so: (so.company_id.sudo().finance_gates_enabled or so.company_id == self.company_id)
            and not so.finance_purchase_authorized
            and not so._is_partner_finance_exempt()
        )

    def _approval_allowed(self):
        if self.env.context.get("finance_gate_auto_approving"):
            return True
        return super()._approval_allowed()

    def _check_finance_purchase_authorization(self):
        """Enforce or warn on unapproved purchase confirmation depending on company/user config."""
        if self.env.context.get("finance_gate_checked"):
            return
        for order in self:
            company_su = order.company_id.sudo()
            if not company_su.finance_gates_enabled:
                continue
            missing = order._get_missing_finance_authorizations()
            if not missing:
                continue
            missing_names = ", ".join(missing.mapped("name"))
            if company_su.finance_block_unapproved_po and not self.env.user.sudo().finance_gates_bypass_po_block:
                raise UserError(
                    _(
                        "No se puede confirmar la compra %s: Finanzas aún no autoriza la compra de %s. "
                        "Se requiere el pago mínimo acordado o usar el botón «Solicitar Excepción de Compra» "
                        "para enviar la solicitud inmediata a Aprobaciones."
                    )
                    % (order.name, missing_names)
                )
            order.message_post(
                body=_(
                    "Advertencia: la orden de compra %s se confirmó sin autorización previa de Finanzas (pendiente: %s)."
                )
                % (order.name, missing_names)
            )

    def _handle_finance_gate_to_approve(self):
        """Evaluate 'to approve' POs: wait with chatter notice or auto-approve if SOs are authorized."""
        if self.env.context.get("finance_gate_to_approve_handled"):
            return
        for order in self:
            company_su = order.company_id.sudo()
            if not company_su.finance_gates_enabled or order.state != "to approve":
                continue
            linked = order._get_linked_sale_orders()
            if not linked:
                continue
            missing = order._get_missing_finance_authorizations()
            if missing:
                missing_names = ", ".join(missing.mapped("name"))
                order.message_post(
                    body=_("Orden en espera de autorización de Finanzas. Falta: %s.") % missing_names
                )
                for so in missing:
                    so.message_post(
                        body=_("La orden de compra %s está lista y espera la autorización de Finanzas.") % order.name
                    )
            elif company_su.finance_auto_approve_po:
                order.sudo().with_context(finance_gate_auto_approving=True).button_approve()
                order.message_post(
                    body=_("Compra autorizada por Finanzas (%s).") % ", ".join(linked.mapped("name"))
                )

    def _serialize_finance_approved_detail(self):
        """Serialize active PO lines into deterministic JSON for cost-change comparison."""
        self.ensure_one()
        lines = self.order_line.filtered(
            lambda l: not l.display_type and not getattr(l, "is_downpayment", False)
        )
        data = {
            str(l.id): {
                "product_id": l.product_id.id,
                "qty": float(l.product_qty),
                "price_unit": float(l.price_unit),
            }
            for l in lines
        }
        return json.dumps(data, sort_keys=True)

    def _save_finance_approved_snapshot(self):
        """Persist approved total and line snapshot upon purchase confirmation."""
        for order in self.sudo():
            order.with_context(skip_finance_cost_reapproval=True).write({
                "finance_approved_total": order.amount_total,
                "finance_approved_detail": order._serialize_finance_approved_detail(),
            })

    def button_confirm(self):
        prev_states = {po.id: po.state for po in self}
        res = super().button_confirm()
        for order in self:
            if order.company_id.sudo().finance_gates_enabled and prev_states.get(order.id) != "to approve" and order.state == "to approve":
                order.with_context(finance_gate_to_approve_handled=True)._handle_finance_gate_to_approve()
        return res

    def button_approve(self, force=False):
        if not self.env.context.get("finance_gate_auto_approving"):
            self._check_finance_purchase_authorization()
        prev_states = {po.id: po.state for po in self}
        res = super(PurchaseOrder, self.with_context(finance_gate_checked=True)).button_approve(force=force)
        for order in self:
            company_su = order.company_id.sudo()
            if (
                company_su.finance_gates_enabled
                and company_su.finance_detect_po_cost_change
                and prev_states.get(order.id) != "purchase"
                and order.state == "purchase"
            ):
                order._save_finance_approved_snapshot()
        return res

    def write(self, vals):
        prev_states = {}
        if vals.get("state") in ("to approve", "purchase"):
            prev_states = {po.id: po.state for po in self}
        if vals.get("state") == "purchase" and not self.env.context.get("finance_gate_auto_approving"):
            self.filtered(lambda p: p.state != "purchase")._check_finance_purchase_authorization()
        res = super().write(vals)
        if vals.get("state") == "to approve" and not self.env.context.get("finance_gate_to_approve_handled"):
            for order in self:
                if order.company_id.sudo().finance_gates_enabled and prev_states.get(order.id) != "to approve":
                    order._handle_finance_gate_to_approve()
        elif vals.get("state") == "purchase" and not self.env.context.get("skip_finance_approved_snapshot"):
            for order in self:
                company_su = order.company_id.sudo()
                if (
                    company_su.finance_gates_enabled
                    and company_su.finance_detect_po_cost_change
                    and prev_states.get(order.id) != "purchase"
                ):
                    order._save_finance_approved_snapshot()
        return res

    def _evaluate_finance_cost_change(self):
        """Compare confirmed PO against approved snapshot; create or update re-approval request if changed."""
        if self.env.context.get("skip_finance_cost_reapproval"):
            return
        Product = self.env["product.product"].sudo()
        ApprovalRequest = self.env["approval.request"].sudo()

        for order in self.sudo():
            company = order.company_id.sudo()
            if not (company.finance_gates_enabled and company.finance_detect_po_cost_change):
                continue
            if order.state != "purchase":
                continue

            if not order.finance_approved_detail:
                order._save_finance_approved_snapshot()
                continue

            try:
                before = json.loads(order.finance_approved_detail or "{}")
            except (ValueError, TypeError):
                order._save_finance_approved_snapshot()
                continue

            base_total = order.finance_approved_total or 0.0
            lines = order.order_line.filtered(
                lambda l: not l.display_type and not getattr(l, "is_downpayment", False)
            )
            changes = []
            product_changed = False

            for line in lines:
                key = str(line.id)
                if key not in before:
                    changes.append(
                        _("Línea nueva: %s, %s x %s")
                        % (line.product_id.display_name, line.product_qty, line.price_unit)
                    )
                    product_changed = True
                    continue
                prev = before[key]
                prev_pid = prev.get("product_id")
                prev_qty = float(prev.get("qty", 0.0))
                prev_price = float(prev.get("price_unit", 0.0))
                if prev_pid != line.product_id.id:
                    changes.append(
                        _("Producto: %s → %s (cant. %s a %s)")
                        % (
                            Product.browse(prev_pid).display_name,
                            line.product_id.display_name,
                            line.product_qty,
                            line.price_unit,
                        )
                    )
                    product_changed = True
                elif abs(prev_qty - line.product_qty) > 0.0001 or abs(prev_price - line.price_unit) > 0.0001:
                    changes.append(
                        _("%s: cant. %s → %s, precio %s → %s")
                        % (line.product_id.display_name, prev_qty, line.product_qty, prev_price, line.price_unit)
                    )

            current_keys = {str(l.id) for l in lines}
            for lid, prev in before.items():
                if lid not in current_keys:
                    changes.append(
                        _("Línea eliminada: %s, %s x %s")
                        % (
                            Product.browse(prev.get("product_id")).display_name,
                            prev.get("qty", 0.0),
                            prev.get("price_unit", 0.0),
                        )
                    )
                    product_changed = True

            tol = (company.finance_gate_cost_tolerance_pct or 0.0) / 100.0
            total_changed = abs(order.amount_total - base_total) > (abs(base_total) * tol + 0.005)
            if total_changed and not changes:
                changes.append(
                    _("Cambio de total (impuestos/descuento): %s → %s") % (base_total, order.amount_total)
                )

            if not changes or not (product_changed or total_changed):
                continue

            cat = company._get_finance_approval_category("reapproval", create_if_missing=False)
            if not cat:
                order.message_post(
                    body=_("No se encontró la categoría de Re-aprobación de compra en %s.") % company.name
                )
                continue

            linked_sales = order._get_linked_sale_orders()
            sale_names = ", ".join(linked_sales.mapped("name")) or _("sin orden de venta")
            sale_products = ", ".join(linked_sales.mapped("order_line.product_id.display_name")) or "n/d"

            change_items = Markup().join(Markup("<li>%s</li>") % escape(c) for c in changes)
            html = Markup(
                "<p><b>Compra %s</b> · Proveedor: %s<br/>"
                "Orden(es) de venta: %s<br/>Productos de la venta: %s</p>"
                "<p>Total aprobado: %s &rarr; total actual: %s</p><ul>%s</ul>"
            ) % (
                escape(order.name),
                escape(order.partner_id.display_name),
                escape(sale_names),
                escape(sale_products),
                escape(f"{base_total:,.2f}"),
                escape(f"{order.amount_total:,.2f}"),
                change_items,
            )

            req_name = "%s %s [%.2f]" % (cat.name, order.name, order.amount_total)
            line_vals = [
                (0, 0, {
                    "product_id": l.product_id.id,
                    "description": l.name or l.product_id.display_name,
                    "quantity": l.product_qty,
                })
                for l in lines
            ]

            pending = ApprovalRequest.search([
                ("finance_purchase_order_id", "=", order.id),
                ("category_id", "=", cat.id),
                ("request_status", "in", ["new", "pending"]),
            ], limit=1)

            if pending:
                update_vals = {"name": req_name, "reason": html}
                if cat.has_product != "no":
                    pending.product_line_ids.unlink()
                    update_vals["product_line_ids"] = line_vals
                pending.write(update_vals)
                order.message_post(
                    body=_("Se actualizó la solicitud de re-aprobación pendiente con los cambios más recientes.")
                )
                pending._notify_finance_approvers_realtime(
                    title=_("Re-aprobación actualizada: %s") % order.name,
                    message=_("Total aprobado: $%s → Actual: $%s %s.")
                    % (f"{base_total:,.2f}", f"{order.amount_total:,.2f}", order.currency_id.name),
                    notif_type="warning",
                )
                continue

            req_vals = {
                "name": req_name,
                "category_id": cat.id,
                "company_id": company.id,
                "request_owner_id": order.user_id.id or self.env.user.id,
                "finance_purchase_order_id": order.id,
                "finance_gate_type": "po_reapproval",
                "finance_gate_key": "reaprobacion",
                "reason": html,
            }
            if cat.has_product != "no":
                req_vals["product_line_ids"] = line_vals

            req = ApprovalRequest.create(req_vals)
            if order.user_id.partner_id:
                req.message_subscribe(partner_ids=order.user_id.partner_id.ids)

            # Ensure at least approval_minimum approvers exist before confirming.
            if len(req.approver_ids) < req.approval_minimum:
                approvers = company._get_finance_gate_users("approver")
                existing_uids = set(req.approver_ids.mapped("user_id").ids)
                cmds = [
                    (0, 0, {"user_id": u.id, "required": False, "sequence": 20 + i})
                    for i, u in enumerate(approvers)
                    if u.id not in existing_uids
                ]
                if cmds:
                    req.write({"approver_ids": cmds})

            if len(req.approver_ids) < req.approval_minimum:
                req.unlink()
                order.message_post(
                    body=_(
                        "No se pudo enviar la solicitud de re-aprobación «%s»: configura aprobadores en la categoría o Ajustes."
                    )
                    % cat.name
                )
                continue

            req.action_confirm()
            approver_partners = req.approver_ids.mapped("user_id.partner_id")
            if approver_partners:
                req.message_post(
                    body=_("Re-aprobación pendiente: %s.") % req_name,
                    partner_ids=approver_partners.ids,
                    subtype_xmlid="mail.mt_comment",
                    message_type="comment",
                )
            order.message_post(
                body=Markup("<p>Cambios después de aprobarse. Se envió a Finanzas para re-aprobación.</p>%s") % html
            )
            req._notify_finance_approvers_realtime(
                title=_("Re-aprobación de costo: %s") % order.name,
                message=_("Proveedor: %s · Total aprobado: $%s → Actual: $%s %s.")
                % (
                    order.partner_id.display_name,
                    f"{base_total:,.2f}",
                    f"{order.amount_total:,.2f}",
                    order.currency_id.name,
                ),
                notif_type="warning",
            )

    def action_finance_quick_approve_purchase(self):
        """Approve missing Finance purchase authorization directly from the Purchase Order."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden autorizar compras."))
        missing_sos = self._get_missing_finance_authorizations()
        for so in missing_sos:
            so.action_finance_quick_approve_purchase()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Compra autorizada"),
                "message": _("Finanzas autorizó la compra para %s.") % self.name,
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def action_finance_quick_approve_reapproval(self):
        """Approve pending PO cost-change re-approval in 1 click directly from the PO."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden re-aprobar costos."))
        pending = self.sudo().finance_reapproval_ids.filtered(lambda r: r.request_status in ("new", "pending"))
        if pending:
            pending.action_finance_quick_approve()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Costo re-aprobado"),
                "message": _("Se re-aprobó el nuevo total de la OC %s.") % self.name,
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def action_finance_quick_refuse_reapproval(self):
        """Refuse pending PO cost-change re-approval in 1 click directly from the PO."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden rechazar cambios de costo."))
        pending = self.sudo().finance_reapproval_ids.filtered(lambda r: r.request_status in ("new", "pending"))
        if pending:
            pending.action_finance_quick_refuse()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Cambio de costo rechazado"),
                "message": _("Se notificó al comprador del rechazo en %s.") % self.name,
                "type": "warning",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def action_open_finance_purchase_exception_wizard(self):
        """Open exception wizard from Purchase Order for the first sale order missing purchase authorization."""
        self.ensure_one()
        missing = self._get_missing_finance_authorizations()
        if not missing:
            raise UserError(_("Todas las órdenes de venta vinculadas ya cuentan con autorización de compra."))
        target_so = missing[:1]
        return {
            "type": "ir.actions.act_window",
            "name": _("Solicitar Excepción de Compra a Finanzas"),
            "res_model": "corpdiam.finance.exception.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_gate_type": "purchase",
                "default_sale_order_id": target_so.id,
                "default_purchase_order_id": self.id,
                "default_single_picking_only": False,
            },
        }

    def action_finance_remind_purchase_approvers(self):
        """Send realtime reminder to Finance approvers for pending purchase gate requests."""
        self.ensure_one()
        missing = self._get_missing_finance_authorizations()
        if not missing:
            return False
        pending = self.env["approval.request"].sudo().search(
            [
                ("finance_sale_order_id", "in", missing.ids),
                ("finance_gate_type", "=", "purchase"),
                ("request_status", "in", ("new", "pending")),
            ]
        )
        if not pending:
            return self.action_open_finance_purchase_exception_wizard()
        for req in pending:
            req._notify_finance_approvers_realtime(
                title=_("Recordatorio compra %s (%s)") % (self.name, req.finance_sale_order_id.name),
                message=_("%s solicitó revisar la autorización de compra pendiente «%s» para la OC %s.")
                % (self.env.user.name, req.name, self.name),
                notif_type="warning",
            )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Recordatorio enviado"),
                "message": _("Se envió un aviso en tiempo real a Finanzas sobre la OC %s.") % self.name,
                "type": "info",
                "sticky": False,
            },
        }

    def action_view_finance_reapprovals(self):
        self.ensure_one()
        action = {
            "type": "ir.actions.act_window",
            "name": _("Re-aprobaciones de Compra"),
            "res_model": "approval.request",
            "view_mode": "list,form",
            "domain": [("finance_purchase_order_id", "=", self.id)],
            "context": {"default_finance_purchase_order_id": self.id},
        }
        if self.finance_reapproval_count == 1:
            action["view_mode"] = "form"
            action["res_id"] = self.finance_reapproval_ids.id
        return action


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        if not self.env.context.get("skip_finance_cost_reapproval"):
            orders = lines.mapped("order_id").filtered(
                lambda o: o.state == "purchase"
                and o.company_id.sudo().finance_gates_enabled
                and o.company_id.sudo().finance_detect_po_cost_change
            )
            orders._evaluate_finance_cost_change()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get("skip_finance_cost_reapproval") and (COST_WATCH_FIELDS & set(vals.keys())):
            orders = self.mapped("order_id").filtered(
                lambda o: o.state == "purchase"
                and o.company_id.sudo().finance_gates_enabled
                and o.company_id.sudo().finance_detect_po_cost_change
            )
            orders._evaluate_finance_cost_change()
        return res

    def unlink(self):
        orders = self.env["purchase.order"]
        if not self.env.context.get("skip_finance_cost_reapproval"):
            orders = self.mapped("order_id").filtered(
                lambda o: o.state == "purchase"
                and o.company_id.sudo().finance_gates_enabled
                and o.company_id.sudo().finance_detect_po_cost_change
            )
        res = super().unlink()
        if orders:
            orders.exists()._evaluate_finance_cost_change()
        return res
