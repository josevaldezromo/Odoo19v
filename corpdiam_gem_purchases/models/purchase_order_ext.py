from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PurchaseOrderComprasExt(models.Model):
    _inherit = "purchase.order"

    gem_commitment_date = fields.Date(string="Fecha Compromiso", index=True, tracking=True)
    gem_is_resurtido = fields.Boolean(string="Orden de Resurtido", default=False, copy=False)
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
        # Detect if this CORPDIAM PO fulfills a sale from a sister company (DIDIAMANT / BORNMINE / etc.)
        linked_other = self.env["sale.order.line"].sudo().search([
            ("gem_purchase_order_id", "=", self.id),
            ("order_id.company_id", "!=", self.company_id.id),
        ])
        ic_target_comp = linked_other[:1].order_id.company_id if linked_other else self.env["res.company"]
        ic_origin_sos = sorted({l.order_id.name for l in linked_other if l.order_id})
        ic_po = False
        ic_so = False
        if ic_target_comp:
            ic_po = self.env["purchase.order"].sudo().search([
                ("company_id", "=", ic_target_comp.id),
                ("partner_id", "=", self.company_id.partner_id.id),
                ("origin", "ilike", self.name),
                ("state", "!=", "cancel"),
            ], limit=1)
            if ic_po and "auto_purchase_order_id" in self.env["sale.order"]._fields:
                ic_so = self.env["sale.order"].sudo().search([
                    ("company_id", "=", self.company_id.id),
                    ("auto_purchase_order_id", "=", ic_po.id),
                ], limit=1)
        data["ic_target_company_id"] = ic_target_comp.id if ic_target_comp else False
        data["ic_target_company_name"] = ic_target_comp.name if ic_target_comp else ""
        data["ic_origin_sales"] = ic_origin_sos
        data["ic_sale_po_name"] = ic_po.name if ic_po else ""
        data["ic_sale_so_name"] = ic_so.name if ic_so else ""
        has_cert_alert = False
        for ln_d in (data.get("lines") or []):
            cnum = (ln_d.get("cert_number") or "").strip()
            conflict = self._find_physical_stock_cert_conflict(cnum) if cnum else False
            ln_d["cert_in_stock"] = bool(conflict)
            ln_d["cert_in_stock_folio"] = conflict["folio"] if conflict else ""
            ln_d["cert_in_stock_location"] = conflict["location"] if conflict else ""
            ln_d["cert_in_stock_company"] = conflict["company"] if conflict else ""
            if conflict:
                has_cert_alert = True
        data["has_cert_in_stock_alert"] = has_cert_alert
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
        # If Compras is operating in CORPDIAM, pull sales needing purchase from ALL group retail companies (CORPDIAM, DIDIAMANT, BORNMINE, etc.)
        if "corpdiam" in (self.env.company.name or "").lower():
            company_ids = self.env["res.company"].sudo().search([]).ids
        else:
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
                is_desk_order = getattr(so, "desk_order_type", False) == "order"
                if not tmpl.is_gem_vault_master and not is_desk_order:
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
                    "cost_usd": hold_cost_usd or round(float(getattr(lot, "gem_cost_usd", 0.0) or 0.0), 2),
                    "catalog_cost_mxn": round(float(getattr(lot, "standard_price", 0.0) or 0.0), 2),
                    "kind": kind,
                    "kind_label": {"diamond_nat": "Diamante Nat", "diamond_lab": "Diamante Lab", "gem": "Gema", "melee": "Melee", "jewelry": "Joyería"}.get(kind, kind),
                    "sourcing_tag": getattr(line, "gem_sourcing_tag", "") or "",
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
                    "cert_in_stock": bool(self._find_physical_stock_cert_conflict(lot.gem_cert_number)) if (lot and lot.gem_cert_number) else False,
                    "cert_in_stock_info": self._find_physical_stock_cert_conflict(lot.gem_cert_number) if (lot and lot.gem_cert_number) else False,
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

        # Central purchasing: when Compras is in CORPDIAM, PO to external vendor is always created in CORPDIAM even for DIDIAMANT/BORNMINE sales
        if "corpdiam" in (self.env.company.name or "").lower():
            company = self.env.company
        else:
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
                "name": f"[{sl.order_id.company_id.name} · {sl.order_id.name}] {(sl.name or sl.product_id.display_name)[:130]}",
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
                "is_combinado": bool(getattr(b, "gem_is_combinado", False)),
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
        if "corpdiam.supplier.feed.item" in self.env and "corpdiam" in (self.env.company.name or "").lower():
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


    @api.model
    def _compute_intercompany_price(self, cost_total, target_company_name, gem_kind="diamond_lab"):
        """Apply CORPDIAM inter-company pricing table:
        - DIDIAMANT CDMX (ALL): Costo Total / 0.95
        - DIDIAMANT / BORNMINE (Diamantes Lab): Costo Total / 0.95
        - DIDIAMANT / BORNMINE (Joyería Lab/Nat, Diamantes Nat, Gemas, Melees Nat/Lab): Costo Total / 0.975
        """
        c = float(cost_total or 0.0)
        cname = (target_company_name or "").strip().lower()
        gk = (gem_kind or "diamond_lab").strip().lower()
        if "cdmx" in cname:
            return round(c / 0.95, 2), "÷ 0.95 (CDMX)"
        if gk == "diamond_lab":
            return round(c / 0.95, 2), "÷ 0.95 (Diam. Lab)"
        return round(c / 0.975, 2), "÷ 0.975 (Nat/Joyería/Melee)"

    @api.model
    def action_gem_purchase_ic_sale_preview(self, po_id):
        """Return preview of inter-company sale (CORPDIAM -> DIDIAMANT/BORNMINE/CDMX) with table formulas."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        linked_other = self.env["sale.order.line"].sudo().search([
            ("gem_purchase_order_id", "=", po.id),
            ("order_id.company_id", "!=", po.company_id.id),
        ])
        if not linked_other:
            raise UserError(_("Esta OC no está vinculada a ninguna venta de otra empresa del grupo."))
        target_comp = linked_other[0].order_id.company_id
        origin_sales = sorted({l.order_id.name for l in linked_other if l.order_id})

        # Compute prorated indirect charges (Shipping / Wire Transfer) from vendor bills on this PO
        indirect_total = 0.0
        for inv in po.invoice_ids.filtered(lambda m: m.state != "cancel"):
            for il in inv.invoice_line_ids:
                nm = (il.name or "").lower()
                if any(k in nm for k in ("shipping", "wire transfer", "flete", "aduana", "indirecto")):
                    indirect_total += abs(float(il.price_subtotal or 0.0))

        po_lines = po.order_line.filtered(lambda l: not l.display_type)
        base_sum = sum(float(l.price_subtotal or 0.0) for l in po_lines) or 1.0
        n_lines = len(po_lines) or 1

        preview_lines = []
        for ln in po_lines:
            lot = ln.gem_restock_source_lot_id.sudo() if getattr(ln, "gem_restock_source_lot_id", False) else False
            gkind = (lot.gem_kind if lot and lot.gem_kind else None) or getattr(ln.product_id.product_tmpl_id, "gem_master_kind", False) or "diamond_lab"
            base_cost = float(ln.price_subtotal or 0.0)
            share = (indirect_total * (base_cost / base_sum)) if base_cost > 0 else (indirect_total / n_lines)
            cost_total = round(base_cost + share, 2)
            ic_price, formula_lbl = self._compute_intercompany_price(cost_total, target_comp.name, gkind)
            preview_lines.append({
                "line_id": ln.id,
                "product_id": ln.product_id.id,
                "lot_id": lot.id if lot else False,
                "lot_name": lot.name if lot else "",
                "description": (ln.name or ln.product_id.display_name).split("\n")[0][:120],
                "gem_kind": gkind,
                "qty": float(ln.product_qty or 1.0),
                "base_cost": round(base_cost, 2),
                "indirect_share": round(share, 2),
                "cost_total": cost_total,
                "formula_label": formula_lbl,
                "ic_price": ic_price,
            })

        return {
            "po_id": po.id,
            "po_name": po.name,
            "target_company_id": target_comp.id,
            "target_company_name": target_comp.name,
            "origin_sales": origin_sales,
            "currency_name": po.currency_id.name if po.currency_id else "USD",
            "indirect_total": round(indirect_total, 2),
            "lines": preview_lines,
        }

    @api.model
    def action_gem_purchase_execute_ic_sale(self, po_id, lines_payload=None):
        """Create & confirm inter-company PO in target_company (Vendor = CORPDIAM) -> auto-creates mirror SO in CORPDIAM,
        syncs clean anonymized lot metadata, updates Carolina's Mis Ventas stage, and notifies origin salesperson."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        linked_other = self.env["sale.order.line"].sudo().search([
            ("gem_purchase_order_id", "=", po.id),
            ("order_id.company_id", "!=", po.company_id.id),
        ])
        if not linked_other:
            raise UserError(_("Esta OC no tiene ventas vinculadas de otra empresa del grupo."))
        target_comp = linked_other[0].order_id.company_id
        origin_sos = linked_other.mapped("order_id")
        origin_names = sorted({s.name for s in origin_sos})

        # Prevent duplicate inter-company PO
        existing_ic = self.env["purchase.order"].sudo().search([
            ("company_id", "=", target_comp.id),
            ("partner_id", "=", po.company_id.partner_id.id),
            ("origin", "ilike", po.name),
            ("state", "!=", "cancel"),
        ], limit=1)
        if existing_ic:
            raise UserError(_("Ya existe la orden intercompañía %s en %s para %s.") % (existing_ic.name, target_comp.name, po.name))

        price_overrides = {int(x["line_id"]): float(x.get("ic_price") or 0.0) for x in (lines_payload or []) if x.get("line_id")}
        preview = self.action_gem_purchase_ic_sale_preview(po.id)

        ic_lines = []
        Lot = self.env["stock.lot"].sudo()
        for pl in preview["lines"]:
            unit_p = price_overrides.get(pl["line_id"], pl["ic_price"])
            qty = max(0.01, float(pl["qty"] or 1.0))
            clean_desc = pl["description"]
            ic_lines.append((0, 0, {
                "product_id": pl["product_id"],
                "name": clean_desc,
                "product_qty": qty,
                "price_unit": round(unit_p / qty, 2) if qty else unit_p,
                "tax_ids": [(5, 0, 0)],
            }))
            # Sync clean anonymized lot metadata into target_company (ZERO external supplier names)
            if pl.get("lot_id"):
                src_lot = Lot.browse(pl["lot_id"])
                if src_lot.exists():
                    dst_lot = Lot.search([
                        ("name", "=", src_lot.name),
                        ("product_id", "=", src_lot.product_id.id),
                        ("company_id", "=", target_comp.id),
                    ], limit=1)
                    if not dst_lot:
                        copy_vals = {
                            "name": src_lot.name,
                            "product_id": src_lot.product_id.id,
                            "company_id": target_comp.id,
                        }
                        for fname in (
                            "gem_kind", "gem_shape", "gem_carat", "gem_color", "gem_clarity",
                            "gem_cut", "gem_polish", "gem_symmetry", "gem_fluorescence",
                            "gem_lab", "gem_cert_number", "gem_length_mm", "gem_width_mm",
                            "gem_depth_mm", "gem_table_pct", "gem_depth_pct", "gem_photo",
                        ):
                            if fname in Lot._fields and src_lot[fname]:
                                copy_vals[fname] = src_lot[fname]
                        if "gem_supplier_name" in Lot._fields:
                            copy_vals["gem_supplier_name"] = po.company_id.name
                        Lot.with_company(target_comp).create(copy_vals)

        ic_po = self.env["purchase.order"].with_company(target_comp).sudo().create({
            "partner_id": po.company_id.partner_id.id,
            "company_id": target_comp.id,
            "currency_id": po.currency_id.id,
            "origin": f"{po.name} ({', '.join(origin_names)})",
            "order_line": ic_lines,
        })
        ic_po.with_company(target_comp).sudo().button_confirm()

        mirror_so = self.env["sale.order"].sudo().search([
            ("company_id", "=", po.company_id.id),
            ("auto_purchase_order_id", "=", ic_po.id),
        ], limit=1)

        # Full compatibility with Carolina's "Mis ventas" (corpdiam_sales_desk)
        for so in origin_sos:
            if "desk_purchase_order_id" in so._fields and not so.desk_purchase_order_id:
                so.sudo().write({"desk_purchase_order_id": ic_po.id})
            if hasattr(so, "_desk_sync_stage"):
                try:
                    so.sudo()._desk_sync_stage()
                except Exception:
                    pass

        # Notify origin salespersons
        if "corpdiam.notification" in self.env:
            Notif = self.env["corpdiam.notification"]
            for so in origin_sos:
                Notif.notify_users(
                    so.user_id,
                    title=f"Pieza lista para {target_comp.name} ({so.name})",
                    body=f"CORPDIAM generó la venta intercompañía ({mirror_so.name if mirror_so else ic_po.name}) para tu venta {so.name}. Recepción lista en {target_comp.name}.",
                    category="logistics",
                    level="success",
                    icon="fa-exchange",
                    res_model="sale.order",
                    res_id=so.id,
                    company=so.company_id,
                )

        return {
            "ok": True,
            "ic_po_id": ic_po.id,
            "ic_po_name": ic_po.name,
            "mirror_so_name": mirror_so.name if mirror_so else "",
            "message": f"Compra-venta intercompañía creada: OC {ic_po.name} ({target_comp.name}) ↔ Venta {mirror_so.name if mirror_so else 'espejo'} ({po.company_id.name}).",
        }

    @api.model
    def action_gem_set_sourcing_tag(self, sale_line_id, tag=""):
        """Set or clear internal Sourcing tag on a Buzón de Compra sale order line."""
        sol = self.env["sale.order.line"].sudo().browse(int(sale_line_id or 0))
        if not sol.exists():
            return {"ok": False}
        valid = {"", "production", "loan", "urgent", "show", "waiting_vendor"}
        val = tag if tag in valid else ""
        sol.write({"gem_sourcing_tag": val or False})
        return {"ok": True, "sale_line_id": sol.id, "sourcing_tag": val}

    def _notify_salespeople_po_change(self, po, title, body):
        """Notify all salespeople linked to a Purchase Order about edits/splits/deletions."""
        if "corpdiam.notification" not in self.env or not po:
            return
        sols = self.env["sale.order.line"].sudo().search([("gem_purchase_order_id", "=", po.id)])
        users = sols.mapped("order_id.user_id").filtered(lambda u: u.active and not u.share)
        if users:
            self.env["corpdiam.notification"].sudo().notify_users(
                users,
                title=title,
                body=body,
                category="sales",
                level="info",
                action_tag="corpdiam_gem_vault.gem_catalog_action",
                res_model="purchase.order",
                res_id=po.id,
            )

    @api.model
    def action_gem_purchase_revert_to_draft(self, po_id):
        """Revert a PO from ordered / in_production back to Requisición (draft) keeping the exact folio.
        Strictly blocked if the PO already has any non-cancelled vendor bill or is in invoiced+ stage.
        """
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        active_bills = po.invoice_ids.filtered(lambda m: m.state != "cancel")
        if active_bills or (po.gem_purchase_stage or "") in ("invoiced", "shipped", "in_transit", "customs", "lpe", "received"):
            raise UserError(_("No se puede modificar esta OC porque ya se encuentra en estado de Facturación o superior."))
        # Cancel open pickings if any, cancel PO and reset to draft conserving name
        for pk in po.picking_ids.filtered(lambda p: p.state not in ("done", "cancel")):
            pk.sudo().action_cancel()
        if po.state not in ("draft", "cancel"):
            po.sudo().button_cancel()
        if po.state == "cancel":
            po.sudo().button_draft()
        po.sudo().write({"gem_purchase_stage": "requested"})
        po.sudo().message_post(body=_("↩️ Orden revertida a Requisición (borrador) para modificación desde Pipeline."))
        self._notify_salespeople_po_change(
            po,
            title=f"Orden en revisión · {po.name}",
            body=f"Compras regresó la orden {po.name} a Requisición para ajustar piezas o proveedor.",
        )
        return {"ok": True, "po": po._serialize_cockpit_po()}

    @api.model
    def action_gem_purchase_delete_line(self, po_id, line_id):
        """Delete a product line from a PO while in Requisición/draft and notify linked salesperson."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        if (po.gem_purchase_stage or "pending") not in ("pending", "requested") or po.state not in ("draft", "sent"):
            raise UserError(_("Solo se pueden eliminar productos cuando la OC está en Requisición (borrador). Usa 'Modificar Orden de Compra' primero."))
        line = po.order_line.filtered(lambda l: l.id == int(line_id or 0))[:1]
        if not line:
            raise UserError(_("Línea de producto no encontrada en esta OC."))
        if len(po.order_line) <= 1:
            raise UserError(_("La OC debe conservar al menos 1 producto (si ya no procede, cancela la OC)."))
        desc = (line.name or line.product_id.display_name or "").split("\n")[0][:90]
        # Unlink any sale.order.line pointing to this lot on this PO and notify its salesperson
        import re as _re
        lot_rec = (line.gem_lot_id if hasattr(line, "gem_lot_id") and line.gem_lot_id else False) or (line.gem_restock_source_lot_id if hasattr(line, "gem_restock_source_lot_id") and line.gem_restock_source_lot_id else False)
        if not lot_rec and line.name:
            _mf = _re.search(r"Folio[:\s]+([A-Za-z0-9_\-]+)", line.name or "")
            if _mf:
                lot_rec = self.env["stock.lot"].sudo().search([("name", "=", _mf.group(1))], limit=1)
        lot_id = lot_rec.id if lot_rec else False
        sol_dom = [("gem_purchase_order_id", "=", po.id)]
        if lot_id:
            sol_dom.append(("gem_lot_id", "=", lot_id))
        sols = self.env["sale.order.line"].sudo().search(sol_dom)
        users = sols.mapped("order_id.user_id").filtered(lambda u: u.active and not u.share)
        if sols:
            sols.write({"gem_purchase_order_id": False})
        line.sudo().unlink()
        po.sudo().message_post(body=_("🗑️ Producto eliminado en Requisición: %s") % desc)
        if users and "corpdiam.notification" in self.env:
            self.env["corpdiam.notification"].sudo().notify_users(
                users,
                title=f"Cambio en tu solicitud · {po.name}",
                body=f"Compras eliminó de la requisición {po.name} la pieza: {desc}.",
                category="sales",
                level="warning",
                action_tag="corpdiam_gem_vault.gem_catalog_action",
                res_model="purchase.order",
                res_id=po.id,
            )
        return {"ok": True, "po": po._serialize_cockpit_po()}


    @api.model
    def action_gem_purchase_move_targets(self, po_id):
        """Return all other draft/requisition POs in active companies that can receive moved lines."""
        cids = self.env.companies.ids or [self.env.company.id]
        pos = self.sudo().search([
            ("id", "!=", int(po_id or 0)),
            ("company_id", "in", cids),
            ("state", "in", ("draft", "sent")),
            ("gem_purchase_stage", "in", ("pending", "requested")),
        ], order="id desc", limit=60)
        return [
            {
                "id": p.id,
                "name": p.name,
                "vendor_name": p.partner_id.name if p.partner_id else "Sin proveedor",
                "stage_label": "Requisición" if p.gem_purchase_stage == "requested" else "Pendiente",
            }
            for p in pos
        ]

    @api.model
    def action_gem_purchase_move_lines(self, po_id, line_ids, mode="new", target_po_id=False):
        """Move selected PO lines directly inside the Pipeline either to a new PO ('new') or an existing draft/requisition PO ('existing')."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra origen no encontrada."))
        if (po.gem_purchase_stage or "pending") not in ("pending", "requested") or po.state not in ("draft", "sent"):
            raise UserError(_("Para separar o mover piezas, la OC debe estar en Requisición (borrador). Usa 'Modificar Orden de Compra' primero."))
        lids = [int(x) for x in (line_ids or [])]
        lines = po.order_line.filtered(lambda l: l.id in lids)
        if not lines:
            raise UserError(_("Selecciona al menos una pieza para mover."))
        if len(lines) >= len(po.order_line):
            raise UserError(_("No puedes mover todas las piezas; deja al menos 1 en la OC actual."))

        if mode == "existing":
            target_po = self.sudo().browse(int(target_po_id or 0))
            if not target_po.exists() or target_po.id == po.id:
                raise UserError(_("Selecciona una orden de compra destino válida."))
            if (target_po.gem_purchase_stage or "pending") not in ("pending", "requested") or target_po.state not in ("draft", "sent"):
                raise UserError(_("La OC destino debe estar en Requisición (borrador)."))
        else:
            target_po = self.sudo().create({
                "partner_id": po.partner_id.id,
                "company_id": po.company_id.id,
                "currency_id": po.currency_id.id,
                "origin": po.origin or po.name,
                "gem_purchase_stage": "requested",
                "gem_is_requisition": True,
                "note": f"Separada desde {po.name}",
            })

        moved_descs = []
        notified_users = self.env["res.users"]
        import re as _re
        for ln in lines:
            lot = (ln.gem_lot_id if hasattr(ln, "gem_lot_id") and ln.gem_lot_id else False) or (ln.gem_restock_source_lot_id if hasattr(ln, "gem_restock_source_lot_id") and ln.gem_restock_source_lot_id else False)
            if not lot and ln.name:
                _mf = _re.search(r"Folio[:\s]+([A-Za-z0-9_\-]+)", ln.name or "")
                if _mf:
                    lot = self.env["stock.lot"].sudo().search([("name", "=", _mf.group(1))], limit=1)
            vals = {
                "order_id": target_po.id,
                "product_id": ln.product_id.id,
                "name": ln.name,
                "product_qty": ln.product_qty,
                "product_uom_id": ln.product_uom_id.id,
                "price_unit": ln.price_unit,
                "date_planned": ln.date_planned or fields.Datetime.now(),
                "tax_ids": [(5, 0, 0)],
            }
            if lot and "gem_lot_id" in self.env["purchase.order.line"]._fields:
                vals["gem_lot_id"] = lot.id
            if hasattr(ln, "gem_restock_source_lot_id") and ln.gem_restock_source_lot_id:
                vals["gem_restock_source_lot_id"] = ln.gem_restock_source_lot_id.id
            self.env["purchase.order.line"].sudo().create(vals)
            moved_descs.append((ln.name or ln.product_id.display_name or "").split("\n")[0][:70])
            if lot:
                sols = self.env["sale.order.line"].sudo().search([
                    ("gem_purchase_order_id", "=", po.id),
                    ("gem_lot_id", "=", lot.id),
                ])
                if sols:
                    sols.write({"gem_purchase_order_id": target_po.id})
                    notified_users |= sols.mapped("order_id.user_id").filtered(lambda u: u.active and not u.share)
            ln.sudo().unlink()

        summary = "; ".join(moved_descs[:5])
        po.sudo().message_post(body=_("✂️ %s pieza(s) movida(s) a %s: %s") % (len(moved_descs), target_po.name, summary))
        target_po.sudo().message_post(body=_("📥 %s pieza(s) recibida(s) desde %s: %s") % (len(moved_descs), po.name, summary))
        if not notified_users:
            fallback_sols = self.env["sale.order.line"].sudo().search([("gem_purchase_order_id", "=", po.id)])
            notified_users |= fallback_sols.mapped("order_id.user_id").filtered(lambda u: u.active and not u.share)
        if notified_users and "corpdiam.notification" in self.env:
            self.env["corpdiam.notification"].sudo().notify_users(
                notified_users,
                title=f"Tu pedido se separó en {target_po.name}",
                body=f"Compras movió {len(moved_descs)} pieza(s) de {po.name} hacia {target_po.name} para su seguimiento independiente: {summary}.",
                category="sales",
                level="info",
                action_tag="corpdiam_gem_vault.gem_catalog_action",
                res_model="purchase.order",
                res_id=target_po.id,
            )
        return {"ok": True, "source_po": po._serialize_cockpit_po(), "target_po_id": target_po.id, "target_po_name": target_po.name}

    @api.model
    def action_gem_purchase_resurtido_list(self):
        """Return Resurtido Purchase Orders (for sold product restock)."""
        cids = self.env.companies.ids or [self.env.company.id]
        pos = self.sudo().search(
            [("company_id", "in", cids), ("gem_is_resurtido", "=", True), ("state", "!=", "cancel")],
            order="id desc",
            limit=60,
        )
        return [p._serialize_cockpit_po() for p in pos]

    @api.model
    def action_gem_purchase_create_resurtido(self, vendor_id, items_text="", currency_code="USD"):
        """Create a new Resurtido PO tagged 'Resurtido' (for sold products)."""
        vendor = self.env["res.partner"].sudo().browse(int(vendor_id or 0))
        if not vendor.exists():
            raise UserError(_("Selecciona un proveedor para la orden de Resurtido."))
        cur = self.env["res.currency"].sudo().search([("name", "=", (currency_code or "USD").upper())], limit=1) or self.env.company.currency_id
        prod = self.env["product.product"].sudo().search([("default_code", "=", "VAULT-DIAM-LAB")], limit=1) or self.env["product.product"].sudo().search([("type", "=", "consu")], limit=1)
        raw_lines = [ln.strip() for ln in (items_text or "").splitlines() if ln.strip()]
        if not raw_lines:
            raw_lines = ["Pieza de resurtido (actualizar en Excel)"]
        po = self.sudo().create({
            "partner_id": vendor.id,
            "company_id": self.env.company.id,
            "currency_id": cur.id,
            "gem_is_resurtido": True,
            "gem_is_requisition": True,
            "gem_purchase_stage": "requested",
            "origin": "RESURTIDO",
            "note": "Orden de Resurtido (producto ya vendido)",
        })
        for desc in raw_lines:
            self.env["purchase.order.line"].sudo().create({
                "order_id": po.id,
                "product_id": prod.id,
                "name": desc,
                "product_qty": 1.0,
                "product_uom_id": prod.uom_id.id,
                "price_unit": 0.0,
                "date_planned": fields.Datetime.now(),
                "tax_ids": [(5, 0, 0)],
            })
        return {"ok": True, "po_id": po.id, "po_name": po.name}

    @api.model
    def action_gem_purchase_resurtido_export_csv(self, po_id):
        """Export a Resurtido PO in Odoo-ready CSV/Excel format so Compras can fill certs & costs massively."""
        import csv, io
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de resurtido no encontrada."))
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["line_id", "po_folio", "descripcion", "certificado", "costo_unitario", "cantidad"])
        for ln in po.order_line:
            lot = ln.gem_lot_id if hasattr(ln, "gem_lot_id") else False
            cert = (lot.gem_cert_number or "") if lot else ""
            writer.writerow([ln.id, po.name, (ln.name or "").replace("\n", " "), cert, ln.price_unit or 0.0, ln.product_qty or 1.0])
        return {"ok": True, "filename": f"Resurtido_{po.name}.csv", "csv_text": buf.getvalue()}

    @api.model
    def action_gem_purchase_resurtido_import_csv(self, po_id, csv_text):
        """Re-import updated Resurtido CSV onto the SAME PO folio, updating costs & certificates massively."""
        import csv, io
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de resurtido no encontrada."))
        if not (csv_text or "").strip():
            raise UserError(_("El archivo CSV está vacío."))
        reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
        updated = 0
        for row in reader:
            lid = int(row.get("line_id") or 0)
            ln = po.order_line.filtered(lambda l: l.id == lid)[:1]
            if not ln:
                continue
            vals = {}
            if row.get("costo_unitario") not in (None, ""):
                vals["price_unit"] = float(str(row["costo_unitario"]).replace(",", "").strip() or 0.0)
            if row.get("cantidad") not in (None, ""):
                q = float(str(row["cantidad"]).replace(",", "").strip() or 1.0)
                if q > 0:
                    vals["product_qty"] = q
            cert = (row.get("certificado") or "").strip()
            desc = (row.get("descripcion") or "").strip()
            if cert and cert not in (desc or ln.name or ""):
                vals["name"] = f"{desc or ln.name} · Cert: {cert}"
            elif desc:
                vals["name"] = desc
            if vals:
                ln.sudo().write(vals)
            if cert and hasattr(ln, "gem_lot_id") and ln.gem_lot_id:
                ln.gem_lot_id.sudo().write({"gem_cert_number": cert})
            updated += 1
        po.sudo().message_post(body=_("📥 Excel/CSV de Resurtido importado sobre %s: %s línea(s) actualizadas.") % (po.name, updated))
        return {"ok": True, "updated": updated, "po": po._serialize_cockpit_po()}


class AccountMoveCombinado(models.Model):
    _inherit = "account.move"

    gem_is_combinado = fields.Boolean(string="Factura Combinada (Vault + Odoo)", default=False, copy=False)
