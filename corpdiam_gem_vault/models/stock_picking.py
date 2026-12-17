from odoo import _, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        for picking in self:
            if picking.picking_type_code == "outgoing":
                for ml in picking.move_line_ids.filtered(lambda m: m.lot_id and m.lot_id.is_gem_vault and m.lot_id.gem_kind != "melee"):
                    if ml.quantity and abs(ml.quantity - round(ml.quantity)) > 0.001:
                        raise UserError(
                            _("La pieza única %s se controla por unidad entera (1), no por fracción (%.2f). "
                              "Para salidas parciales por quilate usa solo lotes de Melee.")
                            % (ml.lot_id.name, ml.quantity)
                        )
        res = super().button_validate()
        done_picks = self.filtered(lambda p: p.state == "done")
        done_picks._corpdiam_sync_vault_lots()
        if "corpdiam.notification" in self.env:
            Notif = self.env["corpdiam.notification"]
            for pk in done_picks.sudo():
                if pk.picking_type_code == "outgoing" and pk.sale_id:
                    Notif.notify_users(
                        pk.sale_id.user_id,
                        title=f"Entrega Completada: {pk.sale_id.name}",
                        body=f"Logística entregó el pedido {pk.sale_id.name} ({pk.name}) al cliente {pk.partner_id.name or ''}.",
                        category="logistics",
                        level="success",
                        icon="fa-truck",
                        res_model="sale.order",
                        res_id=pk.sale_id.id,
                        company=pk.company_id,
                    )
                elif pk.picking_type_code == "incoming" and pk.purchase_id:
                    linked_sos = self.env["sale.order.line"].sudo().search(
                        [("gem_purchase_order_id", "=", pk.purchase_id.id)]
                    ).mapped("order_id")
                    for so in linked_sos:
                        Notif.notify_users(
                            so.user_id,
                            title=f"Pieza Recibida en MTY: {so.name}",
                            body=f"Logística recibió la compra {pk.purchase_id.name} ({pk.name}) vinculada a tu venta {so.name}.",
                            category="logistics",
                            level="success",
                            icon="fa-check-circle",
                            res_model="sale.order",
                            res_id=so.id,
                            company=so.company_id,
                        )
        return res

    def _action_done(self):
        res = super()._action_done()
        self.filtered(lambda p: p.state == "done")._corpdiam_sync_vault_lots()
        return res

    def _corpdiam_sync_vault_lots(self):
        for picking in self.sudo():
            code = picking.picking_type_code
            if code not in ("outgoing", "incoming"):
                continue
            vault_mls = picking.move_line_ids.filtered(lambda ml: ml.lot_id and ml.lot_id.is_gem_vault)
            for ml in vault_mls:
                lot = ml.lot_id.sudo()
                lot.invalidate_recordset(["product_qty"])
                if code == "outgoing":
                    if lot.gem_kind != "melee" or lot.product_qty <= 0.0001:
                        sold_price = lot.gem_price_oro or 0.0
                        if picking.sale_id:
                            so_line = (
                                ml.move_id.sale_line_id
                                if ml.move_id and ml.move_id.sale_line_id
                                else picking.sale_id.order_line.filtered(lambda l: l.gem_lot_id == lot)[:1]
                            )
                            if so_line and so_line.price_unit > 0:
                                sold_price = so_line.price_unit
                        if lot.gem_state != "sold":
                            lot.write({
                                "gem_state": "sold",
                                "gem_sold_sale_id": picking.sale_id.id if picking.sale_id else lot.gem_sold_sale_id.id,
                                "gem_sold_date": picking.date_done or fields.Datetime.now(),
                                "gem_sold_price_mxn": sold_price,
                                "gem_reserved_sale_id": False,
                            })
                            lot.message_post(
                                body=_("Baja automática del Catálogo Gemas: pieza entregada en %s%s.")
                                % (picking.name, f" (orden {picking.sale_id.name})" if picking.sale_id else "")
                            )
                    else:
                        lot.message_post(
                            body=_("Salida parcial de Melee: %.3f ct en %s. Saldo restante: %.3f ct.")
                            % (ml.quantity, picking.name, lot.product_qty)
                        )
                elif code == "incoming":
                    # 1. If incoming receipt comes from a Restock PO line, inherit ficha & media onto the new unique lot!
                    po_line = ml.move_id.purchase_line_id if ml.move_id else False
                    src_lot = po_line.gem_restock_source_lot_id.sudo() if po_line and po_line.gem_restock_source_lot_id else False
                    if src_lot and src_lot.id != lot.id:
                        inherit_vals = {}
                        always_fields = [
                            "gem_subfamily", "gem_shape", "gem_color", "gem_clarity",
                            "gem_cut", "gem_polish", "gem_symmetry", "gem_fluorescence",
                            "gem_metal", "gem_ring_size", "gem_jewelry_group",
                            "gem_gold_color", "gem_gold_karat", "gem_jewelry_stone_type",
                            "gem_stone_origin", "gem_treatment", "gem_transparency",
                            "gem_brilliance", "gem_pair_mode", "gem_growth_method",
                            "gem_price_oro", "gem_price_aaa", "note",
                        ]
                        src_has_cert = bool((src_lot.gem_cert_number or "").strip())
                        if not src_has_cert:
                            always_fields += [
                                "gem_image", "gem_image_url", "gem_video_url",
                                "gem_carat", "gem_length_mm", "gem_width_mm", "gem_depth_mm",
                                "gem_melee_piece_weight", "gem_melee_price_piece",
                            ]
                        for fname in always_fields:
                            if not lot[fname] and src_lot[fname]:
                                inherit_vals[fname] = src_lot[fname]
                        if not lot.gem_lab or lot.gem_lab == "GIA":
                            if src_lot.gem_lab:
                                inherit_vals["gem_lab"] = src_lot.gem_lab
                        # Set real unit cost from this new PO line in company currency
                        if po_line.price_unit > 0:
                            po_curr = po_line.currency_id or picking.company_id.currency_id
                            comp_curr = picking.company_id.currency_id
                            unit_mxn = po_curr._convert(
                                po_line.price_unit,
                                comp_curr,
                                picking.company_id,
                                picking.date_done or picking.scheduled_date,
                            )
                            inherit_vals["standard_price"] = round(unit_mxn, 2)
                        if inherit_vals:
                            lot.write(inherit_vals)
                            lot.message_post(
                                body=_("♻️ Ficha heredada automáticamente por resurtido desde <b>%s</b> (OC %s · Recepción %s).")
                                % (src_lot.name, po_line.order_id.name, picking.name)
                            )

                    # 2. Return from customer or new stock receipt -> automatically restore to available/memo!
                    if lot.product_qty > 0.0001 and lot.gem_state in ("sold", "returned", "reserved", "hold"):
                        restored_state = "memo" if lot.gem_is_memo else "available"
                        lot.write({
                            "gem_state": restored_state,
                            "gem_sold_sale_id": False,
                            "gem_reserved_sale_id": False,
                        })
                        lot.message_post(
                            body=_("Reintegro automático al Catálogo Gemas tras recepción/devolución %s (saldo: %.3f %s).")
                            % (picking.name, lot.product_qty, lot.product_uom_id.name)
                        )
