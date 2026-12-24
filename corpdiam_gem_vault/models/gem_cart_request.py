from datetime import timedelta
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class CorpdiamGemCartRequest(models.Model):
    _name = "corpdiam.gem.cart.request"
    _description = "Carrito de Hold / Cotización a Compras"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(
        string="Folio Carrito",
        required=True,
        copy=False,
        readonly=True,
        default="New",
        index=True,
    )
    request_type = fields.Selection(
        [
            ("hold", "Carrito de Hold"),
            ("quote", "Carrito de Cotización"),
        ],
        string="Tipo de Solicitud",
        required=True,
        default="hold",
        index=True,
        tracking=True,
    )
    state = fields.Selection(
        [
            ("requested", "Solicitado a Compras"),
            ("requested_supplier", "Solicitado a Proveedor"),
            ("approved", "Aprobado por Proveedor"),
            ("converted", "Convertido a Venta"),
            ("rejected", "Sin Disponibilidad / Rechazado"),
            ("cancelled", "Cancelado"),
        ],
        string="Estado",
        required=True,
        default="requested",
        index=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    user_id = fields.Many2one(
        "res.users",
        string="Vendedora / Solicitante",
        required=True,
        default=lambda self: self.env.user,
        index=True,
        tracking=True,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Cliente",
        index=True,
        tracking=True,
    )
    supplier_id = fields.Many2one(
        "res.partner",
        string="Proveedor",
        domain="[('supplier_rank', '>', 0)]",
    )
    note = fields.Text(string="Notas de Vendedora")
    buyer_note = fields.Text(string="Comentarios de Compras / Proveedor")
    is_big_sale = fields.Boolean(string="Venta Grande (≥ $100,000 MXN)", default=False)
    request_source = fields.Selection(
        [("catalog", "Catálogo Proveedor"), ("manual", "Cotización Manual")],
        string="Origen de Solicitud",
        default="catalog",
    )
    requested_extras = fields.Char(string="Extras Solicitados")
    sub_supplier_name = fields.Char(string="Subproveedor (Solo referencia)")
    approved_by_id = fields.Many2one("res.users", string="Aprobado por (Compras)", readonly=True)
    supplier_requested_at = fields.Datetime(string="Solicitado a Proveedor el", readonly=True)
    supplier_requested_by_id = fields.Many2one("res.users", string="Solicitado a Prov. por", readonly=True)
    approved_date = fields.Datetime(string="Fecha Aprobación", readonly=True)
    expires_at = fields.Datetime(string="Vigencia / Caducidad", tracking=True)
    is_expired = fields.Boolean(string="Vencido", compute="_compute_is_expired")
    sale_order_id = fields.Many2one(
        "sale.order",
        string="Orden de Venta Generada",
        readonly=True,
        copy=False,
    )
    purchase_order_id = fields.Many2one(
        "purchase.order",
        string="Orden de Compra Generada",
        readonly=True,
        copy=False,
    )
    line_ids = fields.One2many(
        "corpdiam.gem.cart.request.line",
        "request_id",
        string="Piezas del Carrito",
    )
    line_count = fields.Integer(string="# Piezas", compute="_compute_totals", store=True)
    total_old_mxn = fields.Float(string="Total Anterior (MXN)", compute="_compute_totals", store=True)
    total_new_mxn = fields.Float(string="Total Confirmado (MXN)", compute="_compute_totals", store=True)

    @api.depends("expires_at", "state")
    def _compute_is_expired(self):
        now = fields.Datetime.now()
        for rec in self:
            rec.is_expired = bool(
                rec.expires_at and rec.state == "approved" and now > rec.expires_at
            )

    @api.depends("line_ids", "line_ids.qty", "line_ids.old_price_mxn", "line_ids.new_price_mxn", "line_ids.supplier_available")
    def _compute_totals(self):
        for rec in self:
            avail = rec.line_ids.filtered(lambda l: l.supplier_available)
            rec.line_count = len(rec.line_ids)
            rec.total_old_mxn = sum((l.old_price_mxn or 0.0) * (l.qty or 1.0) for l in avail)
            rec.total_new_mxn = sum(((l.new_price_mxn or l.old_price_mxn or 0.0) * (l.qty or 1.0)) for l in avail)

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == "New":
                code = (
                    "corpdiam.gem.cart.hold"
                    if vals.get("request_type", "hold") == "hold"
                    else "corpdiam.gem.cart.quote"
                )
                vals["name"] = Seq.next_by_code(code) or "CART-0001"
        return super().create(vals_list)

    def _build_supplier_copy_text(self):
        """Plain text formatted for WhatsApp/email for suppliers that don't open PDFs."""
        self.ensure_one()
        kind_label = "SOLICITUD DE HOLD" if self.request_type == "hold" else "SOLICITUD DE COTIZACIÓN"
        lines = [
            f"*{kind_label} — {self.name}*",
            f"Empresa: {self.company_id.name}",
            f"Piezas ({len(self.line_ids)}):",
            "",
        ]
        for idx, line in enumerate(self.line_ids, start=1):
            lot = line.lot_id
            parts = [f"{idx}. Folio {lot.name}"]
            if lot.gem_supplier_sku:
                parts.append(f"SKU: {lot.gem_supplier_sku}")
            if lot.gem_cert_number:
                lab = f"{lot.gem_lab} " if lot.gem_lab and lot.gem_lab != "NONE" else ""
                parts.append(f"Cert: {lab}{lot.gem_cert_number}")
            specs = []
            if lot.gem_shape or lot.gem_subfamily:
                specs.append(lot.gem_shape or lot.gem_subfamily)
            if lot.gem_carat:
                specs.append(f"{lot.gem_carat:.2f}ct")
            if lot.gem_color:
                specs.append(lot.gem_color)
            if lot.gem_clarity:
                specs.append(lot.gem_clarity)
            if lot.gem_measurements_text:
                specs.append(lot.gem_measurements_text)
            if specs:
                parts.append(" ".join(specs))
            lines.append(" | ".join(parts))
        if self.note:
            lines.extend(["", f"Notas: {self.note}"])
        return "\n".join(lines)

    def _serialize_for_ui(self, include_cost=False):
        self.ensure_one()
        state_labels = dict(self._fields["state"].selection)
        type_labels = dict(self._fields["request_type"].selection)
        lines_data = []
        for l in self.line_ids:
            lot = l.lot_id
            effective_new = l.new_price_mxn if l.new_price_mxn > 0 else l.old_price_mxn
            has_counter = bool(
                l.old_price_mxn > 0
                and l.new_price_mxn > 0
                and abs(l.new_price_mxn - l.old_price_mxn) > 0.01
            )
            lines_data.append({
                "id": l.id,
                "lot_id": lot.id,
                "lot_name": lot.name,
                "supplier_sku": lot.gem_supplier_sku or "",
                "cert_number": lot.gem_cert_number or "",
                "lab": lot.gem_lab or "",
                "shape": lot.gem_shape or lot.gem_subfamily or "",
                "carat": lot.gem_carat or 0.0,
                "color": lot.gem_color or "",
                "clarity": lot.gem_clarity or "",
                "measurements": lot.gem_measurements_text or "",
                "kind": lot.gem_kind or "",
                "kind_label": {"diamond_nat": "Natural", "diamond_lab": "Lab", "gem": "Gema", "melee": "Melee", "jewelry": "Joyería"}.get(lot.gem_kind, lot.gem_kind or ""),
                "supplier_name": (getattr(lot, "gem_vendor_id", False) and lot.gem_vendor_id.display_name) or (self.supplier_id.display_name if self.supplier_id else ""),
                "origin": lot.gem_stone_origin or "Internacional",
                "qty": l.qty or 1.0,
                "old_price_mxn": l.old_price_mxn or 0.0,
                "new_price_mxn": l.new_price_mxn or 0.0,
                "effective_price_mxn": (effective_new or 0.0) if l.supplier_available else 0.0,
                "has_counter_price": has_counter,
                "price_delta": round((l.new_price_mxn - l.old_price_mxn), 2) if has_counter else 0.0,
                "cost_usd": (l.cost_usd or 0.0) if include_cost else 0.0,
                "supplier_status": getattr(l, "supplier_status", None) or ("available" if l.supplier_available else "rejected"),
                "production_lead_time": getattr(l, "production_lead_time", "") or "",
                "is_alternative": bool(getattr(l, "is_alternative", False)),
                "alt_description": getattr(l, "alt_description", "") or "",
                "alt_cert": getattr(l, "alt_cert", "") or "",
                "parent_line_id": l.parent_line_id.id if getattr(l, "parent_line_id", False) else False,
                "supplier_available": bool(l.supplier_available),
                "supplier_reject_reason": l.supplier_reject_reason or "",
                "approved_at": l.approved_at.strftime("%d/%m/%Y %H:%M") if l.approved_at else "",
                "note": l.note or "",
                "cert_lab": (getattr(l, "cert_lab", "") or (l.lot_id.gem_lab if l.lot_id else "") or "").upper(),
                "line_supplier_id": l.line_supplier_id.id if getattr(l, "line_supplier_id", False) else False,
                "line_supplier_name": l.line_supplier_id.name if getattr(l, "line_supplier_id", False) else "",
                "sub_supplier_name": getattr(l, "sub_supplier_name", "") or "",
            })
        return {
            "id": self.id,
            "name": self.name,
            "request_type": self.request_type,
            "request_type_label": type_labels.get(self.request_type, self.request_type),
            "state": self.state,
            "state_label": state_labels.get(self.state, self.state),
            "company_id": self.company_id.id,
            "company_name": self.company_id.name,
            "user_id": self.user_id.id,
            "user_name": self.user_id.name,
            "partner_id": self.partner_id.id if self.partner_id else False,
            "partner_name": self.partner_id.name if self.partner_id else "",
            "supplier_id": self.supplier_id.id if self.supplier_id else False,
            "supplier_name": self.supplier_id.name if self.supplier_id else "",
            "note": self.note or "",
            "buyer_note": self.buyer_note or "",
            "is_big_sale": bool(getattr(self, "is_big_sale", False) or (self.total_old_mxn or 0.0) >= 100000.0 or (self.total_new_mxn or 0.0) >= 100000.0),
            "request_source": getattr(self, "request_source", "catalog") or "catalog",
            "requested_extras": getattr(self, "requested_extras", "") or "",
            "sub_supplier_name": getattr(self, "sub_supplier_name", "") or "",
            "supplier_requested_at": self.supplier_requested_at.strftime("%d/%m/%Y %H:%M") if self.supplier_requested_at else "",
            "supplier_requested_by_name": self.supplier_requested_by_id.name if self.supplier_requested_by_id else "",
            "approved_by_name": self.approved_by_id.name if self.approved_by_id else "",
            "approved_date": self.approved_date.strftime("%d/%m/%Y %H:%M") if self.approved_date else "",
            "expires_at": self.expires_at.strftime("%d/%m/%Y %H:%M") if self.expires_at else "",
            "is_expired": bool(self.is_expired),
            "hours_left": max(0, int((self.expires_at - fields.Datetime.now()).total_seconds() // 3600)) if (self.expires_at and not self.is_expired and self.state == "approved") else 0,
            "create_date": self.create_date.strftime("%d/%m/%Y %H:%M") if self.create_date else "",
            "sale_order_id": self.sale_order_id.id if self.sale_order_id else False,
            "sale_order_name": self.sale_order_id.name if self.sale_order_id else "",
            "purchase_order_id": self.purchase_order_id.id if self.purchase_order_id else False,
            "purchase_order_name": self.purchase_order_id.name if self.purchase_order_id else "",
            "line_count": len(lines_data),
            "total_old_mxn": self.total_old_mxn,
            "total_new_mxn": self.total_new_mxn,
            "pdf_url": f"/report/pdf/corpdiam_gem_vault.report_gem_cart_request/{self.id}",
            "copy_text": self._build_supplier_copy_text(),
            "lines": lines_data,
        }

    @api.model
    def create_cart_request(self, request_type, lot_entries, partner_id=False, company_id=False, note="", is_big_sale=False, request_source="catalog", requested_extras=""):
        """Create a Hold (HOLD-XXXX) or Quote (COT-XXXX) cart request from the Visual Gem Catalog."""
        if request_type not in ("hold", "quote"):
            raise UserError(_("Tipo de carrito inválido (usa 'hold' o 'quote')."))
        if not lot_entries:
            raise UserError(_("Agrega al menos una pieza al carrito antes de enviarlo a Compras."))
        if not partner_id:
            raise UserError(_("Debes asignar un cliente antes de solicitar un Hold o Cotización."))

        Lot = self.env["stock.lot"].sudo()
        line_cmds = []
        for entry in lot_entries:
            lot = Lot.browse(int(entry.get("lot_id") or 0))
            if not lot.exists() or not lot.is_gem_vault:
                continue
            qty = float(entry.get("qty") or 1.0)
            if lot.gem_kind != "melee":
                qty = 1.0
            old_price = lot._get_effective_sale_price(tier="oro") or 0.0
            line_cmds.append((0, 0, {
                "lot_id": lot.id,
                "qty": qty,
                "old_price_mxn": old_price,
                "new_price_mxn": 0.0,
                "supplier_available": True,
            }))

        if not line_cmds:
            raise UserError(_("No se encontraron piezas válidas para el carrito."))

        cid = int(company_id) if company_id and int(company_id) in self.env.companies.ids else self.env.company.id
        vals = {
            "request_type": request_type,
            "company_id": cid,
            "user_id": self.env.user.id,
            "partner_id": int(partner_id) if partner_id else False,
            "note": (note or "").strip(),
            "is_big_sale": bool(is_big_sale),
            "request_source": request_source if request_source in ("catalog", "manual") else "catalog",
            "requested_extras": (requested_extras or "").strip(),
            "line_ids": line_cmds,
        }
        rec = self.create(vals)
        rec.message_post(
            body=_("Solicitud <b>%s</b> (%s) enviada a Compras por %s con %s pieza(s).")
            % (
                rec.name,
                "Hold" if request_type == "hold" else "Cotización",
                self.env.user.name,
                len(rec.line_ids),
            )
        )
        Notif = self.env["corpdiam.notification"]
        compras_users = Notif._get_role_users("purchases", company=rec.company_id)
        corp_comp = self.env["res.company"].sudo().search([("name", "ilike", "CORPDIAM")], limit=1)
        if corp_comp and corp_comp.id != rec.company_id.id:
            compras_users |= Notif._get_role_users("purchases", company=corp_comp)
        grp_sys = self.env.ref("base.group_system", raise_if_not_found=False)
        if grp_sys:
            compras_users |= grp_sys.sudo().user_ids.filtered(lambda u: u.active and not u.share)
        t_lbl = "Hold" if rec.request_type == "hold" else "Cotización"
        art = "Nuevo" if rec.request_type == "hold" else "Nueva"
        Notif.notify_users(
            compras_users,
            title=f"{art} {t_lbl}: {rec.name}",
            body=f"{rec.user_id.name} ({rec.company_id.name}) solicitó {len(rec.line_ids)} pieza(s) para {rec.partner_id.name or 'Sin cliente'}.",
            category="holds",
            level="warning",
            icon="fa-bookmark",
            action_tag="corpdiam_gem_purchases.compras_app_action",
            company=rec.company_id,
            include_actor=True,
        )
        return rec._serialize_for_ui(include_cost=False)

    @api.model
    def get_my_cart_requests(self, limit=60, include_converted=False, search="", state_filter=""):
        """Return the seller's own Hold/Quote carts (or all for managers) for the Catalog 'Mis Carritos' drawer."""
        is_mgr = self.env.is_superuser() or self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager")
        domain = [("company_id", "=", self.env.company.id)]
        if not is_mgr:
            domain.append(("user_id", "=", self.env.user.id))
        sf = (state_filter or "").strip()
        if sf and sf != "all":
            domain.append(("state", "=", sf))
        elif not include_converted:
            domain.append(("state", "!=", "converted"))
        q = (search or "").strip()
        if q:
            domain.extend([
                "|", "|",
                ("name", "ilike", q),
                ("partner_id.name", "ilike", q),
                ("line_ids.lot_id.name", "ilike", q),
            ])
        recs = self.sudo().search(domain, order="id desc", limit=int(limit or 60))
        return [r._serialize_for_ui(include_cost=is_mgr) for r in recs]

    @api.model
    def get_purchases_cart_requests(self, request_type=None, state=None, limit=80):
        """Return Hold/Quote carts for the Centro de Compras hub."""
        domain = []
        if request_type in ("hold", "quote"):
            domain.append(("request_type", "=", request_type))
        if state and state != "all":
            if state in ("pending", "requested"):
                domain.append(("state", "in", ("requested", "pending")))
            else:
                domain.append(("state", "=", state))
        recs = self.sudo().search(domain, order="id desc", limit=limit)
        return [r._serialize_for_ui(include_cost=True) for r in recs]

    def action_mark_requested_supplier(self, supplier_id=False, buyer_note=""):
        """Mark a Hold or Quote cart as already sent/requested to the supplier before supplier approval."""
        self.ensure_one()
        if self.state in ("approved", "converted", "cancelled", "rejected"):
            raise UserError(_("Este carrito ya está en estado '%s' y no puede marcarse como Solicitado a Proveedor.") % self.state)
        vals = {
            "state": "requested_supplier",
            "supplier_requested_at": fields.Datetime.now(),
            "supplier_requested_by_id": self.env.user.id,
        }
        if supplier_id:
            vals["supplier_id"] = int(supplier_id)
        if sub_supplier_name is not None:
            vals["sub_supplier_name"] = (sub_supplier_name or "").strip()
        if buyer_note:
            vals["buyer_note"] = buyer_note
        self.sudo().write(vals)
        self.sudo().message_post(
            body=_("📤 <b>Solicitado a Proveedor</b> por %s. En espera de confirmación y costos del proveedor.") % self.env.user.name
        )
        self.env["corpdiam.notification"].notify_users(
            self.user_id,
            title=f"Solicitado a Proveedor: {self.name}",
            body=f"{self.env.user.name} ya envió tu solicitud ({len(self.line_ids)} pieza(s)) al proveedor.",
            category="holds",
            level="info",
            icon="fa-paper-plane",
            action_tag="corpdiam_gem_vault.gem_catalog_action",
            company=self.company_id,
        )
        return self._serialize_for_ui(include_cost=True)

    def action_approve_by_supplier(self, line_updates=None, buyer_note="", supplier_id=False, expiry_hours=48, sub_supplier_name=""):
        """Approve a Hold or Quote cart from Compras, recording supplier prices (for counter-price) and availability."""
        self.ensure_one()
        if self.state in ("converted", "cancelled"):
            raise UserError(_("Este carrito ya está en estado '%s' y no puede modificarse.") % self.state)

        updates_by_id = {int(u["id"]): u for u in (line_updates or []) if u.get("id")}
        approved_count = 0
        rejected_count = 0
        rejected_reasons = []
        LineModel = self.env["corpdiam.gem.cart.request.line"].sudo()
        for line in self.line_ids:
            upd = updates_by_id.get(line.id)
            if upd:
                st = upd.get("supplier_status") or ("available" if bool(upd.get("supplier_available", True)) else "rejected")
                if st not in ("available", "production", "rejected"):
                    st = "available"
                avail = st in ("available", "production")
                new_price = float(upd.get("new_price_mxn") or 0.0)
                cost_usd = float(upd.get("cost_usd") or 0.0)
                rej_reason = (upd.get("supplier_reject_reason") or "").strip() if st == "rejected" else ""
                prod_time = (upd.get("production_lead_time") or "").strip() if st == "production" else ""
                ln_vals = {
                    "supplier_status": st,
                    "supplier_available": avail,
                    "supplier_reject_reason": rej_reason,
                    "production_lead_time": prod_time,
                    "line_supplier_id": int(upd.get("line_supplier_id") or 0) or False,
                    "sub_supplier_name": (upd.get("sub_supplier_name") or "").strip(),
                    "new_price_mxn": (new_price if new_price > 0 else line.new_price_mxn) if avail else 0.0,
                    "cost_usd": cost_usd if avail else 0.0,
                    "note": (upd.get("note") or line.note or "").strip(),
                }
                if avail and not line.approved_at:
                    ln_vals["approved_at"] = fields.Datetime.now()
                elif not avail:
                    ln_vals["approved_at"] = False
                line.write(ln_vals)
                for alt in (upd.get("alternatives") or []):
                    alt_desc = (alt.get("alt_description") or "").strip()
                    if not alt_desc:
                        continue
                    LineModel.create({
                        "request_id": self.id,
                        "lot_id": line.lot_id.id if line.lot_id else False,
                        "parent_line_id": line.id,
                        "is_alternative": True,
                        "alt_description": alt_desc,
                        "alt_cert": (alt.get("alt_cert") or "").strip(),
                        "cost_usd": float(alt.get("cost_usd") or 0.0),
                        "new_price_mxn": float(alt.get("new_price_mxn") or 0.0),
                        "supplier_status": "available",
                        "supplier_available": True,
                        "approved_at": fields.Datetime.now(),
                    })
                if avail:
                    approved_count += 1
                    if self.request_type == "hold" and line.lot_id.gem_kind != "melee" and line.lot_id.gem_state in ("available", "hold"):
                        line.lot_id.sudo()._set_gem_state("hold", reason=f"Hold aprobado desde {self.name}")
                        if "corpdiam.gem.hold" in self.env:
                            Hold = self.env["corpdiam.gem.hold"].sudo()
                            existing_h = Hold.search([("lot_id", "=", line.lot_id.id), ("state", "=", "active")], limit=1)
                            if not existing_h:
                                Hold.create({
                                    "company_id": self.company_id.id,
                                    "lot_id": line.lot_id.id,
                                    "salesperson_id": self.user_id.id,
                                    "partner_id": self.partner_id.id or False,
                                    "duration_days": 10,
                                    "notes": f"Sincronizado automáticamente desde carrito {self.name}.",
                                })
                else:
                    rejected_count += 1
                    rejected_reasons.append(f"{line.lot_id.name}: {rej_reason or 'Sin disponibilidad'}")
                    if line.lot_id and "corpdiam.gem.hold" in self.env:
                        Hold = self.env["corpdiam.gem.hold"].sudo()
                        active_h = Hold.search([("lot_id", "=", line.lot_id.id), ("state", "=", "active")])
                        if active_h:
                            active_h.write({"state": "released"})
                        if line.lot_id.gem_state == "hold":
                            line.lot_id.sudo()._set_gem_state("available", reason=f"Pieza rechazada en {self.name}")
            else:
                if line.supplier_available:
                    approved_count += 1
                else:
                    rejected_count += 1

        all_rejected = (approved_count == 0 and rejected_count > 0)
        vals = {
            "state": "rejected" if all_rejected else "approved",
            "buyer_note": (buyer_note or self.buyer_note or ("; ".join(rejected_reasons) if all_rejected else "")).strip(),
            "approved_by_id": self.env.user.id,
            "approved_date": fields.Datetime.now(),
        }
        try:
            eh = int(expiry_hours) if expiry_hours not in (None, "", False) else 48
        except (TypeError, ValueError):
            eh = 48
        vals["expires_at"] = False if all_rejected else ((fields.Datetime.now() + timedelta(hours=eh)) if eh > 0 else False)
        if supplier_id:
            vals["supplier_id"] = int(supplier_id)
        self.write(vals)

        if all_rejected:
            self.message_post(
                body=_("❌ Todas las piezas fueron rechazadas por Compras (%s): %s")
                % (self.env.user.name, "; ".join(rejected_reasons) or self.buyer_note)
            )
            self.env["corpdiam.notification"].notify_users(
                self.user_id,
                title=f"Rechazado por Proveedor: {self.name}",
                body=f"No hubo disponibilidad para {self.partner_id.name or 'tu cliente'}. {'; '.join(rejected_reasons)[:160]}",
                category="holds",
                level="danger",
                icon="fa-times-circle",
                action_tag="corpdiam_gem_vault.gem_catalog_action",
                company=self.company_id,
            )
        else:
            partial_txt = f" ({approved_count} disponible(s), {rejected_count} rechazada(s))" if rejected_count else ""
            self.message_post(
                body=_("✅ Aprobado por proveedor / Compras (%s)%s. %s")
                % (self.env.user.name, partial_txt, self.buyer_note or "Disponibilidad confirmada.")
            )
            self.env["corpdiam.notification"].notify_users(
                self.user_id,
                title=f"Aprobado{' Parcialmente' if rejected_count else ''} por Proveedor: {self.name}",
                body=f"Compras confirmó{partial_txt} para {self.partner_id.name or 'tu cliente'}. Ya puedes confirmar la venta en Mis Carritos.",
                category="holds",
                level="warning" if rejected_count else "success",
                icon="fa-check-circle",
                action_tag="corpdiam_gem_vault.gem_catalog_action",
                company=self.company_id,
            )
        return self._serialize_for_ui(include_cost=True)

    def action_reject_cart(self, reason=""):
        self.ensure_one()
        if self.state == "converted":
            raise UserError(_("Este carrito ya fue convertido a venta."))
        self.write({
            "state": "rejected",
            "buyer_note": (reason or self.buyer_note or "Sin disponibilidad con proveedor.").strip(),
        })
        self.message_post(body=_("❌ Carrito rechazado por Compras: %s") % (self.buyer_note or ""))
        self.env["corpdiam.notification"].notify_users(
            self.user_id,
            title=f"Sin Disponibilidad / Rechazado: {self.name}",
            body=f"Motivo: {reason or 'Sin disponibilidad con proveedor'}.",
            category="holds",
            level="danger",
            icon="fa-times-circle",
            action_tag="corpdiam_gem_vault.gem_catalog_action",
            company=self.company_id,
        )
        return self._serialize_for_ui(include_cost=True)

    def action_release_cart(self, reason=""):
        """Allow salesperson to release/cancel an open Hold or Quote directly from Catálogo -> Mis Carritos."""
        self.ensure_one()
        if self.state in ("converted", "cancelled"):
            raise UserError(_("Este carrito ya está en estado '%s' y no puede liberarse.") % self.state)
        Hold = self.env["corpdiam.gem.hold"].sudo() if "corpdiam.gem.hold" in self.env else None
        released_folios = []
        client_lbl = self.partner_id.display_name if self.partner_id else "—"
        for ln in self.line_ids:
            lot = ln.lot_id.sudo()
            if not lot:
                continue
            if Hold is not None:
                active_holds = Hold.search([("lot_id", "=", lot.id), ("state", "=", "active")])
                if active_holds:
                    active_holds.action_release()
            if lot.gem_state in ("hold", "memo"):
                lot.write({"gem_state": "available"})
            lot.message_post(
                body=_(
                    "🔓 <b>Hold / Apartado liberado desde Catálogo</b> por <b>%s</b><br/>"
                    "• Carrito: %s · Cliente: <b>%s</b>%s"
                )
                % (
                    self.env.user.name,
                    self.name,
                    client_lbl,
                    (f"<br/>• Motivo: {reason}" if reason else ""),
                )
            )
            released_folios.append(lot.name)

        self.sudo().write({
            "state": "cancelled",
            "buyer_note": (self.buyer_note + "\n" if self.buyer_note else "") + f"Liberado por {self.env.user.name}" + (f": {reason}" if reason else ""),
        })
        self.sudo().message_post(
            body=_("🔓 Carrito <b>%s</b> liberado por <b>%s</b> (%s). Piezas disponibles nuevamente.")
            % (self.name, self.env.user.name, ", ".join(released_folios) or "—")
        )
        # Notify Holds Monitor (Itzel) in the bell
        if "corpdiam.notification" in self.env:
            mon_grp = self.env.ref("corpdiam_logistics.group_gem_holds_monitor", raise_if_not_found=False)
            if mon_grp:
                mon_users = mon_grp.sudo().user_ids.filtered(lambda u: u.active and not u.share)
                if mon_users:
                    self.env["corpdiam.notification"].notify_users(
                        mon_users,
                        title=f"🔓 Hold Liberado por Ventas: {self.name}",
                        body=f"{self.env.user.name} liberó {', '.join(released_folios)} (Cliente: {client_lbl}). Pieza(s) disponibles nuevamente.",
                        category="holds",
                        level="info",
                        icon="fa-unlock",
                        action_tag="corpdiam_gem_vault.gem_catalog_action",
                        company=self.company_id,
                    )
        return self._serialize_for_ui(include_cost=False)

    def action_update_seller_prices(self, price_updates):
        """Allow salesperson to adjust selling price (MXN) per available line in their Hold/Quote cart before confirming."""
        self.ensure_one()
        if self.state in ("converted", "cancelled", "rejected"):
            raise UserError(_("Este carrito no se puede editar en estado '%s'.") % self.state)
        updates = {int(u["id"]): float(u.get("new_price_mxn") or 0.0) for u in (price_updates or []) if u.get("id")}
        for line in self.line_ids:
            if line.id in updates and line.supplier_available:
                val = updates[line.id]
                if val < 0:
                    raise UserError(_("El precio de venta no puede ser negativo."))
                line.sudo().write({"new_price_mxn": val})
        return self._serialize_for_ui(include_cost=False)

    def action_remove_cart_line(self, line_id):
        """Remove a line from a Hold/Quote cart before conversion to Sale/Purchase."""
        self.ensure_one()
        if self.state in ("converted", "cancelled"):
            raise UserError(_("No puedes editar un carrito ya convertido a venta o cancelado."))
        line = self.line_ids.filtered(lambda l: l.id == int(line_id))
        if not line:
            raise UserError(_("Línea no encontrada en el carrito."))
        lot = line.lot_id.sudo()
        lot_name = lot.name
        line.sudo().unlink()
        if self.request_type == "hold" and lot.gem_state == "hold":
            lot._set_gem_state("available", reason=f"Quitada del carrito {self.name}")
            if "corpdiam.gem.hold" in self.env:
                active_h = self.env["corpdiam.gem.hold"].sudo().search([("lot_id", "=", lot.id), ("state", "=", "active")])
                if active_h:
                    active_h.action_release()
        self.message_post(body=_("🗑️ Pieza <b>%s</b> eliminada del carrito por %s.") % (lot_name, self.env.user.name))
        if not self.line_ids:
            self.sudo().write({"state": "cancelled"})
        return self._serialize_for_ui(include_cost=False)

    def action_add_lot_to_cart(self, lot_id, qty=1.0, replace_line_id=False):
        """Add or replace a piece in an open Hold/Quote cart; if already approved, returns to requested keeping history on approved lines."""
        self.ensure_one()
        if self.state in ("converted", "cancelled"):
            raise UserError(_("No puedes editar un carrito ya convertido a venta o cancelado."))
        lot = self.env["stock.lot"].sudo().browse(int(lot_id))
        if not lot.exists() or not lot.is_gem_vault:
            raise UserError(_("Pieza no encontrada en el catálogo."))
        if lot.gem_kind != "melee" and lot.gem_state == "sold":
            raise UserError(_("La pieza %s ya fue vendida.") % lot.name)
        use_qty = 1.0 if lot.gem_kind != "melee" else max(0.01, float(qty or 1.0))
        if replace_line_id:
            old_line = self.line_ids.filtered(lambda l: l.id == int(replace_line_id))
            if old_line:
                old_lot = old_line.lot_id.sudo()
                old_line.sudo().unlink()
                if self.request_type == "hold" and old_lot.gem_state == "hold":
                    old_lot._set_gem_state("available", reason=f"Reemplazada en carrito {self.name}")
        existing = self.line_ids.filtered(lambda l: l.lot_id.id == lot.id)
        if not existing:
            self.env["corpdiam.gem.cart.request.line"].sudo().create({
                "request_id": self.id,
                "lot_id": lot.id,
                "qty": use_qty,
                "old_price_mxn": lot._get_effective_sale_price(tier="oro") or 0.0,
                "new_price_mxn": 0.0,
                "supplier_available": True,
            })
        if self.state == "approved":
            self.sudo().write({"state": "requested"})
        self.message_post(
            body=_("🔄 Pieza <b>%s</b> agregada al carrito por %s (piezas ya aprobadas conservan su fecha de aprobación).")
            % (lot.name, self.env.user.name)
        )
        return self._serialize_for_ui(include_cost=False)

    def action_confirm_sale_from_cart(self, partner_id=False, auto_confirm=True):
        """Convert an approved Hold/Quote cart into a Sale Order in 1 click using updated supplier prices."""
        self.ensure_one()
        if self.state == "converted" and self.sale_order_id:
            return {
                "order_id": self.sale_order_id.id,
                "order_name": self.sale_order_id.name,
                "added": len(self.sale_order_id.order_line),
            }
        if self.state != "approved":
            raise UserError(_("Solo puedes confirmar venta de un carrito ya Aprobado por Proveedor / Compras."))
        if self.is_expired:
            raise UserError(
                _("Este carrito (%s) venció el %s. Solicita a Compras renovar disponibilidad y precio.")
                % (self.name, self.expires_at.strftime("%d/%m/%Y %H:%M"))
            )

        pid = int(partner_id) if partner_id else (self.partner_id.id if self.partner_id else False)
        if not pid:
            raise UserError(_("Selecciona un cliente para generar la Orden de Venta desde %s.") % self.name)

        avail_lines = self.line_ids.filtered(lambda l: l.supplier_available)
        if not avail_lines:
            raise UserError(_("Ninguna pieza de este carrito fue marcada como disponible por Compras."))

        entries = []
        for l in avail_lines:
            final_price = l.new_price_mxn if l.new_price_mxn > 0 else l.old_price_mxn
            if final_price <= 0:
                raise UserError(
                    _("La pieza %s no tiene precio de venta asignado ($0). Asigna su precio antes de confirmar.")
                    % l.lot_id.name
                )
            entries.append({
                "lot_id": l.lot_id.id,
                "qty": l.qty or 1.0,
                "price_unit": final_price,
            })

        note_parts = [f"Origen Carrito: {self.name}"]
        if self.note:
            note_parts.append(self.note)
        if self.buyer_note:
            note_parts.append(f"Compras: {self.buyer_note}")

        res = self.env["sale.order"].action_create_quotation_from_gem_catalog(
            pid,
            entries,
            company_id=self.company_id.id,
            note="\n".join(note_parts),
        )
        order = self.env["sale.order"].sudo().browse(res["order_id"])
        order.write({"gem_cart_request_id": self.id})
        if auto_confirm and order.state in ("draft", "sent"):
            order.action_confirm()
        res["order_state"] = order.state

        self.sudo().write({
            "state": "converted",
            "partner_id": pid,
            "sale_order_id": order.id,
        })
        self.message_post(
            body=_("🛍️ Venta generada automáticamente: <b>%s</b>.") % order.name
        )
        return res


    def action_create_po_from_cart(self, vendor_id=False):
        """Convert a sold (converted) Hold/Quote cart directly into a Purchase Order and mark its sale lines as purchased (0 duplicates)."""
        self.ensure_one()
        if self.purchase_order_id and self.purchase_order_id.state != "cancel":
            return {
                "ok": True,
                "po_id": self.purchase_order_id.id,
                "po_name": self.purchase_order_id.name,
                "already_exists": True,
            }
        if self.state != "converted" or not self.sale_order_id:
            raise UserError(_("Solo se puede generar Orden de Compra de un carrito ya convertido a Venta."))

        vid = int(vendor_id) if vendor_id else (self.supplier_id.id if self.supplier_id else False)
        if not vid:
            for l in self.line_ids.filtered(lambda x: x.supplier_available):
                if getattr(l.lot_id, "gem_vendor_id", False):
                    vid = l.lot_id.gem_vendor_id.id
                    break
        if not vid:
            raise UserError(_("Selecciona el proveedor para generar la Orden de Compra de %s.") % self.name)

        so = self.sale_order_id.sudo()
        so_lines = so.order_line.filtered(
            lambda sl: sl.gem_lot_id and (not sl.gem_purchase_order_id or sl.gem_purchase_order_id.state == "cancel")
        )
        if not so_lines:
            raise UserError(_("Todas las piezas de %s ya tienen Orden de Compra asignada.") % self.name)

        res = self.env["purchase.order"].with_company(self.company_id).action_create_consolidated_po_from_queue(
            so_lines.ids,
            vid,
            note=f"Generada desde carrito {self.name} ({so.name})",
        )
        self.sudo().write({"purchase_order_id": res["po_id"], "supplier_id": vid})
        self.message_post(body=_("🛒 Orden de Compra <b>%s</b> generada desde %s.") % (res["po_name"], self.name))
        return res

    @api.model
    def action_create_consolidated_po_from_carts(self, cart_ids, vendor_id, note=""):
        """Consolidate multiple sold (converted) Hold/Quote carts into ONE single Purchase Order for a supplier (0 duplicates)."""
        if not cart_ids:
            raise UserError(_("Selecciona al menos un carrito convertido a venta para consolidar."))
        vid = int(vendor_id or 0)
        if not vid:
            raise UserError(_("Selecciona el proveedor destino para la Orden de Compra consolidada."))

        carts = self.sudo().browse([int(x) for x in cart_ids]).exists()
        converted = carts.filtered(lambda c: c.state == "converted" and c.sale_order_id and (not c.purchase_order_id or c.purchase_order_id.state == "cancel"))
        if not converted:
            raise UserError(_("Los carritos seleccionados ya tienen OC generada o aún no están convertidos a venta."))

        sale_lines = self.env["sale.order.line"].sudo().browse()
        for c in converted:
            so_lns = c.sale_order_id.sudo().order_line.filtered(
                lambda sl: sl.gem_lot_id and (not sl.gem_purchase_order_id or sl.gem_purchase_order_id.state == "cancel")
            )
            sale_lines |= so_lns
        if not sale_lines:
            raise UserError(_("Todas las piezas de los carritos seleccionados ya tienen Orden de Compra."))

        cart_names = ", ".join(converted.mapped("name"))
        res = self.env["purchase.order"].with_company(converted[0].company_id).action_create_consolidated_po_from_queue(
            sale_lines.ids,
            vid,
            note=(note or f"OC Consolidada desde carritos: {cart_names}").strip(),
        )
        converted.write({"purchase_order_id": res["po_id"], "supplier_id": vid})
        for c in converted:
            c.message_post(body=_("📦 Consolidado en Orden de Compra <b>%s</b> junto con: %s.") % (res["po_name"], cart_names))
        res["cart_count"] = len(converted)
        return res


    @api.model
    def create_manual_quote_request(self, payload):
        """Create a structured multi-piece Manual Quote request with full Shape/GemType catalogs & conditional photo rules."""
        payload = payload or {}
        items = payload.get("items") or []
        if not items and payload.get("specs"):
            items = [payload]
        if not items:
            raise UserError(_("Agrega al menos una pieza a la cotización manual antes de enviar."))

        note = (payload.get("note") or "").strip()
        partner_id = int(payload.get("partner_id") or 0) or False
        company_id = int(payload.get("company_id") or 0) or self.env.company.id
        extras = (payload.get("requested_extras") or "").strip()

        line_cmds = []
        photos = []
        total_budget = 0.0
        summary_lines = []
        cat_labels = {
            "diamond_lab": "DIAMANTE LAB",
            "diamond_nat": "DIAMANTE NAT",
            "gem": "GEMA",
            "jewelry": "JOYERÍA",
            "melee": "MELEE",
        }

        for idx, it in enumerate(items, 1):
            cat = (it.get("category") or "diamond_lab").strip()
            color_val = str(it.get("color") or "").strip()
            photo_b64 = (it.get("photo_b64") or "").strip()
            photo_required = (
                cat in ("jewelry", "gem")
                or (cat in ("diamond_lab", "diamond_nat") and "fancy" in color_val.lower())
            )
            if photo_required and not photo_b64:
                raise UserError(_("La pieza #%s requiere fotografía de referencia obligatoria.") % idx)

            budget_usd = float(it.get("budget_usd") or 0.0)
            budget = float(it.get("budget_mxn") or 0.0)
            total_budget += (budget_usd * 20.0 if budget_usd > 0 else budget)

            parts = []
            if it.get("specs"):
                parts.append(str(it["specs"]).strip())
            else:
                if cat == "jewelry":
                    for k, lbl in [
                        ("jewelry_type", ""),
                        ("metal", ""),
                        ("size", "Talla/Largo"),
                        ("gem_type", "Gema"),
                        ("stone_nature", ""),
                        ("shape", "Forma"),
                        ("carat", "ct"),
                        ("color", "Color"),
                        ("clarity", ""),
                    ]:
                        v = str(it.get(k) or "").strip()
                        if v:
                            if k == "carat":
                                parts.append(f"{v}ct")
                            elif lbl:
                                parts.append(f"{lbl}: {v}")
                            else:
                                parts.append(v)
                elif cat == "melee":
                    for k, lbl in [
                        ("melee_kind", ""),
                        ("gem_type", ""),
                        ("stone_nature", ""),
                        ("shape", ""),
                        ("measurements", "Med"),
                        ("carat", "Cant/Peso"),
                        ("color", "Color"),
                        ("clarity", ""),
                    ]:
                        v = str(it.get(k) or "").strip()
                        if v:
                            parts.append(f"{lbl}: {v}" if lbl else v)
                elif cat == "gem":
                    for k, lbl in [
                        ("gem_type", ""),
                        ("stone_nature", ""),
                        ("shape", ""),
                        ("carat", "ct"),
                        ("color", "Color"),
                        ("clarity", ""),
                        ("lab", "Lab"),
                        ("ratio", "Ratio"),
                        ("measurements", "Med"),
                    ]:
                        v = str(it.get(k) or "").strip()
                        if v:
                            if k == "carat":
                                parts.append(f"{v}ct")
                            elif lbl:
                                parts.append(f"{lbl}: {v}")
                            else:
                                parts.append(v)
                else:
                    for k, lbl in [
                        ("shape", ""),
                        ("carat", "ct"),
                        ("color", "Color"),
                        ("clarity", ""),
                        ("lab", "Lab"),
                        ("ratio", "Ratio"),
                        ("measurements", "Med"),
                    ]:
                        v = str(it.get(k) or "").strip()
                        if v:
                            if k == "carat":
                                parts.append(f"{v}ct")
                            elif lbl:
                                parts.append(f"{lbl}: {v}")
                            else:
                                parts.append(v)

            if it.get("origin"):
                parts.append(f"Origen: {str(it['origin']).strip()}")
            if it.get("item_note"):
                parts.append(str(it["item_note"]).strip())
            if budget_usd > 0:
                parts.append(f"Presupuesto: ${budget_usd:,.0f} USD")
            elif budget > 0:
                parts.append(f"Presupuesto: ${budget:,.0f} MXN")
            if not parts:
                raise UserError(_("Captura las especificaciones de la pieza #%s.") % idx)

            full_desc = f"[{cat_labels.get(cat, cat.upper())}] " + " · ".join(parts)
            summary_lines.append(full_desc)
            line_cmds.append((0, 0, {
                "lot_id": False,
                "qty": 1.0,
                "old_price_mxn": budget_usd * 20.0 if budget_usd > 0 else budget,
                "cost_usd": budget_usd,
                "new_price_mxn": 0.0,
                "supplier_available": True,
                "alt_description": full_desc,
                "cert_lab": (it.get("lab") or "").strip().upper(),
                "note": full_desc,
            }))
            if photo_b64:
                photos.append((idx, photo_b64))

        is_big_sale = bool(payload.get("is_big_sale") or total_budget >= 100000.0)
        vals = {
            "request_type": "quote",
            "request_source": "manual",
            "company_id": company_id,
            "user_id": self.env.user.id,
            "partner_id": partner_id,
            "note": note,
            "is_big_sale": is_big_sale,
            "requested_extras": extras,
            "line_ids": line_cmds,
        }
        rec = self.create(vals)

        for idx, photo_b64 in photos:
            clean_b64 = photo_b64.split(",", 1)[1] if "," in photo_b64 else photo_b64
            self.env["ir.attachment"].sudo().create({
                "name": f"Ref_{rec.name}_P{idx}.jpg",
                "datas": clean_b64,
                "res_model": "corpdiam.gem.cart.request",
                "res_id": rec.id,
                "mimetype": "image/jpeg",
            })

        rec.message_post(
            body=_("📝 Cotización Manual <b>%s</b> (%s pieza/s) enviada a Compras por %s%s:<br/>%s")
            % (rec.name, len(line_cmds), self.env.user.name, " (💎 VENTA GRANDE)" if is_big_sale else "", "<br/>".join(summary_lines[:10]))
        )
        Notif = self.env["corpdiam.notification"]
        compras_users = Notif._get_role_users("purchases", company=rec.company_id)
        corp_comp = self.env["res.company"].sudo().search([("name", "ilike", "CORPDIAM")], limit=1)
        if corp_comp and corp_comp.id != rec.company_id.id:
            compras_users |= Notif._get_role_users("purchases", company=corp_comp)
        grp_sys = self.env.ref("base.group_system", raise_if_not_found=False)
        if grp_sys:
            compras_users |= grp_sys.sudo().user_ids.filtered(lambda u: u.active and not u.share)
        if compras_users:
            Notif.notify_users(
                compras_users,
                title=f"{'💎 VENTA GRANDE · ' if is_big_sale else ''}Cotización Manual {rec.name} ({len(line_cmds)} pza/s)",
                body=f"{self.env.user.name} solicitó cotización manual: " + " | ".join(summary_lines[:3])[:180],
                category="purchases",
                level="warning" if is_big_sale else "info",
                action_tag="corpdiam_gem_purchases.compras_app",
                res_model="corpdiam.gem.cart.request",
                res_id=rec.id,
            )
        return rec._serialize_for_ui(include_cost=False)

    @api.model
    def action_bulk_import_holds_csv(self, csv_text):
        """Smart round-trip CSV import for Holds & Cotizaciones:
        - Auto-detects comma (,), semicolon (;) from Spanish Excel, or tab delimiters.
        - Matches rows by 'line_id' OR by 'Folio' + 'Pieza' / 'Certificado' (so older CSVs also work!).
        """
        import csv, io
        raw_text = (csv_text or "").lstrip("\ufeff").strip()
        if not raw_text:
            raise UserError(_("El archivo CSV está vacío."))

        # Auto-detect delimiter from header line
        first_line = raw_text.splitlines()[0]
        if first_line.count(";") > first_line.count(","):
            delim = ";"
        elif first_line.count("\t") > first_line.count(","):
            delim = "\t"
        else:
            delim = ","

        reader = csv.DictReader(io.StringIO(raw_text), delimiter=delim)
        LineModel = self.env["corpdiam.gem.cart.request.line"].sudo()
        by_cart = {}
        updated_lines = 0

        for raw_row in reader:
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items() if k is not None}
            line = LineModel.browse()

            # 1) Exact match by line_id
            lid_str = row.get("line_id") or ""
            if lid_str.isdigit():
                cand = LineModel.browse(int(lid_str))
                if cand.exists():
                    line = cand

            # 2) Fallback match by Folio + Pieza / Certificado (supports CSVs without line_id)
            if not line:
                folio = row.get("folio") or ""
                pieza = row.get("pieza") or ""
                cert = row.get("certificado") or ""
                if folio:
                    cart_rec = self.sudo().search([("name", "=", folio)], limit=1)
                    if cart_rec:
                        if pieza:
                            line = cart_rec.line_ids.filtered(lambda l: (l.lot_id and l.lot_id.name == pieza) or (l.alt_description and pieza in l.alt_description))[:1]
                        if not line and cert:
                            line = cart_rec.line_ids.filtered(lambda l: (l.lot_id and l.lot_id.gem_cert_number == cert) or l.alt_cert == cert)[:1]
                        if not line and len(cart_rec.line_ids) == 1:
                            line = cart_rec.line_ids[:1]

            if not line or not line.request_id:
                continue

            raw_st = (row.get("disponibilidad") or "disponible").lower()
            if any(k in raw_st for k in ("no disp", "rechaz", "vendid", "reject")):
                st = "rejected"
            elif any(k in raw_st for k in ("prod", "fabric")):
                st = "production"
            else:
                st = "available"

            upd = {
                "id": line.id,
                "supplier_status": st,
                "supplier_available": st != "rejected",
                "production_lead_time": row.get("tiempo produccion") or row.get("tiempo_produccion") or "",
                "supplier_reject_reason": row.get("motivo rechazo") or row.get("motivo_rechazo") or "",
                "sub_supplier_name": row.get("subproveedor") or "",
                "cost_usd": float((row.get("costo usd") or row.get("costo_usd") or "0").replace("$", "").replace(",", "").strip() or 0.0),
                "new_price_mxn": float((row.get("precio venta mxn") or row.get("precio_venta_mxn") or "0").replace("$", "").replace(",", "").strip() or 0.0),
            }
            by_cart.setdefault(line.request_id.id, []).append(upd)
            updated_lines += 1

        if not by_cart:
            raise UserError(_("No se encontraron filas válidas que coincidan con un Folio/Pieza existente en el CSV. Descarga el CSV con 'CSV Bloque' y vuélvelo a subir."))

        updated_carts = []
        for cid, upds in by_cart.items():
            cart = self.sudo().browse(cid)
            if not cart.exists():
                continue
            for u in upds:
                ln = LineModel.browse(u["id"])
                if not ln.exists():
                    continue
                ln_vals = {
                    "supplier_status": u["supplier_status"],
                    "supplier_available": u["supplier_available"],
                    "production_lead_time": u["production_lead_time"],
                    "supplier_reject_reason": u["supplier_reject_reason"],
                    "sub_supplier_name": u["sub_supplier_name"],
                    "cost_usd": u["cost_usd"],
                }
                if u["new_price_mxn"] > 0:
                    ln_vals["new_price_mxn"] = u["new_price_mxn"]
                ln.write(ln_vals)
            cart.message_post(body=_("📥 CSV cargado: %s pieza(s) actualizadas (pendiente de revisión y aprobación manual por Compras).") % len(upds))
            updated_carts.append(cart.name)
        return {"ok": True, "updated_lines": updated_lines, "updated_carts": updated_carts}


class CorpdiamGemCartRequestLine(models.Model):
    _name = "corpdiam.gem.cart.request.line"
    _description = "Línea de Carrito Hold / Cotización"

    request_id = fields.Many2one(
        "corpdiam.gem.cart.request",
        string="Carrito",
        required=True,
        ondelete="cascade",
        index=True,
    )
    lot_id = fields.Many2one(
        "stock.lot",
        string="Pieza / Lote",
        required=False,
        index=True,
    )
    supplier_status = fields.Selection(
        [
            ("available", "Disponible"),
            ("production", "Producción"),
            ("rejected", "Rechazada"),
        ],
        string="Estatus Proveedor",
        default="available",
    )
    production_lead_time = fields.Char(string="Tiempo de Producción")
    is_alternative = fields.Boolean(string="Opción Alternativa", default=False)
    alt_description = fields.Char(string="Descripción Opción")
    alt_cert = fields.Char(string="Certificado Opción")
    parent_line_id = fields.Many2one("corpdiam.gem.cart.request.line", string="Pieza Base", ondelete="set null")
    qty = fields.Float(string="Cantidad / CTW", default=1.0, digits=(8, 3))
    old_price_mxn = fields.Float(string="Precio Anterior (MXN)", digits="Product Price")
    new_price_mxn = fields.Float(string="Precio Confirmado (MXN)", digits="Product Price")
    cost_usd = fields.Float(string="Costo Proveedor (USD)", digits=(10, 2))
    supplier_available = fields.Boolean(string="Disponible Proveedor", default=True)
    supplier_reject_reason = fields.Char(string="Motivo Rechazo Pieza")
    approved_at = fields.Datetime(string="Aprobado en", readonly=True)
    note = fields.Char(string="Nota")

    line_supplier_id = fields.Many2one("res.partner", string="Proveedor de Línea")
    sub_supplier_name = fields.Char(string="Subproveedor (Referencia)")
    cert_lab = fields.Char(string="Certificadora")
