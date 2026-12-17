from odoo import _, api, fields, models
from odoo.exceptions import UserError


class CorpdiamGemReplaceWizard(models.TransientModel):
    _name = "corpdiam.gem.replace.wizard"
    _description = "Reemplazo de Pieza en Orden de Venta (Con Candado Contable)"

    order_id = fields.Many2one("sale.order", string="Orden de Venta", required=True, readonly=True)
    has_accounting_entry = fields.Boolean(related="order_id.has_accounting_entry", readonly=True)
    order_line_id = fields.Many2one(
        "sale.order.line",
        string="Pieza Actual a Reemplazar",
        required=True,
        domain="[('order_id', '=', order_id), ('gem_lot_id', '!=', False)]",
    )
    old_lot_id = fields.Many2one(
        "stock.lot",
        string="Folio Anterior",
        related="order_line_id.gem_lot_id",
        readonly=True,
    )
    old_price_unit = fields.Float(
        string="Precio Anterior (MXN)",
        related="order_line_id.price_unit",
        readonly=True,
    )
    new_lot_id = fields.Many2one(
        "stock.lot",
        string="Nueva Pieza (Folio / Cert.)",
        required=True,
        domain="[('is_gem_vault', '=', True), ('gem_state', 'in', ('available', 'hold', 'memo'))]",
    )
    new_price_unit = fields.Float(string="Nuevo Precio Unitario (MXN)", digits="Product Price")
    reason = fields.Char(string="Motivo del Reemplazo", required=True)

    @api.onchange("new_lot_id")
    def _onchange_new_lot_id(self):
        if self.new_lot_id:
            eff = self.new_lot_id._get_effective_sale_price(tier="oro")
            self.new_price_unit = eff if eff > 0 else self.old_price_unit

    def action_confirm_replace(self):
        self.ensure_one()
        order = self.order_id
        if order.has_accounting_entry:
            raise UserError(
                _(
                    "⛔ Reemplazo bloqueado: la orden %s ya tiene un Asiento Contable "
                    "(factura publicada o pago registrado).\n\n"
                    "Para proteger la contabilidad, debes cancelar la venta / emitir Nota de Crédito "
                    "en lugar de reemplazar la pieza."
                )
                % order.name
            )
        if not self.order_line_id or not self.new_lot_id:
            raise UserError(_("Selecciona la pieza actual y la nueva pieza de reemplazo."))
        if self.old_lot_id == self.new_lot_id:
            raise UserError(_("La nueva pieza debe ser diferente a la pieza actual."))
        if self.new_lot_id.gem_kind != "melee" and self.new_lot_id.gem_state in ("sold", "reserved"):
            raise UserError(_("La pieza %s no está disponible para reemplazo.") % self.new_lot_id.name)
        done_moves = self.order_line_id.move_ids.filtered(lambda m: m.state == "done")
        if done_moves:
            raise UserError(
                _("⛔ La pieza %s ya fue entregada físicamente en inventario (%s). Registra primero una devolución antes de reemplazar.")
                % (self.old_lot_id.name if self.old_lot_id else "—", ", ".join(done_moves.mapped("picking_id.name")))
            )

        old_lot = self.old_lot_id.sudo()
        new_lot = self.new_lot_id.sudo()
        old_price = self.order_line_id.price_unit
        new_price = self.new_price_unit if self.new_price_unit > 0 else old_price

        # Release old lot
        if old_lot and old_lot.gem_kind != "melee":
            old_lot.write({
                "gem_state": "available",
                "gem_reserved_sale_id": False,
            })

        # Update sale order line
        self.order_line_id.write({
            "product_id": new_lot.product_id.id,
            "gem_lot_id": new_lot.id,
            "name": new_lot.get_vault_line_description(),
            "price_unit": new_price,
        })

        # Sync any pending outgoing stock moves so Warehouse delivers the NEW lot, not the old one!
        pending_moves = self.order_line_id.move_ids.filtered(lambda m: m.state not in ("done", "cancel"))
        if pending_moves:
            quant = self.env["stock.quant"].sudo().search([
                ("lot_id", "=", new_lot.id),
                ("location_id.usage", "=", "internal"),
                ("quantity", ">", 0),
            ], order="quantity desc", limit=1)
            for move in pending_moves:
                move_sudo = move.sudo()
                move_sudo._do_unreserve()
                if move_sudo.product_id != new_lot.product_id:
                    move_sudo.write({"product_id": new_lot.product_id.id, "product_uom": new_lot.product_id.uom_id.id})
                src_loc_id = quant.location_id.id if quant else move_sudo.location_id.id
                self.env["stock.move.line"].sudo().create({
                    "move_id": move_sudo.id,
                    "picking_id": move_sudo.picking_id.id,
                    "product_id": new_lot.product_id.id,
                    "product_uom_id": move_sudo.product_uom.id,
                    "location_id": src_loc_id,
                    "location_dest_id": move_sudo.location_dest_id.id,
                    "lot_id": new_lot.id,
                    "quantity": move_sudo.product_uom_qty,
                })

        # Reserve new lot
        if new_lot.gem_kind != "melee":
            new_lot.write({
                "gem_state": "reserved",
                "gem_reserved_sale_id": order.id,
            })

        log_entry = (
            f"[{fields.Datetime.now().strftime('%d/%m/%Y %H:%M')}] {self.env.user.name}: "
            f"{old_lot.name if old_lot else '—'} (${old_price:,.0f}) → "
            f"{new_lot.name} (${new_price:,.0f}) · Motivo: {self.reason}"
        )
        prev_log = (order.gem_replacement_log or "").strip()
        order.sudo().write({
            "gem_replacement_log": f"{prev_log}\n{log_entry}".strip() if prev_log else log_entry,
        })
        order.message_post(
            body=_(
                "🔄 <b>Reemplazo de Pieza aplicado (Sin Asiento Contable)</b><br/>"
                "Anterior: <b>%s</b> ($%s) → Nueva: <b>%s</b> ($%s)<br/>"
                "Motivo: %s"
            )
            % (
                old_lot.name if old_lot else "—",
                f"{old_price:,.0f}",
                new_lot.name,
                f"{new_price:,.0f}",
                self.reason,
            )
        )
        return {"type": "ir.actions.act_window_close"}
