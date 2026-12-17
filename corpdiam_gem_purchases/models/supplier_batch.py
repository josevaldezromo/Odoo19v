# -*- coding: utf-8 -*-
import base64
import csv
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import openpyxl
import xlsxwriter

from odoo import _, api, fields, models
from odoo.exceptions import UserError

MX_TZ = ZoneInfo("America/Monterrey")


class CorpdiamSupplierBatchTemplate(models.Model):
    _name = "corpdiam.supplier.batch.template"
    _description = "Plantilla Configurable de Lotes a Proveedor (ALTR / Feronia / Futuros)"
    _order = "sequence, id"

    name = fields.Char(string="Nombre Plantilla", required=True)
    code = fields.Char(string="Código", required=True, index=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    partner_id = fields.Many2one("res.partner", string="Proveedor", domain="[('supplier_rank', '>', 0)]")

    send_mode = fields.Selection([
        ("daily_batch", "Lote Diario Automático"),
        ("per_order", "Pedido por Pedido"),
        ("event_batch", "Lote por Evento / Show"),
    ], string="Modo de Envío", required=True, default="daily_batch")
    cutoff_hour = fields.Float(
        string="Hora de Corte (MX, 24h)",
        default=18.5,
        help="Hora de corte en horario de México (ej. 18.5 = 18:30). Lo registrado después pasa al lote del día siguiente.",
    )
    send_days = fields.Char(string="Días de Envío", default="mon,tue,wed,thu,fri,sat")
    recipient_email = fields.Char(string="Correo Contacto Proveedor")
    auto_send_email = fields.Boolean(
        string="Envío Automático por Correo al Corte",
        default=False,
        help="Cuando está activo, el cron de Odoo genera el Excel y lo envía por correo automáticamente a la hora de corte.",
    )
    require_availability_check = fields.Boolean(
        string="Exigir Verificación Previa de Disponibilidad",
        default=True,
        help="Obligatorio para ALTR: ninguna compra puede entrar o enviarse sin disponibilidad verificada (<24h).",
    )

    # Tabs included in Excel
    include_tab_purchases = fields.Boolean(string="Pestaña: Compras", default=True)
    include_tab_holds = fields.Boolean(string="Pestaña: Holds", default=True)
    include_tab_media = fields.Boolean(string="Pestaña: Fotos y Videos", default=True)

    # Configurable columns (Folio is ALWAYS locked True; client & sale price NEVER exist here!)
    include_folio = fields.Boolean(string="Folio de Venta / Solicitud (Obligatorio)", default=True, readonly=True)
    include_supplier_design_folio = fields.Boolean(string="Folio de Diseño / SKU Proveedor", default=True)
    include_description = fields.Boolean(string="Descripción / Personalizaciones", default=True)
    include_gold_color = fields.Boolean(string="Color de Oro", default=False)
    include_size = fields.Boolean(string="Talla / Tamaño", default=False)
    include_photo_url = fields.Boolean(string="Liga de Foto (Odoo)", default=False)
    include_specs_cert_stock = fields.Boolean(string="Specs, # Certificado y # Stock", default=True)
    include_cost = fields.Boolean(string="Costo (USD)", default=True)
    include_owner_supplier = fields.Boolean(string="Proveedor Dueño y Contacto", default=True)
    include_hold_expiry = fields.Boolean(string="Vigencia Solicitada (Holds)", default=True)
    include_priority = fields.Boolean(string="Prioridad (Normal / Urgente)", default=True)

    # Owner-supplier incidence alert thresholds
    owner_alert_count_threshold = fields.Integer(string="Umbral Incidencias (#)", default=3)
    owner_alert_pct_threshold = fields.Float(string="Umbral Incidencias (%)", default=15.0)

    def write(self, vals):
        # Folio de venta CANNOT be removed from any template (Acceptance Criterion #14)
        if "include_folio" in vals and not vals["include_folio"]:
            raise UserError(_("El Folio de Venta es obligatorio y no se puede quitar de ninguna plantilla."))
        return super().write(vals)

    def _get_target_batch_date(self, now_dt=None):
        """Return today's date in Mexico if before cutoff_hour, else tomorrow's date."""
        self.ensure_one()
        now_utc = now_dt or fields.Datetime.now()
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=ZoneInfo("UTC"))
        now_mx = now_utc.astimezone(MX_TZ)
        cur_hour = now_mx.hour + (now_mx.minute / 60.0)
        if self.send_mode == "daily_batch" and cur_hour >= (self.cutoff_hour or 18.5):
            return (now_mx + timedelta(days=1)).date()
        return now_mx.date()

    def _format_cutoff_label(self):
        self.ensure_one()
        h = int(self.cutoff_hour or 0)
        m = int(round(((self.cutoff_hour or 0) - h) * 60))
        return f"{h:02d}:{m:02d} MX"


class CorpdiamOwnerSupplierIncidence(models.Model):
    _name = "corpdiam.owner.supplier.incidence"
    _description = "Incidencias de Disponibilidad por Proveedor Dueño (ALTR)"
    _order = "unavailable_count desc, unavailable_pct desc, id desc"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    owner_supplier_name = fields.Char(string="Proveedor Dueño", required=True, index=True)
    owner_supplier_contact = fields.Char(string="Contacto")
    total_sent = fields.Integer(string="Piezas Enviadas", default=0)
    unavailable_count = fields.Integer(string="No Disponibles", default=0)
    unavailable_pct = fields.Float(string="% No Disponible", compute="_compute_metrics", store=True)
    is_low_priority = fields.Boolean(string="Baja Prioridad (Alerta)", compute="_compute_metrics", store=True)
    last_incidence_date = fields.Datetime(string="Última Incidencia")

    @api.depends("total_sent", "unavailable_count")
    def _compute_metrics(self):
        for rec in self:
            base = max(rec.total_sent, rec.unavailable_count, 1)
            rec.unavailable_pct = round((rec.unavailable_count / base) * 100.0, 1) if rec.unavailable_count else 0.0
            rec.is_low_priority = bool(rec.unavailable_count >= 3 or rec.unavailable_pct >= 15.0)

    @api.model
    def record_event(self, owner_name, owner_contact="", is_unavailable=False, company_id=False):
        name = (owner_name or "").strip()
        if not name:
            return False
        cid = company_id or self.env.company.id
        rec = self.sudo().search([("company_id", "=", cid), ("owner_supplier_name", "=ilike", name)], limit=1)
        if not rec:
            rec = self.sudo().create({
                "company_id": cid,
                "owner_supplier_name": name,
                "owner_supplier_contact": (owner_contact or "").strip(),
                "total_sent": 0,
                "unavailable_count": 0,
            })
        vals = {}
        if owner_contact and not rec.owner_supplier_contact:
            vals["owner_supplier_contact"] = owner_contact.strip()
        if is_unavailable:
            vals["unavailable_count"] = rec.unavailable_count + 1
            vals["last_incidence_date"] = fields.Datetime.now()
            if rec.total_sent < rec.unavailable_count + 1:
                vals["total_sent"] = rec.unavailable_count + 1
        else:
            vals["total_sent"] = rec.total_sent + 1
        rec.write(vals)
        return rec


class CorpdiamSupplierBatch(models.Model):
    _name = "corpdiam.supplier.batch"
    _description = "Lote de Envío Masivo a Proveedor (ALTR / Feronia)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "batch_date desc, id desc"

    name = fields.Char(string="Folio de Lote", required=True, copy=False, readonly=True, default="Nuevo", index=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    template_id = fields.Many2one("corpdiam.supplier.batch.template", string="Plantilla Proveedor", required=True, index=True)
    partner_id = fields.Many2one("res.partner", string="Proveedor", related="template_id.partner_id", store=True, readonly=False)
    batch_date = fields.Date(string="Fecha de Lote", required=True, default=fields.Date.context_today, index=True)
    event_name = fields.Char(string="Nombre de Evento / Show", help="Solo para lotes de eventos/shows de Feronia.")
    state = fields.Selection([
        ("draft", "Borrador (Acumulando)"),
        ("sent", "Enviado al Proveedor"),
        ("partially_answered", "Respuesta Parcial"),
        ("answered", "Respondido Completo"),
        ("cancelled", "Cancelado"),
    ], string="Estado", required=True, default="draft", index=True, tracking=True)
    sent_at = fields.Datetime(string="Fecha/Hora Envío", readonly=True)
    sent_by_id = fields.Many2one("res.users", string="Enviado por", readonly=True)
    excel_attachment_id = fields.Many2one("ir.attachment", string="Archivo Excel Generado", readonly=True, copy=False)
    line_ids = fields.One2many("corpdiam.supplier.batch.line", "batch_id", string="Líneas del Lote")
    line_count = fields.Integer(compute="_compute_counts", store=True)
    urgent_count = fields.Integer(compute="_compute_counts", store=True)
    answered_count = fields.Integer(compute="_compute_counts", store=True)

    @api.depends("line_ids", "line_ids.priority", "line_ids.response_status")
    def _compute_counts(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)
            rec.urgent_count = len(rec.line_ids.filtered(lambda l: l.priority == "urgent"))
            rec.answered_count = len(rec.line_ids.filtered(lambda l: l.response_status not in ("pending", "no_response")))

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == "Nuevo":
                tmpl = self.env["corpdiam.supplier.batch.template"].sudo().browse(vals.get("template_id") or 0)
                prefix = (tmpl.code or "PROV").upper()
                bdate = str(vals.get("batch_date") or fields.Date.context_today(self)).replace("-", "")
                seq_num = Seq.next_by_code("corpdiam.supplier.batch") or "001"
                if vals.get("event_name"):
                    ev_slug = "".join(c for c in vals["event_name"].upper() if c.isalnum())[:12]
                    vals["name"] = f"LOTE-{prefix}-EV-{ev_slug}-{seq_num}"
                else:
                    vals["name"] = f"LOTE-{prefix}-{bdate}-{seq_num}"
        return super().create(vals_list)

    @api.model
    def get_or_create_open_batch(self, template_id, event_name="", now_dt=None):
        """Return today's (or tomorrow's if past cutoff!) draft batch for template, or event batch if event_name given."""
        tmpl = self.env["corpdiam.supplier.batch.template"].sudo().browse(int(template_id))
        if not tmpl.exists():
            raise UserError(_("Plantilla de proveedor no encontrada."))
        ev = (event_name or "").strip()
        target_date = tmpl._get_target_batch_date(now_dt=now_dt)
        domain = [
            ("template_id", "=", tmpl.id),
            ("state", "=", "draft"),
            ("company_id", "=", tmpl.company_id.id),
        ]
        if ev:
            domain.append(("event_name", "=ilike", ev))
        else:
            domain.extend([("event_name", "in", (False, "")), ("batch_date", "=", target_date)])
        batch = self.sudo().search(domain, order="id desc", limit=1)
        if not batch:
            batch = self.sudo().create({
                "company_id": tmpl.company_id.id,
                "template_id": tmpl.id,
                "batch_date": target_date,
                "event_name": ev or False,
            })
        return batch

    def action_add_line(self, vals):
        """Add a purchase, hold, or photo/video line to this draft batch enforcing availability gate for ALTR purchases."""
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("Solo se pueden agregar líneas a un lote en estado Borrador."))
        tmpl = self.template_id.sudo()
        ltype = vals.get("line_type") or "purchase"
        avail = vals.get("availability_state") or "pending"

        # Acceptance Criterion #1: ALTR purchase without verified availability CANNOT enter the batch!
        if ltype == "purchase" and tmpl.require_availability_check and avail != "verified":
            raise UserError(
                _("Bloqueo ALTR: ninguna compra puede entrar al lote sin disponibilidad verificada primero.")
            )

        folio = (vals.get("folio") or "").strip()
        if not folio:
            raise UserError(_("El Folio de Venta / Solicitud es obligatorio en cada línea del lote."))

        lot = self.env["stock.lot"].sudo().browse(int(vals["lot_id"])) if vals.get("lot_id") else False
        base_url = self.env["ir.config_parameter"].sudo().get_param("web.base.url", "")
        photo_url = (vals.get("photo_url") or "").strip()
        if not photo_url and lot and lot.exists() and getattr(lot, "gem_image_1920", False):
            photo_url = f"{base_url}/web/image/stock.lot/{lot.id}/gem_image_1920"

        line_vals = {
            "batch_id": self.id,
            "line_type": ltype,
            "folio": folio,
            "sale_order_id": int(vals["sale_order_id"]) if vals.get("sale_order_id") else False,
            "sale_line_id": int(vals["sale_line_id"]) if vals.get("sale_line_id") else False,
            "cart_request_id": int(vals["cart_request_id"]) if vals.get("cart_request_id") else False,
            "lot_id": lot.id if (lot and lot.exists()) else False,
            "salesperson_id": int(vals["salesperson_id"]) if vals.get("salesperson_id") else self.env.user.id,
            "specs_text": (vals.get("specs_text") or (lot.get_vault_line_description() if (lot and lot.exists()) else "")).strip(),
            "cert_number": (vals.get("cert_number") or (lot.gem_cert_number if (lot and lot.exists()) else "") or "").strip(),
            "stock_number": (vals.get("stock_number") or (lot.name if (lot and lot.exists()) else "") or "").strip(),
            "supplier_design_folio": (vals.get("supplier_design_folio") or (lot.gem_supplier_sku if (lot and lot.exists()) else "") or "").strip(),
            "gold_color": (vals.get("gold_color") or (getattr(lot, "gem_metal", "") if (lot and lot.exists()) else "") or "").strip(),
            "size_spec": (vals.get("size_spec") or (getattr(lot, "gem_measurements_text", "") if (lot and lot.exists()) else "") or "").strip(),
            "customizations": (vals.get("customizations") or "").strip(),
            "photo_url": photo_url,
            "cost_usd": float(vals.get("cost_usd") or 0.0),
            "hold_expiry_requested": (vals.get("hold_expiry_requested") or "").strip(),
            "media_request_kind": vals.get("media_request_kind") or "both",
            "priority": vals.get("priority") or "normal",
            "availability_state": avail,
            "verified_by_id": self.env.user.id if avail == "verified" else False,
            "verified_at": fields.Datetime.now() if avail == "verified" else False,
            "owner_supplier_name": (vals.get("owner_supplier_name") or "").strip(),
            "owner_supplier_contact": (vals.get("owner_supplier_contact") or "").strip(),
        }
        return self.env["corpdiam.supplier.batch.line"].sudo().create(line_vals)

    def action_remove_line(self, line_id):
        """Allow Compras to remove lines from a draft batch before cutoff/sending (Acceptance Criterion #5)."""
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("No se pueden quitar líneas de un lote ya enviado."))
        ln = self.line_ids.filtered(lambda l: l.id == int(line_id))
        if not ln:
            raise UserError(_("Línea no encontrada en el lote."))
        folio = ln.folio
        ln.sudo().unlink()
        self.message_post(body=_("🗑️ Línea <b>%s</b> retirada del lote antes del envío.") % folio)
        return True

    def _build_sheet_columns(self, tab_type):
        """Return ordered list of (header, extractor_fn) respecting template config. Folio is ALWAYS first; client/sale price NEVER included."""
        self.ensure_one()
        t = self.template_id.sudo()
        cols = [("Folio", lambda l: l.folio or "")]
        if t.include_supplier_design_folio:
            cols.append(("Folio Diseño / SKU", lambda l: l.supplier_design_folio or ""))
        if t.include_description:
            cols.append(("Descripción / Personalización", lambda l: " · ".join(filter(None, [l.specs_text, l.customizations]))))
        if t.include_specs_cert_stock:
            cols.append(("Certificado", lambda l: l.cert_number or ""))
            cols.append(("No. Stock", lambda l: l.stock_number or ""))
        if t.include_gold_color:
            cols.append(("Color de Oro", lambda l: l.gold_color or ""))
        if t.include_size:
            cols.append(("Talla / Medidas", lambda l: l.size_spec or ""))
        if t.include_photo_url:
            cols.append(("Foto (Liga)", lambda l: l.photo_url or ""))
        if tab_type == "purchase" and t.include_cost:
            cols.append(("Costo USD", lambda l: l.cost_usd or 0.0))
        if t.include_owner_supplier:
            cols.append(("Proveedor Dueño", lambda l: l.owner_supplier_name or ""))
            cols.append(("Contacto Proveedor Dueño", lambda l: l.owner_supplier_contact or ""))
        if tab_type == "hold" and t.include_hold_expiry:
            cols.append(("Vigencia Solicitada", lambda l: l.hold_expiry_requested or "48h"))
        if tab_type == "media":
            media_map = {"photo": "Foto", "video": "Video", "both": "Foto y Video"}
            cols.append(("Qué se pide", lambda l: media_map.get(l.media_request_kind, "Foto y Video")))
        if t.include_priority:
            cols.append(("Prioridad", lambda l: "URGENTE" if l.priority == "urgent" else "Normal"))
        # Add empty response column so supplier can fill directly in the same Excel!
        cols.append(("Respuesta Proveedor", lambda l: ""))
        cols.append(("Nota / Vigencia Proveedor", lambda l: ""))
        return cols

    def action_generate_excel(self):
        """Generate real .xlsx file named <batch.name>.xlsx with up to 3 tabs (Compras, Holds, Fotos y Videos)."""
        self.ensure_one()
        t = self.template_id.sudo()
        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        hdr_fmt = wb.add_format({"bold": True, "bg_color": "#1E293B", "font_color": "#FFFFFF", "border": 1})
        cell_fmt = wb.add_format({"border": 1})
        urg_fmt = wb.add_format({"bold": True, "bg_color": "#FEE2E2", "font_color": "#991B1B", "border": 1})

        tabs = []
        if t.include_tab_purchases:
            tabs.append(("Compras", "purchase", self.line_ids.filtered(lambda l: l.line_type == "purchase")))
        if t.include_tab_holds:
            tabs.append(("Holds", "hold", self.line_ids.filtered(lambda l: l.line_type == "hold")))
        if t.include_tab_media:
            tabs.append(("Fotos y Videos", "media", self.line_ids.filtered(lambda l: l.line_type == "media")))
        if not tabs:
            tabs.append(("Pedidos", "purchase", self.line_ids))

        for sheet_name, tab_type, lines in tabs:
            ws = wb.add_worksheet(sheet_name[:31])
            cols = self._build_sheet_columns(tab_type)
            for c_idx, (h_label, _fn) in enumerate(cols):
                ws.write(0, c_idx, h_label, hdr_fmt)
                ws.set_column(c_idx, c_idx, max(16, len(h_label) + 4))
            for r_idx, ln in enumerate(lines, start=1):
                rfmt = urg_fmt if ln.priority == "urgent" else cell_fmt
                for c_idx, (_h, fn) in enumerate(cols):
                    ws.write(r_idx, c_idx, fn(ln), rfmt)

        wb.close()
        xlsx_bytes = buf.getvalue()
        filename = f"{self.name}.xlsx"
        if self.excel_attachment_id:
            self.excel_attachment_id.sudo().write({
                "name": filename,
                "datas": base64.b64encode(xlsx_bytes),
            })
            att = self.excel_attachment_id
        else:
            att = self.env["ir.attachment"].sudo().create({
                "name": filename,
                "datas": base64.b64encode(xlsx_bytes),
                "res_model": self._name,
                "res_id": self.id,
                "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            })
            self.sudo().write({"excel_attachment_id": att.id})
        return att

    def action_build_notion_copy_text(self):
        """Format Feronia orders cleanly for 1-click copy/paste into Notion (Acceptance Criterion #6)."""
        self.ensure_one()
        header = f"LOTE {self.name}" + (f" · EVENTO: {self.event_name}" if self.event_name else "")
        out = [header, "=" * len(header)]
        for idx, ln in enumerate(self.line_ids, start=1):
            parts = [f"{idx}. Folio: {ln.folio}"]
            if ln.priority == "urgent":
                parts.append("[URGENTE]")
            if ln.supplier_design_folio:
                parts.append(f"Diseño: {ln.supplier_design_folio}")
            if ln.specs_text:
                parts.append(ln.specs_text)
            if ln.gold_color:
                parts.append(f"Oro: {ln.gold_color}")
            if ln.size_spec:
                parts.append(f"Talla: {ln.size_spec}")
            if ln.customizations:
                parts.append(f"Personalización: {ln.customizations}")
            if ln.photo_url:
                parts.append(f"Foto: {ln.photo_url}")
            out.append(" | ".join(parts))
        return "\n".join(out)

    def action_send_batch(self, send_email=True):
        """Validate all ALTR availability checks (<24h), generate <batch.name>.xlsx, send email, and mark Sent."""
        self.ensure_one()
        if not self.line_ids:
            raise UserError(_("El lote %s no tiene líneas para enviar.") % self.name)
        t = self.template_id.sudo()
        if t.require_availability_check:
            unverified = self.line_ids.filtered(lambda l: l.line_type == "purchase" and l.availability_state != "verified")
            if unverified:
                raise UserError(
                    _("Bloqueo ALTR: las siguientes compras no tienen disponibilidad verificada: %s")
                    % ", ".join(unverified.mapped("folio"))
                )
            stale = self.line_ids.filtered(lambda l: l.line_type == "purchase" and l.needs_recheck)
            if stale:
                raise UserError(
                    _("Verificación vencida (>24h): vuelve a verificar disponibilidad antes de enviar: %s")
                    % ", ".join(stale.mapped("folio"))
                )

        att = self.action_generate_excel()
        now = fields.Datetime.now()
        self.sudo().write({
            "state": "sent",
            "sent_at": now,
            "sent_by_id": self.env.user.id,
        })
        # Record total_sent on owner-supplier scoring table
        Inc = self.env["corpdiam.owner.supplier.incidence"].sudo()
        for ln in self.line_ids:
            if ln.owner_supplier_name:
                Inc.record_event(ln.owner_supplier_name, ln.owner_supplier_contact, is_unavailable=False, company_id=self.company_id.id)

        email_sent = False
        if send_email and t.recipient_email:
            mail = self.env["mail.mail"].sudo().create({
                "subject": f"{self.name} — Lote de Compras CORPDIAM ({self.line_count} líneas)",
                "email_to": t.recipient_email,
                "body_html": (
                    f"<p>Adjunto enviamos el lote <b>{self.name}</b> con <b>{self.line_count}</b> línea(s) "
                    f"(Urgentes: {self.urgent_count}).</p>"
                    f"<p>Por favor responder conservando el <b>Folio</b> de cada línea.</p>"
                ),
                "attachment_ids": [(4, att.id)],
            })
            mail.send(raise_exception=False)
            email_sent = True

        self.message_post(
            body=_("📤 Lote <b>%s</b> enviado al proveedor (%d líneas · Archivo: %s%s).")
            % (self.name, self.line_count, att.name, f" · Correo enviado a {t.recipient_email}" if email_sent else ""),
            attachment_ids=[att.id],
        )
        return {
            "ok": True,
            "batch_id": self.id,
            "batch_name": self.name,
            "attachment_id": att.id,
            "attachment_name": att.name,
            "email_sent": email_sent,
        }

    def action_import_supplier_response(self, file_b64, file_name="respuesta.xlsx"):
        """Cross-reference supplier response (.xlsx or .csv) automatically by Folio (Acceptance Criterion #8)."""
        self.ensure_one()
        raw_b64 = file_b64.split(",", 1)[1] if "," in (file_b64 or "") else (file_b64 or "")
        data = base64.b64decode(raw_b64)
        rows = []
        if (file_name or "").lower().endswith(".csv"):
            text = data.decode("utf-8-sig", errors="replace")
            reader = csv.DictReader(io.StringIO(text))
            for r in reader:
                rows.append({(k or "").strip().lower(): (v or "").strip() for k, v in r.items()})
        else:
            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
            for ws in wb.worksheets:
                ws_rows = list(ws.iter_rows(values_only=True))
                if not ws_rows:
                    continue
                headers = [str(h or "").strip().lower() for h in ws_rows[0]]
                for r in ws_rows[1:]:
                    if not any(r):
                        continue
                    row_d = {}
                    for idx, h in enumerate(headers):
                        row_d[h] = str(r[idx] if idx < len(r) and r[idx] is not None else "").strip()
                    rows.append(row_d)

        lines_by_folio = {}
        for ln in self.line_ids:
            lines_by_folio.setdefault((ln.folio or "").strip().upper(), []).append(ln)

        updated = 0
        now = fields.Datetime.now()
        Inc = self.env["corpdiam.owner.supplier.incidence"].sudo()

        for r in rows:
            folio_val = (r.get("folio") or r.get("folio de venta") or r.get("folio de venta / solicitud") or "").strip().upper()
            if not folio_val or folio_val not in lines_by_folio:
                continue
            resp_raw = (r.get("respuesta proveedor") or r.get("respuesta") or r.get("estatus") or r.get("status") or "").strip().lower()
            note_raw = (r.get("nota / vigencia proveedor") or r.get("nota") or r.get("vigencia") or "").strip()
            if not resp_raw:
                continue

            for ln in lines_by_folio[folio_val]:
                new_status = None
                if any(k in resp_raw for k in ("comprad", "placed", "ordered", "ok", "confirm")):
                    new_status = "ordered" if ln.line_type == "purchase" else ("hold_accepted" if ln.line_type == "hold" else "media_sent")
                elif any(k in resp_raw for k in ("acept", "hold")):
                    new_status = "hold_accepted"
                elif any(k in resp_raw for k in ("enviad", "sent", "foto", "video")):
                    new_status = "media_sent"
                elif any(k in resp_raw for k in ("rechaz", "reject", "no disp", "unavailable", "vendid", "sold")):
                    new_status = "hold_rejected" if ln.line_type == "hold" else "replacement_required"

                if not new_status:
                    continue
                ln.sudo().write({
                    "response_status": new_status,
                    "responded_at": now,
                    "supplier_response_note": note_raw or resp_raw,
                    "hold_expiry_response": note_raw if new_status == "hold_accepted" else ln.hold_expiry_response,
                })
                updated += 1
                # Record incidence against owner supplier if reported unavailable!
                if new_status == "replacement_required":
                    if ln.owner_supplier_name:
                        Inc.record_event(ln.owner_supplier_name, ln.owner_supplier_contact, is_unavailable=True, company_id=self.company_id.id)
                    ln._notify_salesperson_status(
                        _("⚠️ Pieza %s (%s) reportada NO DISPONIBLE por proveedor — Requiere reemplazo. %s")
                        % (ln.stock_number or ln.folio, ln.folio, note_raw)
                    )
                elif new_status == "hold_accepted":
                    ln._notify_salesperson_status(
                        _("✅ Hold %s aceptado por proveedor. Vigencia/Nota: %s") % (ln.folio, note_raw or "Confirmado")
                    )
                elif new_status == "hold_rejected":
                    ln._notify_salesperson_status(
                        _("❌ Hold %s rechazado / no disponible por proveedor. %s") % (ln.folio, note_raw)
                    )

        # Mark lines with no answer yet as no_response if batch was sent
        pending_after = self.line_ids.filtered(lambda l: l.response_status == "pending")
        if pending_after and updated > 0:
            pending_after.sudo().write({"response_status": "no_response"})

        if all(l.response_status not in ("pending", "no_response") for l in self.line_ids):
            self.sudo().write({"state": "answered"})
        elif updated > 0:
            self.sudo().write({"state": "partially_answered"})

        self.message_post(body=_("📥 Respuesta de proveedor importada (%s): <b>%d</b> línea(s) actualizadas por folio.") % (file_name, updated))
        return {"ok": True, "updated": updated, "state": self.state}

    @api.model
    def _cron_auto_send_daily_batches(self):
        """Scheduled cron: at each template's cutoff_hour (MX), automatically generates & emails the 3-tab Excel batch."""
        now_mx = fields.Datetime.now().replace(tzinfo=ZoneInfo("UTC")).astimezone(MX_TZ)
        cur_hour = now_mx.hour + (now_mx.minute / 60.0)
        today_mx = now_mx.date()
        day_code = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][now_mx.weekday()]

        templates = self.env["corpdiam.supplier.batch.template"].sudo().search([
            ("active", "=", True),
            ("send_mode", "=", "daily_batch"),
            ("auto_send_email", "=", True),
        ])
        for tmpl in templates:
            allowed_days = [d.strip().lower() for d in (tmpl.send_days or "").split(",") if d.strip()]
            if allowed_days and day_code not in allowed_days:
                continue
            if cur_hour < (tmpl.cutoff_hour or 18.5):
                continue
            batches = self.sudo().search([
                ("template_id", "=", tmpl.id),
                ("state", "=", "draft"),
                ("batch_date", "<=", today_mx),
            ])
            for b in batches:
                if not b.line_ids:
                    continue
                try:
                    b.action_send_batch(send_email=True)
                except Exception as exc:
                    b.message_post(body=_("⚠️ Corte automático pospuesto: %s") % str(exc))

    @api.model
    def action_get_batch_hub_data(self):
        """Return full data for Centro de Compras -> Lotes ALTR/Feronia, Revisión de la Mañana, Owner Scoring, and 6 KPIs."""
        cids = self.env.companies.ids
        Template = self.env["corpdiam.supplier.batch.template"].sudo()
        Batch = self.sudo()
        Line = self.env["corpdiam.supplier.batch.line"].sudo()
        Inc = self.env["corpdiam.owner.supplier.incidence"].sudo()

        templates = Template.search([("company_id", "in", cids), ("active", "=", True)], order="sequence, id")
        batches = Batch.search([("company_id", "in", cids), ("state", "!=", "cancelled")], order="batch_date desc, id desc", limit=40)

        # Morning review: lines from sent / partially_answered / answered batches (last 14 days) + replacement_required
        since_dt = fields.Datetime.now() - timedelta(days=14)
        review_lines = Line.search([
            ("batch_id.company_id", "in", cids),
            ("batch_id.state", "in", ("sent", "partially_answered", "answered")),
            ("create_date", ">=", since_dt),
        ], order="id desc", limit=150)

        # KPIs (Page 7 of Andrea's spec)
        sent_batches = Batch.search([("company_id", "in", cids), ("state", "in", ("sent", "partially_answered", "answered"))])
        all_sent_lines = sent_batches.mapped("line_ids")
        answered_lines = all_sent_lines.filtered(lambda l: l.response_status not in ("pending", "no_response"))
        purchase_lines = all_sent_lines.filtered(lambda l: l.line_type == "purchase")
        unavail_purchases = purchase_lines.filtered(lambda l: l.response_status == "replacement_required")
        hold_lines = all_sent_lines.filtered(lambda l: l.line_type == "hold")
        holds_accepted = hold_lines.filtered(lambda l: l.response_status == "hold_accepted")
        resp_hours_list = [l.response_hours for l in answered_lines if l.response_hours > 0]

        kpis = {
            "total_batches_sent": len(sent_batches),
            "avg_lines_per_batch": round(len(all_sent_lines) / len(sent_batches), 1) if sent_batches else 0.0,
            "response_rate_pct": round((len(answered_lines) / len(all_sent_lines)) * 100.0, 1) if all_sent_lines else 0.0,
            "avg_response_hours": round(sum(resp_hours_list) / len(resp_hours_list), 1) if resp_hours_list else 0.0,
            "unavailable_rate_pct": round((len(unavail_purchases) / len(purchase_lines)) * 100.0, 1) if purchase_lines else 0.0,
            "holds_accepted_pct": round((len(holds_accepted) / len(hold_lines)) * 100.0, 1) if hold_lines else 0.0,
        }

        incidences = Inc.search([("company_id", "in", cids)], order="unavailable_count desc, unavailable_pct desc", limit=30)

        return {
            "templates": [
                {
                    "id": t.id,
                    "name": t.name,
                    "code": t.code,
                    "partner_name": t.partner_id.display_name if t.partner_id else t.name,
                    "send_mode": t.send_mode,
                    "cutoff_label": t._format_cutoff_label(),
                    "recipient_email": t.recipient_email or "",
                    "auto_send_email": bool(t.auto_send_email),
                    "require_availability_check": bool(t.require_availability_check),
                }
                for t in templates
            ],
            "batches": [b._serialize_batch() for b in batches],
            "morning_review": [ln._serialize_line() for ln in review_lines],
            "owner_incidences": [
                {
                    "id": i.id,
                    "owner_supplier_name": i.owner_supplier_name,
                    "owner_supplier_contact": i.owner_supplier_contact or "",
                    "total_sent": i.total_sent,
                    "unavailable_count": i.unavailable_count,
                    "unavailable_pct": i.unavailable_pct,
                    "is_low_priority": bool(i.is_low_priority),
                }
                for i in incidences
            ],
            "kpis": kpis,
        }

    def _serialize_batch(self):
        self.ensure_one()
        state_labels = dict(self._fields["state"].selection)
        return {
            "id": self.id,
            "name": self.name,
            "template_id": self.template_id.id,
            "template_name": self.template_id.name,
            "template_code": self.template_id.code,
            "require_availability_check": bool(self.template_id.require_availability_check),
            "batch_date": str(self.batch_date or ""),
            "event_name": self.event_name or "",
            "state": self.state,
            "state_label": state_labels.get(self.state, self.state),
            "sent_at": self.sent_at.strftime("%d/%m/%Y %H:%M") if self.sent_at else "",
            "line_count": self.line_count,
            "urgent_count": self.urgent_count,
            "answered_count": self.answered_count,
            "excel_url": f"/web/content/{self.excel_attachment_id.id}?download=true" if self.excel_attachment_id else "",
            "excel_name": self.excel_attachment_id.name if self.excel_attachment_id else "",
            "notion_text": self.action_build_notion_copy_text(),
            "lines": [ln._serialize_line() for ln in self.line_ids],
        }


class CorpdiamSupplierBatchLine(models.Model):
    _name = "corpdiam.supplier.batch.line"
    _description = "Línea de Lote Masivo a Proveedor"
    _order = "priority desc, id asc"

    batch_id = fields.Many2one("corpdiam.supplier.batch", required=True, ondelete="cascade", index=True)
    template_id = fields.Many2one(related="batch_id.template_id", store=True)
    line_type = fields.Selection([
        ("purchase", "Compra"),
        ("hold", "Hold"),
        ("media", "Foto / Video"),
    ], string="Tipo", required=True, default="purchase", index=True)
    folio = fields.Char(string="Folio Venta / Solicitud", required=True, index=True)
    sale_order_id = fields.Many2one("sale.order", string="Orden de Venta", index=True)
    sale_line_id = fields.Many2one("sale.order.line", string="Línea de Venta")
    cart_request_id = fields.Many2one("corpdiam.gem.cart.request", string="Carrito Hold/Cot.")
    lot_id = fields.Many2one("stock.lot", string="Pieza / Lote")
    salesperson_id = fields.Many2one("res.users", string="Vendedora")

    specs_text = fields.Char(string="Specs / Descripción")
    cert_number = fields.Char(string="Certificado")
    stock_number = fields.Char(string="No. Stock")
    supplier_design_folio = fields.Char(string="Folio Diseño / SKU Prov.")
    gold_color = fields.Char(string="Color de Oro")
    size_spec = fields.Char(string="Talla / Medidas")
    customizations = fields.Char(string="Personalizaciones")
    photo_url = fields.Char(string="Liga Foto")
    cost_usd = fields.Float(string="Costo USD", digits=(10, 2))
    hold_expiry_requested = fields.Char(string="Vigencia Solicitada")
    media_request_kind = fields.Selection([
        ("photo", "Solo Foto"),
        ("video", "Solo Video"),
        ("both", "Foto y Video"),
    ], default="both")
    priority = fields.Selection([
        ("normal", "Normal"),
        ("urgent", "Urgente"),
    ], string="Prioridad", default="normal", required=True)

    # Pre-send verification (ALTR)
    availability_state = fields.Selection([
        ("pending", "Sin Verificar"),
        ("verified", "Verificado Disponible"),
        ("unavailable", "No Disponible"),
    ], string="Disponibilidad", default="pending", required=True)
    verified_by_id = fields.Many2one("res.users", string="Verificado por", readonly=True)
    verified_at = fields.Datetime(string="Fecha Verificación", readonly=True)
    needs_recheck = fields.Boolean(string="Re-verificar (>24h)", compute="_compute_needs_recheck")
    owner_supplier_name = fields.Char(string="Proveedor Dueño")
    owner_supplier_contact = fields.Char(string="Contacto Proveedor Dueño")

    # Supplier response & morning review
    response_status = fields.Selection([
        ("pending", "Esperando Respuesta"),
        ("ordered", "Pedido Colocado"),
        ("replacement_required", "Requiere Reemplazo"),
        ("hold_accepted", "Hold Aceptado"),
        ("hold_rejected", "Hold Rechazado"),
        ("media_sent", "Foto/Video Recibido"),
        ("no_response", "Sin Respuesta"),
    ], string="Respuesta Proveedor", default="pending", required=True, index=True)
    responded_at = fields.Datetime(string="Fecha Respuesta", readonly=True)
    response_hours = fields.Float(string="Tiempo Respuesta (h)", compute="_compute_response_hours", store=True)
    hold_expiry_response = fields.Char(string="Vigencia Confirmada")
    supplier_response_note = fields.Text(string="Nota de Respuesta")
    media_attachment_ids = fields.Many2many("ir.attachment", string="Fotos / Videos Recibidos")

    @api.depends("verified_at", "availability_state")
    def _compute_needs_recheck(self):
        cutoff = fields.Datetime.now() - timedelta(hours=24)
        for rec in self:
            rec.needs_recheck = bool(
                rec.availability_state == "verified" and rec.verified_at and rec.verified_at < cutoff
            )

    @api.depends("batch_id.sent_at", "responded_at")
    def _compute_response_hours(self):
        for rec in self:
            if rec.batch_id.sent_at and rec.responded_at and rec.responded_at >= rec.batch_id.sent_at:
                rec.response_hours = round((rec.responded_at - rec.batch_id.sent_at).total_seconds() / 3600.0, 2)
            else:
                rec.response_hours = 0.0

    def _notify_salesperson_status(self, message):
        self.ensure_one()
        if self.sale_order_id:
            self.sale_order_id.sudo().message_post(body=message)
        if self.cart_request_id:
            self.cart_request_id.sudo().message_post(body=message)

    def action_verify_availability(self, new_state, owner_supplier="", owner_contact="", note=""):
        """Mark availability as verified or unavailable; unavailable immediately sets Requiere reemplazo & notifies salesperson."""
        self.ensure_one()
        if new_state not in ("verified", "unavailable"):
            raise UserError(_("Estado de verificación inválido."))
        vals = {
            "availability_state": new_state,
            "verified_by_id": self.env.user.id,
            "verified_at": fields.Datetime.now(),
        }
        if owner_supplier:
            vals["owner_supplier_name"] = owner_supplier.strip()
        if owner_contact:
            vals["owner_supplier_contact"] = owner_contact.strip()
        if new_state == "unavailable":
            vals["response_status"] = "replacement_required"
            vals["supplier_response_note"] = (note or "No disponible en verificación previa").strip()
            self.sudo().write(vals)
            if self.owner_supplier_name:
                self.env["corpdiam.owner.supplier.incidence"].sudo().record_event(
                    self.owner_supplier_name, self.owner_supplier_contact, is_unavailable=True, company_id=self.batch_id.company_id.id
                )
            self._notify_salesperson_status(
                _("⚠️ Verificación de Compras: pieza %s (%s) NO disponible — Requiere reemplazo. %s")
                % (self.stock_number or self.folio, self.folio, note or "")
            )
        else:
            self.sudo().write(vals)
        return self._serialize_line()

    def action_attach_media_response(self, file_name, file_b64, note=""):
        """Attach received photo/video to batch line, Sale Order, Hold Cart, and Lot so salesperson sees it immediately."""
        self.ensure_one()
        clean_b64 = file_b64.split(",", 1)[1] if "," in (file_b64 or "") else (file_b64 or "")
        if not clean_b64 or not file_name:
            raise UserError(_("Adjunta un archivo de foto o video válido."))
        att = self.env["ir.attachment"].sudo().create({
            "name": file_name,
            "datas": clean_b64,
            "res_model": self._name,
            "res_id": self.id,
        })
        self.sudo().write({
            "media_attachment_ids": [(4, att.id)],
            "response_status": "media_sent",
            "responded_at": fields.Datetime.now(),
            "supplier_response_note": (note or f"Archivo recibido: {file_name}").strip(),
        })
        # Also attach onto Sale Order, Hold Cart, and Stock Lot so salesperson sees it in Odoo!
        for target in (self.sale_order_id, self.cart_request_id, self.lot_id):
            if target:
                att_copy = att.copy({"res_model": target._name, "res_id": target.id})
                target.sudo().message_post(
                    body=_("📸 Foto/Video recibido de proveedor para <b>%s</b> (%s). %s") % (self.folio, file_name, note or ""),
                    attachment_ids=[att_copy.id],
                )
        return self._serialize_line()

    def _serialize_line(self):
        self.ensure_one()
        type_labels = dict(self._fields["line_type"].selection)
        avail_labels = dict(self._fields["availability_state"].selection)
        resp_labels = dict(self._fields["response_status"].selection)
        return {
            "id": self.id,
            "batch_id": self.batch_id.id,
            "batch_name": self.batch_id.name,
            "template_name": self.batch_id.template_id.name,
            "line_type": self.line_type,
            "line_type_label": type_labels.get(self.line_type, self.line_type),
            "folio": self.folio,
            "specs_text": self.specs_text or "",
            "cert_number": self.cert_number or "",
            "stock_number": self.stock_number or "",
            "supplier_design_folio": self.supplier_design_folio or "",
            "gold_color": self.gold_color or "",
            "size_spec": self.size_spec or "",
            "customizations": self.customizations or "",
            "photo_url": self.photo_url or "",
            "cost_usd": self.cost_usd or 0.0,
            "priority": self.priority,
            "availability_state": self.availability_state,
            "availability_label": avail_labels.get(self.availability_state, ""),
            "verified_by": self.verified_by_id.name if self.verified_by_id else "",
            "verified_at": self.verified_at.strftime("%d/%m %H:%M") if self.verified_at else "",
            "needs_recheck": bool(self.needs_recheck),
            "owner_supplier_name": self.owner_supplier_name or "",
            "owner_supplier_contact": self.owner_supplier_contact or "",
            "response_status": self.response_status,
            "response_label": resp_labels.get(self.response_status, ""),
            "supplier_response_note": self.supplier_response_note or "",
            "hold_expiry_response": self.hold_expiry_response or "",
            "salesperson_name": self.salesperson_id.name if self.salesperson_id else "",
            "media_count": len(self.media_attachment_ids),
            "media_urls": [{"id": a.id, "name": a.name, "url": f"/web/content/{a.id}?download=true"} for a in self.media_attachment_ids],
        }
