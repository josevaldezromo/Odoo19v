from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PurchaseOrderComprasExt(models.Model):
    _inherit = "purchase.order"

    gem_commitment_date = fields.Date(string="Fecha Compromiso", index=True, tracking=True)
    gem_is_requisition = fields.Boolean(string="Requisición Urgente", default=False, index=True, tracking=True)
    gem_is_replacement = fields.Boolean(string="En Reemplazo", default=False, index=True, tracking=True)
    gem_replacement_reason = fields.Char(string="Motivo de Reemplazo")

    def _serialize_cockpit_po(self):
        data = super()._serialize_cockpit_po()
        today = fields.Date.today()
        overdue = bool(
            self.gem_commitment_date
            and self.gem_commitment_date < today
            and (self.gem_purchase_stage or "pending") != "received"
        )
        data.update({
            "commitment_date": self.gem_commitment_date.isoformat() if self.gem_commitment_date else "",
            "commitment_overdue": overdue,
            "is_requisition": bool(self.gem_is_requisition),
            "is_replacement": bool(self.gem_is_replacement),
            "replacement_reason": self.gem_replacement_reason or "",
            "buyer_name": self.user_id.name if self.user_id else "",
        })
        sister = self.env["res.company"].sudo().search([
            ("partner_id", "=", self.partner_id.id),
            ("id", "!=", self.company_id.id),
        ], limit=1) if self.partner_id else self.env["res.company"]
        mirror_so = False
        if "auto_sale_order_id" in self._fields and self.auto_sale_order_id:
            mirror_so = self.auto_sale_order_id.sudo()
        elif sister and "auto_purchase_order_id" in self.env["sale.order"]._fields:
            mirror_so = self.env["sale.order"].sudo().search([
                ("auto_purchase_order_id", "=", self.id),
            ], limit=1)
        data["is_intercompany"] = bool(sister) or bool(getattr(self, "auto_generated", False))
        data["intercompany_company_name"] = sister.name if sister else (mirror_so.company_id.name if mirror_so else "")
        data["intercompany_mirror_so"] = mirror_so.name if mirror_so else ""
        return data

    @api.model
    def action_gem_purchase_set_commitment(self, order_id, date_str=""):
        po = self.browse(int(order_id))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        po.write({"gem_commitment_date": date_str or False})
        po.message_post(body=_("📅 Fecha compromiso actualizada: <b>%s</b>.") % (date_str or "sin fecha"))
        return {"id": po.id, "commitment_date": date_str or ""}

    @api.model
    def action_gem_purchase_toggle_requisition(self, order_id):
        po = self.browse(int(order_id))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        new_val = not bool(po.gem_is_requisition)
        po.write({"gem_is_requisition": new_val})
        return {"id": po.id, "is_requisition": new_val}

    @api.model
    def action_gem_purchase_mark_replacement(self, order_id, reason=""):
        po = self.browse(int(order_id))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        new_val = not bool(po.gem_is_replacement)
        po.write({
            "gem_is_replacement": new_val,
            "gem_replacement_reason": (reason or "").strip() if new_val else False,
        })
        if new_val:
            po.message_post(body=_("🔄 Marcada en <b>Reemplazo</b>%s.") % (f": {reason}" if reason else ""))
        return {"id": po.id, "is_replacement": new_val}

    @api.model
    def action_gem_purchase_update_line_cost(self, line_id, new_price_unit, new_desc=None):
        line = self.env["purchase.order.line"].browse(int(line_id))
        if not line.exists():
            raise UserError(_("Línea de compra no encontrada."))
        vals = {"price_unit": float(new_price_unit or 0.0)}
        if new_desc is not None and str(new_desc).strip():
            vals["name"] = str(new_desc).strip()
        line.write(vals)
        line.order_id.message_post(
            body=_("💲 Costo actualizado en línea (%s): <b>%.2f</b>.") % (line.name[:60], vals["price_unit"])
        )
        return {"line_id": line.id, "price_unit": line.price_unit}

    @api.model
    def action_gem_purchase_post_comment(self, order_id, body):
        po = self.browse(int(order_id))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        text = (body or "").strip()
        if not text:
            raise UserError(_("Escribe un comentario antes de enviar."))
        po.message_post(body=text)
        return True

    @api.model
    def action_gem_purchase_create_vendor(self, name, email="", phone=""):
        clean_name = (name or "").strip()
        if not clean_name:
            raise UserError(_("Escribe el nombre del proveedor."))
        partner = self.env["res.partner"].create({
            "name": clean_name,
            "email": (email or "").strip() or False,
            "phone": (phone or "").strip() or False,
            "supplier_rank": 1,
        })
        return {"id": partner.id, "name": partner.display_name}

    @api.model
    def action_gem_purchase_sourcing_queue(self, only_finance_approved=True, vendor_filter=""):
        """Cola de Surtido: confirmed Sale Orders with gem/jewelry lines that need sourcing or PO, enriched with Supplier, Origin, Company, Nat/Lab, and Finance approval status."""
        company_ids = self.env.companies.ids
        orders = self.env["sale.order"].sudo().search([
            ("company_id", "in", company_ids),
            ("state", "in", ("sale", "sent")),
        ], order="date_order desc", limit=120)

        kind_labels = {
            "diamond_nat": "Natural",
            "diamond_lab": "Lab",
            "gem": "Gema",
            "melee": "Melee",
            "jewelry": "Joyería",
        }
        v_q = (vendor_filter if isinstance(vendor_filter, str) else "").strip().lower()
        queue = []
        for so in orders:
            # Check Finance approval status (Brenda gate / posted payment)
            comp = so.company_id.sudo()
            fin_enabled = bool(getattr(comp, "finance_gates_enabled", False))
            if not fin_enabled:
                finance_approved = True
            else:
                # Approved if no pending purchase/payment_proof gate OR has posted/in_payment invoice OR approved gate
                reqs = self.env["approval.request"].sudo().search([
                    ("finance_sale_order_id", "=", so.id),
                    ("finance_gate_type", "in", ("purchase", "payment_proof")),
                ]) if "approval.request" in self.env else self.env["sale.order"].browse()
                has_approved_gate = bool(reqs.filtered(lambda r: r.request_status == "approved")) if reqs else False
                has_paid_inv = bool(so.invoice_ids.filtered(
                    lambda inv: inv.move_type == "out_invoice" and inv.state == "posted" and inv.payment_state in ("paid", "in_payment", "partial")
                ))
                finance_approved = bool(has_approved_gate or has_paid_inv)

            if only_finance_approved and not finance_approved:
                continue

            cart_sup = so.gem_cart_request_id.supplier_id if getattr(so, "gem_cart_request_id", False) else False
            for line in so.order_line:
                tmpl = line.product_id.product_tmpl_id
                if not tmpl.is_gem_vault_master:
                    continue
                if line.qty_delivered >= line.product_uom_qty and line.product_uom_qty > 0:
                    continue
                # Skip if already linked to a non-cancelled Purchase Order (0 duplicates!)
                if getattr(line, "gem_purchase_order_id", False) and line.gem_purchase_order_id.state != "cancel":
                    continue
                lot = line.gem_lot_id.sudo() if line.gem_lot_id else False
                # Only skip if piece is genuinely IN-HOUSE Mexico stock (not India/USA/supplier & not from Hold/Quote cart)
                from_cart = bool(getattr(so, "gem_cart_request_id", False))
                tier = (getattr(lot, "gem_delivery_tier", "immediate") or "immediate").lower() if lot else "supplier"
                loc_txt = (getattr(lot, "gem_physical_location", "") or "").lower() if lot else ""
                orig_txt = (getattr(lot, "gem_stone_origin", "") or "").lower() if lot else ""
                is_external_supplier = (
                    from_cart
                    or tier != "immediate"
                    or "altr" in loc_txt
                    or "india" in loc_txt
                    or "usa" in loc_txt
                    or "proveedor" in loc_txt
                    or "india" in orig_txt
                    or "usa" in orig_txt
                )
                has_local_mx_stock = bool(lot and lot.product_qty > 0.0001 and not is_external_supplier)
                if has_local_mx_stock:
                    continue

                sup = (getattr(lot, "gem_vendor_id", False) if lot else False) or cart_sup
                sup_name = sup.display_name if sup else "Sin proveedor asignado"
                if v_q and v_q not in sup_name.lower():
                    continue

                kind = (lot.gem_kind if lot and lot.gem_kind else None) or tmpl.gem_master_kind or "diamond_nat"
                origin = (lot.gem_stone_origin or "") if lot else ""
                hold_cost_usd = 0.0
                if getattr(so, "gem_cart_request_id", False) and lot:
                    cln = so.gem_cart_request_id.line_ids.filtered(lambda x: x.lot_id.id == lot.id)[:1]
                    if cln and cln.cost_usd > 0:
                        hold_cost_usd = cln.cost_usd
                ic_stock_company = ""
                ic_partner_id = False
                if lot:
                    q_other = self.env["stock.quant"].sudo().search([
                        ("lot_id", "=", lot.id),
                        ("location_id.usage", "=", "internal"),
                        ("quantity", ">", 0),
                        ("company_id", "!=", comp.id),
                    ], limit=1)
                    if q_other and q_other.company_id:
                        ic_stock_company = q_other.company_id.name
                        ic_partner_id = q_other.company_id.partner_id.id
                        if not sup_name or sup_name == "Sin proveedor asignado":
                            sup_name = ic_stock_company
                queue.append({
                    "intercompany_stock_company": ic_stock_company,
                    "intercompany_partner_id": ic_partner_id,
                    "sale_line_id": line.id,
                    "cost_usd": hold_cost_usd,
                    "sale_order_id": so.id,
                    "sale_order_name": so.name,
                    "company_id": comp.id,
                    "company_name": comp.name,
                    "customer_name": so.partner_id.display_name if so.partner_id else "",
                    "salesperson_name": so.user_id.name if so.user_id else "",
                    "buyer_name": self.env.user.name,
                    "supplier_id": sup.id if sup else False,
                    "supplier_name": sup_name,
                    "origin": origin or "Internacional",
                    "source_tag": f"Hold/Cotiz ({so.gem_cart_request_id.name})" if getattr(so, "gem_cart_request_id", False) else "Venta",
                    "cart_name": so.gem_cart_request_id.name if getattr(so, "gem_cart_request_id", False) else "",
                    "finance_approved": finance_approved,
                    "kind": kind,
                    "kind_label": kind_labels.get(kind, kind),
                    "product_name": line.product_id.display_name,
                    "description": (line.name or "").split("\n")[0][:100],
                    "qty": line.product_uom_qty,
                    "sale_price": line.price_unit,
                    "lot_id": lot.id if lot else False,
                    "lot_name": lot.name if lot else "",
                    "lab": (lot.gem_lab or "").upper() if lot and lot.gem_lab else "",
                    "cert_number": (lot.gem_cert_number or "") if lot else "",
                    "specs": " · ".join(filter(None, [
                        str(lot.gem_shape) if lot and lot.gem_shape else "",
                        f"{lot.gem_carat:.2f}ct" if lot and lot.gem_carat else "",
                        str(lot.gem_color) if lot and lot.gem_color else "",
                        str(lot.gem_clarity) if lot and lot.gem_clarity else "",
                    ])) if lot else "",
                    "date_order": so.date_order.strftime("%Y-%m-%d") if so.date_order else "",
                })
        queue.sort(key=lambda x: ((x.get("supplier_name") or "zzz").lower(), x.get("sale_order_name") or ""))
        return queue

    @api.model
    def action_create_consolidated_po_from_queue(self, sale_line_ids, vendor_id, note=""):
        """Consolidate multiple sourcing queue lines (from 1 or more Sale Orders) into ONE single Purchase Order for a supplier."""
        if not sale_line_ids:
            raise UserError(_("Selecciona al menos una pieza de la Cola de Surtido para consolidar."))
        vendor = self.env["res.partner"].sudo().browse(int(vendor_id or 0))
        if not vendor.exists():
            raise UserError(_("Selecciona el proveedor destino para la Orden de Compra consolidada."))

        sale_lines = self.env["sale.order.line"].sudo().browse([int(x) for x in sale_line_ids]).exists()
        if not sale_lines:
            raise UserError(_("No se encontraron líneas de venta válidas."))

        company = sale_lines[0].order_id.company_id
        origins = sorted({sl.order_id.name for sl in sale_lines if sl.order_id})
        po_lines = []
        for sl in sale_lines:
            lot = sl.gem_lot_id.sudo() if sl.gem_lot_id else False
            cost = 0.0
            cart_req = getattr(sl.order_id, "gem_cart_request_id", False)
            if cart_req and lot:
                cln = cart_req.line_ids.filtered(lambda x: x.lot_id.id == lot.id)[:1]
                if cln and cln.cost_usd > 0:
                    cost = cln.cost_usd
            if cost <= 0 and lot:
                cost = lot.standard_price or 0.0
            po_lines.append((0, 0, {
                "product_id": sl.product_id.id,
                "name": f"[{sl.order_id.name}] {(sl.name or sl.product_id.display_name)[:140]}",
                "product_qty": sl.product_uom_qty or 1.0,
                "product_uom_id": sl.product_uom_id.id,
                "price_unit": cost,
                "gem_restock_source_lot_id": lot.id if lot else False,
            }))

        po = self.with_company(company).sudo().create({
            "partner_id": vendor.id,
            "company_id": company.id,
            "origin": ", ".join(origins),
            "note": (note or f"OC Consolidada desde Cola de Surtido ({len(po_lines)} piezas)").strip(),
            "order_line": po_lines,
        })
        sale_lines.write({"gem_purchase_order_id": po.id})
        for so in sale_lines.mapped("order_id"):
            if getattr(so, "gem_cart_request_id", False) and not so.gem_cart_request_id.purchase_order_id:
                so.gem_cart_request_id.sudo().write({"purchase_order_id": po.id})
        po.message_post(
            body=_("📦 OC Consolidada creada con %d pieza(s) para <b>%s</b> desde ventas: %s.")
            % (len(po_lines), vendor.display_name, ", ".join(origins))
        )
        return {
            "ok": True,
            "po_id": po.id,
            "po_name": po.name,
            "line_count": len(po_lines),
        }

    @api.model
    def action_gem_purchase_vendor_bills(self, pay_filter="all"):
        """Consolidated Vendor Bills (account.move in_invoice) for the Facturas tab."""
        company_ids = self.env.companies.ids
        domain = [
            ("company_id", "in", company_ids),
            ("move_type", "=", "in_invoice"),
            ("state", "!=", "cancel"),
        ]
        if pay_filter == "unpaid":
            domain.append(("payment_state", "not in", ("paid", "in_payment")))
        elif pay_filter == "paid":
            domain.append(("payment_state", "in", ("paid", "in_payment")))

        bills = self.env["account.move"].search(domain, order="invoice_date desc, id desc", limit=100)
        pay_labels = dict(self.env["account.move"]._fields["payment_state"].selection)
        return [
            {
                "id": b.id,
                "name": b.name,
                "ref": b.ref or "",
                "partner_id": b.partner_id.id if b.partner_id else False,
                "partner_name": b.partner_id.display_name if b.partner_id else "",
                "invoice_origin": b.invoice_origin or "",
                "date": b.invoice_date.isoformat() if b.invoice_date else "",
                "due_date": b.invoice_date_due.isoformat() if b.invoice_date_due else "",
                "amount_total": round(b.amount_total, 2),
                "amount_residual": round(b.amount_residual, 2),
                "payment_state": b.payment_state,
                "payment_label": pay_labels.get(b.payment_state, b.payment_state or ""),
                "state": b.state,
            }
            for b in bills
        ]

    # ==================== COTIZACIONES A PROVEEDOR (RFQ) ====================
    @api.model
    def action_gem_purchase_rfq_list(self, search=""):
        """List native Odoo RFQs (state in draft/sent) for comparison before confirming to PO."""
        company_ids = self.env.companies.ids
        domain = [
            ("company_id", "in", company_ids),
            ("state", "in", ("draft", "sent")),
        ]
        rfqs = self.search(domain, order="id desc", limit=100)
        q = (search or "").strip().lower()
        if q:
            rfqs = rfqs.filtered(
                lambda r: q in (r.name or "").lower()
                or q in (r.partner_id.display_name or "").lower()
                or q in (r.partner_ref or "").lower()
                or q in (r.origin or "").lower()
                or any(q in (l.name or "").lower() for l in r.order_line)
            )
        state_labels = {"draft": "Borrador RFQ", "sent": "Enviada a Proveedor"}
        return [
            {
                "id": r.id,
                "name": r.name,
                "partner_id": r.partner_id.id if r.partner_id else False,
                "partner_name": r.partner_id.display_name if r.partner_id else "",
                "partner_ref": r.partner_ref or "",
                "origin": r.origin or "",
                "state": r.state,
                "state_label": state_labels.get(r.state, r.state),
                "date_order": r.date_order.strftime("%Y-%m-%d") if r.date_order else "",
                "date_planned": r.date_planned.strftime("%Y-%m-%d") if r.date_planned else "",
                "amount_total": round(r.amount_total, 2),
                "currency_name": r.currency_id.name if r.currency_id else "MXN",
                "lines": [
                    {
                        "id": ln.id,
                        "name": ln.name or ln.product_id.display_name,
                        "qty": ln.product_qty,
                        "price_unit": round(ln.price_unit, 2),
                    }
                    for ln in r.order_line
                ],
            }
            for r in rfqs
        ]

    @api.model
    def action_gem_purchase_create_rfq(self, payload):
        """Create a draft RFQ (without confirming) so Compras can compare vendor quotes."""
        payload = dict(payload or {})
        payload["confirm_now"] = False
        res = self.action_gem_purchase_create_quick_po(payload)
        return res

    @api.model
    def action_gem_purchase_mark_rfq_sent(self, order_id):
        po = self.browse(int(order_id))
        if not po.exists() or po.state not in ("draft", "sent"):
            raise UserError(_("Cotización no encontrada o ya confirmada."))
        po.write({"state": "sent"})
        po.message_post(body=_("📨 Cotización marcada como <b>Enviada a Proveedor</b>."))
        return {"id": po.id, "state": po.state}

    @api.model
    def action_gem_purchase_confirm_rfq(self, order_id):
        po = self.browse(int(order_id))
        if not po.exists() or po.state not in ("draft", "sent"):
            raise UserError(_("Cotización no encontrada o ya confirmada."))
        po.button_confirm()
        po.write({"gem_purchase_stage": "sourcing"})
        po.message_post(body=_("✅ Cotización aprobada y convertida a <b>Orden de Compra</b>."))
        return {"id": po.id, "name": po.name, "state": po.state}

    @api.model
    def action_gem_purchase_cancel_rfq(self, order_id):
        po = self.browse(int(order_id))
        if not po.exists():
            raise UserError(_("Cotización no encontrada."))
        po.button_cancel()
        return {"id": po.id, "state": po.state}

    @api.model
    def action_replace_sourcing_line_gem(self, sale_line_id, new_lot_id=False, reason="", feed_id=False):
        """Replace a gem directly on a Sale Order line from Cola de Surtido (before PO is created)."""
        sol = self.env["sale.order.line"].sudo().browse(int(sale_line_id or 0))
        if not sol.exists():
            raise UserError(_("Línea de venta no encontrada."))
        so = sol.order_id.sudo()
        if feed_id and not new_lot_id:
            feed = self.env["corpdiam.supplier.feed.item"].sudo().browse(int(feed_id))
            if not feed.exists():
                raise UserError(_("Pieza de proveedor API no encontrada."))
            mat = feed.action_materialize_to_lot()
            new_lot_id = mat.get("lot_id")
        new_lot = self.env["stock.lot"].sudo().browse(int(new_lot_id or 0))
        if not new_lot.exists() or not new_lot.is_gem_vault:
            raise UserError(_("Pieza de reemplazo no encontrada en el catálogo."))
        if new_lot.gem_kind != "melee" and new_lot.gem_state == "sold":
            raise UserError(_("La pieza de reemplazo %s ya está vendida.") % new_lot.name)

        old_lot = sol.gem_lot_id.sudo() if sol.gem_lot_id else False
        old_label = old_lot.name if old_lot else (sol.name or "")[:40]
        if old_lot and old_lot.gem_state in ("reserved", "hold"):
            old_lot._set_gem_state("available", reason=f"Reemplazada en {so.name} por {new_lot.name}")

        sol.write({
            "product_id": new_lot.product_id.id,
            "gem_lot_id": new_lot.id,
            "name": f"[REEMPLAZO de {old_label} → {new_lot.name}] {new_lot.get_vault_line_description()[:180]}",
        })
        if new_lot.gem_kind != "melee" and new_lot.gem_state == "available":
            new_lot._set_gem_state("reserved", reason=f"Reemplazo en {so.name}")

        reason_clean = (reason or "Reemplazo desde Cola de Surtido").strip()
        so.message_post(
            body=Markup("🔁 Reemplazo en Cola de Surtido por Compras: <b>%s</b> → <b>%s</b>. Motivo: %s")
            % (old_label, new_lot.name, reason_clean)
        )
        if "corpdiam.notification" in self.env:
            self.env["corpdiam.notification"].notify_users(
                so.user_id,
                title=f"Reemplazo de pieza en {so.name}",
                body=f"Compras reemplazó {old_label} por {new_lot.name} antes de comprar. Motivo: {reason_clean}",
                category="purchases",
                level="warning",
                icon="fa-exchange",
                res_model="sale.order",
                res_id=so.id,
                company=so.company_id,
            )
        return {"ok": True, "po_name": so.name, "old_lot": old_label, "new_lot": new_lot.name}

    @api.model
    def action_replace_sourcing_line_gem_manual(self, sale_line_id, payload, reason=""):
        """Create a manual stock.lot and replace the gem on a Sale Order line from Cola de Surtido."""
        sol = self.env["sale.order.line"].sudo().browse(int(sale_line_id or 0))
        if not sol.exists():
            raise UserError(_("Línea de venta no encontrada."))
        so = sol.order_id.sudo()
        p = payload or {}
        kind = p.get("gem_kind") or "diamond_lab"
        prod = self.env["product.product"].sudo().search([("product_tmpl_id.gem_master_kind", "=", kind)], limit=1) or sol.product_id
        Lot = self.env["stock.lot"].sudo()

        def _norm_sel(field_name, raw_val):
            if not raw_val:
                return False
            sel = dict(Lot._fields[field_name].selection or [])
            if raw_val in sel:
                return raw_val
            low = str(raw_val).strip().lower()
            for k, v in sel.items():
                if str(k).lower() == low or str(v).lower() == low:
                    return k
            return False

        cert = (p.get("cert_number") or "").strip()
        prefix = "R-LAB" if kind == "diamond_lab" else ("R-NAT" if kind == "diamond_natural" else "R-GEM")
        suffix = cert[-6:] if len(cert) >= 4 else str(fields.Datetime.now().strftime("%m%d%H%M"))
        folio = f"{prefix}-{suffix}"
        if Lot.search_count([("name", "=", folio)]):
            folio = f"{folio}-{sol.id}"

        cost_usd = float(p.get("cost_usd") or 0.0)
        lot_vals = {
            "name": folio,
            "product_id": prod.id,
            "company_id": so.company_id.id,
            "gem_shape": _norm_sel("gem_shape", p.get("shape")),
            "gem_carat": float(p.get("carat") or 0.0),
            "gem_color": (p.get("color") or "").strip(),
            "gem_clarity": (p.get("clarity") or "").strip(),
            "gem_cut": (p.get("cut") or "").strip(),
            "gem_polish": (p.get("polish") or "").strip(),
            "gem_symmetry": (p.get("symmetry") or "").strip(),
            "gem_fluorescence": (p.get("fluorescence") or "").strip(),
            "gem_length_mm": float(p.get("length_mm") or 0.0),
            "gem_width_mm": float(p.get("width_mm") or 0.0),
            "gem_depth_mm": float(p.get("depth_mm") or 0.0),
            "gem_table_pct": float(p.get("table_pct") or 0.0),
            "gem_depth_pct": float(p.get("depth_pct") or 0.0),
            "gem_lab": _norm_sel("gem_lab", p.get("lab")),
            "gem_cert_number": cert,
            "gem_stone_origin": (p.get("origin") or "India").strip(),
            "gem_state": "available",
        }
        if cost_usd > 0 and "standard_price" in Lot._fields:
            lot_vals["standard_price"] = cost_usd
        new_lot = Lot.create(lot_vals)
        return self.action_replace_sourcing_line_gem(sale_line_id, new_lot_id=new_lot.id, reason=reason)


    @api.model
    def action_gem_purchase_vendor_catalog(self, po_id, query="", same_vendor_only=True, limit=40):
        """Return mini-catalog of stones/pieces for adding to an existing PO (vendor-filtered by default)."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        vendor_name = (po.partner_id.name or "").strip()
        # First significant token (e.g. 'ALTR' from 'ALTR Created Diamonds')
        v_tokens = [t for t in vendor_name.replace("-", " ").split() if len(t) >= 3]
        v_key = v_tokens[0] if v_tokens else vendor_name
        q = (query or "").strip()
        lim = max(10, min(int(limit or 40), 80))

        items = []

        # 1) Live API Feed Items
        if "corpdiam.supplier.feed.item" in self.env:
            Feed = self.env["corpdiam.supplier.feed.item"].sudo()
            f_dom = [("available", "=", True)]
            if same_vendor_only and v_key:
                f_dom += ["|", "|", ("supplier_name", "ilike", v_key), ("source_id.name", "ilike", v_key), ("supplier_sku", "ilike", v_key)]
            if q:
                f_dom += ["|", "|", "|", "|", "|",
                          ("supplier_sku", "ilike", q),
                          ("cert_number", "ilike", q),
                          ("shape", "ilike", q),
                          ("color", "ilike", q),
                          ("clarity", "ilike", q),
                          ("supplier_name", "ilike", q)]
            feed_recs = Feed.search(f_dom, order="carat desc, id desc", limit=lim)
            for f in feed_recs:
                specs = " · ".join([x for x in [
                    f.shape or "",
                    f"{f.carat:.2f}ct" if f.carat else "",
                    f.color or "",
                    f.clarity or "",
                    f"Cut {f.cut}" if f.cut else "",
                ] if x])
                items.append({
                    "uid": f"api_{f.id}",
                    "source_type": "api",
                    "item_id": f.id,
                    "lot_name": f.supplier_sku or f"API-{f.id}",
                    "lab": (f.lab or "").upper(),
                    "cert_number": f.cert_number or "",
                    "specs": specs,
                    "cost_usd": round(float(f.price_usd or 0.0), 2),
                    "supplier_name": f.supplier_name or (f.source_id.name if f.source_id else ""),
                    "gem_kind": f.gem_kind or "diamond_lab",
                    "photo_url": f.photo_url or "",
                })

        # 2) Local Stock Lots
        Lot = self.env["stock.lot"].sudo()
        l_dom = [("is_gem_vault", "=", True)]
        if same_vendor_only and v_key:
            l_or = [("name", "ilike", v_key)]
            if "gem_supplier_id" in Lot._fields:
                l_or = ["|", ("gem_supplier_id", "=", po.partner_id.id)] + l_or
            if "gem_supplier_name" in Lot._fields:
                l_or = ["|", ("gem_supplier_name", "ilike", v_key)] + l_or
            l_dom += l_or
        if q:
            l_dom += ["|", "|", "|", "|",
                      ("name", "ilike", q),
                      ("gem_cert_number", "ilike", q),
                      ("gem_shape", "ilike", q),
                      ("gem_color", "ilike", q),
                      ("gem_clarity", "ilike", q)]
        lots = Lot.search(l_dom, order="id desc", limit=max(10, lim - len(items)))
        for l in lots:
            specs = " · ".join([x for x in [
                l.gem_shape or l.gem_subfamily or "",
                f"{l.gem_carat:.2f}ct" if l.gem_carat else "",
                l.gem_color or "",
                l.gem_clarity or "",
            ] if x])
            cost_val = 0.0
            if "gem_cost_usd" in Lot._fields and l.gem_cost_usd:
                cost_val = float(l.gem_cost_usd)
            elif "standard_price" in Lot._fields and l.standard_price:
                cost_val = float(l.standard_price)
            items.append({
                "uid": f"lot_{l.id}",
                "source_type": "lot",
                "item_id": l.id,
                "lot_name": l.name or f"LOT-{l.id}",
                "lab": (l.gem_lab or "").upper() if l.gem_lab and l.gem_lab != "NONE" else "",
                "cert_number": l.gem_cert_number or "",
                "specs": specs or (l.product_id.display_name if l.product_id else ""),
                "cost_usd": round(cost_val, 2),
                "supplier_name": (getattr(l, "gem_supplier_name", "") or vendor_name or "Catálogo Local"),
                "gem_kind": l.gem_kind or "diamond_lab",
                "photo_url": "",
            })

        return {
            "po_id": po.id,
            "vendor_name": vendor_name or "Proveedor",
            "same_vendor_only": bool(same_vendor_only),
            "items": items[:lim],
        }

    @api.model
    def action_gem_purchase_add_line(self, po_id, mode="catalog", payload=None):
        """Add a product/stone line to an existing Purchase Order (from vendor catalog or manual entry), 0% IVA."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        if po.state == "cancel":
            raise UserError(_("No puedes agregar piezas a una orden cancelada."))

        p = payload or {}
        qty = max(0.01, float(p.get("qty") or 1.0))
        product = False
        desc = ""
        price_unit = float(p.get("price_unit") or 0.0)
        gem_kind = (p.get("gem_kind") or "diamond_lab").strip()

        if mode == "catalog":
            src_type = p.get("source_type") or "api"
            item_id = int(p.get("item_id") or 0)
            if src_type == "api" and "corpdiam.supplier.feed.item" in self.env:
                item = self.env["corpdiam.supplier.feed.item"].sudo().browse(item_id)
                if not item.exists():
                    raise UserError(_("Pieza del catálogo API no encontrada."))
                gem_kind = item.gem_kind or "diamond_lab"
                parts = []
                if item.supplier_sku:
                    parts.append(f"Folio: {item.supplier_sku}")
                if item.cert_number:
                    lbl = f"{(item.lab or '').upper()} {item.cert_number}".strip()
                    parts.append(f"Cert: {lbl}")
                if item.shape:
                    parts.append(str(item.shape))
                if item.carat:
                    parts.append(f"{item.carat:.2f} ct")
                if item.color:
                    parts.append(f"Color {item.color}")
                if item.clarity:
                    parts.append(f"Claridad {item.clarity}")
                desc = " · ".join(parts) or (item.supplier_sku or f"Pieza API #{item.id}")
                if price_unit <= 0:
                    price_unit = float(item.price_usd or 0.0)
            elif src_type == "lot":
                lot = self.env["stock.lot"].sudo().browse(item_id)
                if not lot.exists():
                    raise UserError(_("Pieza del catálogo local no encontrada."))
                product = lot.product_id
                gem_kind = lot.gem_kind or "diamond_lab"
                parts = [f"Folio: {lot.name}"]
                if lot.gem_cert_number:
                    lbl = f"{(lot.gem_lab or '').upper()} {lot.gem_cert_number}".strip()
                    parts.append(f"Cert: {lbl}")
                if lot.gem_shape:
                    parts.append(str(lot.gem_shape))
                if lot.gem_carat:
                    parts.append(f"{lot.gem_carat:.2f} ct")
                if lot.gem_color:
                    parts.append(f"Color {lot.gem_color}")
                if lot.gem_clarity:
                    parts.append(f"Claridad {lot.gem_clarity}")
                desc = " · ".join(parts)
                if price_unit <= 0:
                    price_unit = float(getattr(lot, "gem_cost_usd", 0.0) or getattr(lot, "standard_price", 0.0) or 0.0)
        else:
            folio = (p.get("folio") or "").strip()
            lab = (p.get("lab") or "").strip().upper()
            cert = (p.get("cert_number") or "").strip()
            shape = (p.get("shape") or "").strip()
            carat = float(p.get("carat") or 0.0)
            color = (p.get("color") or "").strip().upper()
            clarity = (p.get("clarity") or "").strip().upper()
            free_desc = (p.get("description") or "").strip()
            parts = []
            if folio:
                parts.append(f"Folio: {folio}")
            if cert:
                parts.append(f"Cert: {(lab + ' ' + cert).strip()}")
            if shape:
                parts.append(shape)
            if carat > 0:
                parts.append(f"{carat:.2f} ct")
            if color:
                parts.append(f"Color {color}")
            if clarity:
                parts.append(f"Claridad {clarity}")
            if free_desc:
                parts.append(free_desc)
            desc = " · ".join(parts)
            if not desc:
                raise UserError(_("Ingresa al menos una descripción, folio o especificaciones de la pieza."))

        if not product:
            if hasattr(po, "_get_or_create_gem_purchase_product"):
                product = po._get_or_create_gem_purchase_product(gem_kind)
            else:
                product = self.env["product.product"].sudo().search([("purchase_ok", "=", True)], limit=1)

        line_vals = {
            "order_id": po.id,
            "product_id": product.id,
            "name": desc,
            "product_qty": qty,
            "product_uom_id": product.uom_id.id,
            "price_unit": price_unit,
            "date_planned": po.date_planned or fields.Datetime.now(),
            "tax_ids": [(5, 0, 0)],
        }
        was_done = po.state == "done"
        if was_done:
            po.with_company(po.company_id).sudo().button_unlock()
        self.env["purchase.order.line"].with_company(po.company_id).sudo().create(line_vals)
        if was_done:
            po.with_company(po.company_id).sudo().button_done()

        po.invalidate_recordset()
        return {
            "ok": True,
            "order": po._serialize_cockpit_po(),
            "message": f"Pieza agregada a {po.name}.",
        }
