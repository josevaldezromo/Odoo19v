from odoo import _, api, fields, models
from odoo.exceptions import UserError

SHIPMENT_STATE_SELECTION = [
    ("draft", "Armando Guía"),
    ("in_transit", "En Tránsito"),
    ("customs", "En Aduana"),
    ("lpe", "En Camino a Oficina"),
    ("received", "Recibido en Oficina"),
    ("cancel", "Cancelado"),
]

CARRIER_SELECTION = [
    ("fedex", "FedEx"),
    ("dhl", "DHL"),
    ("ups", "UPS"),
    ("malca_amit", "Malca-Amit"),
    ("brinks", "Brinks"),
    ("ferrari", "Ferrari Group"),
    ("other", "Otra Paquetería"),
]

ORIGIN_HUB_SELECTION = [
    ("usa", "USA"),
    ("india", "India"),
    ("israel", "Israel"),
    ("hk", "Hong Kong"),
    ("europe", "Europa"),
    ("mx", "Nacional (MX)"),
    ("other", "Otro"),
]

SPLIT_METHOD_SELECTION = [
    ("by_value", "Proporcional al costo de cada pieza"),
    ("equal", "Partes iguales por pieza"),
    ("by_carat", "Proporcional a quilates (CTW)"),
]


class CorpdiamGemShipment(models.Model):
    _name = "corpdiam.gem.shipment"
    _description = "Guía de Tráfico y Costos Indirectos (Vault Logística)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(
        string="Folio de Guía",
        required=True,
        copy=False,
        readonly=True,
        default="Nuevo",
        tracking=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    responsible_id = fields.Many2one(
        "res.users",
        string="Responsable Logística",
        default=lambda self: self.env.user,
        tracking=True,
    )
    carrier = fields.Selection(CARRIER_SELECTION, string="Paquetería", default="fedex", required=True, tracking=True)
    tracking_number = fields.Char(string="Número de Guía / Tracking", index=True, tracking=True)
    origin_hub = fields.Selection(ORIGIN_HUB_SELECTION, string="Origen", default="usa", tracking=True)
    state = fields.Selection(
        SHIPMENT_STATE_SELECTION,
        string="Etapa de Tránsito",
        default="draft",
        required=True,
        index=True,
        tracking=True,
    )

    # Timeline & ETA Monterrey
    eta_monterrey = fields.Date(string="ETA Monterrey", tracking=True, index=True)
    date_shipped = fields.Datetime(string="Fecha Salida (Tránsito)", readonly=True)
    date_customs = fields.Datetime(string="Fecha Ingreso Aduana", readonly=True)
    date_lpe = fields.Datetime(string="Fecha LPE", readonly=True)
    date_received = fields.Datetime(string="Fecha Recepción Oficina", readonly=True)
    notes = fields.Text(string="Notas de Logística / Aduana")

    # Grouped items & POs
    lot_ids = fields.Many2many(
        "stock.lot",
        "corpdiam_gem_shipment_lot_rel",
        "shipment_id",
        "lot_id",
        string="Piezas / Gemas en esta Guía",
        domain="[('is_gem_vault', '=', True)]",
    )
    purchase_order_ids = fields.Many2many(
        "purchase.order",
        "corpdiam_gem_shipment_po_rel",
        "shipment_id",
        "po_id",
        string="Órdenes de Compra",
    )
    lot_count = fields.Integer(string="Piezas", compute="_compute_counts", store=True)
    po_count = fields.Integer(string="OCs", compute="_compute_counts", store=True)

    # Indirect Costs (exact Vault structure)
    exchange_rate = fields.Float(string="Tipo de Cambio (USD → MXN)", default=20.0, digits=(10, 4), tracking=True)
    cost_wire_usd = fields.Float(string="Wire Transfer (USD)", digits=(12, 2))
    cost_shipping_usd = fields.Float(string="Shipping (USD)", digits=(12, 2))
    cost_transport_usd = fields.Float(string="Transporte (USD)", digits=(12, 2))
    cost_logistics_usd = fields.Float(string="Logística / Aduana (USD)", digits=(12, 2))
    cost_strategy_usd = fields.Float(string="Estrategia / Seguro (USD)", digits=(12, 2))
    cost_other_mxn = fields.Float(string="Otros Gastos Locales (MXN)", digits=(12, 2))

    total_indirect_usd = fields.Float(
        string="Total Indirectos (USD)",
        compute="_compute_indirect_totals",
        store=True,
        digits=(12, 2),
    )
    total_indirect_mxn = fields.Float(
        string="Total Indirectos (MXN)",
        compute="_compute_indirect_totals",
        store=True,
        digits=(12, 2),
    )
    split_method = fields.Selection(
        SPLIT_METHOD_SELECTION,
        string="Método de Prorrateo",
        default="by_value",
        required=True,
    )
    indirect_applied = fields.Boolean(
        string="Costos Indirectos Aplicados",
        default=False,
        readonly=True,
        copy=False,
        tracking=True,
    )
    allocation_ids = fields.One2many(
        "corpdiam.gem.shipment.allocation",
        "shipment_id",
        string="Desglose de Prorrateo por Pieza",
        readonly=True,
    )

    @api.depends("lot_ids", "purchase_order_ids")
    def _compute_counts(self):
        for rec in self:
            rec.lot_count = len(rec.lot_ids)
            rec.po_count = len(rec.purchase_order_ids)

    @api.depends(
        "exchange_rate",
        "cost_wire_usd",
        "cost_shipping_usd",
        "cost_transport_usd",
        "cost_logistics_usd",
        "cost_strategy_usd",
        "cost_other_mxn",
    )
    def _compute_indirect_totals(self):
        for rec in self:
            usd = (
                (rec.cost_wire_usd or 0.0)
                + (rec.cost_shipping_usd or 0.0)
                + (rec.cost_transport_usd or 0.0)
                + (rec.cost_logistics_usd or 0.0)
                + (rec.cost_strategy_usd or 0.0)
            )
            rec.total_indirect_usd = round(usd, 2)
            rate = rec.exchange_rate if rec.exchange_rate and rec.exchange_rate > 0 else 1.0
            rec.total_indirect_mxn = round(usd * rate + (rec.cost_other_mxn or 0.0), 2)

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.gem.shipment") or "GUIA-0001"
        records = super().create(vals_list)
        records._propagate_eta_and_status()
        return records

    def write(self, vals):
        res = super().write(vals)
        if any(k in vals for k in ("eta_monterrey", "state", "lot_ids", "purchase_order_ids")):
            self._propagate_eta_and_status()
        return res

    def _propagate_eta_and_status(self):
        """Auto-propagate ETA Monterrey and transit stage to all linked gem lots and purchase orders."""
        state_map = {
            "draft": "none",
            "in_transit": "in_transit",
            "customs": "customs",
            "lpe": "lpe",
            "received": "received",
            "cancel": "none",
        }
        for rec in self:
            mapped_state = state_map.get(rec.state, "none")
            if rec.lot_ids:
                lot_vals = {"gem_transit_state": mapped_state}
                if rec.eta_monterrey:
                    lot_vals["gem_eta_monterrey"] = rec.eta_monterrey
                rec.lot_ids.sudo().write(lot_vals)
            if rec.purchase_order_ids:
                open_pos = rec.purchase_order_ids.filtered(lambda p: p.state not in ("cancel",))
                if open_pos:
                    po_vals = {}
                    if rec.eta_monterrey:
                        po_vals["date_planned"] = fields.Datetime.to_datetime(rec.eta_monterrey)
                    if rec.state in ("in_transit", "customs", "lpe", "received"):
                        po_vals["gem_purchase_stage"] = rec.state
                    if po_vals:
                        open_pos.sudo().write(po_vals)

    def _transition_state(self, new_state, ts_field=None):
        now = fields.Datetime.now()
        stage_labels = dict(SHIPMENT_STATE_SELECTION)
        for rec in self:
            vals = {"state": new_state}
            if ts_field and not rec[ts_field]:
                vals[ts_field] = now
            rec.write(vals)
            label = stage_labels.get(new_state, new_state)
            eta_txt = f" · ETA Monterrey: {rec.eta_monterrey}" if rec.eta_monterrey else ""
            rec.message_post(body=_("Guía avanzada a etapa: <b>%s</b>%s.") % (label, eta_txt))
            for lot in rec.lot_ids:
                lot.sudo().message_post(
                    body=_("Tráfico Guía %s (%s): etapa → <b>%s</b>%s.")
                    % (rec.name, rec.tracking_number or "s/n", label, eta_txt)
                )
            if new_state in ("in_transit", "customs", "lpe", "received") and rec.purchase_order_ids:
                hub_lbl = "ETA Apodaca" if getattr(rec, "eta_hub", "laredo") == "apodaca" else "ETA Laredo"
                parts = []
                if rec.eta_laredo:
                    parts.append(f"{hub_lbl}: {rec.eta_laredo}")
                if rec.eta_monterrey:
                    parts.append(f"ETA Oficina MTY: {rec.eta_monterrey}")
                extra = " · ".join(parts)
                rec.purchase_order_ids.sudo()._notify_linked_salespeople(new_state, extra_note=extra)

    def action_mark_in_transit(self):
        self._transition_state("in_transit", "date_shipped")

    def action_mark_customs(self):
        self._transition_state("customs", "date_customs")

    def action_mark_lpe(self):
        self._transition_state("lpe", "date_lpe")

    def action_mark_received(self):
        self._transition_state("received", "date_received")

    def action_cancel(self):
        self._transition_state("cancel")

    def action_reset_draft(self):
        self._transition_state("draft")

    def _create_native_landed_cost(self):
        """Create and validate native Odoo stock.landed.cost record(s) covering ALL done incoming pickings
        across ALL purchase orders of this shipment (grouped by company, idempotent per picking)."""
        self.ensure_one()
        if "stock.landed.cost" not in self.env:
            return self.env["stock.landed.cost"] if "stock.landed.cost" in self.env else False

        all_pickings = self.purchase_order_ids.sudo().mapped("picking_ids").filtered(
            lambda pk: pk.picking_type_code == "incoming" and pk.state == "done"
        )
        if not all_pickings:
            return self.env["stock.landed.cost"]

        # Idempotency: exclude pickings that already have a posted landed cost for this shipment
        LC = self.env["stock.landed.cost"].sudo()
        existing_lcs = LC.search([
            ("picking_ids", "in", all_pickings.ids),
            ("state", "=", "done"),
            ("cost_lines.name", "ilike", f"({self.name})"),
        ])
        already_costed_ids = set(existing_lcs.mapped("picking_ids").ids)
        pickings = all_pickings.filtered(lambda pk: pk.id not in already_costed_ids)
        if not pickings:
            return existing_lcs

        fx = self.exchange_rate or 20.0
        cost_specs = []
        if getattr(self, "cost_shipping_usd", 0.0) > 0:
            cost_specs.append(("VAULT-LC-SHIPPING", "Shipping / Envío Proveedor", round(self.cost_shipping_usd * fx, 2)))
        if getattr(self, "cost_wire_usd", 0.0) > 0:
            cost_specs.append(("VAULT-LC-WIRE", "Wire Transfer / Comisión", round(self.cost_wire_usd * fx, 2)))
        if getattr(self, "cost_pobox_usd", 0.0) > 0:
            cost_specs.append(("VAULT-LC-POBOX", "PO Box Laredo", round(self.cost_pobox_usd * fx, 2)))
        if getattr(self, "cost_transport_usd", 0.0) > 0:
            cost_specs.append(("VAULT-LC-LAREDO", "Transporte Laredo (1.5%)", round(self.cost_transport_usd * fx, 2)))
        if getattr(self, "cost_broker_mxn", 0.0) > 0:
            cost_specs.append(("VAULT-LC-AGENTE", "Agente Aduanal", round(self.cost_broker_mxn, 2)))
        customs_trans = (getattr(self, "cost_freight_mxn", 0.0) or 0.0) + (getattr(self, "cost_customs_transport_mxn", 0.0) or 0.0)
        if customs_trans > 0:
            cost_specs.append(("VAULT-LC-TRANSPORTE", "Transporte Apodaca / Local", round(customs_trans, 2)))
        if getattr(self, "cost_other_mxn", 0.0) > 0:
            cost_specs.append(("VAULT-LC-ADUANA", "Aduana / Otros Gastos Destino", round(self.cost_other_mxn, 2)))

        if not cost_specs and self.total_indirect_mxn > 0:
            cost_specs.append(("VAULT-LC-ADUANA", f"Costos Destino {self.name}", round(self.total_indirect_mxn, 2)))
        if not cost_specs:
            return self.env["stock.landed.cost"]

        # Group done pickings by company so multi-PO / multi-company shipments each get their own valid LC
        by_comp = {}
        total_qty = 0.0
        for pk in pickings:
            q = sum(pk.move_ids.filtered(lambda m: m.state == "done").mapped("quantity")) or 1.0
            by_comp.setdefault(pk.company_id, {"pickings": self.env["stock.picking"], "qty": 0.0})
            by_comp[pk.company_id]["pickings"] |= pk
            by_comp[pk.company_id]["qty"] += q
            total_qty += q

        split_map = {"equal": "equal", "by_value": "by_current_cost_price", "by_carat": "equal"}
        lc_split = split_map.get(self.split_method or "equal", "equal")

        created_lcs = self.env["stock.landed.cost"]
        for comp, info in by_comp.items():
            share = (info["qty"] / total_qty) if total_qty > 0 else (1.0 / len(by_comp))
            Prod = self.env["product.product"].with_company(comp).sudo()
            stj = self.env["account.journal"].sudo().search([("company_id", "=", comp.id), ("code", "=", "STJ")], limit=1)
            if not stj:
                stj = self.env["account.journal"].sudo().search([("company_id", "=", comp.id), ("type", "=", "general")], limit=1)

            line_cmds = []
            for code, label, amount_mxn in cost_specs:
                comp_amt = round(amount_mxn * share, 2)
                if comp_amt <= 0:
                    continue
                prod = Prod.search([("default_code", "=", code)], limit=1) or Prod.search([("landed_cost_ok", "=", True)], limit=1)
                if not prod:
                    continue
                exp_acc = prod.property_account_expense_id or prod.categ_id.property_account_expense_categ_id
                lvals = {
                    "product_id": prod.id,
                    "name": f"{label} ({self.name})",
                    "split_method": lc_split,
                    "price_unit": comp_amt,
                }
                if exp_acc:
                    lvals["account_id"] = exp_acc.id
                line_cmds.append((0, 0, lvals))

            if not line_cmds:
                continue

            lc = self.env["stock.landed.cost"].with_company(comp).sudo().create({
                "date": fields.Date.context_today(self),
                "target_model": "picking",
                "picking_ids": [(6, 0, info["pickings"].ids)],
                "account_journal_id": stj.id if stj else False,
                "cost_lines": line_cmds,
            })
            lc.compute_landed_cost()
            if lc.valuation_adjustment_lines:
                lc.button_validate()
            created_lcs |= lc
        return created_lcs

    def action_apply_indirect_costs(self):
        """Prorate total_indirect_mxn across linked gem lots and update each lot's individual standard_price."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager"):
            raise UserError(_("Solo Inventario / Logística puede aplicar costos indirectos."))
        if self.indirect_applied:
            raise UserError(_("Los costos indirectos de esta guía ya fueron aplicados previamente."))
        if not self.lot_ids:
            raise UserError(_("Agrega al menos una pieza/gema a la guía antes de prorratear costos indirectos."))
        if self.total_indirect_mxn <= 0:
            raise UserError(_("El total de costos indirectos debe ser mayor a 0 MXN."))

        lots = self.lot_ids
        total_mxn = self.total_indirect_mxn

        # Determine weights per lot based on split_method
        weights = []
        if self.split_method == "by_value":
            raw = [max(l.standard_price or 0.0, 0.0) for l in lots]
            total_w = sum(raw)
            weights = [r / total_w for r in raw] if total_w > 0 else [1.0 / len(lots)] * len(lots)
        elif self.split_method == "by_carat":
            raw = [max(l.gem_carat or 0.0, 0.0) for l in lots]
            total_w = sum(raw)
            weights = [r / total_w for r in raw] if total_w > 0 else [1.0 / len(lots)] * len(lots)
        else:
            weights = [1.0 / len(lots)] * len(lots)

        self.allocation_ids.unlink()
        Alloc = self.env["corpdiam.gem.shipment.allocation"]
        remaining = total_mxn

        for idx, (lot, w) in enumerate(zip(lots, weights)):
            if idx == len(lots) - 1:
                alloc_mxn = round(remaining, 2)
            else:
                alloc_mxn = round(total_mxn * w, 2)
                remaining -= alloc_mxn

            base_cost = lot.standard_price or 0.0
            final_cost = round(base_cost + alloc_mxn, 2)

            Alloc.create({
                "shipment_id": self.id,
                "lot_id": lot.id,
                "base_cost_mxn": base_cost,
                "allocated_indirect_mxn": alloc_mxn,
                "final_cost_mxn": final_cost,
            })
            lot.sudo().write({
                "standard_price": final_cost,
                "gem_indirect_cost_mxn": round((lot.gem_indirect_cost_mxn or 0.0) + alloc_mxn, 2),
            })
            lot.sudo().message_post(
                body=_("Costo indirecto prorrateado desde Guía %s: +%.2f MXN (Costo base: %.2f → Costo real: %.2f MXN).")
                % (self.name, alloc_mxn, base_cost, final_cost)
            )

        lc_rec = False
        try:
            lc_rec = self._create_native_landed_cost()
        except Exception as exc:
            _logger.warning("Native stock.landed.cost creation skipped for %s: %s", self.name, exc)
        self.write({"indirect_applied": True})
        if lc_rec:
            lc_summary = ", ".join(f"{r.name} ({r.state})" for r in lc_rec)
            self.message_post(body=_("📒 Costo(s) en Destino nativo(s) generado(s) en Odoo: <b>%s</b>.") % lc_summary)
        self.message_post(
            body=_("Costos indirectos (<b>%.2f MXN</b>) prorrateados en <b>%d</b> pieza(s) con método «%s».")
            % (total_mxn, len(lots), dict(SPLIT_METHOD_SELECTION).get(self.split_method, self.split_method))
        )
        return True

    def action_open_pos_reception(self):
        self.ensure_one()
        return {
            "type": "ir.actions.client",
            "tag": "corpdiam_gem_vault.reception_action",
            "name": _("Recepción POS — %s") % self.name,
            "context": {"active_shipment_id": self.id},
        }


class CorpdiamGemShipmentAllocation(models.Model):
    _name = "corpdiam.gem.shipment.allocation"
    _description = "Desglose de Prorrateo de Costo Indirecto por Pieza"
    _order = "id asc"

    shipment_id = fields.Many2one("corpdiam.gem.shipment", string="Guía", required=True, ondelete="cascade")
    lot_id = fields.Many2one("stock.lot", string="Pieza (Folio / Cert.)", required=True, ondelete="restrict")
    base_cost_mxn = fields.Float(string="Costo Base (MXN)", digits="Product Price")
    allocated_indirect_mxn = fields.Float(string="Indirecto Asignado (MXN)", digits="Product Price")
    final_cost_mxn = fields.Float(string="Costo Real Final (MXN)", digits="Product Price")
