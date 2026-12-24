import logging
from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class StockPicking(models.Model):
    _inherit = "stock.picking"

    gem_trace_origin = fields.Char(
        string="Rastro de Origen (OV / OC / Lote)",
        copy=False,
        index=True,
        help="Trazabilidad automática del origen de la pieza a través de traslados entre almacenes o empresas.",
    )
    gem_trace_purchase_id = fields.Many2one(
        "purchase.order",
        string="OC de Origen",
        copy=False,
        index=True,
    )
    gem_trace_sale_id = fields.Many2one(
        "sale.order",
        string="OV de Origen",
        copy=False,
        index=True,
    )
    gem_trace_source_company_id = fields.Many2one(
        "res.company",
        string="Empresa de Origen",
        copy=False,
    )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        try:
            records._corpdiam_propagate_origin_trace()
        except Exception as exc:
            _logger.warning("Origin trace propagation on create skipped: %s", exc)
        return records

    def _corpdiam_propagate_origin_trace(self):
        """Ticket 01681: Preserve original PO / SO / Company / Lot trace across internal & intercompany transfers."""
        MoveLine = self.env["stock.move.line"].sudo()
        for pk in self.sudo():
            po = pk.gem_trace_purchase_id or pk.purchase_id
            so = pk.gem_trace_sale_id or pk.sale_id
            src_comp = pk.gem_trace_source_company_id

            if pk.backorder_id:
                po = po or pk.backorder_id.gem_trace_purchase_id or pk.backorder_id.purchase_id
                so = so or pk.backorder_id.gem_trace_sale_id or pk.backorder_id.sale_id
                src_comp = src_comp or pk.backorder_id.gem_trace_source_company_id or pk.backorder_id.company_id

            if not po:
                pos = pk.move_ids.mapped("purchase_line_id.order_id")
                if pos:
                    po = pos[:1]
            if not so:
                sos = pk.move_ids.mapped("sale_line_id.order_id")
                if sos:
                    so = sos[:1]

            lots = pk.move_line_ids.mapped("lot_id").filtered(lambda l: l.is_gem_vault)
            if lots and (not po or not so or not src_comp):
                first_in_ml = MoveLine.search([
                    ("lot_id", "in", lots.ids),
                    ("state", "=", "done"),
                    ("picking_id.picking_type_code", "=", "incoming"),
                ], order="date asc, id asc", limit=1)
                if first_in_ml and first_in_ml.picking_id:
                    in_pk = first_in_ml.picking_id
                    po = po or in_pk.purchase_id or first_in_ml.move_id.purchase_line_id.order_id
                    src_comp = src_comp or in_pk.company_id
                for lt in lots:
                    if not so and (lt.gem_reserved_sale_id or lt.gem_sold_sale_id):
                        so = lt.gem_reserved_sale_id or lt.gem_sold_sale_id
                        break

            if po and not so:
                so_lines = self.env["sale.order.line"].sudo().search(
                    [("gem_purchase_order_id", "=", po.id)], limit=1
                )
                if so_lines:
                    so = so_lines.order_id

            src_comp = src_comp or (po.company_id if po else False) or (so.company_id if so else False) or pk.company_id

            parts = []
            if po:
                parts.append(f"OC {po.name}")
            if so:
                parts.append(f"OV {so.name}")
            if lots:
                lot_names = ", ".join(lots[:3].mapped("name"))
                if len(lots) > 3:
                    lot_names += f" (+{len(lots) - 3})"
                parts.append(lot_names)
            if src_comp and src_comp.id != pk.company_id.id:
                parts.append(f"Origen: {src_comp.name}")

            trace_str = " · ".join(parts)
            vals = {}
            if po and pk.gem_trace_purchase_id.id != po.id:
                vals["gem_trace_purchase_id"] = po.id
            if so and pk.gem_trace_sale_id.id != so.id:
                vals["gem_trace_sale_id"] = so.id
            if src_comp and pk.gem_trace_source_company_id.id != src_comp.id:
                vals["gem_trace_source_company_id"] = src_comp.id
            if trace_str and pk.gem_trace_origin != trace_str:
                vals["gem_trace_origin"] = trace_str
            if pk.picking_type_code == "internal" and not pk.origin and trace_str:
                vals["origin"] = trace_str
            if vals:
                pk.write(vals)

    def _corpdiam_get_finance_users(self):
        """Return active Finance / Accounting users for alerts."""
        users = self.env["res.users"]
        for xmlid in (
            "account.group_account_invoice",
            "account.group_account_manager",
            "corpdiam_finance_gates.group_finance_gates_approver",
        ):
            grp = self.env.ref(xmlid, raise_if_not_found=False)
            if grp:
                users |= grp.sudo().user_ids
        return users.filtered(lambda u: u.active and not u.share)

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
        try:
            done_picks._corpdiam_propagate_origin_trace()
        except Exception as exc:
            _logger.warning("Origin trace propagation on validate skipped: %s", exc)

        # Ticket 01680: Auto-create/validate native multi-picking Landed Cost if shipment already has indirect costs
        Shipment = self.env["corpdiam.gem.shipment"].sudo() if "corpdiam.gem.shipment" in self.env else False
        if Shipment:
            incoming_pos = done_picks.sudo().filtered(lambda p: p.picking_type_code == "incoming" and p.purchase_id).mapped("purchase_id")
            if incoming_pos:
                shipments = Shipment.search([
                    ("purchase_order_ids", "in", incoming_pos.ids),
                    ("total_indirect_mxn", ">", 0),
                ])
                for sh in shipments:
                    try:
                        sh._create_native_landed_cost()
                    except Exception as exc:
                        _logger.warning("Auto native stock.landed.cost on reception skipped for %s: %s", sh.name, exc)

        if "corpdiam.notification" in self.env:
            Notif = self.env["corpdiam.notification"]
            finance_users = False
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
                    # Ticket 01682: Detect partial reception (backorder or remaining open incoming pickings) and alert Finance/Accounting!
                    open_backorders = self.env["stock.picking"].sudo().search([
                        ("purchase_id", "=", pk.purchase_id.id),
                        ("picking_type_code", "=", "incoming"),
                        ("state", "not in", ("done", "cancel")),
                    ])
                    if open_backorders:
                        if finance_users is False:
                            finance_users = self._corpdiam_get_finance_users()
                        if finance_users:
                            recv_qty = sum(pk.move_ids.filtered(lambda m: m.state == "done").mapped("quantity"))
                            pend_qty = sum(open_backorders.mapped("move_ids").filtered(lambda m: m.state not in ("done", "cancel")).mapped("product_uom_qty"))
                            bo_names = ", ".join(open_backorders.mapped("name"))
                            Notif.notify_users(
                                finance_users,
                                title=f"Recepción Parcial en OC {pk.purchase_id.name}",
                                body=(
                                    f"Se registró recepción parcial ({pk.name}) de {pk.partner_id.name or 'Proveedor'}: "
                                    f"recibido {recv_qty:.2f}, pendiente {pend_qty:.2f} en backorder(s) {bo_names}. "
                                    f"Validar conciliación con factura de proveedor."
                                ),
                                category="finance",
                                level="warning",
                                icon="fa-exclamation-triangle",
                                res_model="purchase.order",
                                res_id=pk.purchase_id.id,
                                company=pk.company_id,
                            )
        return res

    def _action_done(self):
        res = super()._action_done()
        done_picks = self.filtered(lambda p: p.state == "done")
        done_picks._corpdiam_sync_vault_lots()
        try:
            done_picks._corpdiam_propagate_origin_trace()
        except Exception as exc:
            _logger.warning("Origin trace propagation on _action_done skipped: %s", exc)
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
