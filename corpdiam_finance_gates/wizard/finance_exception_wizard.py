from markupsafe import Markup, escape
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class CorpdiamFinanceExceptionWizard(models.TransientModel):
    _name = "corpdiam.finance.exception.wizard"
    _description = "Solicitar Excepción Financiera a Finanzas"

    gate_type = fields.Selection(
        [
            ("delivery_exception", "Autorización de Entrega (Excepción / Parcial)"),
            ("purchase", "Autorización de Compra (Excepción)"),
        ],
        string="Tipo de solicitud",
        required=True,
        default="delivery_exception",
    )
    sale_order_id = fields.Many2one(
        "sale.order",
        string="Orden de Venta",
        required=True,
        readonly=True,
    )
    picking_id = fields.Many2one(
        "stock.picking",
        string="Entrega / Transferencia",
        readonly=True,
    )
    purchase_order_id = fields.Many2one(
        "purchase.order",
        string="Orden de Compra",
        readonly=True,
    )
    partner_id = fields.Many2one(
        related="sale_order_id.partner_id",
        string="Cliente",
        readonly=True,
    )
    currency_id = fields.Many2one(
        related="sale_order_id.currency_id",
        readonly=True,
    )
    paid_pct = fields.Float(
        string="% Pagado actual",
        compute="_compute_payment_snapshot",
        digits=(5, 1),
    )
    remaining_amount = fields.Monetary(
        string="Saldo pendiente",
        compute="_compute_payment_snapshot",
        currency_field="currency_id",
    )
    single_picking_only = fields.Boolean(
        string="Autorizar únicamente esta entrega puntual (entrega parcial)",
        default=True,
        help="Si está activo, Finanzas liberará solo esta transferencia sin abrir otras entregas pendientes de la orden.",
    )
    reason = fields.Text(
        string="Motivo de la excepción",
        required=True,
        help="Explica brevemente a Finanzas por qué se solicita liberar esta operación (ej. entrega parcial de pieza ya pagada, pago en tránsito con comprobante, cliente VIP).",
    )

    @api.depends("sale_order_id")
    def _compute_payment_snapshot(self):
        for wiz in self:
            if wiz.sale_order_id:
                _paid, _total, pct, rem = wiz.sale_order_id.sudo()._get_finance_payment_summary()
                wiz.paid_pct = pct
                wiz.remaining_amount = rem
            else:
                wiz.paid_pct = 0.0
                wiz.remaining_amount = 0.0

    def action_submit_exception(self):
        self.ensure_one()
        reason_clean = (self.reason or "").strip()
        if not reason_clean:
            raise UserError(_("Por favor escribe el motivo de la solicitud para que Finanzas pueda evaluarla."))

        so = self.sale_order_id.sudo()
        company = so.company_id.sudo()
        if not company.finance_gates_enabled:
            raise UserError(_("Las compuertas financieras no están activas para la empresa %s.") % company.name)

        ApprovalRequest = self.env["approval.request"].sudo()
        target_picking = self.picking_id.sudo() if (self.gate_type == "delivery_exception" and self.single_picking_only and self.picking_id) else self.env["stock.picking"]

        # Avoid duplicate pending requests for the same scope.
        if self.gate_type == "purchase":
            dup_domain = [
                ("finance_sale_order_id", "=", so.id),
                ("finance_gate_type", "=", "purchase"),
                ("request_status", "in", ("new", "pending")),
            ]
        elif target_picking:
            dup_domain = [
                ("finance_sale_order_id", "=", so.id),
                ("request_status", "in", ("new", "pending")),
                "|",
                ("finance_picking_id", "=", target_picking.id),
                "&",
                ("finance_picking_id", "=", False),
                ("finance_gate_type", "in", ("delivery_stock", "delivery_purchased", "delivery_exception")),
            ]
        else:
            dup_domain = [
                ("finance_sale_order_id", "=", so.id),
                ("finance_picking_id", "=", False),
                ("finance_gate_type", "in", ("delivery_stock", "delivery_purchased", "delivery_exception")),
                ("request_status", "in", ("new", "pending")),
            ]

        existing = ApprovalRequest.search(dup_domain, limit=1)
        if existing:
            existing._notify_finance_approvers_realtime(
                title=_("Recordatorio de excepción: %s") % (target_picking.name if target_picking else so.name),
                message=_("%s solicitó revisar la aprobación pendiente «%s». Motivo: %s")
                % (self.env.user.name, existing.name, reason_clean),
                notif_type="warning",
            )
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Recordatorio enviado"),
                    "message": _("Ya existía una solicitud pendiente (%s); se reenvió el aviso a Finanzas.") % existing.name,
                    "type": "info",
                    "sticky": False,
                    "next": {"type": "ir.actions.client", "tag": "soft_reload"},
                },
            }

        cat_kind = "purchase" if self.gate_type == "purchase" else "delivery_unpaid"
        category = company._get_finance_approval_category(cat_kind, create_if_missing=True)
        if not category:
            raise UserError(_("No se pudo obtener ni crear la categoría de aprobación financiera."))

        _paid, _total, pct, remaining = so._get_finance_payment_summary()
        scope_label = target_picking.name if target_picking else so.name
        gate_key = (
            f"excepcion-entrega-{target_picking.id}"
            if target_picking
            else ("excepcion-compra" if self.gate_type == "purchase" else "excepcion-entrega")
        )
        title = (
            _("Excepción Entrega %s (%s)") % (target_picking.name, so.name)
            if target_picking
            else (
                _("Excepción Compra %s") % so.name
                if self.gate_type == "purchase"
                else _("Excepción Entrega %s") % so.name
            )
        )

        extra_doc = ""
        if self.purchase_order_id:
            extra_doc = f"<br/>Orden de Compra: <strong>{escape(self.purchase_order_id.name)}</strong>"
        elif target_picking:
            extra_doc = f"<br/>Entrega puntual: <strong>{escape(target_picking.name)}</strong> (solo esta transferencia)"

        body_html = Markup(
            "<p><strong>Solicitud de excepción enviada por %s</strong></p>"
            "<p>Orden de Venta: <strong>%s</strong> · Cliente: <strong>%s</strong>%s<br/>"
            "Pago acumulado: <strong>%.1f%%</strong> · Saldo pendiente: <strong>$%s %s</strong></p>"
            "<p><strong>Motivo:</strong> %s</p>"
        ) % (
            escape(self.env.user.name),
            escape(so.name),
            escape(so.partner_id.display_name or "-"),
            Markup(extra_doc),
            pct,
            escape(f"{remaining:,.2f}"),
            escape(so.currency_id.name),
            escape(reason_clean),
        )

        req_vals = {
            "name": title,
            "category_id": category.id,
            "company_id": company.id,
            "request_owner_id": self.env.user.id,
            "finance_sale_order_id": so.id,
            "finance_picking_id": target_picking.id if target_picking else False,
            "finance_gate_type": self.gate_type,
            "finance_gate_key": gate_key,
            "reason": body_html,
        }
        if category.has_product != "no":
            lines = (
                target_picking.move_ids.filtered(lambda m: m.state != "cancel" and m.product_id)
                if target_picking
                else so.order_line.filtered(lambda l: not l.display_type and not l.is_downpayment and l.product_id)
            )
            if target_picking:
                req_vals["product_line_ids"] = [
                    (0, 0, {
                        "product_id": m.product_id.id,
                        "description": m.product_id.display_name,
                        "quantity": m.product_uom_qty,
                    })
                    for m in lines
                ]
            else:
                req_vals["product_line_ids"] = [
                    (0, 0, {
                        "product_id": l.product_id.id,
                        "description": l.name or l.product_id.display_name,
                        "quantity": l.product_uom_qty,
                    })
                    for l in lines
                ]

        req = ApprovalRequest.create(req_vals)
        if self.env.user.partner_id:
            req.message_subscribe(partner_ids=self.env.user.partner_id.ids)
        if not so._ensure_approval_request_approvers(req):
            req.unlink()
            raise UserError(
                _(
                    "No hay usuarios configurados en el grupo «Finanzas / Aprobador» ni en los aprobadores "
                    "de la empresa %s. Pide al administrador asignar al menos un aprobador."
                )
                % company.name
            )
        req.action_confirm()

        so.message_post(
            body=_("Se solicitó excepción a Finanzas (%s) por %s. Motivo: %s")
            % (title, self.env.user.name, reason_clean)
        )
        if target_picking:
            target_picking.message_post(
                body=_("Solicitud de excepción enviada a Finanzas (%s) por %s. Motivo: %s")
                % (title, self.env.user.name, reason_clean)
            )
        if self.purchase_order_id:
            self.purchase_order_id.sudo().message_post(
                body=_("Solicitud de excepción de compra enviada a Finanzas (%s) por %s. Motivo: %s")
                % (title, self.env.user.name, reason_clean)
            )

        req._notify_finance_approvers_realtime(
            title=_("Excepción solicitada: %s (%.1f%% pagado)") % (scope_label, pct),
            message=_("%s pide autorización para %s (Cliente: %s · Pendiente: $%s %s). Motivo: %s")
            % (
                self.env.user.name,
                scope_label,
                so.partner_id.display_name or "-",
                f"{remaining:,.2f}",
                so.currency_id.name,
                reason_clean,
            ),
            notif_type="warning",
        )

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Solicitud enviada a Finanzas"),
                "message": _("Se creó «%s» en Aprobaciones y se notificó a Finanzas en tiempo real.") % title,
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }
