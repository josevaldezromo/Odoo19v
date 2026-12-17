from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

SHIPPING_DELIVERY_STATE_SELECTION = [
    ("pending", "Pendiente"),
    ("delivered", "Entregado"),
]

CONSIGNMENT_RETURN_REASON_SELECTION = [
    ("expired", "Vencimiento de consignación"),
    ("not_sold", "Pieza no vendida / cerrada"),
    ("customer_rejected", "Rechazada por el cliente"),
    ("quality_issue", "Defecto o discrepancia de calidad"),
    ("supplier_request", "Solicitada por el proveedor"),
    ("other", "Otro motivo"),
]


class StockPicking(models.Model):
    _inherit = "stock.picking"

    inventory_controls_enabled = fields.Boolean(
        compute="_compute_inventory_controls_enabled",
    )
    inventory_delivery_controls_enabled = fields.Boolean(
        compute="_compute_inventory_controls_enabled",
    )
    inventory_consignment_enabled = fields.Boolean(
        compute="_compute_inventory_controls_enabled",
    )
    location_dest_usage = fields.Selection(
        related="location_dest_id.usage",
    )
    company_currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        string="Moneda de la empresa",
        readonly=True,
    )

    certificate_verified = fields.Boolean(
        string="Certificado cotejado con grabado",
        default=False,
        copy=False,
        tracking=True,
        help="Confirma que el número de certificado o serie fue cotejado con el grabado físico de la pieza.",
    )
    is_appointment_delivery = fields.Boolean(
        string="Entrega en cita",
        default=False,
        copy=False,
        tracking=True,
        help="Si está marcado, exige que la orden de venta esté liquidada al 100% antes de validar la entrega.",
    )
    shipping_tracking_number = fields.Char(
        string="Guía de envío",
        copy=False,
        tracking=True,
        help="Número de guía o rastreo de paquetería.",
    )
    shipping_real_cost = fields.Monetary(
        string="Costo de envío real",
        currency_field="company_currency_id",
        default=0.0,
        copy=False,
        tracking=True,
        help="Costo real del envío por paquetería.",
    )
    shipping_delivery_state = fields.Selection(
        SHIPPING_DELIVERY_STATE_SELECTION,
        string="Estado del envío",
        default="pending",
        copy=False,
        tracking=True,
    )
    consignment_return_reason = fields.Selection(
        CONSIGNMENT_RETURN_REASON_SELECTION,
        string="Motivo de devolución",
        copy=False,
        tracking=True,
        help="Motivo de la devolución al proveedor para lotes en consignación.",
    )
    consignment_days = fields.Integer(
        string="Días de consignación",
        default=0,
        copy=False,
        tracking=True,
        help="Plazo específico en días para esta recepción en consignación. Si es 0, usa el configurado en la empresa.",
    )

    def _compute_inventory_controls_enabled(self):
        for picking in self:
            company_su = picking.company_id.sudo()
            enabled = bool(company_su.inventory_controls_enabled)
            picking.inventory_controls_enabled = enabled
            picking.inventory_delivery_controls_enabled = bool(
                enabled and company_su.inventory_delivery_controls_enabled
            )
            picking.inventory_consignment_enabled = bool(
                enabled and company_su.inventory_consignment_enabled
            )

    @api.constrains("consignment_days")
    def _check_consignment_days(self):
        for picking in self:
            if picking.consignment_days < 0:
                raise ValidationError(_("Los días de consignación no pueden ser negativos."))

    @api.constrains("shipping_real_cost")
    def _check_shipping_real_cost(self):
        for picking in self:
            if picking.shipping_real_cost < 0.0:
                raise ValidationError(_("El costo de envío real no puede ser negativo."))

    def _get_sale_order_collected_amount(self, sale_order):
        """Return cumulative collected amount on posted customer invoices/refunds in SO currency."""
        self.ensure_one()
        so_su = sale_order.sudo()
        collected = 0.0
        posted_invoices = so_su.invoice_ids.filtered(
            lambda inv: inv.state == "posted" and inv.move_type in ("out_invoice", "out_refund")
        )
        today = fields.Date.context_today(self)
        for inv in posted_invoices:
            sign = 1.0 if inv.move_type == "out_invoice" else -1.0
            paid_inv_curr = max(0.0, inv.amount_total - inv.amount_residual)
            # In Odoo 19, payments without an outstanding account can remain linked via matched_payment_ids.
            if "matched_payment_ids" in inv._fields and inv.amount_residual > 0.0:
                unposted_payments = inv.matched_payment_ids.filtered(
                    lambda p: not p.move_id and p.state in ("in_process", "paid")
                )
                extra = 0.0
                for pay in unposted_payments:
                    amt = pay.amount
                    if pay.currency_id != inv.currency_id:
                        amt = pay.currency_id._convert(
                            amt, inv.currency_id, inv.company_id, pay.date or today
                        )
                    extra += amt
                paid_inv_curr += min(inv.amount_residual, extra)
            if inv.currency_id != so_su.currency_id:
                paid_inv_curr = inv.currency_id._convert(
                    paid_inv_curr, so_su.currency_id, so_su.company_id, inv.invoice_date or today
                )
            collected += sign * paid_inv_curr
        return max(0.0, collected)

    def _get_picking_consignment_lots(self):
        """Return consignment stock.lot records referenced on this transfer's move lines."""
        self.ensure_one()
        return self.move_line_ids.mapped("lot_id").filtered(lambda l: l.is_consignment)

    def _get_picking_validated_lots(self):
        """Return lots actually moved with positive quantity on this transfer."""
        self.ensure_one()
        lines = self.move_line_ids.filtered(lambda ml: ml.lot_id and ml.quantity > 0)
        return lines.mapped("lot_id") or self.move_line_ids.mapped("lot_id")

    def _check_inventory_controls_before_validate(self):
        """Enforce Sections 5.5.2 (delivery controls) and 5.5.3/A.25 (consignment return controls)."""
        Attachment = self.env["ir.attachment"].sudo()
        for picking in self:
            if picking.state in ("done", "cancel"):
                continue
            company_su = picking.company_id.sudo()
            if not company_su.inventory_controls_enabled:
                continue

            if (
                company_su.inventory_delivery_controls_enabled
                and picking.picking_type_code == "outgoing"
                and picking.sale_id
            ):
                if not picking.certificate_verified:
                    raise UserError(
                        _(
                            "Antes de entregar, coteja el certificado contra el grabado de la pieza "
                            "y marca 'Certificado cotejado con grabado'."
                        )
                    )
                so = picking.sale_id.sudo()
                if picking.is_appointment_delivery:
                    collected = picking._get_sale_order_collected_amount(so)
                    if collected < so.amount_total - 0.01:
                        paid_pct = (collected / so.amount_total * 100.0) if so.amount_total else 0.0
                        raise UserError(
                            _(
                                "La entrega en cita solo se libera con el pedido liquidado al 100%%. "
                                "Pagado: %.1f%%."
                            )
                            % paid_pct
                        )
                else:
                    if not (picking.shipping_tracking_number or "").strip() or (
                        picking.shipping_real_cost or 0.0
                    ) <= 0.0:
                        raise UserError(
                            _(
                                "Registra la guía de envío y su costo real mayor a cero "
                                "antes de entregar a la paquetería."
                            )
                        )

            if (
                company_su.inventory_consignment_enabled
                and picking.location_dest_id.usage == "supplier"
            ):
                consignment_lots = picking._get_picking_consignment_lots()
                if consignment_lots:
                    if not picking.consignment_return_reason:
                        raise UserError(_("Registra el motivo de la devolución al proveedor."))
                    has_attachment = bool(
                        Attachment.search_count(
                            [("res_model", "=", "stock.picking"), ("res_id", "=", picking.id)],
                            limit=1,
                        )
                    )
                    if not has_attachment:
                        raise UserError(
                            _(
                                "Adjunta en el chatter la evidencia de entrega al proveedor "
                                "(acuse, guía firmada o foto)."
                            )
                        )
                    if not (picking.shipping_tracking_number or "").strip() or (
                        picking.shipping_real_cost or 0.0
                    ) <= 0.0:
                        raise UserError(
                            _("Registra la guía de envío y su costo real mayor a cero.")
                        )

    def _apply_inventory_controls_after_done(self):
        """Post-validation updates for delivery state/SO chatter (A.26), receipt consignment (A.23), and returns (A.25)."""
        for picking in self.filtered(lambda p: p.state == "done"):
            company_su = picking.company_id.sudo()
            if not company_su.inventory_controls_enabled:
                continue

            # 1. Incoming consignment registration (Section 5.5.3 & Annex A.23)
            if (
                company_su.inventory_consignment_enabled
                and picking.picking_type_code == "incoming"
                and picking.owner_id
            ):
                lots = picking._get_picking_validated_lots()
                if lots:
                    days = (
                        picking.consignment_days
                        if picking.consignment_days > 0
                        else (company_su.inventory_consignment_default_days or 30)
                    )
                    warning_days = max(0, company_su.inventory_consignment_warning_days or 0)
                    received_dt = picking.date_done or picking.scheduled_date or fields.Datetime.now()
                    received_date = fields.Date.to_date(received_dt)
                    expiry_date = received_date + timedelta(days=days)
                    today = fields.Date.context_today(company_su)
                    remaining_days = (expiry_date - today).days
                    if remaining_days < 0:
                        initial_state = "expired"
                    elif remaining_days <= warning_days:
                        initial_state = "expiring"
                    else:
                        initial_state = "active"

                    lots.sudo().with_context(skip_corpdiam_consignment_extension=True).write(
                        {
                            "is_consignment": True,
                            "consignment_partner_id": picking.owner_id.id,
                            "consignment_company_id": company_su.id,
                            "consignment_received_date": received_date,
                            "consignment_expiry_date": expiry_date,
                            "consignment_state": initial_state,
                        }
                    )
                    for lot in lots:
                        lot.sudo().message_post(
                            body=_(
                                "Pieza recibida en consignación de %s en %s. Vencimiento: %s."
                            )
                            % (picking.owner_id.display_name, picking.name, expiry_date),
                            subtype_xmlid="mail.mt_note",
                        )

            # 2. Outgoing sale delivery completion (Section 5.5.2 & Annex A.26)
            if (
                company_su.inventory_delivery_controls_enabled
                and picking.picking_type_code == "outgoing"
                and picking.sale_id
            ):
                picking.sudo().write({"shipping_delivery_state": "delivered"})
                if picking.is_appointment_delivery:
                    summary = _("Entrega en cita liberada con el pedido liquidado.")
                else:
                    summary = _("Entregado a paquetería. Guía: %s. Costo de envío: %s.") % (
                        picking.shipping_tracking_number,
                        picking.shipping_real_cost,
                    )
                picking.sale_id.sudo().message_post(
                    body=f"{summary} ({picking.name})",
                    subtype_xmlid="mail.mt_note",
                )

            if (
                company_su.inventory_consignment_enabled
                and picking.picking_type_code == "outgoing"
                and picking.location_dest_id.usage == "customer"
            ):
                consignment_lots = picking._get_picking_validated_lots().filtered(
                    lambda l: l.is_consignment
                )
                for lot in consignment_lots:
                    vendor_name = lot.consignment_partner_id.display_name or _("(sin proveedor)")
                    lot.sudo().with_context(skip_corpdiam_consignment_extension=True).write(
                        {
                            "is_consignment": False,
                            "consignment_state": "sold",
                        }
                    )
                    lot.sudo().message_post(
                        body=_(
                            "Pieza consignada entregada al cliente en %s. Liquidar al proveedor %s."
                        )
                        % (picking.name, vendor_name),
                        subtype_xmlid="mail.mt_note",
                    )

            # 3. Consignment return to supplier (Section 5.5.3 & Annex A.25)
            if (
                company_su.inventory_consignment_enabled
                and picking.location_dest_id.usage == "supplier"
            ):
                consignment_lots = picking._get_picking_validated_lots().filtered(
                    lambda l: l.is_consignment
                )
                if consignment_lots:
                    reason_map = dict(
                        picking._fields["consignment_return_reason"]._description_selection(self.env)
                    )
                    reason_label = reason_map.get(
                        picking.consignment_return_reason,
                        picking.consignment_return_reason,
                    )
                    for lot in consignment_lots:
                        vendor_name = (
                            picking.partner_id.display_name
                            or lot.consignment_partner_id.display_name
                            or _("(sin proveedor)")
                        )
                        lot.sudo().with_context(skip_corpdiam_consignment_extension=True).write(
                            {
                                "is_consignment": False,
                                "consignment_state": "returned",
                            }
                        )
                        lot.sudo().message_post(
                            body=_(
                                "Pieza devuelta al proveedor %s en %s. Motivo: %s. Guía: %s. Costo de envío: %s."
                            )
                            % (
                                vendor_name,
                                picking.name,
                                reason_label,
                                picking.shipping_tracking_number,
                                picking.shipping_real_cost,
                            ),
                            subtype_xmlid="mail.mt_note",
                        )
                    picking.sudo().message_post(
                        body=_("Devolución de consignación cerrada: %s pieza(s).")
                        % len(consignment_lots),
                        subtype_xmlid="mail.mt_note",
                    )

    def button_validate(self):
        if not self.env.context.get("inventory_controls_checked"):
            self._check_inventory_controls_before_validate()
        return super(
            StockPicking, self.with_context(inventory_controls_checked=True)
        ).button_validate()

    def _action_done(self):
        if not self.env.context.get("inventory_controls_checked"):
            self._check_inventory_controls_before_validate()
        res = super(
            StockPicking, self.with_context(inventory_controls_checked=True)
        )._action_done()
        self._apply_inventory_controls_after_done()
        return res
