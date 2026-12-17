from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    workshop_flow_enabled = fields.Boolean(
        compute="_compute_workshop_flow_enabled",
    )
    workshop_purchase_order_id = fields.Many2one(
        "purchase.order",
        string="Orden de Compra a Taller",
        copy=False,
        readonly=True,
        tracking=True,
        help="Solicitud de cotización / orden de compra generada hacia Taller desde esta orden de venta.",
    )
    workshop_sent = fields.Boolean(
        string="SdC Taller enviada",
        compute="_compute_workshop_sent",
        store=True,
    )
    workshop_purchase_order_name = fields.Char(
        string="Referencia OC Taller",
        compute="_compute_workshop_purchase_order_name",
    )

    def _compute_workshop_flow_enabled(self):
        for order in self:
            order.workshop_flow_enabled = bool(order.company_id.sudo().workshop_flow_enabled)

    @api.depends("workshop_purchase_order_id")
    def _compute_workshop_sent(self):
        for order in self:
            order.workshop_sent = bool(order.sudo().workshop_purchase_order_id)

    @api.depends("workshop_purchase_order_id")
    def _compute_workshop_purchase_order_name(self):
        for order in self:
            order.workshop_purchase_order_name = order.sudo().workshop_purchase_order_id.name or False

    def write(self, vals):
        res = super().write(vals)
        if "warehouse_id" in vals:
            self.filtered(lambda o: o.state == "draft").mapped("order_line")._check_workshop_insufficient_stock()
        return res

    def action_send_workshop_rfq(self):
        """Section 5.1.3 & Annex A.1/A.11: create Taller PO with lines, notes, sections, and chatter attachments."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_workshop_flow.group_workshop_requester"
        ):
            raise AccessError(
                _("Solo usuarios del grupo Solicitante Taller pueden enviar solicitudes a Taller.")
            )

        company = self.company_id.sudo()
        if not company.workshop_flow_enabled:
            raise UserError(
                _("El flujo Taller no está habilitado para la empresa %s.") % company.name
            )
        if self.state == "cancel":
            raise UserError(_("No se puede enviar a Taller una orden de venta cancelada."))

        existing_po = self.sudo().workshop_purchase_order_id
        if not existing_po and "x_studio_orden_de_compra_generada" in self._fields:
            existing_po = self.sudo()["x_studio_orden_de_compra_generada"]
        if existing_po:
            raise UserError(
                _(
                    "Ya se envió la Solicitud de Cotización a Taller para esta orden.\n"
                    "Orden de compra: %s"
                )
                % existing_po.name
            )

        taller_partner = company._get_workshop_partner()
        default_date_planned = self.commitment_date or self.date_order or fields.Datetime.now()

        po_lines = []
        for line in self.order_line.sorted(key=lambda l: (l.sequence, l.id)):
            if line.display_type in ("line_note", "line_section", "line_subsection"):
                po_lines.append((0, 0, {
                    "display_type": line.display_type,
                    "name": line.name or "",
                    "product_qty": 0.0,
                    "sequence": line.sequence,
                }))
                continue
            if not line.product_id or getattr(line, "is_downpayment", False):
                continue
            line_vals = {
                "product_id": line.product_id.id,
                "product_qty": line.product_uom_qty,
                "name": line.name or line.product_id.display_name,
                "sequence": line.sequence,
                "date_planned": default_date_planned,
            }
            if line.product_uom_id:
                line_vals["product_uom_id"] = line.product_uom_id.id
            po_lines.append((0, 0, line_vals))

        if not po_lines:
            raise UserError(
                _("La orden de venta %s no tiene líneas de producto ni notas para enviar a Taller.")
                % self.name
            )

        po_vals = {
            "partner_id": taller_partner.id,
            "company_id": company.id,
            "origin": self.name,
            "workshop_source_sale_id": self.id,
            "order_line": po_lines,
        }
        PurchaseOrder = self.env["purchase.order"].sudo()
        if "x_studio_orden_de_venta_de_origen" in PurchaseOrder._fields:
            po_vals["x_studio_orden_de_venta_de_origen"] = self.id

        po = PurchaseOrder.create(po_vals)

        so_update = {"workshop_purchase_order_id": po.id}
        if "x_studio_orden_de_compra_generada" in self._fields:
            so_update["x_studio_orden_de_compra_generada"] = po.id
        self.sudo().write(so_update)

        attachments = self.env["ir.attachment"].sudo().search(
            [
                ("res_model", "=", "sale.order"),
                ("res_id", "=", self.id),
                ("res_field", "=", False),
            ],
            order="id asc",
        )
        for att in attachments:
            att.copy({
                "res_model": "purchase.order",
                "res_id": po.id,
                "res_field": False,
                "company_id": company.id,
            })

        self.sudo().message_post(
            body=_("Solicitud de Cotización enviada a Taller. Orden de compra generada: %s") % po.name,
            subtype_xmlid="mail.mt_note",
        )
        po.sudo().message_post(
            body=_("Esta Orden de compra fue generada desde la Orden de venta %s.") % self.name,
            subtype_xmlid="mail.mt_note",
        )

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("SdC Taller enviada"),
                "message": _("Se generó la orden de compra %s para %s.") % (po.name, taller_partner.display_name),
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def action_view_workshop_purchase_order(self):
        self.ensure_one()
        if not self.workshop_purchase_order_id:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": _("Orden de Compra a Taller"),
            "res_model": "purchase.order",
            "view_mode": "form",
            "res_id": self.workshop_purchase_order_id.id,
        }
