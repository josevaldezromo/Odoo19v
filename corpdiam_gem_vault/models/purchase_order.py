from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.exceptions import UserError

GEM_PURCHASE_STAGES = [
    ("pending", "Pendiente de Compras"),
    ("requested", "Requisición"),
    ("sourcing", "Proceso de Compra"),
    ("production", "En Producción"),
    ("invoiced", "Facturado"),
    ("shipped", "Enviado"),
    ("in_transit", "En Tránsito"),
    ("customs", "Aduana"),
    ("lpe", "En Camino a Oficina"),
    ("received", "Recibida"),
]

STAGE_ORDER = [s[0] for s in GEM_PURCHASE_STAGES]

STAGE_DATE_FIELD = {
    "requested": "gem_date_requested",
    "sourcing": "gem_date_sourcing",
    "production": "gem_date_production",
    "invoiced": "gem_date_invoiced",
    "shipped": "gem_date_shipped",
    "in_transit": "gem_date_transit",
    "customs": "gem_date_customs",
    "lpe": "gem_date_lpe",
    "received": "gem_date_received",
}


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    gem_purchase_stage = fields.Selection(
        GEM_PURCHASE_STAGES,
        string="Sub-estatus Compras",
        default="pending",
        index=True,
        tracking=True,
        copy=False,
    )
    gem_prev_stage = fields.Char(string="Etapa Anterior (Undo)", copy=False)
    gem_shipment_ids = fields.Many2many(
        "corpdiam.gem.shipment",
        "corpdiam_gem_shipment_po_rel",
        "po_id",
        "shipment_id",
        string="Guías de Tráfico",
    )
    gem_date_requested = fields.Datetime(string="Fecha Requisición", copy=False)
    gem_date_sourcing = fields.Datetime(string="Fecha Proceso Compra", copy=False)
    gem_date_production = fields.Datetime(string="Fecha Producción", copy=False)
    gem_date_invoiced = fields.Datetime(string="Fecha Facturado", copy=False)
    gem_date_shipped = fields.Datetime(string="Fecha Enviado", copy=False)
    gem_date_transit = fields.Datetime(string="Fecha Tránsito", copy=False)
    gem_date_customs = fields.Datetime(string="Fecha Aduana", copy=False)
    gem_date_lpe = fields.Datetime(string="Fecha LPE", copy=False)
    gem_date_received = fields.Datetime(string="Fecha Recibida", copy=False)

    @api.model
    def search_restock_vendors(self, query=""):
        """Search suppliers for the Catalog Restock modal."""
        domain = [("supplier_rank", ">", 0)]
        q = (query or "").strip()
        if q:
            domain += ["|", ("name", "ilike", q), ("email", "ilike", q)]
        partners = self.env["res.partner"].sudo().search(domain, order="name asc", limit=25)
        if not partners and not q:
            partners = self.env["res.partner"].sudo().search([("is_company", "=", True)], order="name asc", limit=25)
        return [{"id": p.id, "name": p.name, "email": p.email or ""} for p in partners]

    @api.model
    def action_request_restock_from_lot(self, lot_id, vendor_id, qty=1.0, price_unit=0.0, note=""):
        """Create a Purchase RFQ linked to a source stock.lot so receipt inherits ficha/media automatically."""
        if not lot_id or not vendor_id:
            raise UserError(_("Selecciona una pieza modelo y un proveedor para solicitar el resurtido."))
        lot = self.env["stock.lot"].sudo().browse(int(lot_id))
        if not lot.exists() or not lot.is_gem_vault:
            raise UserError(_("La pieza seleccionada no es válida para resurtido."))
        vendor = self.env["res.partner"].sudo().browse(int(vendor_id))
        if not vendor.exists():
            raise UserError(_("El proveedor seleccionado no existe."))

        qty_val = float(qty or 1.0)
        if qty_val <= 0:
            raise UserError(_("La cantidad a resurtir debe ser mayor a 0."))

        has_cert = bool((lot.gem_cert_number or "").strip())
        prefix = "Reposición similar a" if has_cert else "Resurtido de"
        desc_parts = [f"{prefix} {lot.name}"]
        if lot.gem_shape or lot.gem_subfamily:
            desc_parts.append(lot.gem_shape or lot.gem_subfamily)
        if lot.gem_carat:
            desc_parts.append(f"{lot.gem_carat:.2f}ct")
        if lot.gem_color:
            desc_parts.append(lot.gem_color)
        if lot.gem_clarity:
            desc_parts.append(lot.gem_clarity)
        if lot.gem_lab and lot.gem_lab != "NONE":
            desc_parts.append(lot.gem_lab)
        if lot.gem_metal:
            desc_parts.append(lot.gem_metal)
        if lot.gem_ring_size:
            desc_parts.append(f"Talla {lot.gem_ring_size}")
        line_desc = " · ".join(desc_parts)
        if note and note.strip():
            line_desc = f"{line_desc}\nNota: {note.strip()}"

        unit_cost = float(price_unit) if price_unit not in (None, "", False) and float(price_unit) > 0 else (lot.standard_price or 0.0)
        company = lot.company_id or self.env.company
        po = self.sudo().with_company(company).create({
            "partner_id": vendor.id,
            "company_id": company.id,
            "origin": f"Resurtido {lot.name}",
            "gem_purchase_stage": "pending",
            "order_line": [(0, 0, {
                "product_id": lot.product_id.id,
                "name": line_desc,
                "product_qty": qty_val,
                "price_unit": unit_cost,
                "date_planned": fields.Datetime.now(),
                "gem_restock_source_lot_id": lot.id,
            })],
        })
        po.message_post(
            body=_("♻️ <b>Solicitud de Resurtido</b> generada desde pieza modelo <b>%s</b> por %s.%s")
            % (lot.name, self.env.user.name, f"<br/>Nota: {note.strip()}" if note and note.strip() else "")
        )
        lot.message_post(
            body=_("♻️ Solicitud de Resurtido enviada a Compras: <b>%s</b> (Proveedor: %s · Cant: %.2f).")
            % (po.name, vendor.name, qty_val)
        )
        return {
            "po_id": po.id,
            "po_name": po.name,
            "source_lot_name": lot.name,
            "vendor_name": vendor.name,
        }

    def _get_next_gem_stage(self):
        self.ensure_one()
        cur = self.gem_purchase_stage or "pending"
        if cur not in STAGE_ORDER:
            return "sourcing"
        idx = STAGE_ORDER.index(cur)
        if idx + 1 < len(STAGE_ORDER):
            return STAGE_ORDER[idx + 1]
        return cur

    def _is_jewelry_or_melee_po(self):
        self.ensure_one()
        kinds = set(self.order_line.mapped("product_id.product_tmpl_id.gem_master_kind"))
        return bool(kinds & {"jewelry", "melee"})

    def _build_gem_timeline(self):
        self.ensure_one()
        cur = self.gem_purchase_stage or "pending"
        cur_idx = STAGE_ORDER.index(cur) if cur in STAGE_ORDER else 0
        timeline = []
        for idx, (code, label) in enumerate(GEM_PURCHASE_STAGES):
            dt_field = STAGE_DATE_FIELD.get(code)
            dt_val = self[dt_field] if dt_field else (self.create_date if code == "pending" else False)
            is_future = idx > cur_idx
            has_dt = bool(dt_val) and not is_future
            timeline.append({
                "code": code,
                "label": label,
                "reached": (idx <= cur_idx) and (has_dt or idx == cur_idx),
                "skipped": (idx < cur_idx) and not has_dt,
                "current": idx == cur_idx,
                "date": fields.Datetime.to_string(dt_val)[:16] if (dt_val and not is_future) else "",
            })
        return timeline

    def _serialize_cockpit_po_lines(self):
        self.ensure_one()
        import re
        SaleLine = self.env["sale.order.line"].sudo()
        linked_sols = SaleLine.search([("gem_purchase_order_id", "=", self.id)])
        sol_by_lot_name = {}
        for sl in linked_sols:
            if sl.gem_lot_id:
                sol_by_lot_name[sl.gem_lot_id.name] = sl.gem_lot_id
        res = []
        for l in self.order_line.filtered(lambda x: not x.display_type):
            lot = l.gem_restock_source_lot_id.sudo() if l.gem_restock_source_lot_id else False
            full_text = (l.name or "").strip()
            if not lot and sol_by_lot_name:
                for lname, lrec in sol_by_lot_name.items():
                    if lname and lname in full_text:
                        lot = lrec.sudo()
                        break
            if not lot and full_text:
                m_fol = re.search(r"Folio[:\s]+([A-Za-z0-9_\-]+)", full_text)
                if m_fol:
                    lot = self.env["stock.lot"].sudo().search([("name", "=", m_fol.group(1))], limit=1)
            specs_parts = []
            cert_num = ""
            lab_lbl = ""
            lot_name = ""
            gem_kind = ""
            if lot:
                lot_name = lot.name or ""
                gem_kind = lot.gem_kind or ""
                if lot.gem_shape:
                    specs_parts.append(str(lot.gem_shape))
                if lot.gem_carat:
                    specs_parts.append(f"{lot.gem_carat:.2f}ct")
                if lot.gem_color:
                    specs_parts.append(str(lot.gem_color))
                if lot.gem_clarity:
                    specs_parts.append(str(lot.gem_clarity))
                if lot.gem_cut:
                    specs_parts.append(f"Cut {lot.gem_cut}")
                if lot.gem_lab:
                    lab_lbl = str(lot.gem_lab).upper()
                if lot.gem_cert_number:
                    cert_num = str(lot.gem_cert_number)
            else:
                m_cert = re.search(r"Cert(?:ificado)?[:\s#]+([A-Za-z0-9\-\s]+?)(?:\s*·|\n|$)", full_text)
                if m_cert:
                    cert_num = m_cert.group(1).strip()
            text_lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
            extra_desc = " · ".join(text_lines[1:]) if len(text_lines) > 1 else ""
            res.append({
                "id": l.id,
                "product_name": l.product_id.display_name if l.product_id else "",
                "name": text_lines[0][:110] if text_lines else "",
                "full_desc": extra_desc[:220],
                "lot_id": lot.id if lot else False,
                "lot_name": lot_name,
                "gem_kind": gem_kind,
                "specs": " · ".join(specs_parts),
                "lab": lab_lbl,
                "cert_number": cert_num,
                "qty": l.product_qty,
                "uom": l.product_uom_id.name if l.product_uom_id else "",
                "price_unit": l.price_unit,
                "subtotal": l.price_subtotal,
                "currency_name": self.currency_id.name if self.currency_id else "USD",
                "gem_line_status": getattr(l, "gem_line_status", "normal") or "normal",
                "gem_line_status_label": dict(l._fields["gem_line_status"].selection).get(getattr(l, "gem_line_status", "normal") or "normal", "Sigue OC") if "gem_line_status" in l._fields else "Sigue OC",
                "gem_line_prod_eta": getattr(l, "gem_line_prod_eta", "") or "",
            })
        return res

    def _serialize_cockpit_po(self):
        self.ensure_one()
        stage_labels = dict(GEM_PURCHASE_STAGES)
        po_state_labels = dict(self._fields["state"].selection)
        cur_stage = self.gem_purchase_stage or "pending"
        next_stage = self._get_next_gem_stage()

        bills = self.invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state != "cancel")
        paid_bills = bills.filtered(lambda m: m.payment_state in ("paid", "in_payment"))
        if not bills:
            bill_status = "none"
            bill_label = "Sin factura"
        elif len(paid_bills) == len(bills):
            bill_status = "paid"
            bill_label = "Pagada"
        else:
            bill_status = "open"
            bill_label = "Pendiente pago"

        shipments = self.gem_shipment_ids.filtered(lambda s: s.state != "cancel")
        eta_dates = [s.eta_monterrey for s in shipments if s.eta_monterrey]
        eta_str = min(eta_dates).isoformat() if eta_dates else (self.date_planned.date().isoformat() if self.date_planned else "")

        pickings = self.picking_ids.filtered(lambda p: p.state != "cancel")
        if pickings and all(p.state == "done" for p in pickings):
            picking_status = "done"
        elif pickings:
            picking_status = "pending"
        else:
            picking_status = "none"

        return {
            "id": self.id,
            "name": self.name,
            "partner_id": self.partner_id.id if self.partner_id else False,
            "partner_name": self.partner_id.display_name if self.partner_id else "Sin proveedor",
            "state": self.state,
            "state_label": po_state_labels.get(self.state, self.state),
            "gem_stage": cur_stage,
            "gem_stage_label": stage_labels.get(cur_stage, cur_stage),
            "next_stage": next_stage if next_stage != cur_stage else "",
            "next_stage_label": stage_labels.get(next_stage, "") if next_stage != cur_stage else "",
            "amount_total": round(self.amount_total, 2),
            "currency_symbol": self.currency_id.symbol or "$",
            "currency_name": self.currency_id.name or "MXN",
            "date_order": self.date_order.strftime("%Y-%m-%d") if self.date_order else "",
            "eta_monterrey": eta_str,
            "origin": self.origin or "",
            "partner_ref": self.partner_ref or "",
            "bill_count": len(bills),
            "bill_status": bill_status,
            "bill_label": bill_label,
            "shipment_names": [s.name for s in shipments],
            "shipment_count": len(shipments),
            "picking_status": picking_status,
            "is_jewelry_or_melee": self._is_jewelry_or_melee_po(),
            "company_name": self.company_id.name if self.company_id else "",
            "currency_id": self.currency_id.id if self.currency_id else False,
            "finance_missing_sos": (
                self._get_missing_finance_authorizations().mapped("name")
                if hasattr(self, "_get_missing_finance_authorizations") and self.state in ("draft", "sent", "to approve")
                else []
            ),
            "lines": self._serialize_cockpit_po_lines(),
            "timeline": self._build_gem_timeline(),
        }

    @api.model
    def action_gem_purchase_search_vendors(self, query=""):
        domain = [("active", "=", True)]
        q = (query or "").strip()
        if q:
            domain += ["|", "|", ("name", "ilike", q), ("email", "ilike", q), ("phone", "ilike", q)]
        partners = self.env["res.partner"].search(domain, order="supplier_rank desc, name asc", limit=15)
        return [{"id": p.id, "name": p.display_name, "email": p.email or "", "phone": p.phone or ""} for p in partners]

    @api.model
    def action_gem_purchase_cockpit_data(self, filters=None):
        """Return Purchase Cockpit pipeline, stage counts, KPIs, vendor scorecards, and active shipments."""
        filters = filters or {}
        company_ids = self.env.companies.ids
        base_domain = [
            ("company_id", "in", company_ids),
            ("state", "!=", "cancel"),
        ]
        all_pos = self.search(base_domain, order="id desc", limit=250)

        stage_counts = {code: 0 for code, _ in GEM_PURCHASE_STAGES}
        for po in all_pos:
            st = po.gem_purchase_stage or "pending"
            if st in stage_counts:
                stage_counts[st] += 1

        # Apply UI filters
        filtered = all_pos
        stage_f = (filters.get("stage") or "active").strip()
        if stage_f == "active":
            filtered = filtered.filtered(lambda p: (p.gem_purchase_stage or "pending") != "received")
        elif stage_f and stage_f != "all":
            filtered = filtered.filtered(lambda p: (p.gem_purchase_stage or "pending") == stage_f)

        vendor_id = filters.get("vendor_id")
        if vendor_id:
            try:
                vid = int(vendor_id)
                filtered = filtered.filtered(lambda p: p.partner_id.id == vid)
            except (TypeError, ValueError):
                pass

        if filters.get("only_no_shipment"):
            filtered = filtered.filtered(lambda p: not p.gem_shipment_ids.filtered(lambda s: s.state != "cancel"))

        if filters.get("only_unpaid_bill"):
            filtered = filtered.filtered(
                lambda p: any(
                    m.move_type == "in_invoice" and m.state != "cancel" and m.payment_state not in ("paid", "in_payment")
                    for m in p.invoice_ids
                )
            )

        q = (filters.get("search") or "").strip().lower()
        if q:
            filtered = filtered.filtered(
                lambda p: q in (p.name or "").lower()
                or q in (p.partner_id.display_name or "").lower()
                or q in (p.origin or "").lower()
                or q in (p.partner_ref or "").lower()
                or any(q in (l.name or "").lower() for l in p.order_line)
            )

        orders_data = [po._serialize_cockpit_po() for po in filtered[:120]]

        # Vendor Scorecards
        vendor_map = {}
        for po in all_pos:
            if not po.partner_id:
                continue
            vid = po.partner_id.id
            if vid not in vendor_map:
                vendor_map[vid] = {
                    "id": vid,
                    "name": po.partner_id.display_name,
                    "email": po.partner_id.email or "",
                    "phone": po.partner_id.phone or "",
                    "total_orders": 0,
                    "active_orders": 0,
                    "total_amount": 0.0,
                    "bill_count": 0,
                    "unpaid_bills": 0,
                }
            vm = vendor_map[vid]
            vm["total_orders"] += 1
            if (po.gem_purchase_stage or "pending") != "received":
                vm["active_orders"] += 1
            vm["total_amount"] = round(vm["total_amount"] + (po.amount_total or 0.0), 2)
            bills = po.invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state != "cancel")
            vm["bill_count"] += len(bills)
            vm["unpaid_bills"] += len(bills.filtered(lambda m: m.payment_state not in ("paid", "in_payment")))

        vendors_list = sorted(vendor_map.values(), key=lambda x: x["total_amount"], reverse=True)

        # Active shipments for 1-click grouping
        shipments = self.env["corpdiam.gem.shipment"].search([
            ("state", "in", ("draft", "in_transit", "customs", "lpe")),
            ("company_id", "in", company_ids),
        ], order="id desc", limit=25)
        ship_list = [
            {
                "id": s.id,
                "name": s.name,
                "tracking_number": s.tracking_number or "",
                "carrier": s.carrier,
                "eta_monterrey": s.eta_monterrey.isoformat() if s.eta_monterrey else "",
                "po_count": s.po_count,
                "lot_count": s.lot_count,
            }
            for s in shipments
        ]

        active_pos = all_pos.filtered(lambda p: (p.gem_purchase_stage or "pending") != "received")
        in_transit_pos = all_pos.filtered(lambda p: (p.gem_purchase_stage or "pending") in ("shipped", "in_transit", "customs", "lpe"))
        kpis = {
            "active_count": len(active_pos),
            "pending_count": stage_counts["pending"] + stage_counts["sourcing"],
            "in_transit_count": len(in_transit_pos),
            "total_active_amount": round(sum(p.amount_total for p in active_pos), 2),
            "unpaid_bills_count": sum(v["unpaid_bills"] for v in vendors_list),
        }

        return {
            "orders": orders_data,
            "stages": [{"code": c, "label": l, "count": stage_counts[c]} for c, l in GEM_PURCHASE_STAGES],
            "kpis": kpis,
            "vendors": vendors_list,
            "all_vendors": [
                {"id": p.id, "name": p.display_name}
                for p in self.env["res.partner"].sudo().search(
                    ["|", "|", ("supplier_rank", ">", 0), ("is_company", "=", True), ("id", "in", all_pos.mapped("partner_id").ids)],
                    order="name asc", limit=250
                )
            ],
            "shipments": ship_list,
            "active_company_name": self.env.company.name,
            "can_view_api_providers": "corpdiam" in (self.env.company.name or "").lower(),
        }

    def _find_linked_sales_orders(self):
        """Find all linked sale.order records across all group companies (direct, Mis Ventas, cart request, or [S00xxx] reference)."""
        import re
        self.ensure_one()
        SO = self.env["sale.order"].sudo()
        linked = SO.browse()
        linked |= self.env["sale.order.line"].sudo().search([("gem_purchase_order_id", "=", self.id)]).mapped("order_id")
        if "corpdiam.gem.cart.request" in self.env:
            linked |= self.env["corpdiam.gem.cart.request"].sudo().search([("purchase_order_id", "=", self.id)]).mapped("sale_order_id")
        if "desk_purchase_order_id" in SO._fields:
            linked |= SO.search([("desk_purchase_order_id", "=", self.id)])
        # Also detect [S00xxx] / [EMPRESA · S00xxx] references in origin or line descriptions
        blob = " ".join(filter(None, [self.origin or ""] + [l.name or "" for l in self.order_line]))
        so_names = sorted(set(re.findall(r"\bS\d{4,6}\b", blob)))
        if so_names:
            linked |= SO.search([("name", "in", so_names), ("state", "!=", "cancel")])
        return linked.filtered(lambda s: s.exists() and s.state != "cancel")

    def _notify_linked_salespeople(self, stage_key, extra_note="", level="info", icon="fa-truck"):
        """Send 100% anonymized live tracking notifications to linked salespeople and refresh Mis Ventas stage."""
        stage_copy = {
            "requested": ("Requisición recibida", "Tu pedido entró a requisición de compras.", "purchases", "fa-file-text-o", "info"),
            "sourcing": ("En proceso de compra", "Tu pieza ya está confirmada en proceso de compra.", "purchases", "fa-shopping-cart", "info"),
            "production": ("En producción", "Tu pieza se encuentra en producción.", "purchases", "fa-cogs", "info"),
            "invoiced": ("Preparando envío", "Compra documentada, preparando despacho.", "purchases", "fa-file-o", "info"),
            "shipped": ("Enviado por proveedor", "Tu pieza ya fue despachada.", "logistics", "fa-paper-plane", "info"),
            "in_transit": ("En Tránsito", "Tu pieza ya va en tránsito.", "logistics", "fa-plane", "info"),
            "customs": ("En Aduana", "Tu pieza se encuentra en proceso aduanal.", "logistics", "fa-shield", "warning"),
            "lpe": ("En Camino a Oficina", "Tu pieza salió de aduana y va en camino a oficina para recepción.", "logistics", "fa-truck", "info"),
            "received": ("Recibido en Oficina", "Tu pieza ya fue recibida en oficina y está lista para validación de entrega a cliente.", "sales", "fa-check-circle", "success"),
        }
        lbl, default_msg, cat, def_ico, def_lvl = stage_copy.get(
            stage_key, (stage_key, "Actualización de estatus de tu pedido.", "sales", icon, level)
        )
        Notif = self.env["corpdiam.notification"] if "corpdiam.notification" in self.env else False
        for po in self:
            sos = po._find_linked_sales_orders()
            for so in sos:
                msg = default_msg + (f" {extra_note}" if extra_note else "")
                try:
                    so.sudo().message_post(
                        body=Markup("📍 <b>Seguimiento de Pedido · %s</b><br/>%s") % (lbl, msg),
                        subtype_xmlid="mail.mt_note",
                    )
                except Exception:
                    pass
                if Notif is not False and so.user_id:
                    Notif.notify_users(
                        so.user_id,
                        title=f"Pedido {so.name}: {lbl}",
                        body=f"Cliente: {so.partner_id.name or '—'} · {msg}",
                        category=cat,
                        level=def_lvl,
                        icon=def_ico,
                        res_model="sale.order",
                        res_id=so.id,
                        company=so.company_id,
                        include_actor=False,
                    )
                if hasattr(so, "_desk_refresh_stage"):
                    try:
                        so.sudo()._desk_refresh_stage()
                    except Exception:
                        pass

    @api.model
    def action_gem_purchase_advance_stage(self, order_ids, target_stage=None, partner_id=None):
        """Advance one or more POs to next stage (or explicit target_stage), returning prev state for 1-click Undo."""
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo Compras / Inventario puede avanzar etapas de compra."))
        orders = self.browse([int(oid) for oid in (order_ids or [])]).exists()
        if not orders:
            raise UserError(_("Selecciona al menos una orden de compra."))

        valid_codes = set(STAGE_ORDER)
        if target_stage and target_stage not in valid_codes:
            raise UserError(_("Etapa inválida: %s") % target_stage)

        stage_labels = dict(GEM_PURCHASE_STAGES)
        now = fields.Datetime.now()
        prev_entries = []
        skipped_no_vendor = 0
        updated = 0

        for po in orders:
            cur_stage = po.gem_purchase_stage or "pending"
            new_stage = target_stage or po._get_next_gem_stage()
            if new_stage == cur_stage and not partner_id:
                continue
            if new_stage == "production" and po._is_jewelry_or_melee_po():
                if not po.partner_id and not partner_id:
                    skipped_no_vendor += 1
                    continue

            prev_entries.append({
                "order_id": po.id,
                "prev_stage": po.gem_purchase_stage or "pending",
                "prev_partner_id": po.partner_id.id if po.partner_id else False,
            })

            vals = {
                "gem_prev_stage": po.gem_purchase_stage or "pending",
                "gem_purchase_stage": new_stage,
            }
            if partner_id and po.state in ("draft", "sent"):
                vals["partner_id"] = int(partner_id)
            dt_field = STAGE_DATE_FIELD.get(new_stage)
            if dt_field and not po[dt_field]:
                vals[dt_field] = now
            # If moving backwards, clear dates of stages after new_stage so timeline stays accurate
            new_idx = STAGE_ORDER.index(new_stage) if new_stage in STAGE_ORDER else 0
            cur_idx_po = STAGE_ORDER.index(cur_stage) if cur_stage in STAGE_ORDER else 0
            if new_idx < cur_idx_po:
                for later_code in STAGE_ORDER[new_idx + 1:]:
                    lf = STAGE_DATE_FIELD.get(later_code)
                    if lf and po[lf]:
                        vals[lf] = False
            po.write(vals)
            # Proceso de Compra (and later stages) implies the PO is confirmed
            if new_stage in ("sourcing", "production", "invoiced", "shipped", "in_transit", "customs", "lpe", "received") and po.state in ("draft", "sent", "to approve"):
                po.order_line.filtered(lambda l: not l.display_type).write({"tax_ids": [(5, 0, 0)]})
                po.with_company(po.company_id).sudo().button_confirm()
            st_lbl = stage_labels.get(new_stage, new_stage)
            # Notify linked salespersons with 100% anonymized status (no external vendor names)
            Notif = self.env["corpdiam.notification"]
            po._notify_linked_salespeople(new_stage)
            if new_stage in ("in_transit", "customs"):
                log_users = Notif._get_role_users("logistics", company=po.company_id)
                Notif.notify_users(
                    log_users,
                    title=f"Compra {po.name}: {st_lbl}",
                    body=f"Proveedor: {po.partner_id.name or '—'}. Prepárate para recepción en MTY.",
                    category="logistics",
                    level="info",
                    icon="fa-plane",
                    res_model="purchase.order",
                    res_id=po.id,
                    company=po.company_id,
                )
            updated += 1

        return {
            "updated": updated,
            "skipped_no_vendor": skipped_no_vendor,
            "prev_entries": prev_entries,
        }

    @api.model
    def action_gem_purchase_undo_stage(self, prev_entries):
        """Revert the last stage advance(s) (Vault-style 6s Undo)."""
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Sin permisos para deshacer cambios en Compras."))
        reverted = 0
        for entry in prev_entries or []:
            po = self.browse(int(entry.get("order_id") or 0))
            if not po.exists():
                continue
            vals = {"gem_purchase_stage": entry.get("prev_stage") or "pending"}
            if entry.get("prev_partner_id") and po.state in ("draft", "sent"):
                vals["partner_id"] = int(entry["prev_partner_id"])
            po.write(vals)
            reverted += 1
        return {"reverted": reverted}

    @api.model
    def action_gem_purchase_bulk_assign_vendor(self, order_ids, partner_id):
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo Compras / Inventario puede asignar proveedores."))
        partner = self.env["res.partner"].browse(int(partner_id))
        if not partner.exists():
            raise UserError(_("Proveedor no encontrado."))
        orders = self.browse([int(oid) for oid in (order_ids or [])]).exists()
        updated = 0
        for po in orders:
            if po.state in ("draft", "sent"):
                po.write({"partner_id": partner.id})
                po.message_post(body=_("Proveedor asignado desde Centro de Compras: <b>%s</b>.") % partner.display_name)
                updated += 1
        return {"updated": updated, "partner_name": partner.display_name}

    @api.model
    def action_gem_purchase_group_to_shipment(self, order_ids, shipment_id=None, new_shipment_vals=None):
        """Group selected POs into an existing or newly created Traffic Shipment (Guía) and advance to shipped."""
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo Compras / Logística puede agrupar órdenes en una Guía."))
        orders = self.browse([int(oid) for oid in (order_ids or [])]).exists()
        if not orders:
            raise UserError(_("Selecciona al menos una orden de compra."))

        Shipment = self.env["corpdiam.gem.shipment"]
        if shipment_id:
            shipment = Shipment.browse(int(shipment_id))
            if not shipment.exists():
                raise UserError(_("La guía seleccionada no existe."))
            shipment.write({"purchase_order_ids": [(4, po.id) for po in orders]})
        else:
            nv = new_shipment_vals or {}
            create_vals = {
                "carrier": nv.get("carrier") or "fedex",
                "tracking_number": (nv.get("tracking_number") or "").strip() or False,
                "origin_hub": nv.get("origin_hub") or "usa",
                "eta_monterrey": nv.get("eta_monterrey") or False,
                "purchase_order_ids": [(6, 0, orders.ids)],
            }
            shipment = Shipment.create(create_vals)

        now = fields.Datetime.now()
        for po in orders:
            if (po.gem_purchase_stage or "pending") in ("pending", "sourcing", "production", "requested", "invoiced"):
                po.write({
                    "gem_purchase_stage": "shipped",
                    "gem_date_shipped": po.gem_date_shipped or now,
                })
            po.message_post(
                body=_("Agrupada en Guía de Tráfico <b>%s</b> (Tracking: %s).")
                % (shipment.name, shipment.tracking_number or "pendiente")
            )

        return {"shipment_id": shipment.id, "shipment_name": shipment.name, "grouped_count": len(orders)}

    @api.model
    def action_gem_purchase_create_quick_po(self, payload):
        """Create a Purchase Order directly from the Purchase Cockpit in 1 step."""
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo Compras / Inventario puede crear órdenes de compra."))
        payload = payload or {}
        partner_id = payload.get("partner_id")
        if not partner_id:
            raise UserError(_("Selecciona un proveedor para crear la compra."))

        kind = (payload.get("kind") or "diamond_nat").strip()
        xmlid_map = {
            "diamond_nat": "corpdiam_gem_vault.product_master_diamond_natural",
            "diamond_lab": "corpdiam_gem_vault.product_master_diamond_lab",
            "gem": "corpdiam_gem_vault.product_master_gem",
            "jewelry": "corpdiam_gem_vault.product_master_jewelry",
            "melee": "corpdiam_gem_vault.product_master_melee",
        }
        tmpl = self.env.ref(xmlid_map.get(kind, xmlid_map["diamond_nat"]), raise_if_not_found=False)
        if not tmpl:
            raise UserError(_("No se encontró el producto maestro para %s.") % kind)

        qty = float(payload.get("qty") or 1.0)
        price_unit = float(payload.get("price_unit") or 0.0)
        desc = (payload.get("description") or "").strip() or tmpl.display_name

        po = self.create({
            "partner_id": int(partner_id),
            "company_id": self.env.company.id,
            "partner_ref": (payload.get("partner_ref") or "").strip() or False,
            "origin": (payload.get("origin") or "").strip() or False,
            "gem_purchase_stage": "sourcing",
            "gem_date_sourcing": fields.Datetime.now(),
            "order_line": [
                (0, 0, {
                    "product_id": tmpl.product_variant_id.id,
                    "name": desc,
                    "product_qty": qty,
                    "price_unit": price_unit,
                })
            ],
        })
        if payload.get("confirm_now"):
            po.button_confirm()
            po.write({"gem_purchase_stage": "requested"})
        return {"order_id": po.id, "order_name": po.name}

    @api.model
    def action_gem_purchase_vendor_detail(self, partner_id):
        """Return 3-tab Vendor Scorecard (Resumen, Órdenes, Facturas) matching Vault's Ficha de Proveedor."""
        partner = self.env["res.partner"].browse(int(partner_id))
        if not partner.exists():
            raise UserError(_("Proveedor no encontrado."))

        company_ids = self.env.companies.ids
        pos = self.search([
            ("partner_id", "=", partner.id),
            ("company_id", "in", company_ids),
            ("state", "!=", "cancel"),
        ], order="id desc", limit=100)

        bills = self.env["account.move"].search([
            ("partner_id", "=", partner.id),
            ("company_id", "in", company_ids),
            ("move_type", "=", "in_invoice"),
            ("state", "!=", "cancel"),
        ], order="invoice_date desc, id desc", limit=80)

        stage_breakdown = {}
        stage_labels = dict(GEM_PURCHASE_STAGES)
        for po in pos:
            st = po.gem_purchase_stage or "pending"
            lbl = stage_labels.get(st, st)
            stage_breakdown[lbl] = stage_breakdown.get(lbl, 0) + 1

        pay_labels = dict(self.env["account.move"]._fields["payment_state"].selection)
        return {
            "vendor": {
                "id": partner.id,
                "name": partner.display_name,
                "email": partner.email or "",
                "phone": partner.phone or "",
                "city": partner.city or "",
                "country": partner.country_id.name if partner.country_id else "",
            },
            "summary": {
                "total_orders": len(pos),
                "total_purchased": round(sum(p.amount_total for p in pos), 2),
                "total_bills": len(bills),
                "total_invoiced": round(sum(b.amount_total for b in bills), 2),
                "stage_breakdown": [{"label": k, "count": v} for k, v in stage_breakdown.items()],
            },
            "orders": [p._serialize_cockpit_po() for p in pos[:50]],
            "bills": [
                {
                    "id": b.id,
                    "name": b.name,
                    "ref": b.ref or "",
                    "date": b.invoice_date.isoformat() if b.invoice_date else "",
                    "amount_total": round(b.amount_total, 2),
                    "amount_residual": round(b.amount_residual, 2),
                    "payment_state": b.payment_state,
                    "payment_label": pay_labels.get(b.payment_state, b.payment_state or ""),
                }
                for b in bills
            ],
        }


    @api.model
    def action_request_restock_batch(self, lot_ids, vendor_id, note=""):
        """Create ONE consolidated Restock Purchase Order from multiple sold lots (Carrito de Resurtido para Compras)."""
        if not lot_ids:
            raise UserError(_("Selecciona al menos una pieza para resurtir."))
        vendor = self.env["res.partner"].sudo().browse(int(vendor_id or 0))
        if not vendor.exists():
            raise UserError(_("Selecciona el proveedor para la Orden de Compra de resurtido."))

        lots = self.env["stock.lot"].sudo().browse([int(x) for x in lot_ids]).exists()
        if not lots:
            raise UserError(_("No se encontraron piezas válidas para resurtir."))

        company = lots[0].company_id or self.env.company
        po_lines = []
        folios = []
        for lot in lots:
            folios.append(lot.name)
            po_lines.append((0, 0, {
                "product_id": lot.product_id.id,
                "name": f"[RESURTIDO {lot.name}] {lot.get_vault_line_description()[:140]}",
                "product_qty": 1.0 if lot.gem_kind != "melee" else max(1.0, lot.gem_carat or 1.0),
                "product_uom_id": lot.product_id.uom_id.id,
                "price_unit": lot.standard_price or 0.0,
                "gem_restock_source_lot_id": lot.id,
            }))

        po = self.with_company(company).sudo().create({
            "partner_id": vendor.id,
            "company_id": company.id,
            "origin": f"RESURTIDO INVENTARIO ({len(folios)} pzas)",
            "note": (note or f"Resurtido consolidado de piezas: {', '.join(folios[:10])}").strip(),
            "order_line": po_lines,
        })
        po.message_post(
            body=_("🔄 OC de Resurtido Inventario creada con %d pieza(s): %s.")
            % (len(po_lines), ", ".join(folios[:15]))
        )
        return {
            "ok": True,
            "po_id": po.id,
            "po_name": po.name,
            "line_count": len(po_lines),
        }

    @api.model
    def action_replace_po_line_gem(self, po_line_id, new_lot_id=False, reason="", feed_id=False):
        """Replace a gem piece directly on a Purchase Order line when supplier reports broken/sold stone (strict accounting lock)."""
        po_line = self.env["purchase.order.line"].sudo().browse(int(po_line_id or 0))
        if not po_line.exists():
            raise UserError(_("Línea de Orden de Compra no encontrada."))
        po = po_line.order_id.sudo()

        # Accounting lock: block if PO already has posted vendor bill
        posted_bills = po.invoice_ids.filtered(lambda m: m.state == "posted")
        if posted_bills:
            raise UserError(
                _("Bloqueo contable: la OC %s ya tiene factura de proveedor contabilizada (%s). No se puede reemplazar la pieza.")
                % (po.name, ", ".join(posted_bills.mapped("name")))
            )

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

        old_lot = po_line.gem_restock_source_lot_id.sudo() if po_line.gem_restock_source_lot_id else False
        old_label = old_lot.name if old_lot else (po_line.name or "")[:40]

        po_line.write({
            "product_id": new_lot.product_id.id,
            "name": f"[REEMPLAZO de {old_label} → {new_lot.name}] {new_lot.get_vault_line_description()[:160]}",
            "gem_restock_source_lot_id": new_lot.id,
            "price_unit": new_lot.standard_price or po_line.price_unit,
            "tax_ids": [(5, 0, 0)],
        })
        po.write({"gem_is_replacement": True})
        reason_clean = (reason or "Reemplazo acordado con proveedor").strip()
        po.message_post(
            body=Markup("🔁 Reemplazo en OC por proveedor: <b>%s</b> → <b>%s</b>. Motivo: %s")
            % (old_label, new_lot.name, reason_clean)
        )
        linked_sos = self.env["sale.order.line"].sudo().search([("gem_purchase_order_id", "=", po.id)]).mapped("order_id")
        for so in linked_sos:
            self.env["corpdiam.notification"].notify_users(
                so.user_id,
                title=f"Reemplazo de pieza en {po.name} ({so.name})",
                body=f"Compras reemplazó {old_label} por {new_lot.name}. Motivo: {reason_clean}",
                category="purchases",
                level="warning",
                icon="fa-exchange",
                res_model="sale.order",
                res_id=so.id,
                company=so.company_id,
            )
        return {
            "ok": True,
            "po_id": po.id,
            "po_name": po.name,
            "old_lot": old_label,
            "new_lot": new_lot.name,
        }

    @staticmethod
    def _extract_cert_from_text(text):
        import re
        raw = (text or "").strip()
        if not raw:
            return ""
        # Match patterns like "Cert: IGI 853664933", "Cert: 853664933", "GIA 45156854654", "IGI-LG612345"
        m = re.search(r"(?:Cert\.?\s*[:#-]\s*(?:(?:GIA|IGI|HRD|GCAL)\s+)?|(?:GIA|IGI|HRD|GCAL)\s*[:#-]?\s*)([A-Z0-9-]{5,25})", raw, re.IGNORECASE)
        return m.group(1).strip() if m else ""

    @api.model
    @api.model
    def _is_virtual_supplier_lot(self, lot, quants=None):
        """Return True if a stock.lot is a virtual supplier catalog placeholder (not real physical office stock)."""
        if not lot:
            return True
        lname = (lot.name or "").upper()
        if lname.startswith(("F-ALTR-", "API-", "SUP-", "PROV-")):
            return True
        if quants is None:
            quants = self.env["stock.quant"].sudo().search([
                ("lot_id", "=", lot.id),
                ("location_id.usage", "=", "internal"),
                ("quantity", ">", 0),
            ])
        if not quants:
            return True
        virtual_keywords = ("altr", "india", "proveedor", "supplier", "virtual", "usa")
        for q in quants:
            loc_full = (q.location_id.complete_name or q.location_id.name or "").lower()
            if not any(kw in loc_full for kw in virtual_keywords):
                return False
        return True

    @api.model
    def _find_physical_stock_cert_conflict(self, cert_val, company_id=False, exclude_lot_id=False):
        """Return dict with folio/location/company if cert_val ALREADY exists in real physical stock."""
        cert = (cert_val or "").strip()
        if not cert:
            return False
        dom = [("gem_cert_number", "=", cert)]
        if company_id:
            dom.append(("company_id", "=", int(company_id)))
        if exclude_lot_id:
            dom.append(("id", "!=", int(exclude_lot_id)))
        lots = self.env["stock.lot"].sudo().search(dom)
        Quant = self.env["stock.quant"].sudo()
        for l in lots:
            quants = Quant.search([
                ("lot_id", "=", l.id),
                ("location_id.usage", "=", "internal"),
                ("quantity", ">", 0),
            ])
            if not self._is_virtual_supplier_lot(l, quants=quants):
                loc_name = quants[:1].location_id.name if quants else (l.gem_physical_location or "Stock")
                return {
                    "lot_id": l.id,
                    "folio": l.name,
                    "location": loc_name,
                    "company": l.company_id.name if l.company_id else "",
                    "cert_number": cert,
                }
        return False

    def action_get_po_reception_lines(self, po_id, mode="all", picking_id=False):
        """Return pending incoming stock moves for a Purchase Order for QC, Reception, or Partials."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        pickings = po.picking_ids.filtered(lambda p: p.picking_type_code == "incoming" and p.state not in ("done", "cancel"))
        if not pickings:
            return {"ok": True, "po_name": po.name, "picking_id": False, "picking_name": "", "locations": [], "lines": []}
        if picking_id:
            picking = pickings.filtered(lambda p: p.id == int(picking_id))[:1] or pickings[0]
        elif mode == "partial":
            picking = pickings.filtered(lambda p: bool(p.backorder_id) or any(m.gem_qc_state == "failed" for m in p.move_ids))[:1] or pickings[0]
        else:
            picking = pickings.filtered(lambda p: not p.backorder_id)[:1] or pickings[0]

        internal_locs = self.env["stock.location"].sudo().search(
            [("usage", "=", "internal"), ("company_id", "=", po.company_id.id)],
            order="complete_name asc",
        )
        locations = [
            {
                "id": loc.id,
                "name": loc.complete_name,
                "short_name": loc.name,
            }
            for loc in internal_locs
        ]
        default_loc = internal_locs.filtered(lambda l: "stock recepciones" in (l.name or "").lower())[:1]
        if not default_loc:
            default_loc = internal_locs.filtered(lambda l: "caja fuerte" in (l.name or "").lower())[:1]
        if not default_loc and picking.location_dest_id and picking.location_dest_id.usage == "internal":
            default_loc = picking.location_dest_id
        if not default_loc and internal_locs:
            default_loc = internal_locs[0]
        default_loc_id = default_loc.id if default_loc else False

        import re
        SO = self.env["sale.order"].sudo()
        valeria_loc = internal_locs.filtered(lambda l: "valeria" in (l.name or "").lower())[:1]
        vend_locs = internal_locs.filtered(lambda l: "cajas por vendedora" in (l.complete_name or "").lower() and l.name != "Cajas por Vendedora")
        po_linked_sos = po._find_linked_sales_orders() if hasattr(po, "_find_linked_sales_orders") else SO.browse()

        lines = []
        cand_moves = picking.move_ids.filtered(lambda m: m.state not in ("done", "cancel"))
        if mode == "qc":
            cand_moves = cand_moves.filtered(lambda m: (m.gem_qc_state or "pending") == "pending")
        elif mode == "passed":
            cand_moves = cand_moves.filtered(lambda m: m.gem_qc_state == "passed")
        elif mode == "partial":
            cand_moves = cand_moves.filtered(
                lambda m: bool(picking.backorder_id) or (m.gem_qc_state == "failed" and m.gem_qc_decision == "keep_stock")
            )
        for mv in cand_moves:
            po_line = mv.purchase_line_id
            src_lot = po_line.gem_restock_source_lot_id.sudo() if (po_line and po_line.gem_restock_source_lot_id) else False
            kind = (src_lot.gem_kind if src_lot else (mv.product_id.product_tmpl_id.gem_master_kind or "diamond_lab"))
            requires_cert = kind in ("diamond_nat", "diamond_lab", "gem")
            desc_full = (po_line.name if po_line else mv.name or "")
            auto_cert = ""
            if requires_cert:
                if src_lot and src_lot.gem_cert_number:
                    auto_cert = str(src_lot.gem_cert_number).strip()
                if not auto_cert:
                    auto_cert = self._extract_cert_from_text(desc_full)

            # Resolve linked Sale Order for THIS line to display salesperson & auto-pick destination box
            line_so = False
            m_so = re.search(r"\b(S\d{4,6})\b", desc_full)
            if m_so:
                line_so = SO.search([("name", "=", m_so.group(1)), ("state", "!=", "cancel")], limit=1)
            if not line_so and po_linked_sos:
                line_so = po_linked_sos[0]

            so_name = line_so.name if line_so else ""
            salesperson_name = (line_so.user_id.name if (line_so and line_so.user_id) else "")
            sale_company_name = (line_so.company_id.name if (line_so and line_so.company_id) else "")

            chosen_loc = default_loc
            if line_so:
                if any(k in (sale_company_name or "").lower() for k in ("didiamant", "bornmine", "bornmiine")) and valeria_loc:
                    chosen_loc = valeria_loc
                elif salesperson_name and vend_locs:
                    sp_first = salesperson_name.strip().lower().split()[0]
                    matched = vend_locs.filtered(lambda l: sp_first in (l.name or "").lower())[:1]
                    if matched:
                        chosen_loc = matched

            line_loc_id = chosen_loc.id if chosen_loc else (default_loc_id or (mv.location_dest_id.id if mv.location_dest_id else False))
            lines.append({
                "move_id": mv.id,
                "product_id": mv.product_id.id,
                "product_name": mv.product_id.display_name,
                "description": desc_full[:120],
                "qty": mv.product_uom_qty,
                "source_lot_id": src_lot.id if src_lot else False,
                "source_lot_name": src_lot.name if src_lot else "",
                "sale_order_name": so_name,
                "salesperson_name": salesperson_name,
                "sale_company_name": sale_company_name,
                "kind": kind,
                "requires_cert": requires_cert,
                "shape": src_lot.gem_shape if src_lot else "",
                "carat": src_lot.gem_carat if src_lot else 0.0,
                "color": src_lot.gem_color if src_lot else "",
                "clarity": src_lot.gem_clarity if src_lot else "",
                "cert_number": auto_cert,
                "cert_in_stock_warning": self._find_physical_stock_cert_conflict(auto_cert) if auto_cert else False,
                "location_id": line_loc_id,
                "location_text": chosen_loc.name if chosen_loc else (default_loc.name if default_loc else "Stock Recepciones"),
                "qc_state": mv.gem_qc_state or "pending",
                "qc_note": mv.gem_qc_note or "",
                "qc_decision": mv.gem_qc_decision or "pending",
            })
        return {
            "ok": True,
            "po_id": po.id,
            "po_name": po.name,
            "picking_id": picking.id,
            "picking_name": picking.name,
            "default_location_id": default_loc_id,
            "locations": locations,
            "lines": lines,
        }

    def _notify_partial_reception_alert(self, picking, received_count, ordered_count, missing_desc_list):
        """Ticket 01682: Alert Purchases, Logistics, and linked Salespeople when an incoming PO reception is partial."""
        self.ensure_one()
        Notif = self.env["corpdiam.notification"] if "corpdiam.notification" in self.env else False
        missing_txt = "; ".join(missing_desc_list[:5]) if missing_desc_list else f"Faltan {max(0, ordered_count - received_count):.0f} pieza(s)"
        self.sudo().message_post(
            body=Markup(
                "⚠️ <b>Alerta de Recepción Parcial (%s)</b>: Se recibieron <b>%s</b> de <b>%s</b> pieza(s). Pendiente: %s."
            ) % (picking.name, received_count, ordered_count, missing_txt)
        )
        if Notif is not False:
            targets = Notif._get_role_users("purchases", company=self.company_id)
            targets |= Notif._get_role_users("logistics", company=self.company_id)
            corp_comp = self.env["res.company"].sudo().search([("name", "ilike", "CORPDIAM")], limit=1)
            if corp_comp and corp_comp.id != self.company_id.id:
                targets |= Notif._get_role_users("purchases", company=corp_comp)
            Notif.notify_users(
                targets,
                title=f"⚠ Recepción Parcial · {self.name} ({picking.name})",
                body=f"Llegaron {received_count} de {ordered_count} pieza(s) ({self.partner_id.name or 'Proveedor'}). Pendiente: {missing_txt}",
                category="purchases",
                level="warning",
                icon="fa-exclamation-triangle",
                res_model="purchase.order",
                res_id=self.id,
                action_tag="corpdiam_gem_purchases.compras_app_action",
                company=self.company_id,
                include_actor=True,
            )
            # Also notify linked salespeople (100% anonymized)
            for so in self._find_linked_sales_orders():
                if so.user_id:
                    Notif.notify_users(
                        so.user_id,
                        title=f"Recepción Parcial en pedido {so.name}",
                        body=f"Cliente: {so.partner_id.name or '—'} · Llegaron {received_count} de {ordered_count} pieza(s) a oficina; Compras ya fue notificado del faltante.",
                        category="sales",
                        level="warning",
                        icon="fa-exclamation-triangle",
                        res_model="sale.order",
                        res_id=so.id,
                        company=so.company_id,
                    )

    @api.model
    def action_receive_po_batch(self, po_id, entries):
        """Batch-receive all pieces of a Purchase Order in 1 click: auto-generates consecutive folios inheriting specs/media, assigns certificates and chosen internal location, and validates the picking."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        pickings = po.picking_ids.filtered(lambda p: p.picking_type_code == "incoming" and p.state not in ("done", "cancel"))
        if not pickings:
            raise UserError(_("La OC %s no tiene recepciones pendientes (o aún no está confirmada).") % po.name)
        picking = pickings[0]
        entry_by_move = {int(e["move_id"]): e for e in (entries or []) if e.get("move_id")}
        Lot = self.env["stock.lot"].with_company(po.company_id).sudo()
        Loc = self.env["stock.location"].sudo()
        Seq = self.env["ir.sequence"].sudo()

        created_lots = []
        for mv in picking.move_ids.filtered(lambda m: m.state not in ("done", "cancel")):
            ent = entry_by_move.get(mv.id) or {}
            qty = float(ent.get("qty") or mv.product_uom_qty or 1.0)
            if qty <= 0:
                continue
            po_line = mv.purchase_line_id
            src_lot = po_line.gem_restock_source_lot_id.sudo() if (po_line and po_line.gem_restock_source_lot_id) else False
            kind = (src_lot.gem_kind if src_lot else (mv.product_id.product_tmpl_id.gem_master_kind or "diamond_lab"))
            requires_cert = kind in ("diamond_nat", "diamond_lab", "gem")
            seq_code_map = {
                "diamond_nat": "corpdiam.gem.folio.diamond",
                "diamond_lab": "corpdiam.gem.folio.diamond",
                "gem": "corpdiam.gem.folio.gem",
                "melee": "corpdiam.gem.folio.melee",
                "jewelry": "corpdiam.gem.folio.jewelry",
            }
            new_folio = Seq.next_by_code(seq_code_map.get(kind, "corpdiam.gem.folio.diamond")) or f"F-{po.id}-{mv.id}"

            dest_loc = mv.location_dest_id
            req_loc_id = int(ent.get("location_id") or 0)
            if req_loc_id:
                cand = Loc.browse(req_loc_id)
                if cand.exists() and cand.usage == "internal" and (not cand.company_id or cand.company_id.id == po.company_id.id):
                    dest_loc = cand

            cert_val = (ent.get("cert_number") or "").strip() if requires_cert else ""
            if requires_cert and not cert_val:
                if src_lot and src_lot.gem_cert_number:
                    cert_val = str(src_lot.gem_cert_number).strip()
                else:
                    cert_val = self._extract_cert_from_text(po_line.name if po_line else mv.name or "")

            lot_vals = {
                "name": new_folio,
                "product_id": mv.product_id.id,
                "company_id": po.company_id.id,
                "is_gem_vault": True,
                "gem_kind": kind,
                "gem_state": "available",
                "gem_delivery_tier": "immediate",
                "gem_physical_location": (dest_loc.name if dest_loc else (ent.get("location_text") or "Caja Fuerte")).strip(),
                "gem_cert_number": cert_val,
            }
            if src_lot:
                for fld in (
                    "gem_shape", "gem_carat", "gem_color", "gem_clarity", "gem_cut",
                    "gem_polish", "gem_symmetry", "gem_fluorescence", "gem_lab",
                    "gem_measurements_text", "gem_subfamily", "gem_metal",
                    "gem_stone_origin", "gem_price_oro", "gem_price_aaa",
                    "gem_image_1920", "gem_video_url", "gem_melee_piece_weight",
                ):
                    if hasattr(src_lot, fld) and getattr(src_lot, fld):
                        lot_vals[fld] = getattr(src_lot, fld)
            if cert_val:
                dups = Lot.search([
                    ("gem_cert_number", "=", cert_val),
                    ("company_id", "=", po.company_id.id),
                ])
                for dup in dups:
                    if not self._is_virtual_supplier_lot(dup):
                        conflict = self._find_physical_stock_cert_conflict(cert_val, company_id=po.company_id.id)
                        loc_lbl = conflict["location"] if conflict else (dup.gem_physical_location or "Stock")
                        raise UserError(_(
                            "Certificado duplicado en stock físico: el certificado «%s» ya existe en inventario "
                            "(Folio: %s · Ubicación: %s). Verifica el inventario antes de recibir esta pieza."
                        ) % (cert_val, dup.name, loc_lbl))
                    # Virtual supplier catalog placeholder (e.g. F-ALTR-015 in Stock ALTR India) or 0 stock:
                    # release the certificate so the new physical office folio takes ownership cleanly.
                    dup.sudo().write({"gem_cert_number": False})
            new_lot = Lot.create(lot_vals)
            created_lots.append(new_lot.name)

            # Bind new lot onto incoming move line at the selected destination location
            mv.move_line_ids.unlink()
            self.env["stock.move.line"].sudo().create({
                "move_id": mv.id,
                "picking_id": picking.id,
                "product_id": mv.product_id.id,
                "product_uom_id": mv.product_uom.id,
                "location_id": mv.location_id.id,
                "location_dest_id": dest_loc.id if dest_loc else mv.location_dest_id.id,
                "lot_id": new_lot.id,
                "quantity": qty,
            })

        ordered_total = sum(m.product_uom_qty for m in picking.move_ids.filtered(lambda m: m.state != "cancel"))
        received_total = sum(ml.quantity for ml in picking.move_line_ids)
        missing_descs = []
        for m in picking.move_ids.filtered(lambda x: x.state != "cancel"):
            got = sum(ml.quantity for ml in m.move_line_ids)
            if got + 0.001 < m.product_uom_qty:
                missing_descs.append(f"{(m.product_id.name or m.name)[:45]} (faltan {m.product_uom_qty - got:.0f})")
        is_partial = bool(missing_descs) or (received_total + 0.001 < ordered_total)

        picking.sudo().with_context(skip_backorder=not is_partial).button_validate()
        if is_partial:
            po._notify_partial_reception_alert(picking, int(round(received_total)), int(round(ordered_total)), missing_descs)
        else:
            po.sudo().write({"gem_purchase_stage": "received", "gem_date_received": fields.Datetime.now()})
        po._notify_linked_salespeople("received", extra_note=f"Folios ingresados: {', '.join(created_lots)}.")
        po.message_post(
            body=_("📥 Recepción masiva validada (%s). Folios generados en inventario: <b>%s</b>.")
            % (picking.name, ", ".join(created_lots))
        )
        return {
            "ok": True,
            "po_name": po.name,
            "picking_name": picking.name,
            "picking_state": picking.state,
            "created_lots": created_lots,
        }


    @api.model
    def action_get_logistics_incoming_pos(self, search="", queue="receptions"):
        """Return confirmed POs for Logística queues: 'qc' (Control de Calidad), 'receptions' (Aprobadas QC), 'partials' (Backorders y Rechazos QC)."""
        domain = [("state", "in", ("purchase", "done"))]
        cids = self.env.companies.ids or ([self.env.company.id] if self.env.company else [])
        if cids:
            domain.append(("company_id", "in", cids))
        q = (search or "").strip()
        if q:
            domain.extend([
                "|", "|", "|",
                ("name", "ilike", q),
                ("partner_id.name", "ilike", q),
                ("partner_ref", "ilike", q),
                ("order_line.name", "ilike", q),
            ])
        pos = self.sudo().search(domain, order="date_planned asc, id desc", limit=100)
        stage_labels = dict(GEM_PURCHASE_STAGES)
        rows = []
        for po in pos:
            pending_picks = po.picking_ids.filtered(
                lambda p: p.picking_type_code == "incoming" and p.state not in ("done", "cancel")
            )
            if not pending_picks:
                continue
            linked_sols = self.env["sale.order.line"].sudo().search([("gem_purchase_order_id", "=", po.id)])
            linked_sos = list(dict.fromkeys(linked_sols.mapped("order_id.name")))
            linked_companies = list(dict.fromkeys(linked_sols.mapped("order_id.company_id.name")))
            is_sister_ic = any(
                any(k in (cn or "").lower() for k in ("didiamant", "bornmine", "bornmiine"))
                for cn in linked_companies
            )
            stage = po.gem_purchase_stage or "ordered"

            if queue == "partials":
                for pk in pending_picks:
                    open_moves = pk.move_ids.filtered(lambda m: m.state not in ("done", "cancel"))
                    if pk.backorder_id:
                        target_moves = open_moves
                    else:
                        target_moves = open_moves.filtered(lambda m: m.gem_qc_state == "failed")
                    if not target_moves:
                        continue
                    items = []
                    for mv in target_moves:
                        po_line = mv.purchase_line_id
                        src_lot = po_line.gem_lot_id.sudo() if (po_line and hasattr(po_line, "gem_lot_id") and po_line.gem_lot_id) else False
                        items.append({
                            "move_id": mv.id,
                            "description": ((po_line.name if po_line else (mv.description_picking or mv.product_id.display_name)) or "").split("\n")[0][:95],
                            "qty": mv.product_uom_qty,
                            "lot_name": src_lot.name if src_lot else "",
                            "cert_number": (src_lot.gem_cert_number or "") if src_lot else "",
                            "is_qc_failed": mv.gem_qc_state == "failed",
                            "is_backorder": bool(pk.backorder_id),
                            "qc_note": mv.gem_qc_note or "",
                            "qc_decision": mv.gem_qc_decision or "pending",
                        })
                    has_receivable = any((it["is_backorder"] and not it["is_qc_failed"]) or it["qc_decision"] == "keep_stock" for it in items)
                    rows.append({
                        "id": po.id,
                        "row_key": f"{po.id}_{pk.id}",
                        "name": po.name,
                        "partner_name": po.partner_id.name or "Sin proveedor",
                        "company_name": po.company_id.name or "",
                        "sale_companies": linked_companies,
                        "is_sister_ic": is_sister_ic,
                        "stage": stage,
                        "stage_label": stage_labels.get(stage, stage),
                        "eta": po.date_planned.strftime("%d/%m/%Y") if po.date_planned else "",
                        "shipment_name": po.gem_shipment_id.name if getattr(po, "gem_shipment_id", False) and po.gem_shipment_id else "",
                        "picking_id": pk.id,
                        "picking_name": pk.name,
                        "is_backorder": bool(pk.backorder_id),
                        "backorder_of": pk.backorder_id.name if pk.backorder_id else "",
                        "pending_lines": len(items),
                        "has_receivable": has_receivable,
                        "linked_sales": linked_sos,
                        "items": items,
                    })
                continue

            pk = pending_picks.filtered(lambda p: not p.backorder_id)[:1]
            if not pk:
                continue
            open_moves = pk.move_ids.filtered(lambda m: m.state not in ("done", "cancel"))
            if queue == "qc":
                target_moves = open_moves.filtered(lambda m: (m.gem_qc_state or "pending") == "pending")
            else:
                target_moves = open_moves.filtered(lambda m: m.gem_qc_state == "passed")
            if not target_moves:
                continue
            rows.append({
                "id": po.id,
                "name": po.name,
                "partner_name": po.partner_id.name or "Sin proveedor",
                "company_name": po.company_id.name or "",
                "sale_companies": linked_companies,
                "is_sister_ic": is_sister_ic,
                "stage": stage,
                "stage_label": stage_labels.get(stage, stage),
                "eta": po.date_planned.strftime("%d/%m/%Y") if po.date_planned else "",
                "shipment_name": po.gem_shipment_id.name if getattr(po, "gem_shipment_id", False) and po.gem_shipment_id else "",
                "picking_id": pk.id,
                "picking_name": pk.name,
                "pending_lines": len(target_moves),
                "linked_sales": linked_sos,
                "lines_preview": [(m.purchase_line_id.name if m.purchase_line_id else (m.description_picking or m.product_id.display_name or "")).split("\n")[0][:90] for m in target_moves[:3]],
            })
        return {"orders": rows, "count": len(rows)}

    @api.model
    def action_submit_po_qc(self, po_id, entries):
        """Process piece-by-piece Quality Control (Sí Pasa / No Pasa).
        Passed pieces move to Recepciones; Failed pieces move to Órdenes Parciales & notify Compras/Intercompañía.
        """
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        if not entries:
            raise UserError(_("No se recibieron piezas para evaluar en Control de Calidad."))

        Move = self.env["stock.move"].sudo()
        now = fields.Datetime.now()
        passed_count = 0
        failed_details = []
        failed_ic_companies = set()

        for ent in entries:
            mv = Move.browse(int(ent.get("move_id") or 0))
            if not mv.exists() or mv.state in ("done", "cancel"):
                continue
            result = (ent.get("qc_state") or "passed").strip()
            note = (ent.get("qc_note") or "").strip()
            if result == "failed":
                if not note:
                    raise UserError(_("Indica el motivo de rechazo para las piezas que NO pasaron Control de Calidad."))
                mv.write({
                    "gem_qc_state": "failed",
                    "gem_qc_note": note,
                    "gem_qc_decision": "pending",
                    "gem_qc_date": now,
                    "gem_qc_user_id": self.env.user.id,
                })
                po_line = mv.purchase_line_id
                desc = ((po_line.name if po_line else (mv.description_picking or mv.product_id.display_name)) or "").split("\n")[0][:80]
                failed_details.append(f"{desc} — Motivo: {note}")
                sols = self.env["sale.order.line"].sudo().search([("gem_purchase_order_id", "=", po.id)])
                for s in sols:
                    cname = (s.order_id.company_id.name or "") if s.order_id else ""
                    if any(k in cname.lower() for k in ("didiamant", "bornmine", "bornmiine")):
                        failed_ic_companies.add(cname)
            else:
                mv.write({
                    "gem_qc_state": "passed",
                    "gem_qc_note": note,
                    "gem_qc_date": now,
                    "gem_qc_user_id": self.env.user.id,
                })
                passed_count += 1

        if failed_details:
            summary_txt = "; ".join(failed_details[:6])
            po.sudo().message_post(
                body=Markup("⚠️ <b>Control de Calidad — Piezas Rechazadas (%s):</b> %s") % (len(failed_details), summary_txt)
            )
            if "corpdiam.notification" in self.env:
                Notif = self.env["corpdiam.notification"].sudo()
                users = self.env["res.users"].sudo().search([
                    ("active", "=", True),
                    ("share", "=", False),
                ])
                purch_users = users.filtered(lambda u: u.has_group("purchase.group_purchase_user") or u.has_group("base.group_system"))
                if purch_users:
                    Notif.notify_users(
                        purch_users,
                        title=f"No pasó Control de Calidad · {po.name}",
                        body=f"{len(failed_details)} pieza(s) de {po.name} ({po.partner_id.name}) NO pasaron calidad y se enviaron a Órdenes Parciales: {summary_txt}",
                        level="danger",
                        category="purchases",
                        action_tag="corpdiam_gem_purchases.compras_app",
                        res_model="purchase.order",
                        res_id=po.id,
                    )
                fin_users = users.filtered(lambda u: u.has_group("account.group_account_invoice") or u.has_group("account.group_account_manager"))
                if fin_users:
                    Notif.notify_users(
                        fin_users,
                        title=f"Recepción Parcial / Calidad · {po.name}",
                        body=f"{len(failed_details)} pieza(s) de {po.name} ({po.partner_id.name}) quedaron pendientes en Órdenes Parciales por Calidad: {summary_txt}. Revisar conciliación de factura.",
                        level="warning",
                        category="finance",
                        icon="fa-exclamation-triangle",
                        res_model="purchase.order",
                        res_id=po.id,
                        company=po.company_id,
                    )
                if failed_ic_companies:
                    ic_lbl = ", ".join(sorted(failed_ic_companies))
                    Notif.notify_users(
                        users.filtered(lambda u: u.has_group("stock.group_stock_user") or u.has_group("sales_team.group_sale_manager")),
                        title=f"Decisión requerida (Calidad {ic_lbl}) · {po.name}",
                        body=f"Pieza(s) de {ic_lbl} en {po.name} no pasaron calidad ({summary_txt}). Decide en Logística → Órdenes Parciales si se aceptan para Stock/Taller o van a Devolución.",
                        level="warning",
                        category="logistics",
                        action_tag="corpdiam_logistics.logistics_center",
                        res_model="purchase.order",
                        res_id=po.id,
                    )

        return {
            "ok": True,
            "po_name": po.name,
            "passed_count": passed_count,
            "failed_count": len(failed_details),
        }

    @api.model
    def action_qc_partial_decision(self, move_id, decision, reason=""):
        """Handle post-QC decision on a failed piece: 'keep_stock' (receive into Caja Valeria/Stock) or 'return_vendor' (cancel & notify Compras)."""
        mv = self.env["stock.move"].sudo().browse(int(move_id or 0))
        if not mv.exists():
            raise UserError(_("Movimiento no encontrado."))
        po = mv.picking_id.purchase_id if mv.picking_id else False
        decision = (decision or "").strip()
        if decision == "keep_stock":
            mv.write({"gem_qc_decision": "keep_stock"})
            if po:
                po.sudo().message_post(
                    body=Markup("📦 <b>Calidad — Aceptada para Stock / Taller:</b> %s (lista para recibir en Caja Valeria / Stock desde Órdenes Parciales).") % ((mv.purchase_line_id.name if mv.purchase_line_id else (mv.description_picking or mv.product_id.display_name)) or "")
                )
            return {"ok": True, "decision": "keep_stock"}
        elif decision == "return_vendor":
            cancel_reason = (reason or "").strip() or f"Devolución — No pasó calidad ({mv.gem_qc_note or 'Rechazo QC'})"
            mv.write({
                "gem_qc_decision": "return_vendor",
                "gem_partial_cancel_reason": cancel_reason,
            })
            mv._action_cancel()
            if po:
                po.sudo().message_post(
                    body=Markup("↩️ <b>Orden Parcial Cancelada (Devolución a Proveedor):</b> %s · Motivo: %s") % ((mv.purchase_line_id.name if mv.purchase_line_id else (mv.description_picking or mv.product_id.display_name)) or "", cancel_reason)
                )
                if "corpdiam.notification" in self.env:
                    users = self.env["res.users"].sudo().search([("active", "=", True), ("share", "=", False)])
                    purch_users = users.filtered(lambda u: u.has_group("purchase.group_purchase_user") or u.has_group("base.group_system"))
                    if purch_users:
                        self.env["corpdiam.notification"].sudo().notify_users(
                            purch_users,
                            title=f"Devolución a Proveedor · {po.name}",
                            body=f"Se canceló la orden parcial de {po.name} ({((mv.purchase_line_id.name if mv.purchase_line_id else (mv.description_picking or mv.product_id.display_name)) or "")[:60]}). Motivo: {cancel_reason}. Gestionar devolución/RMA con proveedor.",
                            level="warning",
                            category="purchases",
                            action_tag="corpdiam_gem_purchases.compras_app",
                            res_model="purchase.order",
                            res_id=po.id,
                            )
            return {"ok": True, "decision": "return_vendor"}
        raise UserError(_("Decisión inválida."))

    @api.model
    def action_cancel_partial_move(self, move_id, reason=""):
        """Cancel a partial/backorder move with mandatory reason."""
        reason = (reason or "").strip()
        if not reason:
            raise UserError(_("Debes indicar el motivo de cancelación de la orden parcial."))
        return self.action_qc_partial_decision(move_id, "return_vendor", reason=reason)


    @api.model
    def action_gem_purchase_set_currency(self, po_id, currency_code):
        """Switch PO currency between USD and MXN and keep purchase lines free of IVA."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        if po.invoice_ids.filtered(lambda m: m.state == "posted"):
            raise UserError(_("No se puede cambiar la moneda: la OC ya tiene factura contabilizada."))
        cur = self.env["res.currency"].sudo().search([("name", "=", (currency_code or "USD").upper())], limit=1)
        if not cur:
            raise UserError(_("Moneda no encontrada: %s") % currency_code)
        po.write({"currency_id": cur.id})
        po.order_line.filtered(lambda l: not l.display_type).write({"tax_ids": [(5, 0, 0)]})
        return {"ok": True, "currency_id": cur.id, "currency_name": cur.name, "amount_total": round(po.amount_total, 2)}

    @api.model
    def action_gem_purchase_request_finance_exception(self, po_id, reason=""):
        """Request Finance Gate purchase exception directly from Centro de Compras."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        if not hasattr(po, "_get_missing_finance_authorizations"):
            return {"ok": True, "message": "Sin compuerta financiera pendiente."}
        missing = po._get_missing_finance_authorizations()
        if not missing:
            return {"ok": True, "message": "Todas las ventas ligadas ya están autorizadas por Finanzas."}
        reason_txt = (reason or f"Solicitud de excepción de compra desde Centro de Compras para {po.name} por {self.env.user.name}.").strip()
        created_count = 0
        for so in missing:
            if hasattr(so, "action_request_finance_purchase_exception"):
                so.with_context(finance_exception_reason=reason_txt).action_request_finance_purchase_exception()
                created_count += 1
            elif "corpdiam.finance.exception.wizard" in self.env:
                wiz = self.env["corpdiam.finance.exception.wizard"].sudo().create({
                    "purchase_order_id": po.id,
                    "sale_order_id": so.id,
                    "reason": reason_txt,
                })
                if hasattr(wiz, "action_confirm"):
                    wiz.action_confirm()
                    created_count += 1
        return {
            "ok": True,
            "count": created_count,
            "missing_names": ", ".join(missing.mapped("name")),
            "message": f"Solicitud enviada a Finanzas para {', '.join(missing.mapped('name'))}.",
        }

    @api.model
    def action_search_replace_candidates(self, po_line_id, query=""):
        """Search replacement candidates across both local Stock/Vault and live Supplier API feeds."""
        q = (query or "").strip()
        Lot = self.env["stock.lot"].sudo()
        dom_local = [("is_gem_vault", "=", True), ("gem_state", "!=", "sold")]
        if q:
            dom_local += ["|", "|", "|", ("name", "ilike", q), ("gem_cert_number", "ilike", q), ("gem_shape", "ilike", q), ("gem_color", "ilike", q)]
        lots = Lot.search(dom_local, order="id desc", limit=20)
        local_list = []
        for l in lots:
            local_list.append({
                "source": "local",
                "id": l.id,
                "name": l.name,
                "shape": l.gem_shape or l.gem_subfamily or "",
                "carat": l.gem_carat or 0.0,
                "color": l.gem_color or "",
                "clarity": l.gem_clarity or "",
                "cut": l.gem_cut or "",
                "lab": (l.gem_lab or "").upper(),
                "cert_number": l.gem_cert_number or "",
                "price_usd": round(l.standard_price or 0.0, 2),
                "delivery": l.gem_delivery_tier or "Inmediato",
            })

        api_list = []
        if "corpdiam.supplier.feed.item" in self.env and "corpdiam" in (self.env.company.name or "").lower():
            Feed = self.env["corpdiam.supplier.feed.item"].sudo()
            dom_api = [("active", "=", True)] if "active" in Feed._fields else []
            if q:
                dom_api += ["|", "|", "|", ("supplier_sku", "ilike", q), ("cert_number", "ilike", q), ("shape", "ilike", q), ("color", "ilike", q)]
            order_fld = "price_usd asc" if "price_usd" in Feed._fields else "id desc"
            feeds = Feed.search(dom_api, order=order_fld, limit=20)
            for f in feeds:
                orig = getattr(f, "origin", None) or getattr(f, "country", None) or "Internacional"
                p_usd = getattr(f, "price_usd", None) or getattr(f, "total_price_usd", 0.0) or 0.0
                api_list.append({
                    "source": "api",
                    "feed_id": f.id,
                    "name": f.supplier_sku or f.cert_number or f"API-{f.id}",
                    "provider": getattr(f, "supplier_name", None) or (f.source_id.name if getattr(f, "source_id", False) else "API"),
                    "origin": orig,
                    "shape": f.shape or "",
                    "carat": f.carat or 0.0,
                    "color": f.color or "",
                    "clarity": f.clarity or "",
                    "cut": f.cut or "",
                    "lab": (f.lab or "").upper(),
                    "cert_number": f.cert_number or "",
                    "price_usd": round(float(p_usd), 2),
                    "delivery": "1-2 SEM" if str(orig).upper() in ("USA", "US", "MX") else "3-4 SEM",
                })
        return {"local": local_list, "api": api_list}

    @api.model
    def action_replace_po_line_gem_manual(self, po_line_id, payload, reason=""):
        """Create a brand-new stock.lot from manual replacement specs (Vault-style) and apply it to the PO line."""
        po_line = self.env["purchase.order.line"].sudo().browse(int(po_line_id or 0))
        if not po_line.exists():
            raise UserError(_("Línea de Orden de Compra no encontrada."))
        po = po_line.order_id.sudo()
        posted_bills = po.invoice_ids.filtered(lambda m: m.state == "posted")
        if posted_bills:
            raise UserError(
                _("Bloqueo contable: la OC %s ya tiene factura de proveedor contabilizada (%s).")
                % (po.name, ", ".join(posted_bills.mapped("name")))
            )

        p = payload or {}
        kind = p.get("gem_kind") or "diamond_lab"
        prod = self.env["product.product"].sudo().search([("product_tmpl_id.gem_master_kind", "=", kind)], limit=1)
        if not prod:
            prod = po_line.product_id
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
        folio = (p.get("folio") or "").strip()
        if not folio:
            prefix = "R-LAB" if kind == "diamond_lab" else ("R-NAT" if kind == "diamond_natural" else "R-GEM")
            suffix = cert[-6:] if len(cert) >= 4 else str(fields.Datetime.now().strftime("%m%d%H%M"))
            folio = f"{prefix}-{suffix}"
            if Lot.search_count([("name", "=", folio)]):
                folio = f"{folio}-{po_line.id}"

        cost_usd = float(p.get("cost_usd") or 0.0)
        lot_vals = {
            "name": folio,
            "product_id": prod.id,
            "company_id": po.company_id.id,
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

        res = self.action_replace_po_line_gem(po_line_id, new_lot_id=new_lot.id, reason=reason)
        if cost_usd > 0:
            po_line.write({"price_unit": cost_usd, "tax_ids": [(5, 0, 0)]})
        if p.get("vendor_name"):
            po.message_post(body=Markup("🏷️ Proveedor de reemplazo indicado: <b>%s</b> (Origen: %s). %s") % (
                p.get("vendor_name"), p.get("origin") or "—", (p.get("notes") or "").strip()
            ))
        return res



    @api.model
    def action_gem_purchase_confirm_po(self, po_id):
        """Confirm RFQ -> Purchase Order directly from Centro de Compras (respecting Finance Gates)."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        if po.state in ("purchase", "done"):
            return {"ok": True, "po_name": po.name, "state": po.state, "message": f"{po.name} ya está confirmada."}
        po.order_line.filtered(lambda l: not l.display_type).write({"tax_ids": [(5, 0, 0)]})
        po.with_company(po.company_id).button_confirm()
        if (po.gem_purchase_stage or "pending") in ("pending", "requested"):
            now = fields.Datetime.now()
            po.write({"gem_purchase_stage": "sourcing", "gem_date_sourcing": po.gem_date_sourcing or now})
        return {"ok": True, "po_name": po.name, "state": po.state, "message": f"Orden de Compra {po.name} confirmada."}

    @api.model
    def action_gem_purchase_create_bill(self, po_id, vendor_ref="", invoice_date=False, indirect_iva=0.0, indirect_freight=0.0, attachments=None, is_combinado=False):
        """Create draft vendor bill directly from Centro de Compras, optionally adding IVA / Freight as indirect lines."""
        po = self.sudo().browse(int(po_id or 0))
        if not po.exists():
            raise UserError(_("Orden de compra no encontrada."))
        if po.state not in ("purchase", "done"):
            raise UserError(_("Primero confirma la Orden de Compra %s antes de generar su factura.") % po.name)
        res_act = po.with_company(po.company_id).action_create_invoice()
        bill_id = res_act.get("res_id") if isinstance(res_act, dict) else False
        bill = self.env["account.move"].with_company(po.company_id).sudo().browse(bill_id) if bill_id else po.invoice_ids.sorted("id", reverse=True)[:1]
        if is_combinado and bill and "gem_is_combinado" in bill._fields:
            bill.sudo().write({"gem_is_combinado": True})
        if not bill:
            raise UserError(_("No se pudo generar la factura borrador para %s.") % po.name)
        vals = {}
        if vendor_ref:
            vals["ref"] = vendor_ref.strip()
        vals["invoice_date"] = invoice_date or fields.Date.context_today(self)
        bill.write(vals)
        extra_lines = []
        iva_amt = float(indirect_iva or 0.0)
        fr_amt = float(indirect_freight or 0.0)
        Prod = self.env["product.product"].with_company(po.company_id).sudo()
        has_lc_flag = "is_landed_costs_line" in self.env["account.move.line"]._fields
        if iva_amt > 0:
            prod_wire = Prod.search([("default_code", "=", "VAULT-LC-WIRE")], limit=1)
            line_vals = {
                "name": f"Wire Transfer / Comisión transferencia ({po.name})",
                "quantity": 1.0,
                "price_unit": iva_amt,
                "tax_ids": [(5, 0, 0)],
            }
            if prod_wire:
                line_vals["product_id"] = prod_wire.id
                if has_lc_flag and prod_wire.landed_cost_ok:
                    line_vals["is_landed_costs_line"] = True
            extra_lines.append((0, 0, line_vals))
        if fr_amt > 0:
            prod_ship = Prod.search([("default_code", "=", "VAULT-LC-SHIPPING")], limit=1)
            line_vals = {
                "name": f"Shipping / Envío proveedor ({po.name})",
                "quantity": 1.0,
                "price_unit": fr_amt,
                "tax_ids": [(5, 0, 0)],
            }
            if prod_ship:
                line_vals["product_id"] = prod_ship.id
                if has_lc_flag and prod_ship.landed_cost_ok:
                    line_vals["is_landed_costs_line"] = True
            extra_lines.append((0, 0, line_vals))
        if extra_lines:
            bill.write({"invoice_line_ids": extra_lines})
        if (po.gem_purchase_stage or "pending") in ("pending", "requested", "sourcing", "production"):
            po.write({"gem_purchase_stage": "invoiced", "gem_date_invoiced": po.gem_date_invoiced or fields.Datetime.now()})
        created_atts = self.env["ir.attachment"].sudo()
        main_att = False
        for att in (attachments or []):
            fname = (att.get("name") or "factura_proveedor.pdf").strip()
            b64 = (att.get("datas_b64") or "").strip()
            if not b64:
                continue
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            rec_att = self.env["ir.attachment"].sudo().create({
                "name": fname,
                "type": "binary",
                "datas": b64,
                "res_model": "account.move",
                "res_id": bill.id,
                "mimetype": att.get("mimetype") or False,
            })
            created_atts |= rec_att
            if not main_att and fname.lower().endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
                main_att = rec_att
        if main_att and "message_main_attachment_id" in bill._fields:
            bill.write({"message_main_attachment_id": main_att.id})
        if created_atts:
            att_names = ", ".join(created_atts.mapped("name"))
            bill.message_post(
                body=Markup("📎 Factura de proveedor adjuntada por <b>%s</b> desde Sourcing (%s): %s")
                % (self.env.user.name, po.name, att_names),
                attachment_ids=created_atts.ids,
            )
            po.message_post(
                body=Markup("🧾 Factura proveedor registrada (%s) con adjunto(s): <b>%s</b>.")
                % (vendor_ref or bill.name, att_names),
            )
        # Notify Finance / Accounts Payable (Lorena / Brenda)
        if "corpdiam.notification" in self.env:
            Notif = self.env["corpdiam.notification"]
            fin_users = Notif._get_role_users("finance", company=po.company_id)
            lorena = self.env["res.users"].sudo().search([("name", "ilike", "lorena"), ("active", "=", True)])
            recipients = fin_users | lorena
            if recipients:
                Notif.notify_users(
                    recipients,
                    title=f"Nueva Factura Proveedor: {po.partner_id.name} ({po.name})",
                    body=f"Ref: {vendor_ref or '—'} · Total: {round(bill.amount_total, 2)} {bill.currency_id.name}. {len(created_atts)} archivo(s) adjunto(s) listo(s) para pago.",
                    category="finance",
                    level="info",
                    icon="fa-file-pdf-o",
                    res_model="account.move",
                    res_id=bill.id,
                    company=po.company_id,
                )
        return {
            "ok": True,
            "bill_id": bill.id,
            "bill_name": bill.name or f"Borrador #{bill.id}",
            "amount_total": round(bill.amount_total, 2),
            "attachments_count": len(created_atts),
        }

    @api.model
    def action_gem_purchase_set_line_status(self, line_id, status="normal", prod_eta=""):
        """Update individual piece status & production lead time inside a PO, notifying ONLY that piece's salesperson."""
        import re
        line = self.env["purchase.order.line"].sudo().browse(int(line_id or 0))
        if not line.exists():
            raise UserError(_("Línea de compra no encontrada."))
        valid = {"normal", "production", "loan", "ready_ship", "received"}
        st = status if status in valid else "normal"
        eta_txt = (prod_eta or "").strip()
        line.write({
            "gem_line_status": st,
            "gem_line_prod_eta": eta_txt,
        })
        po = line.order_id.sudo()
        st_labels = {
            "normal": "Sigue OC",
            "production": "En Producción",
            "loan": "En Préstamo",
            "ready_ship": "Listo para Envío",
            "received": "Recibida",
        }
        st_lbl = st_labels.get(st, st)
        eta_part = f" · Tiempo/Fecha: {eta_txt}" if eta_txt else ""
        po.message_post(
            body=Markup("🔹 Estatus individual actualizado en <b>%s</b>: <b>%s</b>%s.")
            % ((line.name or "")[:80], st_lbl, eta_part)
        )
        # Notify linked salesperson(s) for THIS specific piece (100% anonymized)
        if st in ("production", "loan", "ready_ship"):
            SO = self.env["sale.order"].sudo()
            sos = self.env["sale.order.line"].sudo().search([("gem_purchase_order_id", "=", po.id)]).mapped("order_id")
            names = re.findall(r"\bS\d{4,6}\b", line.name or "")
            if names:
                exact_sos = SO.search([("name", "in", names), ("state", "!=", "cancel")])
                if exact_sos:
                    sos = exact_sos
            Notif = self.env["corpdiam.notification"] if "corpdiam.notification" in self.env else False
            for so in sos:
                msg = f"Una pieza de tu pedido pasó a {st_lbl}{eta_part}."
                try:
                    so.message_post(body=Markup("📍 <b>Seguimiento por Pieza · %s</b><br/>%s") % (st_lbl, msg), subtype_xmlid="mail.mt_note")
                except Exception:
                    pass
                if Notif is not False and so.user_id:
                    Notif.notify_users(
                        so.user_id,
                        title=f"Pedido {so.name}: Pieza {st_lbl}",
                        body=f"Cliente: {so.partner_id.name or '—'} · {msg}",
                        category="sales",
                        level="warning" if st in ("production", "loan") else "info",
                        icon="fa-cogs" if st == "production" else "fa-clock-o",
                        res_model="sale.order",
                        res_id=so.id,
                        company=so.company_id,
                    )
        return {
            "ok": True,
            "line_id": line.id,
            "gem_line_status": st,
            "gem_line_status_label": st_lbl,
            "gem_line_prod_eta": eta_txt,
        }


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    gem_line_status = fields.Selection(
        [
            ("normal", "Sigue OC"),
            ("production", "En Producción"),
            ("loan", "En Préstamo"),
            ("ready_ship", "Listo p/ Envío"),
            ("received", "Recibida"),
        ],
        string="Estatus Individual Pieza",
        default="normal",
        copy=False,
    )
    gem_line_prod_eta = fields.Char(
        string="Tiempo / Fecha Producción",
        copy=False,
    )
    gem_restock_source_lot_id = fields.Many2one(
        "stock.lot",
        string="Pieza Modelo (Resurtido)",
        index=True,
        copy=False,
        help="Si esta compra es resurtido de una pieza existente, al recibirla el nuevo folio heredará automáticamente ficha técnica y media.",
    )

    def _compute_tax_id(self):
        super()._compute_tax_id()
        for line in self:
            if line.product_id and (
                getattr(line.product_id.product_tmpl_id, "is_gem_vault", False)
                or getattr(line.product_id.product_tmpl_id, "gem_master_kind", False)
            ):
                line.tax_ids = False


class StockPickingPartialAlert(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        res = super().button_validate()
        for pk in self:
            if pk.picking_type_code == "incoming" and pk.purchase_id and pk.state == "done":
                backorders = self.sudo().search([
                    ("backorder_id", "=", pk.id),
                    ("state", "not in", ("done", "cancel")),
                ])
                if backorders:
                    po = pk.purchase_id.sudo()
                    ordered_total = sum(l.product_qty for l in po.order_line.filtered(lambda x: not x.display_type))
                    received_total = sum(l.qty_received for l in po.order_line.filtered(lambda x: not x.display_type))
                    missing = [
                        f"{(m.product_id.name or m.name)[:45]} (faltan {m.product_uom_qty:.0f})"
                        for bo in backorders for m in bo.move_ids.filtered(lambda x: x.state != "cancel")
                    ]
                    if hasattr(po, "_notify_partial_reception_alert"):
                        po._notify_partial_reception_alert(pk, int(round(received_total)), int(round(ordered_total)), missing)
        return res


class StockMoveQC(models.Model):
    _inherit = "stock.move"

    gem_qc_state = fields.Selection(
        [
            ("pending", "Pendiente Calidad"),
            ("passed", "Sí Pasa"),
            ("failed", "No Pasa"),
        ],
        string="Control de Calidad",
        default="pending",
        copy=False,
    )
    gem_qc_note = fields.Char(string="Motivo / Observación Calidad", copy=False)
    gem_qc_decision = fields.Selection(
        [
            ("pending", "Pendiente Decisión"),
            ("keep_stock", "Aceptar para Stock / Taller"),
            ("return_vendor", "Devolución a Proveedor"),
        ],
        string="Decisión Post-Calidad",
        default="pending",
        copy=False,
    )
    gem_qc_date = fields.Datetime(string="Fecha Calidad", copy=False)
    gem_qc_user_id = fields.Many2one("res.users", string="Revisado por", copy=False)
    gem_partial_cancel_reason = fields.Char(string="Motivo Cancelación Parcial", copy=False)
