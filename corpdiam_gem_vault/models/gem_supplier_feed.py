# -*- coding: utf-8 -*-
import json
import logging
import requests
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)


def _pick(d, keys, default=""):
    for k in keys:
        if k in d and d[k] not in (None, "", "null", "None"):
            return d[k]
    return default


def _to_float(val, default=0.0):
    try:
        if val in (None, "", "null"):
            return default
        s = str(val).replace(",", "").replace("$", "").strip()
        return float(s)
    except Exception:
        return default


class CorpdiamSupplierFeedSource(models.Model):
    _name = "corpdiam.supplier.feed.source"

    @api.model
    def _is_supplier_api_allowed(self):
        """Strict CORPDIAM-only access for raw API Provider Hub & management."""
        cname = (self.env.company.name or "").strip().lower()
        return "corpdiam" in cname

    @api.model
    def _is_catalog_feed_allowed(self):
        """Retail companies (CORPDIAM, DIDIAMANT, BORNMINE) can browse Sobre Pedido catalog (anonymized outside CORPDIAM)."""
        cname = (self.env.company.name or "").strip().lower()
        return "taller" not in cname
    _description = "Fuente API de Proveedor Externo"
    _order = "sequence asc, name asc"

    name = fields.Char(string="Proveedor / API", required=True)
    code = fields.Selection(
        [
            ("pldlive", "PLD Live"),
            ("mthila", "Mthila"),
            ("greenstar", "GreenStar"),
            ("sheetal", "Sheetal"),
            ("labgrown", "LabGrown (LGD USA)"),
            ("gemorder", "GemOrder (Gemas)"),
            ("vdblab", "VDB Lab-Grown"),
            ("vdbnat", "VDB Natural"),
            ("rapnet", "RapNet"),
            ("vault_json", "Espejo JSON de Vault"),
        ],
        string="Conector",
        required=True,
        index=True,
    )
    active = fields.Boolean(string="Activo (Cron / Catálogo)", default=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one("res.company", string="Empresa", default=lambda self: self.env.company)
    vendor_id = fields.Many2one("res.partner", string="Proveedor Odoo", domain="[('supplier_rank', '>', 0)]")
    gem_kind = fields.Selection(
        [
            ("diamond_lab", "Diamante Laboratorio"),
            ("diamond_nat", "Diamante Natural"),
            ("gem", "Gema de Color"),
        ],
        string="Tipo de Pieza",
        required=True,
        default="diamond_lab",
    )
    origin = fields.Char(string="Origen", default="India")
    endpoint_url = fields.Char(string="Endpoint URL", required=True)
    api_token = fields.Char(string="Token / API Key")
    extra_config_json = fields.Text(string="Config Extra (JSON)", default="{}")
    max_items = fields.Integer(string="Límite de Piezas por Sync", default=500)
    last_sync_at = fields.Datetime(string="Última Sincronización", readonly=True)
    last_sync_count = fields.Integer(string="Piezas Sincronizadas", readonly=True)
    last_sync_status = fields.Selection(
        [("never", "Nunca"), ("ok", "OK"), ("error", "Error")],
        string="Estado Sync",
        default="never",
        readonly=True,
    )
    last_sync_error = fields.Text(string="Último Error", readonly=True)
    item_count = fields.Integer(string="En Catálogo", compute="_compute_item_count")

    def _compute_item_count(self):
        Item = self.env["corpdiam.supplier.feed.item"].sudo()
        for rec in self:
            rec.item_count = Item.search_count([("source_id", "=", rec.id), ("available", "=", True)])

    def _fetch_raw_list(self):
        self.ensure_one()
        cfg = {}
        try:
            cfg = json.loads(self.extra_config_json or "{}")
        except Exception:
            cfg = {}
        timeout = int(cfg.get("timeout", 45))
        code = self.code
        url = (self.endpoint_url or "").strip()
        tok = (self.api_token or "").strip()

        if code in ("pldlive", "vault_json"):
            r = requests.get(url, headers={"Accept": "application/json"}, timeout=timeout)
            r.raise_for_status()
            data = r.json()
            return data.get("data", data) if isinstance(data, dict) else (data if isinstance(data, list) else [])

        if code == "mthila":
            hdrs = {"Accept": "application/json"}
            if tok:
                hdrs["Authorization"] = f"Bearer {tok}"
            r = requests.get(url, headers=hdrs, timeout=timeout)
            r.raise_for_status()
            data = r.json()
            return data.get("data", data) if isinstance(data, dict) else (data if isinstance(data, list) else [])

        if code == "greenstar":
            full_url = f"{url}?APIToken={tok}" if ("APIToken=" not in url and tok) else url
            r = requests.post(full_url, headers={"Content-Type": "application/json"}, data="", timeout=timeout)
            r.raise_for_status()
            data = r.json()
            if isinstance(data, dict):
                return data.get("StoneList") or data.get("data") or []
            return data if isinstance(data, list) else []

        if code == "sheetal":
            party_id = int(cfg.get("PartyId", 6292))
            r = requests.post(
                url,
                json={"Token": tok, "PartyId": party_id},
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                timeout=timeout,
            )
            r.raise_for_status()
            data = r.json()
            if isinstance(data, dict):
                inner = data.get("Data")
                if isinstance(inner, dict) and isinstance(inner.get("Table"), list):
                    return inner["Table"]
                if isinstance(inner, list):
                    return inner
                return data.get("Table") or data.get("data") or data.get("StoneList") or []
            return data if isinstance(data, list) else []

        if code == "labgrown":
            all_rows = []
            max_pages = int(cfg.get("max_pages", 3))
            for page in range(1, max_pages + 1):
                sep = "&" if "?" in url else "?"
                purl = f"{url}{sep}key={tok}&page={page}" if ("key=" not in url and tok) else f"{url}{sep}page={page}"
                r = requests.get(purl, headers={"Accept": "application/json"}, timeout=timeout)
                r.raise_for_status()
                data = r.json()
                batch = data.get("data") or data.get("diamonds") or (data if isinstance(data, list) else [])
                if not batch:
                    break
                all_rows.extend(batch)
                if len(all_rows) >= (self.max_items or 500):
                    break
            return all_rows

        if code == "gemorder":
            r = requests.post(
                url,
                data={"username": cfg.get("username", ""), "password": tok},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=max(timeout, 90),
            )
            r.raise_for_status()
            data = r.json()
            if isinstance(data, dict):
                return data.get("response") or data.get("data") or []
            return data if isinstance(data, list) else []

        if code in ("vdblab", "vdbnat"):
            api_key = cfg.get("api_key", "")
            type_param = cfg.get("type_param") or ("Lab_grown_Diamond" if code == "vdblab" else "Diamond")
            hdrs = {
                "Accept": "application/json",
                "Authorization": f"Token token={tok}, api_key={api_key}",
                "User-Agent": "Mozilla/5.0 (CorpDiam Integration)",
            }
            all_rows = []
            max_pages = int(cfg.get("max_pages", 5))
            page_size = int(cfg.get("page_size", 200))
            for page in range(1, max_pages + 1):
                purl = f"{url}?type={type_param}&page_size={page_size}&page_number={page}"
                r = requests.get(purl, headers=hdrs, timeout=timeout)
                r.raise_for_status()
                data = r.json()
                batch = []
                if isinstance(data, dict):
                    resp = data.get("response") or {}
                    body = resp.get("body") if isinstance(resp, dict) else {}
                    if isinstance(body, dict) and isinstance(body.get("diamonds"), list):
                        batch = body["diamonds"]
                    elif isinstance(data.get("diamonds"), list):
                        batch = data["diamonds"]
                    elif isinstance(data.get("data"), list):
                        batch = data["data"]
                elif isinstance(data, list):
                    batch = data
                if not batch:
                    break
                all_rows.extend(batch)
                if len(all_rows) >= (self.max_items or 1000):
                    break
            return all_rows

        raise UserError(_("Conector '%s' requiere configuración adicional o modo espejo JSON.") % code)

    def _normalize_raw_item(self, raw):
        self.ensure_one()
        if not isinstance(raw, dict):
            return None
        sku = str(_pick(raw, ["stock_num", "Lot #", "Stone_NO", "STONE_NO", "StockNo", "stock_no", "Stock_No", "StoneNo", "RefNo", "PacketNo", "stone_id", "STONE_ID", "Stone_Id", "StockId", "id", "sku", "SKU", "Ref_No"], "")).strip()
        cert = str(_pick(raw, ["cert_num", "Certificate #", "Lab_Report_No", "CERTNO", "ReportNo", "CertNo", "CertificateNo", "cert_num", "Cert_No", "Report_No", "certificate_number", "CertiNo", "lab_report_no", "cert_number"], "")).strip()
        if not sku and not cert:
            return None
        ext_key = f"{self.code}:{sku or cert}"
        shape = str(_pick(raw, ["Shape", "shape", "SHAPE", "SHAPE_CODE", "CutShape", "StoneShape"], "")).strip()
        carat = _to_float(_pick(raw, ["Weight", "CARAT", "Carat", "carat", "Cts", "cts", "Size", "size", "Weight_Ct", "CaratWeight"], 0.0))
        color = str(_pick(raw, ["color", "Color", "COLOR", "COLOR_CODE", "color", "Col", "Shade"], "")).strip()
        clarity = str(_pick(raw, ["clarity", "Clarity", "CLARITY", "CLARITY_CODE", "clarity", "Purity", "Cla"], "")).strip()
        cut = str(_pick(raw, ["Cut", "Cut Grade", "CUT", "CUT_CODE", "cut", "CutGrade"], "")).strip()
        polish = str(_pick(raw, ["Polish", "polish", "POL"], "")).strip()
        sym = str(_pick(raw, ["Symmetry", "Symm", "symmetry", "SYM"], "")).strip()
        fluo = str(_pick(raw, ["Fluorescence", "Fluor", "FlrIntens", "FLS", "Fluo", "fluorescence", "FluorescenceIntensity"], "")).strip()
        lab = str(_pick(raw, ["Lab", "lab", "LAB", "Certificate", "CertLab"], "")).strip().upper()[:16]
        meas = str(_pick(raw, ["Measurement", "Measurements", "measurement", "measurements", "Meas"], "")).strip()
        price_ct = _to_float(_pick(raw, ["SaleRate", "PRICEPERCRT", "Price/Ct", "PricePerCarat", "price_per_carat", "NET_RATE", "PPC", "Rate", "NetRate", "CostPricePerCt", "RapPrice"], 0.0))
        total_usd = _to_float(_pick(raw, ["SaleAmt", "Total Amount", "TotalPrice", "NET_VALUE", "total_price", "NetValue", "Amount", "TotalAmount", "total_sales_price", "price", "Price", "CostAmount"], 0.0))
        if total_usd <= 0 and price_ct > 0 and carat > 0:
            total_usd = round(price_ct * carat, 2)
        if price_ct <= 0 and total_usd > 0 and carat > 0:
            price_ct = round(total_usd / carat, 2)
        photo_url = str(_pick(raw, ["ImageLink", "Image", "image_url", "ImageURL", "Img", "Photo", "photo_url", "image"], "")).strip()
        video_url = str(_pick(raw, ["VideoLink", "Video", "video_url", "VideoURL", "Video360", "video"], "")).strip()
        cert_url = str(_pick(raw, ["LabLink", "CertLink", "CertificateLink", "cert_url", "CertURL", "PdfLink", "ReportLink"], "")).strip()

        return {
            "source_id": self.id,
            "source_code": self.code,
            "supplier_name": self.name,
            "external_key": ext_key[:120],
            "supplier_sku": (sku or cert)[:80],
            "gem_kind": self.gem_kind,
            "origin": self.origin or "India",
            "shape": shape[:60],
            "carat": round(carat, 4),
            "color": color[:32],
            "clarity": clarity[:32],
            "cut": cut[:32],
            "polish": polish[:32],
            "symmetry": sym[:32],
            "fluorescence": fluo[:32],
            "lab": lab,
            "cert_number": cert[:64],
            "measurements": meas[:80],
            "price_usd": round(total_usd, 2),
            "price_per_ct": round(price_ct, 2),
            "photo_url": photo_url if photo_url.startswith("http") else "",
            "video_url": video_url if video_url.startswith("http") else "",
            "cert_url": cert_url if cert_url.startswith("http") else "",
            "available": True,
            "synced_at": fields.Datetime.now(),
        }

    def action_sync_now(self):
        """Fetch live inventory from the supplier API and refresh corpdiam.supplier.feed.item."""
        Item = self.env["corpdiam.supplier.feed.item"].sudo()
        for src in self.sudo():
            try:
                raw_list = src._fetch_raw_list()
                limit = int(src.max_items or 500)
                vals_list = []
                seen_keys = set()
                for raw in raw_list:
                    norm = src._normalize_raw_item(raw)
                    if not norm:
                        continue
                    if norm["external_key"] in seen_keys:
                        continue
                    seen_keys.add(norm["external_key"])
                    vals_list.append(norm)
                    if len(vals_list) >= limit:
                        break

                old_items = Item.search([("source_id", "=", src.id)])
                if old_items:
                    old_items.unlink()
                if vals_list:
                    Item.create(vals_list)

                src.write({
                    "last_sync_at": fields.Datetime.now(),
                    "last_sync_count": len(vals_list),
                    "last_sync_status": "ok",
                    "last_sync_error": False,
                })
                _logger.info("Supplier feed %s synced OK: %s items", src.name, len(vals_list))
            except Exception as exc:
                err_msg = str(exc)[:500]
                src.write({
                    "last_sync_at": fields.Datetime.now(),
                    "last_sync_status": "error",
                    "last_sync_error": err_msg,
                })
                _logger.warning("Supplier feed %s sync error: %s", src.name, err_msg)
        return True

    @api.model
    def _cron_sync_active_sources(self):
        sources = self.sudo().search([("active", "=", True)])
        for src in sources:
            src.action_sync_now()


class CorpdiamSupplierFeedItem(models.Model):
    _name = "corpdiam.supplier.feed.item"
    _description = "Pieza en Vivo de API de Proveedor"
    _order = "carat asc, price_usd asc, id desc"

    source_id = fields.Many2one("corpdiam.supplier.feed.source", string="Fuente API", required=True, ondelete="cascade", index=True)
    source_code = fields.Char(string="Código API", index=True)
    supplier_name = fields.Char(string="Proveedor", index=True)
    external_key = fields.Char(string="Clave Externa", required=True, index=True)
    supplier_sku = fields.Char(string="SKU Proveedor", index=True)
    gem_kind = fields.Selection(
        [
            ("diamond_lab", "Diamante Lab"),
            ("diamond_nat", "Diamante Natural"),
            ("gem", "Gema"),
        ],
        string="Tipo",
        default="diamond_lab",
        index=True,
    )
    origin = fields.Char(string="Origen", default="India")
    shape = fields.Char(string="Forma", index=True)
    carat = fields.Float(string="Quilates", digits=(10, 4), index=True)
    color = fields.Char(string="Color", index=True)
    clarity = fields.Char(string="Claridad", index=True)
    cut = fields.Char(string="Corte")
    polish = fields.Char(string="Pulido")
    symmetry = fields.Char(string="Simetría")
    fluorescence = fields.Char(string="Fluorescencia")
    lab = fields.Char(string="Lab", index=True)
    cert_number = fields.Char(string="Certificado", index=True)
    measurements = fields.Char(string="Medidas")
    price_usd = fields.Float(string="Costo Ref. (USD)", digits=(12, 2))
    price_per_ct = fields.Float(string="USD/ct", digits=(12, 2))
    photo_url = fields.Char(string="URL Foto")
    video_url = fields.Char(string="URL Video")
    cert_url = fields.Char(string="URL Certificado")
    available = fields.Boolean(default=True, index=True)
    synced_at = fields.Datetime(string="Sincronizado")

    @api.model
    def _is_supplier_api_allowed(self):
        return self.env["corpdiam.supplier.feed.source"]._is_supplier_api_allowed()

    @api.model
    def action_search_feed_items(self, filters=None):
        src_model = self.env["corpdiam.supplier.feed.source"]
        if not src_model._is_catalog_feed_allowed():
            return {"allowed": False, "is_anonymized": True, "items": [], "total": 0, "sources": [], "offset": 0, "limit": 0}
        is_corpdiam = src_model._is_supplier_api_allowed()
        is_anonymized = not is_corpdiam
        cname_l = (self.env.company.name or "").strip().lower()
        is_cdmx = "cdmx" in cname_l
        """Paginated search of external supplier API items for the Catálogo Visual."""
        f = filters or {}
        domain = [("available", "=", True), ("source_id.active", "=", True)]
        if f.get("source_code") and f["source_code"] != "all":
            domain.append(("source_code", "=", f["source_code"]))
        if f.get("gem_kind") and f["gem_kind"] != "all":
            domain.append(("gem_kind", "=", f["gem_kind"]))
        if f.get("shape"):
            domain.append(("shape", "ilike", f["shape"]))
        if f.get("color"):
            domain.append(("color", "ilike", f["color"]))
        if f.get("clarity"):
            domain.append(("clarity", "ilike", f["clarity"]))
        if f.get("carat_min"):
            domain.append(("carat", ">=", float(f["carat_min"])))
        if f.get("carat_max"):
            domain.append(("carat", "<=", float(f["carat_max"])))
        if f.get("price_min"):
            domain.append(("price_usd", ">=", float(f["price_min"])))
        if f.get("price_max"):
            domain.append(("price_usd", "<=", float(f["price_max"])))
        q = (f.get("search") or "").strip()
        if q:
            domain.extend([
                "|", "|", "|",
                ("supplier_sku", "ilike", q),
                ("cert_number", "ilike", q),
                ("shape", "ilike", q),
                ("supplier_name", "ilike", q),
            ])

        offset = int(f.get("offset") or 0)
        limit = min(int(f.get("limit") or 60), 120)
        total = self.sudo().search_count(domain)
        sort_map = {
            "price_asc": "price_usd asc, carat asc, id desc",
            "price_desc": "price_usd desc, carat desc, id desc",
            "carat_asc": "carat asc, price_usd asc, id desc",
            "carat_desc": "carat desc, price_usd desc, id desc",
        }
        order_str = sort_map.get(f.get("sort") or "carat_desc", "carat desc, price_usd asc, id desc")
        recs = self.sudo().search(domain, order=order_str, offset=offset, limit=limit)

        sources = self.env["corpdiam.supplier.feed.source"].sudo().search([("active", "=", True)])
        src_list = [
            {
                "code": s.code,
                "name": s.name,
                "count": s.item_count,
                "last_sync_at": s.last_sync_at.strftime("%d/%m %H:%M") if s.last_sync_at else "",
            }
            for s in sources
        ]

        kind_labels = {"diamond_lab": "Lab", "diamond_nat": "Natural", "gem": "Gema"}
        items = []
        for r in recs:
            gkind = r.gem_kind or "diamond_lab"
            raw_usd = float(r.price_usd or 0.0)
            if is_anonymized:
                div = 0.95 if (is_cdmx or gkind == "diamond_lab") else 0.975
                disp_usd = round(raw_usd / div, 2) if raw_usd > 0 else 0.0
                disp_per_ct = round(disp_usd / r.carat, 2) if (disp_usd > 0 and r.carat) else 0.0
            else:
                disp_usd = round(raw_usd, 2)
                disp_per_ct = round(r.price_per_ct or 0.0, 2)
            items.append({
                "id": r.id,
                "source_code": "" if is_anonymized else (r.source_code or ""),
                "supplier_name": "CORPDIAM · Sobre Pedido" if is_anonymized else (r.supplier_name or ""),
                "supplier_sku": f"CP-{r.id}" if is_anonymized else (r.supplier_sku or ""),
                "gem_kind": gkind,
                "kind_label": kind_labels.get(gkind, gkind),
                "origin": "Sobre Pedido" if is_anonymized else (r.origin or "India"),
                "shape": r.shape or "",
                "carat": round(r.carat or 0.0, 2),
                "color": r.color or "",
                "clarity": r.clarity or "",
                "cut": r.cut or "",
                "polish": r.polish or "",
                "symmetry": r.symmetry or "",
                "lab": r.lab or "",
                "cert_number": r.cert_number or "",
                "measurements": r.measurements or "",
                "price_usd": disp_usd,
                "price_per_ct": disp_per_ct,
                "photo_url": r.photo_url or "",
                "video_url": r.video_url or "",
                "cert_url": r.cert_url or "",
            })
        if is_anonymized:
            src_list = []
        return {
            "allowed": True,
            "is_anonymized": is_anonymized,
            "items": items,
            "total": total,
            "offset": offset,
            "limit": limit,
            "has_more": (offset + len(items)) < total,
            "sources": src_list,
        }

    @api.model
    def action_materialize_to_lot(self, feed_item_id):
        if not self.env["corpdiam.supplier.feed.source"]._is_catalog_feed_allowed():
            raise AccessError(_("Catálogo Sobre Pedido no está habilitado para esta empresa."))
        """Materialize an external supplier API item into a real stock.lot ONLY when requested for Hold/Quote."""
        item = self.sudo().browse(int(feed_item_id or 0))
        if not item.exists():
            raise UserError(_("Pieza de proveedor no encontrada."))
        comp = self.env.company
        Lot = self.env["stock.lot"].with_company(comp).sudo()

        existing = False
        if item.cert_number:
            existing = Lot.search([("company_id", "=", comp.id), ("gem_cert_number", "=", item.cert_number)], limit=1)
        if not existing and item.supplier_sku:
            existing = Lot.search([("company_id", "=", comp.id), ("gem_supplier_sku", "=", item.supplier_sku)], limit=1)
        if existing:
            return {"lot_id": existing.id, "lot_name": existing.name, "reused": True}

        prod = self.env["product.product"].sudo().search(
            [("product_tmpl_id.gem_master_kind", "=", item.gem_kind)],
            limit=1,
        )
        if not prod:
            prod = self.env["product.product"].sudo().search([("tracking", "=", "lot")], limit=1)
        if not prod:
            raise UserError(_("No se encontró producto maestro para tipo %s.") % item.gem_kind)

        folio_name = f"API-{(item.source_code or 'EXT').upper()[:4]}-{item.supplier_sku}"[:60]
        if Lot.search_count([("company_id", "=", comp.id), ("name", "=", folio_name)]):
            folio_name = f"{folio_name}-{item.id}"

        lot_vals = {
            "name": folio_name,
            "product_id": prod.id,
            "company_id": comp.id,
            "is_gem_vault": True,
            "gem_kind": item.gem_kind,
            "gem_availability_tier": "supplier",
            "gem_state": "available",
            "gem_stone_origin": item.origin or "India",
            "gem_supplier_sku": item.supplier_sku,
            "gem_shape": item.shape,
            "gem_carat": item.carat,
            "gem_color": item.color,
            "gem_clarity": item.clarity,
            "gem_cut": item.cut,
            "gem_polish": item.polish,
            "gem_symmetry": item.symmetry,
            "gem_fluorescence": item.fluorescence,
            "gem_lab": item.lab if item.lab in ("GIA", "IGI", "HRD", "GCAL") else False,
            "gem_cert_number": item.cert_number,
            "gem_measurements_text": item.measurements,
            "standard_price": item.price_usd,
        }
        if item.source_id.vendor_id and "gem_vendor_id" in Lot._fields:
            lot_vals["gem_vendor_id"] = item.source_id.vendor_id.id
        if item.photo_url and "gem_media_url" in Lot._fields:
            lot_vals["gem_media_url"] = item.photo_url
        if item.video_url and "gem_video_url" in Lot._fields:
            lot_vals["gem_video_url"] = item.video_url
        if item.cert_url and "gem_cert_url" in Lot._fields:
            lot_vals["gem_cert_url"] = item.cert_url

        clean_vals = {}
        for k, v in lot_vals.items():
            if k not in Lot._fields:
                continue
            fld = Lot._fields[k]
            if fld.type == "selection" and v:
                sel_keys = [opt[0] for opt in (fld.selection(Lot) if callable(fld.selection) else fld.selection)]
                v_str = str(v).strip()
                matched = next((sk for sk in sel_keys if sk.lower() == v_str.lower()), None)
                if not matched and "Other" in sel_keys:
                    matched = "Other"
                clean_vals[k] = matched or False
            else:
                clean_vals[k] = v
        new_lot = Lot.create(clean_vals)
        return {"lot_id": new_lot.id, "lot_name": new_lot.name, "reused": False}
