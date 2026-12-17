# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class CorpdiamGemShipmentPurchasesExt(models.Model):
    _inherit = "corpdiam.gem.shipment"

    cost_iva_mxn = fields.Float(
        string="IVA Indirecto / Importación (MXN)",
        digits=(12, 2),
        help="IVA pagado en importación o como costo indirecto sobre el embarque (las piezas se compran sin IVA).",
    )

    @api.depends(
        "exchange_rate",
        "cost_wire_usd",
        "cost_shipping_usd",
        "cost_transport_usd",
        "cost_logistics_usd",
        "cost_strategy_usd",
        "cost_other_mxn",
        "cost_iva_mxn",
    )
    def _compute_indirect_totals(self):
        super()._compute_indirect_totals()
        for rec in self:
            iva = rec.cost_iva_mxn or 0.0
            if iva:
                rec.total_indirect_mxn = round((rec.total_indirect_mxn or 0.0) + iva, 2)

    @api.model
    def action_get_shipments_pro(self, state_filter="active", search=""):
        """Return enriched Guías de Tráfico with indirect costs & prorating breakdown for Compras Pro."""
        dom = [("company_id", "in", self.env.companies.ids)]
        if state_filter == "active":
            dom.append(("state", "not in", ("received", "cancel")))
        elif state_filter == "received":
            dom.append(("state", "=", "received"))
        if search:
            q = search.strip()
            dom += ["|", "|", ("name", "ilike", q), ("tracking_number", "ilike", q), ("notes", "ilike", q)]

        recs = self.sudo().search(dom, order="id desc", limit=80)
        state_labels = dict(self._fields["state"].selection)
        carrier_labels = dict(self._fields["carrier"].selection)
        origin_labels = dict(self._fields["origin_hub"].selection)

        rows = []
        for s in recs:
            rows.append({
                "id": s.id,
                "name": s.name,
                "state": s.state,
                "state_label": state_labels.get(s.state, s.state),
                "carrier": s.carrier,
                "carrier_label": carrier_labels.get(s.carrier, s.carrier),
                "origin_hub": s.origin_hub,
                "origin_label": origin_labels.get(s.origin_hub, s.origin_hub or ""),
                "tracking_number": s.tracking_number or "",
                "eta_monterrey": s.eta_monterrey.isoformat() if s.eta_monterrey else "",
                "po_count": s.po_count,
                "lot_count": s.lot_count,
                "po_names": s.purchase_order_ids.mapped("name"),
                "exchange_rate": s.exchange_rate or 20.0,
                "cost_wire_usd": s.cost_wire_usd or 0.0,
                "cost_shipping_usd": s.cost_shipping_usd or 0.0,
                "cost_transport_usd": s.cost_transport_usd or 0.0,
                "cost_logistics_usd": s.cost_logistics_usd or 0.0,
                "cost_strategy_usd": s.cost_strategy_usd or 0.0,
                "cost_iva_mxn": s.cost_iva_mxn or 0.0,
                "cost_other_mxn": s.cost_other_mxn or 0.0,
                "total_indirect_usd": round(s.total_indirect_usd or 0.0, 2),
                "total_indirect_mxn": round(s.total_indirect_mxn or 0.0, 2),
                "split_method": s.split_method or "value",
                "indirect_applied": bool(s.indirect_applied),
                "notes": s.notes or "",
                "allocations": [
                    {
                        "id": a.id,
                        "lot_name": a.lot_id.name if a.lot_id else "",
                        "base_cost_mxn": round(a.base_cost_mxn or 0.0, 2),
                        "allocated_indirect_mxn": round(a.allocated_indirect_mxn or 0.0, 2),
                        "final_cost_mxn": round(a.final_cost_mxn or 0.0, 2),
                    }
                    for a in s.allocation_ids[:30]
                ],
            })
        return {"shipments": rows, "count": len(rows)}

    @api.model
    def action_save_shipment_costs(self, shipment_id, payload, apply_prorate=False):
        """Update indirect costs (including IVA Indirecto) on a Guía and optionally prorate onto pieces."""
        s = self.sudo().browse(int(shipment_id or 0))
        if not s.exists():
            raise UserError(_("Guía de Tráfico no encontrada."))
        p = payload or {}
        vals = {
            "tracking_number": (p.get("tracking_number") or s.tracking_number or "").strip(),
            "eta_monterrey": p.get("eta_monterrey") or s.eta_monterrey or False,
            "exchange_rate": float(p.get("exchange_rate") or s.exchange_rate or 20.0),
            "cost_wire_usd": float(p.get("cost_wire_usd") or 0.0),
            "cost_shipping_usd": float(p.get("cost_shipping_usd") or 0.0),
            "cost_transport_usd": float(p.get("cost_transport_usd") or 0.0),
            "cost_logistics_usd": float(p.get("cost_logistics_usd") or 0.0),
            "cost_strategy_usd": float(p.get("cost_strategy_usd") or 0.0),
            "cost_iva_mxn": float(p.get("cost_iva_mxn") or 0.0),
            "cost_other_mxn": float(p.get("cost_other_mxn") or 0.0),
            "split_method": p.get("split_method") or s.split_method or "value",
            "notes": (p.get("notes") if p.get("notes") is not None else (s.notes or "")),
        }
        s.write(vals)
        if apply_prorate:
            s.action_apply_indirect_costs()
        return {
            "ok": True,
            "name": s.name,
            "total_indirect_mxn": round(s.total_indirect_mxn or 0.0, 2),
            "indirect_applied": bool(s.indirect_applied),
        }

    @api.model
    def action_transition_shipment(self, shipment_id, target_state):
        """Advance Guía state (in_transit, customs, lpe, received) directly from Compras Pro."""
        s = self.sudo().browse(int(shipment_id or 0))
        if not s.exists():
            raise UserError(_("Guía no encontrada."))
        method_map = {
            "in_transit": "action_mark_in_transit",
            "customs": "action_mark_customs",
            "lpe": "action_mark_lpe",
            "received": "action_mark_received",
        }
        fn = method_map.get(target_state)
        if not fn:
            raise UserError(_("Estado de guía inválido: %s") % target_state)
        getattr(s, fn)()
        return {"ok": True, "state": s.state}
