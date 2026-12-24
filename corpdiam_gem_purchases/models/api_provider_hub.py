# -*- coding: utf-8 -*-
import json
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class CorpdiamSupplierFeedSourceHub(models.Model):
    _inherit = "corpdiam.supplier.feed.source"

    @api.model
    def action_get_api_providers_hub(self):
        """Return all API supplier sources (active + inactive) for Compras CORPDIAM -> Proveedores API."""
        if not self._is_supplier_api_allowed():
            return {"allowed": False, "providers": [], "kpis": {"total": 0, "active": 0, "inactive": 0, "total_stones": 0}, "vendors": []}
        sources = self.with_context(active_test=False).sudo().search([], order="sequence asc, name asc")
        code_labels = dict(self._fields["code"].selection)
        kind_labels = dict(self._fields["gem_kind"].selection)
        rows = []
        total_stones = 0
        active_count = 0
        for s in sources:
            ic = s.item_count or 0
            if s.active:
                active_count += 1
                total_stones += ic
            rows.append({
                "id": s.id,
                "name": s.name,
                "code": s.code,
                "code_label": code_labels.get(s.code, s.code),
                "active": bool(s.active),
                "vendor_id": s.vendor_id.id if s.vendor_id else False,
                "vendor_name": s.vendor_id.display_name if s.vendor_id else "",
                "gem_kind": s.gem_kind,
                "gem_kind_label": kind_labels.get(s.gem_kind, s.gem_kind),
                "origin": s.origin or "",
                "endpoint_url": s.endpoint_url or "",
                "has_token": bool(s.api_token),
                "extra_config_json": s.extra_config_json or "{}",
                "max_items": s.max_items or 500,
                "item_count": ic,
                "last_sync_at": fields.Datetime.to_string(s.last_sync_at)[:16] if s.last_sync_at else "",
                "last_sync_count": s.last_sync_count or 0,
                "last_sync_status": s.last_sync_status or "never",
                "last_sync_error": s.last_sync_error or "",
            })
        return {
            "providers": rows,
            "connectors": [{"code": k, "label": v} for k, v in self._fields["code"].selection],
            "gem_kinds": [{"code": k, "label": v} for k, v in self._fields["gem_kind"].selection],
            "kpis": {
                "total": len(rows),
                "active": active_count,
                "inactive": len(rows) - active_count,
                "total_stones": total_stones,
            },
        }

    @api.model
    def action_toggle_api_provider(self, source_id, is_active):
        if not self._is_supplier_api_allowed():
            raise AccessError(_("Proveedores API no está habilitado para esta empresa."))
        """Turn an API supplier ON or OFF immediately."""
        src = self.with_context(active_test=False).sudo().browse(int(source_id or 0))
        if not src.exists():
            raise UserError(_("Proveedor API no encontrado."))
        src.write({"active": bool(is_active)})
        return {"ok": True, "id": src.id, "name": src.name, "active": bool(src.active)}

    @api.model
    def action_save_api_provider(self, source_id, payload):
        if not self._is_supplier_api_allowed():
            raise AccessError(_("Proveedores API no está habilitado para esta empresa."))
        """Create or update an API supplier configuration & JSON field mapping."""
        p = payload or {}
        name = (p.get("name") or "").strip()
        endpoint = (p.get("endpoint_url") or "").strip()
        if not name or not endpoint:
            raise UserError(_("Nombre y Endpoint URL son obligatorios."))
        cfg_raw = (p.get("extra_config_json") or "{}").strip()
        try:
            json.loads(cfg_raw)
        except Exception as e:
            raise UserError(_("Config / Mapeo JSON inválido: %s") % str(e))

        vals = {
            "name": name,
            "code": p.get("code") or "pldlive",
            "active": bool(p.get("active", True)),
            "vendor_id": int(p["vendor_id"]) if p.get("vendor_id") else False,
            "gem_kind": p.get("gem_kind") or "diamond_lab",
            "origin": (p.get("origin") or "India").strip(),
            "endpoint_url": endpoint,
            "extra_config_json": cfg_raw,
            "max_items": max(1, int(p.get("max_items") or 500)),
        }
        if p.get("api_token"):
            vals["api_token"] = str(p["api_token"]).strip()

        if source_id:
            src = self.with_context(active_test=False).sudo().browse(int(source_id))
            if not src.exists():
                raise UserError(_("Proveedor API no encontrado."))
            src.write(vals)
        else:
            src = self.sudo().create(vals)
        return {"ok": True, "id": src.id, "name": src.name}

    @api.model
    def action_sync_api_provider(self, source_id):
        if not self._is_supplier_api_allowed():
            raise AccessError(_("Proveedores API no está habilitado para esta empresa."))
        """Trigger live sync for one API supplier."""
        src = self.with_context(active_test=False).sudo().browse(int(source_id or 0))
        if not src.exists():
            raise UserError(_("Proveedor API no encontrado."))
        if not src.active:
            raise UserError(_("Enciende primero el proveedor %s antes de sincronizar.") % src.name)
        src.action_sync_now()
        return {
            "ok": src.last_sync_status == "ok",
            "name": src.name,
            "status": src.last_sync_status,
            "count": src.last_sync_count,
            "item_count": src.item_count,
            "error": src.last_sync_error or "",
        }

    @api.model
    def action_test_api_mapping(self, source_id):
        if not self._is_supplier_api_allowed():
            raise AccessError(_("Proveedores API no está habilitado para esta empresa."))
        """Fetch 1 raw sample record from the API so the user can inspect JSON keys for mapping."""
        src = self.with_context(active_test=False).sudo().browse(int(source_id or 0))
        if not src.exists():
            raise UserError(_("Proveedor API no encontrado."))
        try:
            raw_list = src._fetch_raw_list()
            sample = raw_list[0] if raw_list and isinstance(raw_list, list) else {}
            keys = list(sample.keys()) if isinstance(sample, dict) else []
            preview = {k: str(sample.get(k, ""))[:60] for k in keys[:25]}
            return {"ok": True, "total_raw": len(raw_list or []), "keys": keys, "preview": preview}
        except Exception as e:
            return {"ok": False, "error": str(e), "keys": [], "preview": {}}
