from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

GEM_STATE_SELECTION = [
    ("available", "Disponible"),
    ("hold", "Hold"),
    ("reserved", "Reservado en Venta"),
    ("in_workshop", "En Taller"),
    ("memo", "Memo (Consignación)"),
    ("sold", "Vendido"),
    ("returned", "Retornado"),
]

GEM_LAB_SELECTION = [
    ("GIA", "GIA"),
    ("IGI", "IGI"),
    ("HRD", "HRD"),
    ("GCAL", "GCAL"),
    ("NONE", "Sin Certificado"),
]

GEM_SHAPE_SELECTION = [
    ("Round", "Round"),
    ("Oval", "Oval"),
    ("Emerald", "Emerald"),
    ("Princess", "Princess"),
    ("Cushion", "Cushion"),
    ("Pear", "Pear"),
    ("Radiant", "Radiant"),
    ("Marquise", "Marquise"),
    ("Asscher", "Asscher"),
    ("Heart", "Heart"),
    ("Baguette", "Baguette"),
    ("Other", "Otra"),
]

FOLIO_SEQUENCE_BY_KIND = {
    "diamond_nat": "corpdiam.gem.folio.diamond",
    "diamond_lab": "corpdiam.gem.folio.diamond",
    "gem": "corpdiam.gem.folio.gem",
    "melee": "corpdiam.gem.folio.melee",
    "jewelry": "corpdiam.gem.folio.jewelry",
}


class StockLot(models.Model):
    _inherit = "stock.lot"
    _rec_names_search = ["name", "gem_cert_number", "gem_supplier_sku"]

    is_gem_vault = fields.Boolean(
        string="Gestionado en Catálogo Gemas (Vault)",
        compute="_compute_is_gem_vault",
        store=True,
        index=True,
    )
    gem_kind = fields.Selection(
        related="product_id.product_tmpl_id.gem_master_kind",
        string="Familia Vault",
        store=True,
        readonly=True,
        index=True,
    )

    # Doble identificación (name = Folio de Stock, gem_cert_number = Certificado)
    gem_cert_number = fields.Char(
        string="Número de Certificado",
        index=True,
        copy=False,
        tracking=True,
        help="Número único de certificado (GIA, IGI, HRD, etc.). Permite buscar la pieza por Folio o por Certificado.",
    )
    gem_lab = fields.Selection(
        GEM_LAB_SELECTION,
        string="Laboratorio",
        default="GIA",
        index=True,
    )
    gem_cert_url = fields.Char(string="URL Certificado")
    gem_supplier_sku = fields.Char(string="SKU Proveedor Externo", index=True)
    gem_subfamily = fields.Char(string="Subfamilia / Tipo", help="Ej. Esmeralda, Zafiro, Anillo Solitario")

    # 4Cs y especificaciones
    gem_shape = fields.Selection(GEM_SHAPE_SELECTION, string="Forma", index=True)
    gem_carat = fields.Float(string="Quilates (CTW)", digits=(8, 3), index=True)
    gem_color = fields.Char(string="Color", index=True)
    gem_clarity = fields.Char(string="Claridad", index=True)
    gem_cut = fields.Char(string="Corte")
    gem_polish = fields.Char(string="Pulido")
    gem_symmetry = fields.Char(string="Simetría")
    gem_fluorescence = fields.Char(string="Fluorescencia")

    # Medidas y proporciones (también usadas por Taller / Renders)
    gem_length_mm = fields.Float(string="Largo (mm)", digits=(6, 2))
    gem_width_mm = fields.Float(string="Ancho (mm)", digits=(6, 2))
    gem_depth_mm = fields.Float(string="Profundidad (mm)", digits=(6, 2))
    gem_ratio = fields.Float(string="Ratio", compute="_compute_gem_ratio", store=True, digits=(5, 2))
    gem_table_pct = fields.Float(string="Table %", digits=(5, 1))
    gem_depth_pct = fields.Float(string="Depth %", digits=(5, 1))
    gem_measurements_text = fields.Char(
        string="Medidas (mm)",
        compute="_compute_gem_ratio",
        store=True,
    )

    # Joyería, Gemas de Color y Melee (campos específicos por categoría)
    gem_metal = fields.Char(string="Metal")
    gem_ring_size = fields.Char(string="Talla")
    gem_jewelry_group = fields.Char(string="Grupo Joyería")
    gem_gold_color = fields.Char(string="Color Oro", index=True)
    gem_gold_karat = fields.Char(string="Kilates Oro", index=True)
    gem_jewelry_stone_type = fields.Selection(
        [("natural", "Natural"), ("lab", "Laboratorio")],
        string="Tipo de Piedra",
        index=True,
    )
    gem_stone_origin = fields.Char(string="Origen Gema", index=True)
    gem_treatment = fields.Selection(
        [("no", "Sin Tratamiento"), ("yes", "Con Tratamiento")],
        string="Tratamiento",
        index=True,
    )
    gem_transparency = fields.Selection(
        [("transparent", "Transparente"), ("translucent", "Translúcida"), ("opaque", "Opaca")],
        string="Transparencia",
    )
    gem_brilliance = fields.Selection(
        [("excellent", "Excelente"), ("very_good", "Muy Bueno"), ("good", "Bueno"), ("fair", "Regular")],
        string="Brillo",
    )
    gem_pair_mode = fields.Selection(
        [("individual", "Individual"), ("pair", "Par")],
        string="Par / Individual",
        default="individual",
    )
    gem_growth_method = fields.Selection(
        [("CVD", "CVD"), ("HPHT", "HPHT")],
        string="Método Crecimiento",
        index=True,
    )
    gem_delivery_tier = fields.Selection(
        [("immediate", "Entrega Inmediata"), ("usa", "1-2 Semanas"), ("international", "3-4 Semanas")],
        string="Tiempo de Entrega",
        default="immediate",
        index=True,
    )
    gem_melee_piece_weight = fields.Float(string="Peso aprox. por pieza (ct)", digits=(8, 4))
    gem_melee_price_piece = fields.Float(string="Precio por pieza Melee (MXN)", digits="Product Price")

    # Estado comercial, precios y ubicación física
    gem_state = fields.Selection(
        GEM_STATE_SELECTION,
        string="Estado Vault",
        default="available",
        index=True,
        tracking=True,
        copy=False,
    )
    gem_is_memo = fields.Boolean(string="Es Memo (Consignación)", default=False, index=True, tracking=True)
    gem_price_oro = fields.Float(string="Precio Venta ORO (MXN)", digits="Product Price", tracking=True)
    gem_price_aaa = fields.Float(string="Precio Venta AAA (MXN)", digits="Product Price")
    gem_memo_price_mxn = fields.Float(string="Precio Fijo Memo (MXN)", digits="Product Price")
    gem_physical_location = fields.Char(string="Ubicación Física (Caja / Oficina)", index=True, tracking=True)

    # Media
    gem_image = fields.Image(string="Foto", max_width=512, max_height=512)
    gem_image_url = fields.Char(string="URL Foto")
    gem_video_url = fields.Char(string="URL Video")

    # Vínculos de trazabilidad comercial
    gem_reserved_sale_id = fields.Many2one(
        "sale.order",
        string="Reservado en Orden",
        copy=False,
        index=True,
    )
    gem_sold_sale_id = fields.Many2one(
        "sale.order",
        string="Vendido en Orden",
        copy=False,
        index=True,
    )
    gem_sold_date = fields.Datetime(string="Fecha de Venta", copy=False, index=True)
    gem_sold_price_mxn = fields.Float(string="Precio Vendido (MXN)", digits="Product Price", copy=False)
    gem_sold_margin_mxn = fields.Float(
        string="Margen Venta (MXN)",
        compute="_compute_gem_sold_margin",
        store=True,
        digits="Product Price",
    )
    gem_sold_salesperson_id = fields.Many2one(
        "res.users",
        related="gem_sold_sale_id.user_id",
        string="Vendedora",
        store=True,
        readonly=True,
    )
    gem_sold_partner_id = fields.Many2one(
        "res.partner",
        related="gem_sold_sale_id.partner_id",
        string="Cliente Venta",
        store=True,
        readonly=True,
    )

    gem_analytics_subgroup = fields.Char(
        string="Forma / Subfamilia",
        compute="_compute_gem_analytics_labels",
        store=True,
        index=True,
    )
    gem_analytics_product_label = fields.Char(
        string="Pieza / Producto",
        compute="_compute_gem_analytics_labels",
        store=True,
        index=True,
    )

    @api.depends("name", "gem_kind", "gem_shape", "gem_subfamily", "gem_carat", "gem_color", "gem_clarity", "gem_metal", "gem_cert_number", "gem_lab")
    def _compute_gem_analytics_labels(self):
        for lot in self:
            kind = lot.gem_kind or ""
            sub = (lot.gem_shape or "").strip() if kind in ("diamond_lab", "diamond_nat", "gem", "melee") else (lot.gem_subfamily or "").strip()
            if not sub:
                sub = (lot.gem_subfamily or lot.gem_shape or "").strip()
            if not sub:
                sub = {
                    "jewelry": "Joyería General",
                    "melee": "Melee / Lote",
                    "gem": "Gema",
                    "diamond_lab": "Diamante Lab",
                    "diamond_nat": "Diamante Natural",
                }.get(kind, "Pieza Única")
            lot.gem_analytics_subgroup = sub

            parts = []
            if lot.name:
                parts.append(lot.name)
            if kind == "jewelry":
                desc = (getattr(lot, "gem_description", "") or lot.gem_subfamily or "").strip()
                if desc:
                    parts.append(desc[:55])
                if lot.gem_metal:
                    parts.append(str(lot.gem_metal))
                if lot.gem_carat:
                    parts.append(f"{lot.gem_carat:.2f}ct")
            else:
                if lot.gem_shape:
                    parts.append(str(lot.gem_shape))
                if lot.gem_carat:
                    parts.append(f"{lot.gem_carat:.2f}ct")
                if lot.gem_color:
                    parts.append(str(lot.gem_color))
                if lot.gem_clarity:
                    parts.append(str(lot.gem_clarity))
                if lot.gem_cert_number:
                    lab = f"{lot.gem_lab.upper()} " if lot.gem_lab else ""
                    parts.append(f"{lab}{lot.gem_cert_number}")
            lot.gem_analytics_product_label = " · ".join(parts) if parts else (lot.name or "Pieza")


    # Logística de tráfico, ETA Monterrey y costos indirectos
    gem_shipment_ids = fields.Many2many(
        "corpdiam.gem.shipment",
        "corpdiam_gem_shipment_lot_rel",
        "lot_id",
        "shipment_id",
        string="Guías de Tráfico",
    )
    gem_transit_state = fields.Selection(
        [
            ("none", "En Oficina / Sin Tránsito"),
            ("in_transit", "En Tránsito"),
            ("customs", "En Aduana"),
            ("lpe", "En Camino a Oficina"),
            ("received", "Recibido en Oficina"),
        ],
        string="Etapa de Tránsito",
        default="none",
        index=True,
        tracking=True,
    )
    gem_eta_monterrey = fields.Date(string="ETA Monterrey", tracking=True, index=True)
    gem_indirect_cost_mxn = fields.Float(
        string="Costos Indirectos Aplicados (MXN)",
        digits="Product Price",
        readonly=True,
        copy=False,
    )

    @api.depends("gem_sold_price_mxn", "standard_price")
    def _compute_gem_sold_margin(self):
        for lot in self:
            if lot.gem_sold_price_mxn > 0:
                lot.gem_sold_margin_mxn = round(lot.gem_sold_price_mxn - (lot.standard_price or 0.0), 2)
            else:
                lot.gem_sold_margin_mxn = 0.0

    @api.depends("product_id.product_tmpl_id.is_gem_vault_master")
    def _compute_is_gem_vault(self):
        for lot in self:
            lot.is_gem_vault = bool(lot.product_id.product_tmpl_id.is_gem_vault_master)

    @api.depends("gem_length_mm", "gem_width_mm", "gem_depth_mm")
    def _compute_gem_ratio(self):
        for lot in self:
            if lot.gem_length_mm and lot.gem_width_mm:
                lot.gem_ratio = round(lot.gem_length_mm / lot.gem_width_mm, 2)
            else:
                lot.gem_ratio = 0.0
            if lot.gem_length_mm or lot.gem_width_mm or lot.gem_depth_mm:
                lot.gem_measurements_text = f"{lot.gem_length_mm:.2f} × {lot.gem_width_mm:.2f} × {lot.gem_depth_mm:.2f} mm"
            else:
                lot.gem_measurements_text = False

    @api.constrains("gem_cert_number", "company_id")
    def _check_unique_gem_cert_number(self):
        for lot in self:
            cert = (lot.gem_cert_number or "").strip()
            if not cert:
                continue
            domain = [
                ("id", "!=", lot.id),
                ("gem_cert_number", "=ilike", cert),
            ]
            if lot.company_id:
                domain.append(("company_id", "=", lot.company_id.id))
            dup = self.sudo().search(domain, limit=1)
            if dup:
                raise ValidationError(
                    _("Ya existe otra gema registrada con el Certificado «%s» (Folio: %s).")
                    % (cert, dup.name)
                )


    @api.model
    def _normalize_melee_piece_weight(self, vals):
        pw = vals.get("gem_melee_piece_weight")
        if pw is not None:
            try:
                pw_f = float(pw)
                if pw_f >= 1.0:
                    vals["gem_melee_piece_weight"] = round(pw_f / 100.0, 4)
            except (TypeError, ValueError):
                pass
        return vals


    def write(self, vals):
        self._normalize_melee_piece_weight(vals)
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        Product = self.env["product.product"].sudo()
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            self._normalize_melee_piece_weight(vals)
            if vals.get("gem_cert_number"):
                vals["gem_cert_number"] = vals["gem_cert_number"].strip()
            name = (vals.get("name") or "").strip()
            if not name or name.lower() in ("new", "nuevo", "/"):
                prod = Product.browse(vals.get("product_id")) if vals.get("product_id") else Product
                kind = prod.product_tmpl_id.gem_master_kind if prod else False
                seq_code = FOLIO_SEQUENCE_BY_KIND.get(kind)
                if seq_code:
                    vals["name"] = Seq.next_by_code(seq_code) or "F0001"
            if vals.get("gem_is_memo") and not vals.get("gem_state"):
                vals["gem_state"] = "memo"
        return super().create(vals_list)

    def _compute_display_name(self):
        super()._compute_display_name()
        for lot in self:
            if not lot.is_gem_vault:
                continue
            parts = [lot.name or ""]
            if lot.gem_cert_number:
                parts.append(f"Cert: {lot.gem_cert_number}")
            specs = []
            if lot.gem_shape:
                specs.append(lot.gem_shape)
            if lot.gem_carat:
                specs.append(f"{lot.gem_carat:.2f}ct")
            if lot.gem_color:
                specs.append(lot.gem_color)
            if lot.gem_clarity:
                specs.append(lot.gem_clarity)
            label = " | ".join(p for p in parts if p)
            if specs:
                label = f"[{label}] {' '.join(specs)}"
            lot.display_name = label

    @api.model
    def get_sold_catalog_data(self, filters=None):
        """Return sold Vault lots with live sales KPIs, Top-Sold rankings, and restock counts (Managers only)."""
        filters = filters or {}
        if not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo personal de Inventario, Compras, Logística o Dirección puede consultar Vendidos y Métricas."))

        domain = [
            ("is_gem_vault", "=", True),
            ("gem_state", "=", "sold"),
        ]
        kind = (filters.get("kind") or "all").strip()
        if kind and kind != "all":
            domain.append(("gem_kind", "=", kind))

        date_from = (filters.get("date_from") or "").strip()
        date_to = (filters.get("date_to") or "").strip()
        if date_from:
            domain.append(("gem_sold_date", ">=", f"{date_from} 00:00:00"))
        if date_to:
            domain.append(("gem_sold_date", "<=", f"{date_to} 23:59:59"))

        search_q = (filters.get("search") or "").strip()
        if search_q:
            domain += [
                "|", "|", "|", "|", "|",
                ("name", "ilike", search_q),
                ("gem_cert_number", "ilike", search_q),
                ("gem_subfamily", "ilike", search_q),
                ("gem_jewelry_group", "ilike", search_q),
                ("gem_sold_partner_id.name", "ilike", search_q),
                ("gem_sold_salesperson_id.name", "ilike", search_q),
            ]

        lots = self.sudo().search(domain, order="gem_sold_date desc, id desc", limit=400)
        kind_labels = dict(self.env["product.template"]._fields["gem_master_kind"].selection)

        # Count restock PO lines referencing each sold lot
        restock_counts = {}
        if lots:
            po_lines = self.env["purchase.order.line"].sudo().search([
                ("gem_restock_source_lot_id", "in", lots.ids),
            ])
            for pl in po_lines:
                lid = pl.gem_restock_source_lot_id.id
                restock_counts[lid] = restock_counts.get(lid, 0) + 1

        by_kind = {}
        by_spec = {}
        by_salesperson = {}
        by_origin = {}
        items = []

        total_rev = 0.0
        total_cost = 0.0
        total_carats = 0.0

        for lot in lots:
            sold_price = lot.gem_sold_price_mxn or lot._get_effective_sale_price(tier="oro") or 0.0
            cost_unit = lot.standard_price or 0.0
            margin = round(sold_price - cost_unit, 2) if sold_price > 0 else 0.0
            margin_pct = round((margin / sold_price) * 100.0, 1) if sold_price > 0 else 0.0

            total_rev += sold_price
            total_cost += cost_unit
            total_carats += lot.gem_carat or 0.0

            # Aggregate by kind
            k_label = kind_labels.get(lot.gem_kind, lot.gem_kind or "Otro")
            bk = by_kind.setdefault(k_label, {"label": k_label, "kind": lot.gem_kind, "count": 0, "revenue": 0.0, "margin": 0.0})
            bk["count"] += 1
            bk["revenue"] += sold_price
            bk["margin"] += margin

            # Aggregate by spec signature (for Top Más Vendidos)
            if lot.gem_kind == "jewelry":
                spec_key = f"{lot.gem_jewelry_group or 'Joyería'} · {lot.gem_subfamily or lot.gem_metal or lot.name}"
            elif lot.gem_kind == "melee":
                spec_key = f"Melee {lot.gem_shape or ''} {lot.gem_color or ''} {lot.gem_clarity or ''}".strip()
            else:
                ct_bucket = f"{lot.gem_carat:.1f}ct" if lot.gem_carat else ""
                spec_key = f"{lot.gem_shape or lot.gem_subfamily or k_label} {ct_bucket} {lot.gem_color or ''} {lot.gem_clarity or ''}".strip()
            bs = by_spec.setdefault(spec_key, {"label": spec_key, "kind": k_label, "count": 0, "revenue": 0.0})
            bs["count"] += 1
            bs["revenue"] += sold_price

            # Aggregate by salesperson
            sp_name = lot.gem_sold_salesperson_id.name if lot.gem_sold_salesperson_id else "Sin vendedora"
            bsp = by_salesperson.setdefault(sp_name, {"label": sp_name, "count": 0, "revenue": 0.0})
            bsp["count"] += 1
            bsp["revenue"] += sold_price

            # Aggregate by origin
            orig = lot.gem_stone_origin or "Sin origen"
            bo = by_origin.setdefault(orig, {"label": orig, "count": 0, "revenue": 0.0})
            bo["count"] += 1
            bo["revenue"] += sold_price

            items.append({
                "id": lot.id,
                "name": lot.name,
                "kind": lot.gem_kind or "",
                "kind_label": k_label,
                "cert_number": lot.gem_cert_number or "",
                "lab": lot.gem_lab or "NONE",
                "cert_verify_url": lot._get_cert_verify_url(),
                "subfamily": lot.gem_subfamily or "",
                "shape": lot.gem_shape or "",
                "carat": lot.gem_carat or 0.0,
                "color": lot.gem_color or "",
                "clarity": lot.gem_clarity or "",
                "cut": lot.gem_cut or "",
                "polish": lot.gem_polish or "",
                "symmetry": lot.gem_symmetry or "",
                "fluorescence": lot.gem_fluorescence or "",
                "measurements": lot.gem_measurements_text or "",
                "ratio": lot.gem_ratio or 0.0,
                "metal": lot.gem_metal or "",
                "ring_size": lot.gem_ring_size or "",
                "jewelry_group": lot.gem_jewelry_group or "",
                "origin": lot.gem_stone_origin or "",
                "image_url": lot.gem_image_url or (f"/web/image/stock.lot/{lot.id}/gem_image" if lot.gem_image else ""),
                "video_url": lot.gem_video_url or "",
                "sold_date": lot.gem_sold_date.strftime("%d/%m/%Y") if lot.gem_sold_date else "",
                "sale_order_id": lot.gem_sold_sale_id.id if lot.gem_sold_sale_id else False,
                "sale_order_name": lot.gem_sold_sale_id.name if lot.gem_sold_sale_id else "",
                "partner_name": lot.gem_sold_partner_id.name if lot.gem_sold_partner_id else "",
                "salesperson_name": sp_name,
                "sold_price_mxn": round(sold_price, 2),
                "cost_unit": round(cost_unit, 2),
                "margin_mxn": margin,
                "margin_pct": margin_pct,
                "is_melee": lot.gem_kind == "melee",
                "restock_po_count": restock_counts.get(lot.id, 0),
                "company_name": lot.company_id.name if lot.company_id else self.env.company.name,
            })

        total_margin = round(total_rev - total_cost, 2)
        total_margin_pct = round((total_margin / total_rev) * 100.0, 1) if total_rev > 0 else 0.0

        return {
            "kpis": {
                "sold_count": len(items),
                "total_carats": round(total_carats, 2),
                "total_revenue_mxn": round(total_rev, 2),
                "total_cost_mxn": round(total_cost, 2),
                "total_margin_mxn": total_margin,
                "margin_pct": total_margin_pct,
            },
            "rankings": {
                "by_kind": sorted(by_kind.values(), key=lambda x: x["count"], reverse=True),
                "top_specs": sorted(by_spec.values(), key=lambda x: (x["count"], x["revenue"]), reverse=True)[:10],
                "by_salesperson": sorted(by_salesperson.values(), key=lambda x: x["revenue"], reverse=True)[:10],
                "by_origin": sorted(by_origin.values(), key=lambda x: x["count"], reverse=True)[:8],
            },
            "items": items,
        }

    def action_open_restock_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Solicitar Resurtido — %s") % self.name,
            "res_model": "corpdiam.gem.restock.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_source_lot_id": self.id,
                "default_qty": 1.0,
                "default_price_unit": self.standard_price or 0.0,
            },
        }

    def _get_effective_sale_price(self, tier="oro"):
        self.ensure_one()
        if self.gem_is_memo and self.gem_memo_price_mxn > 0:
            return self.gem_memo_price_mxn
        if tier == "aaa" and self.gem_price_aaa > 0:
            return self.gem_price_aaa
        if self.gem_price_oro > 0:
            return self.gem_price_oro
        if self.gem_price_aaa > 0:
            return self.gem_price_aaa
        return 0.0

    def _get_cert_verify_url(self):
        self.ensure_one()
        if self.gem_cert_url:
            return self.gem_cert_url.strip()
        cert = (self.gem_cert_number or "").strip()
        if not cert:
            return ""
        lab = (self.gem_lab or "").upper()
        if lab == "GIA":
            return f"https://www.gia.edu/report-check?reportno={cert}"
        if lab == "IGI":
            return f"https://www.igi.org/verify-your-report/?r={cert}"
        if lab == "HRD":
            return f"https://my.hrdantwerp.com/?record_number={cert}"
        if lab == "GCAL":
            return f"https://www.gcalusa.com/certificate-search.html?certificate_id={cert}"
        return ""

    def get_vault_line_description(self):
        """Return clean, concise, client-facing line description (ZERO internal SKUs or supplier folios)."""
        import re
        self.ensure_one()
        kind_labels = {
            "diamond_nat": "Diamante Natural",
            "diamond_lab": "Diamante de Laboratorio",
            "gem": "Gema",
            "melee": "Melee",
            "jewelry": "Joyería",
        }
        kind_lbl = kind_labels.get(self.gem_kind or "", "")
        if not kind_lbl:
            raw = (self.product_id.name or "").strip()
            kind_lbl = re.sub(r"\s*\([^)]*\)", "", raw).strip() or "Pieza"

        head_parts = [kind_lbl]
        if self.gem_subfamily:
            head_parts.append(self.gem_subfamily)
        shape_ct = " ".join(filter(None, [
            self.gem_shape or "",
            f"{self.gem_carat:.2f} ct" if self.gem_carat else "",
        ]))
        if shape_ct:
            head_parts.append(shape_ct)
        if self.gem_color:
            head_parts.append(self.gem_color)
        if self.gem_clarity:
            head_parts.append(self.gem_clarity)
        line1 = " · ".join(head_parts)

        sub_parts = []
        if self.gem_cert_number:
            lab_txt = f"{self.gem_lab} " if self.gem_lab and self.gem_lab != "NONE" else ""
            sub_parts.append(f"Cert. {lab_txt}{self.gem_cert_number}")
        if self.gem_measurements_text:
            sub_parts.append(self.gem_measurements_text)
        if self.gem_metal:
            sub_parts.append(self.gem_metal)
        if self.gem_ring_size:
            sub_parts.append(f"Talla {self.gem_ring_size}")
        if sub_parts:
            return f"{line1}\n" + " · ".join(sub_parts)
        return line1

    @api.model
    def search_gem_catalog_partners(self, query=""):
        """Lightweight customer autocomplete for direct Cart -> Quotation checkout."""
        domain = [("active", "=", True)]
        q = (query or "").strip()
        if q:
            domain += [
                "|", "|",
                ("name", "ilike", q),
                ("email", "ilike", q),
                ("phone", "ilike", q),
            ]
        partners = self.env["res.partner"].search(domain, order="customer_rank desc, name asc", limit=15)
        return [
            {
                "id": p.id,
                "name": p.display_name,
                "phone": p.phone or "",
                "email": p.email or "",
            }
            for p in partners
        ]

    @api.model
    def get_gem_catalog_data(self, filters=None):
        """Return filtered gems/lots and dynamic facets for the Vault-style OWL Visual Catalog."""
        filters = filters or {}
        company_ids = self.env.companies.ids
        base_domain = [
            ("is_gem_vault", "=", True),
            "|",
            ("company_id", "=", False),
            ("company_id", "in", company_ids),
        ]
        domain = list(base_domain)

        kind = (filters.get("kind") or "").strip()
        if kind and kind != "all":
            domain.append(("gem_kind", "=", kind))

        state_f = (filters.get("state") or "available_pool").strip()
        if state_f == "available_pool":
            domain.append(("gem_state", "in", ("available", "memo")))
        elif state_f and state_f != "all":
            domain.append(("gem_state", "=", state_f))

        # Multi-select shapes (backwards compatible with single 'shape')
        shapes = [s.strip() for s in (filters.get("shapes") or []) if s and str(s).strip()]
        single_shape = (filters.get("shape") or "").strip()
        if single_shape and single_shape not in shapes:
            shapes.append(single_shape)
        if shapes:
            domain.append(("gem_shape", "in", shapes))

        # Multi-select labs (backwards compatible with single 'lab')
        labs = [l.strip() for l in (filters.get("labs") or []) if l and str(l).strip()]
        single_lab = (filters.get("lab") or "").strip()
        if single_lab and single_lab not in labs:
            labs.append(single_lab)
        if labs:
            domain.append(("gem_lab", "in", labs))

        # Multi-select colors (or comma-separated text)
        colors = [c.strip().upper() for c in (filters.get("colors") or []) if c and str(c).strip()]
        single_color = (filters.get("color") or "").strip()
        if single_color:
            for part in single_color.split(","):
                if part.strip() and part.strip().upper() not in colors:
                    colors.append(part.strip().upper())
        if colors:
            domain.append(("gem_color", "in", colors))

        # Multi-select clarities
        clarities = [c.strip().upper() for c in (filters.get("clarities") or []) if c and str(c).strip()]
        single_clarity = (filters.get("clarity") or "").strip()
        if single_clarity:
            for part in single_clarity.split(","):
                if part.strip() and part.strip().upper() not in clarities:
                    clarities.append(part.strip().upper())
        if clarities:
            domain.append(("gem_clarity", "in", clarities))

        # Multi-select cuts
        cuts = [c.strip() for c in (filters.get("cuts") or []) if c and str(c).strip()]
        if cuts:
            domain.append(("gem_cut", "in", cuts))

        # Multi-select fluorescence
        fluors = [f.strip() for f in (filters.get("fluorescences") or []) if f and str(f).strip()]
        if fluors:
            domain.append(("gem_fluorescence", "in", fluors))

        # Multi-select polish & symmetry
        polishes = [p.strip() for p in (filters.get("polishes") or []) if p and str(p).strip()]
        if polishes:
            domain.append(("gem_polish", "in", polishes))

        symmetries = [s.strip() for s in (filters.get("symmetries") or []) if s and str(s).strip()]
        if symmetries:
            domain.append(("gem_symmetry", "in", symmetries))

        # Fancy color toggle
        if filters.get("fancy_only"):
            domain.append(("gem_color", "ilike", "fancy"))

        # Delivery tier (Entrega Inmediata / 1-2 sem / 3-4 sem)
        delivery_tiers = [d.strip() for d in (filters.get("delivery_tiers") or []) if d and str(d).strip()]
        if delivery_tiers:
            domain.append(("gem_delivery_tier", "in", delivery_tiers))

        # Gem-specific: origin, treatment, transparency, brilliance, pair_mode
        origins = [o.strip() for o in (filters.get("origins") or []) if o and str(o).strip()]
        if origins:
            orig_dom = []
            for idx, org in enumerate(origins):
                if idx > 0:
                    orig_dom.insert(0, "|")
                orig_dom.append(("gem_stone_origin", "ilike", org))
            domain += orig_dom

        treatments = [t.strip() for t in (filters.get("treatments") or []) if t and str(t).strip()]
        if treatments:
            domain.append(("gem_treatment", "in", treatments))

        transparencies = [t.strip() for t in (filters.get("transparencies") or []) if t and str(t).strip()]
        if transparencies:
            domain.append(("gem_transparency", "in", transparencies))

        brilliances = [b.strip() for b in (filters.get("brilliances") or []) if b and str(b).strip()]
        if brilliances:
            domain.append(("gem_brilliance", "in", brilliances))

        pair_modes = [p.strip() for p in (filters.get("pair_modes") or []) if p and str(p).strip()]
        if pair_modes:
            domain.append(("gem_pair_mode", "in", pair_modes))

        # Jewelry & Melee specific: gold_colors, gold_karats, stone_types, growth_methods
        gold_colors = [g.strip() for g in (filters.get("gold_colors") or []) if g and str(g).strip()]
        if gold_colors:
            gc_dom = []
            for idx, gc in enumerate(gold_colors):
                if idx > 0:
                    gc_dom.insert(0, "|")
                gc_dom += ["|", ("gem_gold_color", "ilike", gc), ("gem_metal", "ilike", gc)]
            domain += gc_dom

        gold_karats = [k.strip() for k in (filters.get("gold_karats") or []) if k and str(k).strip()]
        if gold_karats:
            gk_dom = []
            for idx, gk in enumerate(gold_karats):
                if idx > 0:
                    gk_dom.insert(0, "|")
                gk_dom += ["|", ("gem_gold_karat", "ilike", gk), ("gem_metal", "ilike", gk)]
            domain += gk_dom

        stone_types = [st.strip() for st in (filters.get("stone_types") or []) if st and str(st).strip()]
        if stone_types:
            domain.append(("gem_jewelry_stone_type", "in", stone_types))

        growth_methods = [gm.strip() for gm in (filters.get("growth_methods") or []) if gm and str(gm).strip()]
        if growth_methods:
            domain.append(("gem_growth_method", "in", growth_methods))

        # Separate media filters (has_image / has_video)
        if filters.get("has_image"):
            domain += ["|", ("gem_image", "!=", False), ("gem_image_url", "!=", False)]
        if filters.get("has_video"):
            domain.append(("gem_video_url", "!=", False))

        # Category-specific filters: Gem subfamily, Jewelry group/metal/ring_size, Melee calibre
        subfamilies = [s.strip() for s in (filters.get("subfamilies") or []) if s and str(s).strip()]
        if subfamilies:
            sub_dom = []
            for idx, sf in enumerate(subfamilies):
                if idx > 0:
                    sub_dom.insert(0, "|")
                sub_dom.append(("gem_subfamily", "ilike", sf))
            domain += sub_dom

        jewelry_groups = [g.strip() for g in (filters.get("jewelry_groups") or []) if g and str(g).strip()]
        if jewelry_groups:
            jg_dom = []
            for idx, jg in enumerate(jewelry_groups):
                if idx > 0:
                    jg_dom.insert(0, "|")
                jg_dom += ["|", ("gem_jewelry_group", "ilike", jg), ("gem_subfamily", "ilike", jg)]
            domain += jg_dom

        metals = [m.strip() for m in (filters.get("metals") or []) if m and str(m).strip()]
        if metals:
            m_dom = []
            for idx, mt in enumerate(metals):
                if idx > 0:
                    m_dom.insert(0, "|")
                m_dom.append(("gem_metal", "ilike", mt))
            domain += m_dom

        ring_size = (filters.get("ring_size") or "").strip()
        if ring_size:
            domain.append(("gem_ring_size", "ilike", ring_size))

        size_mm = (filters.get("size_mm") or "").strip()
        if size_mm:
            domain += ["|", ("gem_measurements_text", "ilike", size_mm), ("gem_subfamily", "ilike", size_mm)]

        for field_name, filter_key, op in [
            ("gem_carat", "carat_min", ">="),
            ("gem_carat", "carat_max", "<="),
            ("gem_ratio", "ratio_min", ">="),
            ("gem_ratio", "ratio_max", "<="),
        ]:
            val = filters.get(filter_key)
            if val not in (None, "", False):
                try:
                    domain.append((field_name, op, float(val)))
                except (TypeError, ValueError):
                    pass

        if filters.get("only_with_media"):
            domain += [
                "|", "|",
                ("gem_image", "!=", False),
                ("gem_image_url", "!=", False),
                ("gem_video_url", "!=", False),
            ]

        is_manager = self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager")
        search_q = (filters.get("search") or "").strip()
        if search_q:
            if is_manager:
                domain += [
                    "|", "|", "|", "|",
                    ("name", "ilike", search_q),
                    ("gem_cert_number", "ilike", search_q),
                    ("gem_supplier_sku", "ilike", search_q),
                    ("gem_subfamily", "ilike", search_q),
                    ("gem_physical_location", "ilike", search_q),
                ]
            else:
                domain += [
                    "|", "|", "|",
                    ("name", "ilike", search_q),
                    ("gem_cert_number", "ilike", search_q),
                    ("gem_supplier_sku", "ilike", search_q),
                    ("gem_subfamily", "ilike", search_q),
                ]

        sort_by = (filters.get("sort_by") or "newest").strip()
        order_map = {
            "newest": "id desc",
            "carat_asc": "gem_carat asc, id desc",
            "carat_desc": "gem_carat desc, id desc",
            "price_asc": "gem_price_oro asc, id desc",
            "price_desc": "gem_price_oro desc, id desc",
        }
        order_sql = order_map.get(sort_by, "id desc")

        try:
            page_limit = max(20, min(1000, int(filters.get("limit") or 200)))
        except (TypeError, ValueError):
            page_limit = 200
        try:
            page_offset = max(0, int(filters.get("offset") or 0))
        except (TypeError, ValueError):
            page_offset = 0

        lots = self.search(domain, order=order_sql)
        only_in_stock = bool(filters.get("only_in_stock", False))
        if only_in_stock:
            lots = lots.filtered(lambda l: l.product_qty > 0.0001)

        price_tier = (filters.get("price_tier") or "oro").strip().lower()
        if price_tier not in ("oro", "aaa"):
            price_tier = "oro"

        price_min = None
        price_max = None
        if filters.get("price_min") not in (None, "", False):
            try:
                price_min = float(filters.get("price_min"))
            except (TypeError, ValueError):
                pass
        if filters.get("price_max") not in (None, "", False):
            try:
                price_max = float(filters.get("price_max"))
            except (TypeError, ValueError):
                pass

        kind_labels = dict(self.env["product.template"]._fields["gem_master_kind"].selection)
        state_labels = dict(GEM_STATE_SELECTION)
        transit_labels = dict(self._fields["gem_transit_state"].selection)

        items = []
        for lot in lots:
            eff_price = lot._get_effective_sale_price(tier=price_tier)
            if price_min is not None and eff_price < price_min:
                continue
            if price_max is not None and eff_price > price_max:
                continue
            items.append({
                "id": lot.id,
                "name": lot.name,
                "cert_number": lot.gem_cert_number or "",
                "lab": lot.gem_lab or "NONE",
                "cert_url": lot.gem_cert_url or "",
                "cert_verify_url": lot._get_cert_verify_url(),
                "supplier_sku": lot.gem_supplier_sku or "",
                "kind": lot.gem_kind or "",
                "kind_label": kind_labels.get(lot.gem_kind, ""),
                "subfamily": lot.gem_subfamily or "",
                "shape": lot.gem_shape or "",
                "carat": lot.gem_carat or 0.0,
                "color": lot.gem_color or "",
                "clarity": lot.gem_clarity or "",
                "cut": lot.gem_cut or "",
                "polish": lot.gem_polish or "",
                "symmetry": lot.gem_symmetry or "",
                "fluorescence": lot.gem_fluorescence or "",
                "measurements": lot.gem_measurements_text or "",
                "length_mm": lot.gem_length_mm or 0.0,
                "width_mm": lot.gem_width_mm or 0.0,
                "depth_mm": lot.gem_depth_mm or 0.0,
                "ratio": lot.gem_ratio or 0.0,
                "table_pct": lot.gem_table_pct or 0.0,
                "depth_pct": lot.gem_depth_pct or 0.0,
                "metal": lot.gem_metal or "",
                "ring_size": lot.gem_ring_size or "",
                "jewelry_group": lot.gem_jewelry_group or "",
                "gold_color": lot.gem_gold_color or "",
                "gold_karat": lot.gem_gold_karat or "",
                "stone_type": lot.gem_jewelry_stone_type or "",
                "origin": lot.gem_stone_origin or "",
                "treatment": lot.gem_treatment or "",
                "transparency": lot.gem_transparency or "",
                "brilliance": lot.gem_brilliance or "",
                "pair_mode": lot.gem_pair_mode or "individual",
                "growth_method": lot.gem_growth_method or "",
                "delivery_tier": lot.gem_delivery_tier or "immediate",
                "melee_piece_weight": lot.gem_melee_piece_weight or 0.01,
                "melee_price_piece": lot.gem_melee_price_piece or 0.0,
                "has_default_iva": self.env.company.sudo()._lot_has_default_iva(lot),
                "iva_label": "Con IVA" if self.env.company.sudo()._lot_has_default_iva(lot) else "Sin IVA",
                "state": lot.gem_state or "available",
                "state_label": state_labels.get(lot.gem_state, ""),
                "is_memo": bool(lot.gem_is_memo),
                "is_melee": lot.gem_kind == "melee",
                "qty_available": round(lot.product_qty, 4),
                "uom_name": lot.product_uom_id.name or "",
                "price_display": eff_price,
                "price_oro": lot._get_effective_sale_price(tier="oro"),
                "price_aaa": lot.gem_price_aaa or 0.0,
                "memo_price_mxn": lot.gem_memo_price_mxn or 0.0,
                "cost_unit": lot.standard_price if is_manager else None,
                "location": (lot.gem_physical_location or "") if is_manager else "",
                "company_name": lot.company_id.name if lot.company_id else self.env.company.name,
                "image_url": lot.gem_image_url or (f"/web/image/stock.lot/{lot.id}/gem_image" if lot.gem_image else ""),
                "video_url": lot.gem_video_url or "",
                "reserved_sale_name": lot.gem_reserved_sale_id.name if lot.gem_reserved_sale_id else "",
                "product_name": lot.product_id.display_name,
                "transit_state": lot.gem_transit_state or "none",
                "transit_state_label": transit_labels.get(lot.gem_transit_state or "none", ""),
                "eta_monterrey": lot.gem_eta_monterrey.isoformat() if lot.gem_eta_monterrey else "",
            })

        if sort_by == "price_asc":
            items.sort(key=lambda x: x["price_display"])
        elif sort_by == "price_desc":
            items.sort(key=lambda x: x["price_display"], reverse=True)

        # Summary KPIs & shape counts across active company vault lots
        all_vault = self.search(base_domain)
        pool_vault = all_vault.filtered(lambda l: l.gem_state in ("available", "memo"))
        shape_counts = {}
        kind_counts = {
            "diamond_nat": 0,
            "diamond_lab": 0,
            "gem": 0,
            "jewelry": 0,
            "melee": 0,
            "immediate": 0,
        }
        for l in pool_vault:
            if l.gem_shape:
                shape_counts[l.gem_shape] = shape_counts.get(l.gem_shape, 0) + 1
            if l.gem_kind in kind_counts:
                kind_counts[l.gem_kind] += 1
            if (l.gem_delivery_tier or "immediate") == "immediate":
                kind_counts["immediate"] += 1

        stats = {
            "total": len(all_vault),
            "available": len(all_vault.filtered(lambda l: l.gem_state == "available")),
            "memo": len(all_vault.filtered(lambda l: l.gem_state == "memo")),
            "reserved": len(all_vault.filtered(lambda l: l.gem_state in ("reserved", "hold"))),
            "sold": len(all_vault.filtered(lambda l: l.gem_state == "sold")),
        }

        total_matching = len(items)
        paged_items = items[page_offset : page_offset + page_limit]
        has_more = (page_offset + len(paged_items)) < total_matching

        return {
            "items": paged_items,
            "total_matching": total_matching,
            "offset": page_offset,
            "limit": page_limit,
            "has_more": has_more,
            "stats": stats,
            "shape_counts": shape_counts,
            "kind_counts": kind_counts,
            "is_manager": is_manager,
            "is_admin_iva": bool(self.env.is_superuser() or self.env.user.has_group("base.group_system") or self.env.user.has_group("account.group_account_manager")),
            "active_company_id": self.env.company.id,
            "active_company_name": self.env.company.name,
            "companies": [{"id": c.id, "name": c.name} for c in self.env.companies],
            "shapes": [s[0] for s in GEM_SHAPE_SELECTION],
            "labs": [l[0] for l in GEM_LAB_SELECTION],
        }

    def _set_gem_state(self, new_state, reason="", location_text=None):
        """Single source of truth for transitioning gem_state across all CORPDIAM modules."""
        valid_states = {s[0] for s in GEM_STATE_SELECTION}
        if new_state not in valid_states:
            raise UserError(_("Estado inválido: %s") % new_state)
        for lot in self:
            vals = {"gem_state": new_state}
            if new_state == "available":
                vals["gem_reserved_sale_id"] = False
            if location_text is not None:
                vals["gem_physical_location"] = location_text.strip()
            lot.write(vals)
            if reason:
                lot.message_post(
                    body=_("%s · Estado → %s%s.")
                    % (
                        reason,
                        dict(GEM_STATE_SELECTION).get(new_state, new_state),
                        f" · Ubicación: {vals['gem_physical_location']}" if location_text is not None else "",
                    )
                )
        return True

    @api.model
    def action_catalog_quick_state(self, lot_id, new_state, location_text=None):
        """Allow Inventory/Logistics managers to update Vault state or physical location in 1 click."""
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo Inventario / Logística puede cambiar el estado o ubicación desde el catálogo."))
        valid_states = {s[0] for s in GEM_STATE_SELECTION}
        if new_state not in valid_states:
            raise UserError(_("Estado inválido: %s") % new_state)
        lot = self.browse(lot_id)
        if not lot.exists():
            raise UserError(_("Pieza no encontrada."))
        vals = {"gem_state": new_state}
        if new_state == "available":
            vals["gem_reserved_sale_id"] = False
        if location_text is not None:
            vals["gem_physical_location"] = location_text.strip()
        lot.write(vals)
        lot.message_post(
            body=_("Actualización rápida desde Catálogo Gemas: estado → %s%s.")
            % (
                dict(GEM_STATE_SELECTION).get(new_state, new_state),
                f" · Ubicación: {vals['gem_physical_location']}" if location_text is not None else "",
            )
        )
        return True

    # ==================== BLOCK B: POS RECEPTION, ALERTS & QR ====================
    def _compute_pos_alerts(self):
        """Return Vault-style consistency alerts for Logistics Reception POS."""
        self.ensure_one()
        alerts = []
        cert = (self.gem_cert_number or "").strip()
        lab = (self.gem_lab or "NONE").upper()
        kind = self.gem_kind or ""

        if kind in ("diamond_nat", "diamond_lab") and not cert:
            alerts.append({
                "code": "MISSING_CERT",
                "level": "warning",
                "message": "Falta número de certificado en diamante.",
            })
        if cert and lab == "NONE":
            alerts.append({
                "code": "MISSING_LAB",
                "level": "warning",
                "message": "Tiene certificado pero falta asignar Laboratorio (GIA/IGI/HRD).",
            })
        if kind == "diamond_nat" and lab == "IGI":
            alerts.append({
                "code": "NAT_IGI_MISMATCH",
                "level": "warning",
                "message": "Diamante Natural con certificado IGI (verificar que no sea Lab-Grown).",
            })
        if kind == "diamond_nat" and cert.upper().startswith("LG"):
            alerts.append({
                "code": "NAT_LG_CERT",
                "level": "danger",
                "message": "Alerta: Diamante marcado como Natural pero el certificado inicia con «LG» (Lab-Grown).",
            })
        has_proportions = bool(self.gem_ratio and self.gem_table_pct and self.gem_depth_pct)
        has_measurements = bool(self.gem_length_mm and self.gem_width_mm and self.gem_depth_mm)
        if kind in ("diamond_nat", "diamond_lab", "gem") and not (has_proportions and has_measurements):
            alerts.append({
                "code": "MISSING_PROPORTIONS",
                "level": "info",
                "message": "Faltan medidas (L×W×D) o proporciones (Table% / Depth%) del certificado.",
            })
        if self.product_qty <= 0.0001:
            alerts.append({
                "code": "ZERO_STOCK",
                "level": "info",
                "message": "Saldo físico en 0: puedes darle ingreso directo al confirmar recepción.",
            })
        return alerts, (has_proportions and has_measurements)

    def _find_pending_incoming_move(self, shipment_id=None):
        """Find an open incoming stock.move (Purchase Order receipt) matching this gem lot."""
        self.ensure_one()
        Move = self.env["stock.move"].sudo()
        # 1. Check pickings linked to active shipment's purchase orders
        shipments = self.env["corpdiam.gem.shipment"].sudo().browse(int(shipment_id)) if shipment_id else self.gem_shipment_ids
        po_ids = shipments.mapped("purchase_order_ids").ids
        if po_ids:
            move = Move.search([
                ("picking_id.picking_type_code", "=", "incoming"),
                ("state", "not in", ("done", "cancel")),
                ("product_id", "=", self.product_id.id),
                ("purchase_line_id.order_id", "in", po_ids),
            ], order="id asc", limit=1)
            if move:
                return move

        # 2. Check any open incoming move already referencing this exact lot
        move_line = self.env["stock.move.line"].sudo().search([
            ("lot_id", "=", self.id),
            ("move_id.picking_id.picking_type_code", "=", "incoming"),
            ("move_id.state", "not in", ("done", "cancel")),
        ], limit=1)
        if move_line:
            return move_line.move_id

        # 3. Check any open incoming PO move for the same product in this company
        company_id = self.company_id.id or self.env.company.id
        return Move.search([
            ("picking_id.picking_type_code", "=", "incoming"),
            ("state", "not in", ("done", "cancel")),
            ("product_id", "=", self.product_id.id),
            ("company_id", "=", company_id),
            ("purchase_line_id", "!=", False),
        ], order="id asc", limit=1)

    def _serialize_pos_lot(self, shipment_id=None):
        self.ensure_one()
        alerts, is_complete = self._compute_pos_alerts()
        kind_labels = dict(self.env["product.template"]._fields["gem_master_kind"].selection)
        state_labels = dict(GEM_STATE_SELECTION)
        pending_move = self._find_pending_incoming_move(shipment_id=shipment_id)
        return {
            "id": self.id,
            "name": self.name,
            "cert_number": self.gem_cert_number or "",
            "lab": self.gem_lab or "NONE",
            "cert_verify_url": self._get_cert_verify_url(),
            "supplier_sku": self.gem_supplier_sku or "",
            "kind": self.gem_kind or "",
            "kind_label": kind_labels.get(self.gem_kind, ""),
            "subfamily": self.gem_subfamily or "",
            "shape": self.gem_shape or "",
            "carat": self.gem_carat or 0.0,
            "color": self.gem_color or "",
            "clarity": self.gem_clarity or "",
            "cut": self.gem_cut or "",
            "polish": self.gem_polish or "",
            "symmetry": self.gem_symmetry or "",
            "fluorescence": self.gem_fluorescence or "",
            "length_mm": self.gem_length_mm or 0.0,
            "width_mm": self.gem_width_mm or 0.0,
            "depth_mm": self.gem_depth_mm or 0.0,
            "ratio": self.gem_ratio or 0.0,
            "table_pct": self.gem_table_pct or 0.0,
            "depth_pct": self.gem_depth_pct or 0.0,
            "measurements": self.gem_measurements_text or "",
            "state": self.gem_state or "available",
            "state_label": state_labels.get(self.gem_state, ""),
            "is_memo": bool(self.gem_is_memo),
            "is_melee": self.gem_kind == "melee",
            "qty_available": round(self.product_qty, 4),
            "uom_name": self.product_uom_id.name or "",
            "price_oro": self.gem_price_oro or 0.0,
            "cost_unit": self.standard_price or 0.0,
            "location": self.gem_physical_location or "",
            "image_url": self.gem_image_url or (f"/web/image/stock.lot/{self.id}/gem_image" if self.gem_image else ""),
            "qr_url": f"/report/barcode/QR/{self.name}?width=180&height=180",
            "alerts": alerts,
            "is_complete": is_complete,
            "pending_picking_name": pending_move.picking_id.name if pending_move else "",
            "pending_po_name": pending_move.purchase_line_id.order_id.name if pending_move and pending_move.purchase_line_id else "",
            "reserved_sale_name": self.gem_reserved_sale_id.name if self.gem_reserved_sale_id else "",
            "reserved_salesperson_name": self.gem_reserved_sale_id.user_id.name if self.gem_reserved_sale_id and self.gem_reserved_sale_id.user_id else "",
        }

    @api.model
    def action_pos_get_init_data(self):
        """Return internal stock locations and active shipments for the Reception POS screen."""
        company_ids = self.env.companies.ids
        wh = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        default_loc_id = wh.lot_stock_id.id if wh and wh.lot_stock_id else False

        locs = self.env["stock.location"].search([
            ("usage", "=", "internal"),
            "|",
            ("company_id", "=", False),
            ("company_id", "in", company_ids),
        ], order="complete_name asc")

        shipments = self.env["corpdiam.gem.shipment"].search([
            ("state", "in", ("draft", "in_transit", "customs", "lpe")),
            ("company_id", "in", company_ids),
        ], order="eta_monterrey asc, id desc", limit=30)

        stage_labels = dict(self.env["corpdiam.gem.shipment"]._fields["state"].selection)
        carrier_labels = dict(self.env["corpdiam.gem.shipment"]._fields["carrier"].selection)
        shipment_list = []
        for s in shipments:
            lots_data = []
            received_count = 0
            for l in s.lot_ids:
                is_rec = l.gem_transit_state == "received" or l.product_qty > 0.0001
                if is_rec:
                    received_count += 1
                lots_data.append({
                    "id": l.id,
                    "name": l.name,
                    "cert_number": l.gem_cert_number or "",
                    "shape": l.gem_shape or l.gem_subfamily or "",
                    "carat": l.gem_carat or 0.0,
                    "received": is_rec,
                    "qty_available": round(l.product_qty, 4),
                })
            shipment_list.append({
                "id": s.id,
                "name": s.name,
                "tracking_number": s.tracking_number or "",
                "carrier_label": carrier_labels.get(s.carrier, s.carrier or ""),
                "state": s.state,
                "state_label": stage_labels.get(s.state, s.state),
                "eta_monterrey": s.eta_monterrey.isoformat() if s.eta_monterrey else "",
                "total_lots": len(s.lot_ids),
                "received_lots": received_count,
                "lots": lots_data,
            })

        return {
            "locations": [{"id": l.id, "name": l.complete_name} for l in locs],
            "default_location_id": default_loc_id,
            "active_shipments": shipment_list,
            "shapes": [s[0] for s in GEM_SHAPE_SELECTION],
            "labs": [l[0] for l in GEM_LAB_SELECTION],
        }

    @api.model
    def action_pos_lookup_gem(self, code, shipment_id=None):
        """Resolve a scanned barcode/QR/certificate/folio for Logistics Reception POS."""
        q = (code or "").strip()
        if not q:
            return {"found": False, "query": "", "message": _("Escanea o escribe un Folio, Certificado o SKU.")}

        company_ids = self.env.companies.ids
        base = [
            ("is_gem_vault", "=", True),
            "|",
            ("company_id", "=", False),
            ("company_id", "in", company_ids),
        ]
        lot = self.search(base + [("name", "=ilike", q)], limit=1)
        if not lot:
            lot = self.search(base + [("gem_cert_number", "=ilike", q)], limit=1)
        if not lot:
            lot = self.search(base + [("gem_supplier_sku", "=ilike", q)], limit=1)
        if not lot:
            lot = self.search(
                base + ["|", "|", ("name", "ilike", q), ("gem_cert_number", "ilike", q), ("gem_supplier_sku", "ilike", q)],
                limit=1,
            )

        if not lot:
            return {
                "found": False,
                "query": q,
                "shapes": [s[0] for s in GEM_SHAPE_SELECTION],
                "labs": [l[0] for l in GEM_LAB_SELECTION],
            }

        return {
            "found": True,
            "query": q,
            "item": lot._serialize_pos_lot(shipment_id=shipment_id),
            "shapes": [s[0] for s in GEM_SHAPE_SELECTION],
            "labs": [l[0] for l in GEM_LAB_SELECTION],
        }

    def _resolve_pos_dest_location(self, location_id=None):
        self.ensure_one()
        if location_id:
            loc = self.env["stock.location"].browse(int(location_id))
            if loc.exists() and loc.usage == "internal":
                return loc
        wh = self.env["stock.warehouse"].search([("company_id", "=", self.company_id.id or self.env.company.id)], limit=1)
        if not wh or not wh.lot_stock_id:
            raise UserError(_("No se encontró una ubicación de inventario para la empresa activa."))
        return wh.lot_stock_id

    def _apply_pos_stock_receipt(self, add_qty, unit_cost=None, location_id=None, shipment_id=None):
        """Receive stock into the chosen Odoo stock.location — validating pending PO incoming picking if one exists."""
        self.ensure_one()
        qty = float(add_qty or 0.0)
        if qty <= 0:
            return {"mode": "none", "picking_name": "", "location_name": ""}

        dest_loc = self._resolve_pos_dest_location(location_id=location_id)
        pending_move = self._find_pending_incoming_move(shipment_id=shipment_id)

        if pending_move and pending_move.picking_id:
            picking = pending_move.picking_id.sudo()
            # Bind exact lot, destination location, and quantity on move line
            target_ml = pending_move.move_line_ids.filtered(lambda ml: ml.lot_id == self or not ml.lot_id)[:1]
            if target_ml:
                target_ml.sudo().write({
                    "lot_id": self.id,
                    "location_dest_id": dest_loc.id,
                    "quantity": qty,
                    "picked": True,
                })
            else:
                self.env["stock.move.line"].sudo().create({
                    "move_id": pending_move.id,
                    "picking_id": picking.id,
                    "product_id": pending_move.product_id.id,
                    "product_uom_id": pending_move.product_uom.id,
                    "location_id": pending_move.location_id.id,
                    "location_dest_id": dest_loc.id,
                    "lot_id": self.id,
                    "quantity": qty,
                    "picked": True,
                })
            pending_move.sudo().write({"picked": True})
            res = picking.with_context(skip_sms=True).button_validate()
            if isinstance(res, dict) and res.get("res_model") == "stock.backorder.confirmation":
                ctx = dict(res.get("context") or {})
                wiz = self.env["stock.backorder.confirmation"].sudo().with_context(**ctx).create({})
                wiz.process()
            if unit_cost is not None and float(unit_cost) > 0:
                self.sudo().write({"standard_price": float(unit_cost)})
            self.invalidate_recordset(["product_qty"])
            return {"mode": "picking", "picking_name": picking.name, "location_name": dest_loc.complete_name}

        # Fallback: direct inventory receipt (no open PO) into exact chosen stock.location
        Quant = self.env["stock.quant"].sudo().with_context(inventory_mode=True)
        existing = Quant.search([
            ("product_id", "=", self.product_id.id),
            ("location_id", "=", dest_loc.id),
            ("lot_id", "=", self.id),
        ], limit=1)
        new_qty = (existing.quantity if existing else 0.0) + qty
        if existing:
            existing.inventory_quantity = new_qty
            existing.action_apply_inventory()
        else:
            q = Quant.create({
                "product_id": self.product_id.id,
                "location_id": dest_loc.id,
                "lot_id": self.id,
                "inventory_quantity": new_qty,
            })
            q.action_apply_inventory()
        if unit_cost is not None and float(unit_cost) > 0:
            self.sudo().write({"standard_price": float(unit_cost)})
        self.invalidate_recordset(["product_qty"])
        return {"mode": "direct", "picking_name": "", "location_name": dest_loc.complete_name}

    def _notify_reserved_salesperson_on_receipt(self, location_name):
        """Notify salesperson automatically when a reserved gem arrives in office."""
        self.ensure_one()
        order = self.gem_reserved_sale_id
        if not order:
            return
        msg = _("📦 Llegó a oficina la pieza <b>%s</b> (Cert: %s) · Ubicación: <b>%s</b>.") % (
            self.name,
            self.gem_cert_number or "—",
            location_name or self.gem_physical_location or "Oficina",
        )
        order.sudo().message_post(body=msg)
        if order.user_id:
            try:
                order.sudo().activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=order.user_id.id,
                    summary=_("Pieza recibida en oficina: %s") % self.name,
                    note=msg,
                )
            except Exception:
                pass

    def _sync_shipment_receipt_progress(self, shipment_id=None):
        """Mark lot as received in transit and auto-complete shipment when all its pieces arrive."""
        self.ensure_one()
        if self.gem_transit_state != "received":
            self.sudo().write({"gem_transit_state": "received"})
        shipments = self.gem_shipment_ids
        if shipment_id:
            shipments |= self.env["corpdiam.gem.shipment"].sudo().browse(int(shipment_id))
        for ship in shipments.filtered(lambda s: s.exists() and s.state in ("draft", "in_transit", "customs", "lpe")):
            if ship.lot_ids and all(l.gem_transit_state == "received" for l in ship.lot_ids):
                ship.sudo().action_mark_received()

    @api.model
    def action_pos_receive_and_update(self, lot_id, payload):
        """Confirm reception of a scanned gem, validate PO receipt into chosen stock.location, notify sales, and update specs."""
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo Inventario / Logística puede recibir y actualizar piezas en POS."))

        lot = self.browse(int(lot_id))
        if not lot.exists() or not lot.is_gem_vault:
            raise UserError(_("Pieza no encontrada en el Catálogo."))

        payload = payload or {}
        location_id = payload.get("location_id") or False
        shipment_id = payload.get("shipment_id") or False

        vals = {}
        str_fields = {
            "cert_number": "gem_cert_number",
            "lab": "gem_lab",
            "shape": "gem_shape",
            "color": "gem_color",
            "clarity": "gem_clarity",
            "cut": "gem_cut",
            "polish": "gem_polish",
            "symmetry": "gem_symmetry",
            "fluorescence": "gem_fluorescence",
            "location": "gem_physical_location",
            "state": "gem_state",
        }
        for key, field_name in str_fields.items():
            if key in payload:
                val = payload.get(key)
                vals[field_name] = val.strip() if isinstance(val, str) else val

        float_fields = {
            "carat": "gem_carat",
            "length_mm": "gem_length_mm",
            "width_mm": "gem_width_mm",
            "depth_mm": "gem_depth_mm",
            "table_pct": "gem_table_pct",
            "depth_pct": "gem_depth_pct",
            "price_oro": "gem_price_oro",
        }
        for key, field_name in float_fields.items():
            if key in payload and payload.get(key) not in (None, ""):
                vals[field_name] = float(payload.get(key))

        if "is_memo" in payload:
            vals["gem_is_memo"] = bool(payload.get("is_memo"))

        if payload.get("image_base64"):
            raw_b64 = payload["image_base64"]
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            vals["gem_image"] = raw_b64

        dest_loc_name = ""
        if location_id:
            dest_loc = lot._resolve_pos_dest_location(location_id=location_id)
            dest_loc_name = dest_loc.complete_name
            if not vals.get("gem_physical_location"):
                vals["gem_physical_location"] = dest_loc_name

        if vals:
            lot.write(vals)

        receipt_info = {"mode": "none", "picking_name": "", "location_name": dest_loc_name}
        if payload.get("add_stock"):
            add_qty = float(payload.get("receive_qty") or (1.0 if lot.gem_kind != "melee" else 0.0))
            cost = payload.get("cost_unit")
            receipt_info = lot._apply_pos_stock_receipt(
                add_qty,
                unit_cost=cost if cost not in (None, "") else None,
                location_id=location_id,
                shipment_id=shipment_id,
            )

        lot._sync_shipment_receipt_progress(shipment_id=shipment_id)
        lot._notify_reserved_salesperson_on_receipt(receipt_info.get("location_name") or lot.gem_physical_location)

        picking_txt = f" · Recepción OC: {receipt_info['picking_name']}" if receipt_info.get("picking_name") else ""
        lot.message_post(
            body=_("Recepción POS confirmada%s · Estado: %s · Ubicación: %s · Saldo: %.3f %s.")
            % (
                picking_txt,
                dict(GEM_STATE_SELECTION).get(lot.gem_state, lot.gem_state),
                receipt_info.get("location_name") or lot.gem_physical_location or "—",
                lot.product_qty,
                lot.product_uom_id.name or "",
            )
        )
        return {
            "found": True,
            "item": lot._serialize_pos_lot(shipment_id=shipment_id),
            "receipt_info": receipt_info,
        }

    @api.model
    def action_pos_quick_create_gem(self, payload):
        """Register and receive a brand-new gem directly from the POS Reception scanner into the chosen location."""
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo Inventario / Logística puede dar de alta piezas desde Recepción POS."))

        payload = payload or {}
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
            raise UserError(_("No se encontró el producto maestro para la familia %s.") % kind)

        location_id = payload.get("location_id") or False
        loc_text = (payload.get("location") or "").strip()
        if location_id and not loc_text:
            loc_rec = self.env["stock.location"].browse(int(location_id))
            if loc_rec.exists():
                loc_text = loc_rec.complete_name

        lot_vals = {
            "product_id": tmpl.product_variant_id.id,
            "company_id": self.env.company.id,
            "gem_cert_number": (payload.get("cert_number") or "").strip() or False,
            "gem_lab": (payload.get("lab") or "GIA").strip(),
            "gem_shape": (payload.get("shape") or "").strip() or False,
            "gem_carat": float(payload.get("carat") or 0.0),
            "gem_color": (payload.get("color") or "").strip().upper() or False,
            "gem_clarity": (payload.get("clarity") or "").strip().upper() or False,
            "gem_length_mm": float(payload.get("length_mm") or 0.0),
            "gem_width_mm": float(payload.get("width_mm") or 0.0),
            "gem_depth_mm": float(payload.get("depth_mm") or 0.0),
            "gem_table_pct": float(payload.get("table_pct") or 0.0),
            "gem_depth_pct": float(payload.get("depth_pct") or 0.0),
            "gem_physical_location": loc_text or False,
            "gem_price_oro": float(payload.get("price_oro") or 0.0),
            "gem_is_memo": bool(payload.get("is_memo", False)),
            "gem_state": "memo" if payload.get("is_memo") else "available",
            "gem_transit_state": "received",
        }
        if payload.get("name"):
            lot_vals["name"] = payload["name"].strip()
        if payload.get("image_base64"):
            raw_b64 = payload["image_base64"]
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            lot_vals["gem_image"] = raw_b64

        lot = self.create(lot_vals)
        receive_qty = float(payload.get("receive_qty") or 1.0)
        cost_unit = float(payload.get("cost_unit") or 0.0)
        receipt_info = {"mode": "none", "picking_name": "", "location_name": loc_text}
        if receive_qty > 0:
            receipt_info = lot._apply_pos_stock_receipt(
                receive_qty,
                unit_cost=cost_unit if cost_unit > 0 else None,
                location_id=location_id,
                shipment_id=payload.get("shipment_id") or False,
            )

        lot.message_post(
            body=_("Alta y Recepción rápida desde POS · Folio: %s · Ubicación: %s.")
            % (lot.name, receipt_info.get("location_name") or lot.gem_physical_location or "—")
        )
        return {"found": True, "item": lot._serialize_pos_lot(), "receipt_info": receipt_info}
