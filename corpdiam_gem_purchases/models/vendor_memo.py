from datetime import timedelta
from odoo import _, api, fields, models
from odoo.exceptions import UserError

MEMO_STATE_SELECTION = [
    ("draft", "Borrador"),
    ("active", "En Consignación"),
    ("partial", "Liquidación Parcial"),
    ("closed", "Cerrado"),
]

MEMO_LINE_STATUS_SELECTION = [
    ("consignment", "En Consignación"),
    ("sold", "Vendida (Pend. Factura)"),
    ("invoiced", "Liquidada / Facturada"),
    ("returned", "Devuelta a Proveedor"),
]

MEMO_ALERT_SELECTION = [
    ("ok", "Al Día"),
    ("stale_30d", "Sin Movimiento (≥30d)"),
    ("due_soon", "Por Vencer"),
    ("overdue", "Vencido"),
]

KIND_XMLID_MAP = {
    "diamond_nat": "corpdiam_gem_vault.product_master_diamond_natural",
    "diamond_lab": "corpdiam_gem_vault.product_master_diamond_lab",
    "gem": "corpdiam_gem_vault.product_master_gem",
    "jewelry": "corpdiam_gem_vault.product_master_jewelry",
    "melee": "corpdiam_gem_vault.product_master_melee",
}


class CorpdiamVendorMemo(models.Model):
    _name = "corpdiam.vendor.memo"
    _description = "Nota de Consignación / Memo de Proveedor"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Memo", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Proveedor",
        required=True,
        index=True,
        tracking=True,
    )
    memo_ref = fields.Char(string="Ref. Nota de Memo Proveedor", required=True, tracking=True)
    requester_id = fields.Many2one(
        "res.users",
        string="Solicitado por",
        domain=[("share", "=", False)],
        tracking=True,
        index=True,
    )
    requester_name = fields.Char(string="Nombre Solicitante", compute="_compute_requester_name", store=True, readonly=False)
    responsible_id = fields.Many2one(
        "res.users",
        string="Responsable Compras",
        default=lambda self: self.env.user,
        tracking=True,
    )
    date_start = fields.Date(string="Fecha Ingreso", required=True, default=fields.Date.context_today, tracking=True)
    term_days = fields.Integer(string="Plazo Memo (días)", default=90, tracking=True)
    no_movement_alert_days = fields.Integer(string="Alerta Sin Movimiento (días)", default=30)
    date_due = fields.Date(string="Fecha Vencimiento", compute="_compute_date_due", store=True)

    shipment_id = fields.Many2one("corpdiam.gem.shipment", string="Guía de Tráfico", tracking=True)
    indirect_cost_mxn = fields.Float(string="Costos Indirectos Pagados (MXN)", digits="Product Price", tracking=True)
    indirect_cost_notes = fields.Char(string="Detalle Indirectos (Shipping / Aéreo / Chivero)")
    notes = fields.Text(string="Notas")

    state = fields.Selection(
        MEMO_STATE_SELECTION,
        string="Estado",
        required=True,
        default="draft",
        index=True,
        tracking=True,
    )
    line_ids = fields.One2many("corpdiam.vendor.memo.line", "memo_id", string="Piezas en Consignación")
    purchase_order_ids = fields.Many2many(
        "purchase.order",
        "corpdiam_vendor_memo_po_rel",
        "memo_id",
        "po_id",
        string="Órdenes de Compra (Liquidación)",
    )

    total_pieces = fields.Integer(string="Total Piezas", compute="_compute_stats", store=True)
    consignment_pieces = fields.Integer(string="En Consignación", compute="_compute_stats", store=True)
    sold_unbilled_pieces = fields.Integer(string="Vendidas Pend. Fact.", compute="_compute_stats", store=True)
    invoiced_pieces = fields.Integer(string="Liquidadas", compute="_compute_stats", store=True)
    returned_pieces = fields.Integer(string="Devueltas", compute="_compute_stats", store=True)
    total_vendor_cost = fields.Float(string="Costo Total Memo", compute="_compute_stats", store=True)
    sold_unbilled_amount = fields.Float(string="Monto Vendido Pend. Fact.", compute="_compute_stats", store=True)

    days_active = fields.Integer(string="Días Activo", compute="_compute_alert")
    alert_status = fields.Selection(MEMO_ALERT_SELECTION, string="Alerta", compute="_compute_alert")

    @api.depends("requester_id")
    def _compute_requester_name(self):
        for rec in self:
            if rec.requester_id:
                rec.requester_name = rec.requester_id.name

    @api.depends("date_start", "term_days")
    def _compute_date_due(self):
        for rec in self:
            if rec.date_start:
                rec.date_due = rec.date_start + timedelta(days=rec.term_days or 90)
            else:
                rec.date_due = False

    @api.depends("line_ids.status", "line_ids.vendor_cost")
    def _compute_stats(self):
        for rec in self:
            lines = rec.line_ids
            rec.total_pieces = len(lines)
            rec.consignment_pieces = len(lines.filtered(lambda l: l.status == "consignment"))
            sold_unbilled = lines.filtered(lambda l: l.status == "sold")
            rec.sold_unbilled_pieces = len(sold_unbilled)
            rec.invoiced_pieces = len(lines.filtered(lambda l: l.status == "invoiced"))
            rec.returned_pieces = len(lines.filtered(lambda l: l.status == "returned"))
            rec.total_vendor_cost = round(sum(lines.mapped("vendor_cost")), 2)
            rec.sold_unbilled_amount = round(sum(sold_unbilled.mapped("vendor_cost")), 2)

    @api.depends("state", "date_start", "date_due", "consignment_pieces", "no_movement_alert_days")
    def _compute_alert(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec.date_start:
                rec.days_active = 0
                rec.alert_status = "ok"
                continue
            days = max(0, (today - rec.date_start).days)
            rec.days_active = days
            if rec.state == "closed" or rec.consignment_pieces == 0:
                rec.alert_status = "ok"
            elif rec.date_due and today > rec.date_due:
                rec.alert_status = "overdue"
            elif rec.date_due and (rec.date_due - today).days <= 15:
                rec.alert_status = "due_soon"
            elif days >= (rec.no_movement_alert_days or 30):
                rec.alert_status = "stale_30d"
            else:
                rec.alert_status = "ok"

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.vendor.memo") or "MEMO-0001"
        return super().create(vals_list)

    def _sync_memo_state(self):
        for rec in self:
            if rec.state == "draft" or not rec.line_ids:
                continue
            if rec.consignment_pieces == 0 and rec.sold_unbilled_pieces == 0:
                rec.state = "closed"
            elif rec.invoiced_pieces > 0 or rec.returned_pieces > 0 or rec.sold_unbilled_pieces > 0:
                rec.state = "partial"
            else:
                rec.state = "active"

    def _get_stock_location(self):
        wh = self.env["stock.warehouse"].search([("company_id", "=", self.company_id.id)], limit=1)
        if wh and wh.lot_stock_id:
            return wh.lot_stock_id
        return self.env.ref("stock.stock_location_stock", raise_if_not_found=False)

    def action_activate(self):
        """Activate Memo: create/link stock.lot with gem_is_memo=True & consignment quant (owner_id=partner_id)."""
        StockLot = self.env["stock.lot"].sudo()
        StockQuant = self.env["stock.quant"].sudo()
        for rec in self:
            if not rec.line_ids:
                raise UserError(_("Agrega al menos una pieza al Memo antes de activarlo."))
            stock_loc = rec._get_stock_location()
            for line in rec.line_ids:
                if not line.lot_id:
                    xmlid = KIND_XMLID_MAP.get(line.kind, "corpdiam_gem_vault.product_master_diamond_natural")
                    tmpl = self.env.ref(xmlid, raise_if_not_found=False)
                    if not tmpl or not tmpl.product_variant_id:
                        raise UserError(_("Producto maestro no encontrado para tipo %s.") % line.kind)
                    folio = (line.stock_folio or "").strip() or f"{rec.name}-{line.vendor_folio}"
                    lot = StockLot.create({
                        "name": folio,
                        "product_id": tmpl.product_variant_id.id,
                        "company_id": rec.company_id.id,
                        "gem_supplier_sku": line.vendor_folio,
                        "gem_cert_number": line.cert_number or False,
                        "gem_carat": line.carat or 0.0,
                        "gem_subfamily": line.description[:64],
                        "gem_is_memo": True,
                        "gem_state": "memo",
                    })
                    line.write({"lot_id": lot.id, "stock_folio": lot.name})
                else:
                    line.lot_id.sudo().write({
                        "gem_is_memo": True,
                        "gem_state": "memo",
                        "gem_supplier_sku": line.vendor_folio or line.lot_id.gem_supplier_sku,
                    })
                    if not line.stock_folio:
                        line.write({"stock_folio": line.lot_id.name})
                # Native Odoo consignment stock: owner_id = vendor (0 inventory valuation until sold)
                if stock_loc and line.lot_id and line.status == "consignment":
                    existing = StockQuant.search([
                        ("location_id", "=", stock_loc.id),
                        ("product_id", "=", line.lot_id.product_id.id),
                        ("lot_id", "=", line.lot_id.id),
                        ("owner_id", "=", rec.partner_id.id),
                    ], limit=1)
                    if not existing:
                        StockQuant._update_available_quantity(
                            line.lot_id.product_id,
                            stock_loc,
                            1.0,
                            lot_id=line.lot_id,
                            owner_id=rec.partner_id,
                        )
            rec.write({"state": "active"})
            rec.message_post(
                body=_("📦 Memo <b>%s</b> activado con %d pieza(s) en consignación (propietario: %s).")
                % (rec.name, len(rec.line_ids), rec.partner_id.display_name)
            )

    def action_create_settlement_po(self, line_ids=None):
        """Corte Mensual (1 clic): create a confirmed Purchase Order ONLY for sold unbilled Memo lines."""
        self.ensure_one()
        target_lines = self.line_ids.filtered(lambda l: l.status == "sold")
        if line_ids:
            id_set = {int(x) for x in line_ids}
            target_lines = target_lines.filtered(lambda l: l.id in id_set)
        if not target_lines:
            raise UserError(_("No hay piezas marcadas como Vendidas pendientes de facturar en este Memo."))

        po_lines = []
        for ln in target_lines:
            product = ln.lot_id.product_id if ln.lot_id else self.env.ref(
                KIND_XMLID_MAP.get(ln.kind, "corpdiam_gem_vault.product_master_diamond_natural")
            ).product_variant_id
            desc = f"[MEMO {self.memo_ref}] Folio Prov: {ln.vendor_folio} | Stock: {ln.stock_folio or '—'} — {ln.description}"
            po_lines.append((0, 0, {
                "product_id": product.id,
                "name": desc,
                "product_qty": 1.0,
                "price_unit": ln.vendor_cost or 0.0,
                "date_planned": fields.Datetime.now(),
            }))

        po = self.env["purchase.order"].create({
            "partner_id": self.partner_id.id,
            "partner_ref": f"CORTE-{self.memo_ref}",
            "origin": self.name,
            "company_id": self.company_id.id,
            "gem_purchase_stage": "invoiced",
            "order_line": po_lines,
        })
        po.button_confirm()

        target_lines.write({
            "status": "invoiced",
            "purchase_order_id": po.id,
            "date_status_change": fields.Date.context_today(self),
        })
        self.write({"purchase_order_ids": [(4, po.id)]})
        self._sync_memo_state()
        self.message_post(
            body=_("🧾 Corte de Consignación generado: <b>%s</b> por %d pieza(s) vendidas (Total: %.2f).")
            % (po.name, len(target_lines), po.amount_total)
        )
        return po

    def _serialize_memo(self):
        self.ensure_one()
        state_labels = dict(MEMO_STATE_SELECTION)
        alert_labels = dict(MEMO_ALERT_SELECTION)
        line_status_labels = dict(MEMO_LINE_STATUS_SELECTION)
        return {
            "id": self.id,
            "name": self.name,
            "memo_ref": self.memo_ref or "",
            "partner_id": self.partner_id.id,
            "partner_name": self.partner_id.display_name,
            "requester_id": self.requester_id.id if self.requester_id else False,
            "requester_name": self.requester_id.name if self.requester_id else (self.requester_name or ""),
            "responsible_name": self.responsible_id.name if self.responsible_id else "",
            "date_start": self.date_start.isoformat() if self.date_start else "",
            "date_due": self.date_due.isoformat() if self.date_due else "",
            "term_days": self.term_days,
            "days_active": self.days_active,
            "alert_status": self.alert_status,
            "alert_label": alert_labels.get(self.alert_status, ""),
            "state": self.state,
            "state_label": state_labels.get(self.state, self.state),
            "indirect_cost_mxn": round(self.indirect_cost_mxn or 0.0, 2),
            "indirect_cost_notes": self.indirect_cost_notes or "",
            "total_pieces": self.total_pieces,
            "consignment_pieces": self.consignment_pieces,
            "sold_unbilled_pieces": self.sold_unbilled_pieces,
            "invoiced_pieces": self.invoiced_pieces,
            "returned_pieces": self.returned_pieces,
            "total_vendor_cost": self.total_vendor_cost,
            "sold_unbilled_amount": self.sold_unbilled_amount,
            "po_names": [p.name for p in self.purchase_order_ids],
            "lines": [
                {
                    "id": l.id,
                    "vendor_folio": l.vendor_folio,
                    "stock_folio": l.stock_folio or (l.lot_id.name if l.lot_id else ""),
                    "description": l.description,
                    "kind": l.kind,
                    "carat": l.carat or 0.0,
                    "cert_number": l.cert_number or "",
                    "vendor_cost": round(l.vendor_cost or 0.0, 2),
                    "status": l.status,
                    "status_label": line_status_labels.get(l.status, l.status),
                    "po_name": l.purchase_order_id.name if l.purchase_order_id else "",
                    "return_note": l.return_note or "",
                }
                for l in self.line_ids
            ],
        }

    @api.model
    def action_purchase_memos_data(self, filters=None):
        filters = filters or {}
        company_ids = self.env.companies.ids
        memos = self.search([("company_id", "in", company_ids)], order="id desc", limit=100)

        st_f = (filters.get("state") or "open").strip()
        q = (filters.get("search") or "").strip().lower()

        filtered = memos
        if st_f == "open":
            filtered = filtered.filtered(lambda m: m.state != "closed")
        elif st_f == "sold_pending":
            filtered = filtered.filtered(lambda m: m.sold_unbilled_pieces > 0)
        elif st_f == "stale":
            filtered = filtered.filtered(lambda m: m.alert_status in ("stale_30d", "due_soon", "overdue"))
        elif st_f != "all":
            filtered = filtered.filtered(lambda m: m.state == st_f)

        if q:
            filtered = filtered.filtered(
                lambda m: q in (m.name or "").lower()
                or q in (m.memo_ref or "").lower()
                or q in (m.partner_id.display_name or "").lower()
                or any(
                    q in (l.vendor_folio or "").lower()
                    or q in (l.stock_folio or "").lower()
                    or q in (l.description or "").lower()
                    for l in m.line_ids
                )
            )

        kpis = {
            "active_memos": len(memos.filtered(lambda m: m.state in ("active", "partial"))),
            "consignment_pieces": sum(memos.mapped("consignment_pieces")),
            "sold_unbilled_pieces": sum(memos.mapped("sold_unbilled_pieces")),
            "sold_unbilled_amount": round(sum(memos.mapped("sold_unbilled_amount")), 2),
            "stale_memos": len(memos.filtered(lambda m: m.alert_status in ("stale_30d", "due_soon", "overdue"))),
        }
        return {
            "memos": [m._serialize_memo() for m in filtered[:80]],
            "kpis": kpis,
        }

    @api.model
    def action_purchase_create_memo(self, payload):
        payload = payload or {}
        partner_id = int(payload.get("partner_id") or 0)
        memo_ref = (payload.get("memo_ref") or "").strip()
        if not partner_id or not memo_ref:
            raise UserError(_("Indica el proveedor y el número de Nota de Memo."))
        vals = {
            "partner_id": partner_id,
            "memo_ref": memo_ref,
            "requester_id": int(payload["requester_id"]) if payload.get("requester_id") else False,
            "requester_name": (payload.get("requester_name") or "").strip() or False,
            "term_days": int(payload.get("term_days") or 90),
            "no_movement_alert_days": int(payload.get("no_movement_alert_days") or 30),
            "indirect_cost_mxn": float(payload.get("indirect_cost_mxn") or 0.0),
            "indirect_cost_notes": (payload.get("indirect_cost_notes") or "").strip() or False,
            "notes": (payload.get("notes") or "").strip() or False,
        }
        # Optional first piece right in the create modal
        if (payload.get("first_vendor_folio") or "").strip() and (payload.get("first_description") or "").strip():
            vals["line_ids"] = [(0, 0, {
                "vendor_folio": payload["first_vendor_folio"].strip(),
                "stock_folio": (payload.get("first_stock_folio") or "").strip() or False,
                "description": payload["first_description"].strip(),
                "kind": payload.get("first_kind") or "diamond_nat",
                "carat": float(payload.get("first_carat") or 0.0),
                "cert_number": (payload.get("first_cert_number") or "").strip() or False,
                "vendor_cost": float(payload.get("first_vendor_cost") or 0.0),
            })]
        memo = self.create(vals)
        if memo.line_ids and payload.get("activate_now", True):
            memo.action_activate()
        return memo._serialize_memo()

    @api.model
    def action_purchase_add_memo_line(self, memo_id, payload):
        memo = self.browse(int(memo_id))
        if not memo.exists():
            raise UserError(_("Memo no encontrado."))
        payload = payload or {}
        vfolio = (payload.get("vendor_folio") or "").strip()
        desc = (payload.get("description") or "").strip()
        if not vfolio or not desc:
            raise UserError(_("Indica el Folio del Proveedor y la Descripción de la pieza."))
        line = self.env["corpdiam.vendor.memo.line"].create({
            "memo_id": memo.id,
            "vendor_folio": vfolio,
            "stock_folio": (payload.get("stock_folio") or "").strip() or False,
            "description": desc,
            "kind": payload.get("kind") or "diamond_nat",
            "carat": float(payload.get("carat") or 0.0),
            "cert_number": (payload.get("cert_number") or "").strip() or False,
            "vendor_cost": float(payload.get("vendor_cost") or 0.0),
        })
        if memo.state in ("active", "partial"):
            memo.action_activate()
        return {"line_id": line.id, "memo": memo._serialize_memo()}

    @api.model
    def action_purchase_memo_line_status(self, line_id, new_status, note=""):
        line = self.env["corpdiam.vendor.memo.line"].browse(int(line_id))
        if not line.exists():
            raise UserError(_("Línea de Memo no encontrada."))
        if new_status == "sold":
            line.action_mark_sold()
        elif new_status == "returned":
            line.action_mark_returned(note=note)
        elif new_status == "consignment":
            line.write({"status": "consignment", "date_status_change": fields.Date.context_today(self)})
            line.memo_id._sync_memo_state()
        else:
            raise UserError(_("Estatus no válido."))
        return line.memo_id._serialize_memo()

    @api.model
    def action_purchase_memo_settle(self, memo_id):
        memo = self.browse(int(memo_id))
        if not memo.exists():
            raise UserError(_("Memo no encontrado."))
        po = memo.action_create_settlement_po()
        return {"po_id": po.id, "po_name": po.name, "amount_total": po.amount_total, "memo": memo._serialize_memo()}

    @api.model
    def action_purchase_search_users(self, query=""):
        q = (query or "").strip()
        domain = [("active", "=", True), ("share", "=", False)]
        if q:
            domain += ["|", ("name", "ilike", q), ("login", "ilike", q)]
        users = self.env["res.users"].sudo().search(domain, order="name asc", limit=25)
        return [{"id": u.id, "name": u.name, "login": u.login or ""} for u in users]


class CorpdiamVendorMemoLine(models.Model):
    _name = "corpdiam.vendor.memo.line"
    _description = "Pieza en Consignación / Memo"
    _order = "id asc"

    memo_id = fields.Many2one("corpdiam.vendor.memo", string="Memo", required=True, ondelete="cascade", index=True)
    partner_id = fields.Many2one("res.partner", related="memo_id.partner_id", store=True, string="Proveedor")
    vendor_folio = fields.Char(string="Folio Proveedor", required=True, index=True)
    stock_folio = fields.Char(string="Folio Stock (Interno)", index=True)
    description = fields.Char(string="Descripción Pieza", required=True)
    kind = fields.Selection([
        ("diamond_nat", "Diamante Natural"),
        ("diamond_lab", "Diamante Lab"),
        ("gem", "Gema"),
        ("melee", "Melee"),
        ("jewelry", "Joyería"),
    ], string="Categoría", default="diamond_nat", required=True)
    carat = fields.Float(string="Quilates", digits=(8, 3))
    cert_number = fields.Char(string="Certificado")
    vendor_cost = fields.Float(string="Costo Proveedor", digits="Product Price")
    lot_id = fields.Many2one("stock.lot", string="Lote / Serie Odoo", index=True)
    status = fields.Selection(
        MEMO_LINE_STATUS_SELECTION,
        string="Estatus",
        required=True,
        default="consignment",
        index=True,
    )
    date_status_change = fields.Date(string="Fecha Cambio Estatus")
    sale_order_id = fields.Many2one("sale.order", string="Venta Relacionada")
    purchase_order_id = fields.Many2one("purchase.order", string="OC Liquidación", readonly=True)
    return_note = fields.Char(string="Nota de Devolución")

    def action_mark_sold(self):
        today = fields.Date.context_today(self)
        for ln in self:
            if ln.status != "consignment":
                raise UserError(_("Solo se pueden marcar como vendidas piezas En Consignación."))
            ln.write({"status": "sold", "date_status_change": today})
            if ln.lot_id:
                ln.lot_id.sudo().write({"gem_state": "sold"})
            ln.memo_id._sync_memo_state()
            ln.memo_id.message_post(
                body=_("💰 Pieza <b>%s</b> (Stock: %s) marcada como <b>Vendida</b> — lista para corte mensual.")
                % (ln.vendor_folio, ln.stock_folio or "—")
            )

    def action_mark_returned(self, note=""):
        today = fields.Date.context_today(self)
        StockQuant = self.env["stock.quant"].sudo()
        for ln in self:
            if ln.status not in ("consignment", "sold"):
                raise UserError(_("Esta pieza ya fue liquidada o devuelta."))
            ln.write({
                "status": "returned",
                "date_status_change": today,
                "return_note": (note or "").strip() or ln.return_note,
            })
            if ln.lot_id:
                ln.lot_id.sudo().write({"gem_state": "returned"})
                stock_loc = ln.memo_id._get_stock_location()
                if stock_loc:
                    quants = StockQuant.search([
                        ("location_id", "=", stock_loc.id),
                        ("lot_id", "=", ln.lot_id.id),
                        ("owner_id", "=", ln.memo_id.partner_id.id),
                        ("quantity", ">", 0),
                    ])
                    for q in quants:
                        StockQuant._update_available_quantity(
                            ln.lot_id.product_id,
                            stock_loc,
                            -q.quantity,
                            lot_id=ln.lot_id,
                            owner_id=ln.memo_id.partner_id,
                        )
            ln.memo_id._sync_memo_state()
            ln.memo_id.message_post(
                body=_("↩️ Pieza <b>%s</b> devuelta a proveedor%s.")
                % (ln.vendor_folio, f" ({note})" if note else "")
            )
