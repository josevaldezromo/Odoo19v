from odoo import _, api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    workshop_stock_warning_signature = fields.Char(
        string="Firma aviso stock Taller",
        copy=False,
    )

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        if not self.env.context.get("skip_workshop_stock_check"):
            lines._check_workshop_insufficient_stock()
        return lines

    def write(self, vals):
        res = super().write(vals)
        watch_fields = {"product_id", "product_uom_qty", "product_uom_id", "display_type", "order_id"}
        if not self.env.context.get("skip_workshop_stock_check") and (watch_fields & vals.keys()):
            self._check_workshop_insufficient_stock()
        return res

    def _check_workshop_insufficient_stock(self):
        """Section 5.1.4 & Annex A.13: post non-repeating chatter warning when quoted storable stock is low."""
        for line in self:
            order = line.order_id
            if not order:
                continue
            company = order.company_id.sudo()
            if not (company.workshop_flow_enabled and company.workshop_notify_insufficient_stock):
                continue

            is_eligible = (
                order.state == "draft"
                and not line.display_type
                and not getattr(line, "is_downpayment", False)
                and line.product_id
                and line.product_id.is_storable
            )
            if not is_eligible:
                if line.workshop_stock_warning_signature:
                    line.sudo().with_context(skip_workshop_stock_check=True).write({
                        "workshop_stock_warning_signature": False,
                    })
                continue

            requested_qty = (
                line.product_uom_id._compute_quantity(line.product_uom_qty, line.product_id.uom_id)
                if line.product_uom_id
                else line.product_uom_qty
            )
            if requested_qty <= 0.0:
                if line.workshop_stock_warning_signature:
                    line.sudo().with_context(skip_workshop_stock_check=True).write({
                        "workshop_stock_warning_signature": False,
                    })
                continue

            warehouse = order.warehouse_id
            product_ctx = (
                line.product_id.sudo().with_context(warehouse_id=warehouse.id)
                if warehouse
                else line.product_id.sudo()
            )
            free_qty = product_ctx.free_qty

            if free_qty < requested_qty - 1e-6:
                signature = (
                    f"{line.product_id.id}:{warehouse.id if warehouse else 0}:"
                    f"{requested_qty:.4f}:{free_qty:.4f}"
                )
                if line.workshop_stock_warning_signature != signature:
                    line.sudo().with_context(skip_workshop_stock_check=True).write({
                        "workshop_stock_warning_signature": signature,
                    })
                    order.sudo().message_post(
                        body=_(
                            "Aviso: %s tiene %s disponible y se piden %s. Se generará compra bajo pedido."
                        )
                        % (line.product_id.display_name, free_qty, line.product_uom_qty),
                        subtype_xmlid="mail.mt_note",
                    )
            elif line.workshop_stock_warning_signature:
                line.sudo().with_context(skip_workshop_stock_check=True).write({
                    "workshop_stock_warning_signature": False,
                })
