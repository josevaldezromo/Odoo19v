from odoo import _, api, fields, models
from odoo.exceptions import UserError

LOAN_STATE_SELECTION = [
    ("draft", "Solicitado"),
    ("out", "En Préstamo"),
    ("returned", "Devuelto a Bóveda"),
    ("sold", "Convertido a Venta"),
    ("cancel", "Cancelado"),
]

LOAN_ALERT_SELECTION = [
    ("ok", "En Tiempo"),
    ("warning", "Alerta (≥7 días)"),
    ("danger", "Crítico (≥15 días)"),
]


class CorpdiamGemLoan(models.Model):
    _name = "corpdiam.gem.loan"
    _description = "Préstamo de Pieza a Cliente (con Custodia de Certificado)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Préstamo", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    lot_id = fields.Many2one(
        "stock.lot",
        string="Pieza (Folio / Cert.)",
        required=True,
        index=True,
        tracking=True,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Cliente",
        required=True,
        index=True,
        tracking=True,
    )
    salesperson_id = fields.Many2one(
        "res.users",
        string="Vendedora Solicitante",
        required=True,
        default=lambda self: self.env.user,
        tracking=True,
    )
    security_user_id = fields.Many2one(
        "res.users",
        string="Validado por Seguridad / Logística",
        tracking=True,
        readonly=True,
    )
    state = fields.Selection(
        LOAN_STATE_SELECTION,
        string="Estado",
        required=True,
        default="draft",
        index=True,
        tracking=True,
    )
    date_requested = fields.Datetime(string="Fecha Solicitud", default=fields.Datetime.now, readonly=True)
    date_out = fields.Datetime(string="Fecha Salida Física", tracking=True, readonly=True)
    date_returned = fields.Datetime(string="Fecha Cierre / Regreso", tracking=True, readonly=True)

    alert_warn_days = fields.Integer(string="Alerta Amarilla (días)", default=7)
    alert_danger_days = fields.Integer(string="Alerta Roja (días)", default=15)
    days_out = fields.Integer(string="Días en Préstamo", compute="_compute_days_and_alert")
    alert_level = fields.Selection(LOAN_ALERT_SELECTION, string="Semáforo", compute="_compute_days_and_alert")

    # Regla operativa clave de Corpdiam: el certificado NUNCA sale en préstamo
    certificate_in_vault = fields.Boolean(
        string="Certificado Retenido en Bóveda",
        default=True,
        tracking=True,
    )
    certificate_vault_location = fields.Char(
        string="Ubicación del Certificado",
        default="Caja de Certificados — Bóveda",
        tracking=True,
    )
    certificate_released = fields.Boolean(
        string="Certificado Liberado (por Venta)",
        default=False,
        tracking=True,
    )
    security_checked = fields.Boolean(
        string="Salida Validada por Seguridad",
        default=False,
        tracking=True,
    )

    sale_order_id = fields.Many2one("sale.order", string="Orden de Venta", readonly=True, copy=False)
    replacement_value_mxn = fields.Float(
        string="Valor de Reposición (×1.15 MXN)",
        compute="_compute_replacement_value",
        store=True,
        digits="Product Price",
    )
    photo_out = fields.Image(string="Foto Evidencia Salida", max_width=1024, max_height=1024)
    photo_return = fields.Image(string="Foto Evidencia Regreso", max_width=1024, max_height=1024)
    notes = fields.Text(string="Notas / Observaciones")

    @api.depends("lot_id", "lot_id.gem_price_oro", "lot_id.standard_price")
    def _compute_replacement_value(self):
        for rec in self:
            base = (rec.lot_id.gem_price_oro or rec.lot_id.standard_price or 0.0) if rec.lot_id else 0.0
            rec.replacement_value_mxn = round(base * 1.15, 2)

    @api.depends("state", "date_out", "date_returned", "alert_warn_days", "alert_danger_days")
    def _compute_days_and_alert(self):
        now = fields.Datetime.now()
        for rec in self:
            if not rec.date_out:
                rec.days_out = 0
                rec.alert_level = "ok"
                continue
            end_dt = rec.date_returned if rec.state in ("returned", "sold", "cancel") and rec.date_returned else now
            delta_days = max(0, (end_dt - rec.date_out).days)
            rec.days_out = delta_days
            if rec.state != "out":
                rec.alert_level = "ok"
            elif delta_days >= (rec.alert_danger_days or 15):
                rec.alert_level = "danger"
            elif delta_days >= (rec.alert_warn_days or 7):
                rec.alert_level = "warning"
            else:
                rec.alert_level = "ok"

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.gem.loan") or "PREST-0001"
        recs = super().create(vals_list)
        for rec in recs:
            if rec.lot_id:
                client_lbl = rec.partner_id.display_name if rec.partner_id else "Sin cliente"
                sp_lbl = rec.salesperson_id.name if getattr(rec, "salesperson_id", False) else self.env.user.name
                rec.lot_id.sudo().message_post(
                    body=_("💎 Préstamo <b>%s</b> registrado para cliente <b>%s</b> (Vendedora: <b>%s</b>).")
                    % (rec.name, client_lbl, sp_lbl)
                )
        return recs

    def action_mark_out(self):
        now = fields.Datetime.now()
        for rec in self:
            if rec.state != "draft":
                raise UserError(_("Solo se puede autorizar salida de préstamos en estado Solicitado."))
            rec.write({
                "state": "out",
                "date_out": now,
                "security_checked": True,
                "security_user_id": self.env.user.id,
                "certificate_in_vault": True,
                "certificate_released": False,
            })
            if rec.lot_id and rec.lot_id.gem_state == "available":
                rec.lot_id.sudo().write({"gem_state": "hold"})
            rec.message_post(
                body=_(
                    "🔐 Salida validada por <b>%s</b>. Sale únicamente la pieza física (<b>%s</b>); "
                    "el certificado permanece retenido en <b>%s</b>."
                )
                % (self.env.user.name, rec.lot_id.name, rec.certificate_vault_location or "Bóveda")
            )
            if rec.lot_id:
                rec.lot_id.sudo().message_post(
                    body=_("💎 Pieza enviada a Préstamo <b>%s</b> para cliente <b>%s</b> (certificado retenido en bóveda).")
                    % (rec.name, rec.partner_id.display_name)
                )

    def action_return_to_vault(self, note=None):
        now = fields.Datetime.now()
        for rec in self:
            if rec.state != "out":
                raise UserError(_("Solo se pueden devolver préstamos actualmente En Préstamo."))
            vals = {"state": "returned", "date_returned": now}
            if note:
                vals["notes"] = ((rec.notes + "\n") if rec.notes else "") + f"Regreso a bóveda: {note}"
            rec.write(vals)
            if rec.lot_id and rec.lot_id.gem_state == "hold":
                rec.lot_id.sudo().write({"gem_state": "available"})
            rec.message_post(
                body=_("✅ Pieza <b>%s</b> devuelta a bóveda tras %d día(s) de préstamo.")
                % (rec.lot_id.name, rec.days_out)
            )
            if rec.lot_id:
                rec.lot_id.sudo().message_post(
                    body=_("✅ Regreso de Préstamo <b>%s</b>: pieza disponible nuevamente en bóveda.") % rec.name
                )

    def action_convert_to_sale(self, sale_order_id=False):
        now = fields.Datetime.now()
        for rec in self:
            if rec.state != "out":
                raise UserError(_("Solo se pueden convertir a venta préstamos En Préstamo."))
            so = self.env["sale.order"].browse(int(sale_order_id)) if sale_order_id else False
            if not so or not so.exists():
                so = self.env["sale.order"].create({
                    "partner_id": rec.partner_id.id,
                    "user_id": rec.salesperson_id.id,
                    "origin": rec.name,
                    "order_line": [(0, 0, {
                        "product_id": rec.lot_id.product_id.id,
                        "name": f"{rec.lot_id.name} — {rec.lot_id.gem_shape or ''} {rec.lot_id.gem_carat or ''}ct (Préstamo {rec.name})".strip(),
                        "product_uom_qty": 1.0,
                        "price_unit": rec.lot_id.gem_price_oro or rec.lot_id.standard_price or 0.0,
                        "gem_lot_id": rec.lot_id.id,
                    })],
                })
            rec.write({
                "state": "sold",
                "date_returned": now,
                "certificate_in_vault": False,
                "certificate_released": True,
                "sale_order_id": so.id,
            })
            if rec.lot_id:
                rec.lot_id.sudo().write({"gem_state": "sold", "gem_sold_sale_id": so.id})
            rec.message_post(
                body=_("💰 Préstamo convertido a venta <b>%s</b>. Certificado autorizado para entrega al cliente.") % so.name
            )
            return so

    def action_cancel(self):
        for rec in self:
            if rec.state in ("returned", "sold"):
                raise UserError(_("No se puede cancelar un préstamo ya cerrado."))
            was_out = rec.state == "out"
            rec.write({"state": "cancel", "date_returned": fields.Datetime.now()})
            if was_out and rec.lot_id and rec.lot_id.gem_state == "hold":
                rec.lot_id.sudo().write({"gem_state": "available"})

    def _serialize_loan(self):
        self.ensure_one()
        state_labels = dict(LOAN_STATE_SELECTION)
        alert_labels = dict(LOAN_ALERT_SELECTION)
        return {
            "id": self.id,
            "name": self.name,
            "state": self.state,
            "state_label": state_labels.get(self.state, self.state),
            "lot_id": self.lot_id.id,
            "lot_name": self.lot_id.name,
            "cert_number": self.lot_id.gem_cert_number or "",
            "shape": self.lot_id.gem_shape or self.lot_id.gem_subfamily or "",
            "carat": self.lot_id.gem_carat or 0.0,
            "partner_id": self.partner_id.id,
            "partner_name": self.partner_id.display_name,
            "salesperson_name": self.salesperson_id.name if self.salesperson_id else "",
            "security_user_name": self.security_user_id.name if self.security_user_id else "",
            "date_requested": fields.Datetime.to_string(self.date_requested)[:16] if self.date_requested else "",
            "date_out": fields.Datetime.to_string(self.date_out)[:16] if self.date_out else "",
            "date_returned": fields.Datetime.to_string(self.date_returned)[:16] if self.date_returned else "",
            "days_out": self.days_out,
            "alert_warn_days": self.alert_warn_days,
            "alert_danger_days": self.alert_danger_days,
            "alert_level": self.alert_level,
            "alert_label": alert_labels.get(self.alert_level, ""),
            "certificate_in_vault": bool(self.certificate_in_vault),
            "certificate_vault_location": self.certificate_vault_location or "",
            "certificate_released": bool(self.certificate_released),
            "security_checked": bool(self.security_checked),
            "sale_order_id": self.sale_order_id.id if self.sale_order_id else False,
            "sale_order_name": self.sale_order_id.name if self.sale_order_id else "",
            "replacement_value_mxn": round(self.replacement_value_mxn or 0.0, 2),
            "notes": self.notes or "",
        }

    @api.model
    def action_logistics_loans_data(self, filters=None):
        filters = filters or {}
        company_ids = self.env.companies.ids
        loans = self.search([("company_id", "in", company_ids)], order="id desc", limit=150)

        st_filter = (filters.get("state") or "active").strip()
        q = (filters.get("search") or "").strip().lower()

        filtered = loans
        if st_filter == "active":
            filtered = filtered.filtered(lambda r: r.state in ("draft", "out"))
        elif st_filter == "closed":
            filtered = filtered.filtered(lambda r: r.state in ("returned", "sold"))
        elif st_filter != "all":
            filtered = filtered.filtered(lambda r: r.state == st_filter)

        if q:
            filtered = filtered.filtered(
                lambda r: q in (r.name or "").lower()
                or q in (r.lot_id.name or "").lower()
                or q in (r.lot_id.gem_cert_number or "").lower()
                or q in (r.partner_id.display_name or "").lower()
                or q in (r.salesperson_id.name or "").lower()
            )

        out_loans = loans.filtered(lambda r: r.state == "out")
        kpis = {
            "draft_count": len(loans.filtered(lambda r: r.state == "draft")),
            "out_count": len(out_loans),
            "warning_count": len(out_loans.filtered(lambda r: r.alert_level == "warning")),
            "danger_count": len(out_loans.filtered(lambda r: r.alert_level == "danger")),
            "certs_in_vault": len(out_loans.filtered(lambda r: r.certificate_in_vault)),
        }
        return {
            "loans": [r._serialize_loan() for r in filtered[:100]],
            "kpis": kpis,
        }

    @api.model
    def action_logistics_create_loan(self, payload):
        payload = payload or {}
        lot_id = int(payload.get("lot_id") or 0)
        partner_id = int(payload.get("partner_id") or 0)
        if not lot_id or not partner_id:
            raise UserError(_("Selecciona la pieza y el cliente para registrar el préstamo."))
        loan = self.create({
            "lot_id": lot_id,
            "partner_id": partner_id,
            "salesperson_id": int(payload.get("salesperson_id") or self.env.user.id),
            "alert_warn_days": int(payload.get("alert_warn_days") or 7),
            "alert_danger_days": int(payload.get("alert_danger_days") or 15),
            "certificate_vault_location": (payload.get("certificate_vault_location") or "Caja de Certificados — Bóveda").strip(),
            "notes": (payload.get("notes") or "").strip() or False,
        })
        if payload.get("authorize_now"):
            loan.action_mark_out()
        return loan._serialize_loan()

    @api.model
    def action_logistics_loan_transition(self, loan_id, action_name, note=""):
        loan = self.browse(int(loan_id))
        if not loan.exists():
            raise UserError(_("Préstamo no encontrado."))
        if action_name == "out":
            loan.action_mark_out()
        elif action_name == "return":
            loan.action_return_to_vault(note=note)
        elif action_name == "sell":
            loan.action_convert_to_sale()
        elif action_name == "cancel":
            loan.action_cancel()
        else:
            raise UserError(_("Acción de préstamo no válida."))
        return loan._serialize_loan()

    @api.model
    def action_logistics_search_lots(self, query=""):
        q = (query or "").strip()
        domain = [("company_id", "in", self.env.companies.ids), ("is_gem_vault", "=", True)]
        if q:
            domain += ["|", "|", ("name", "ilike", q), ("gem_cert_number", "ilike", q), ("gem_supplier_sku", "ilike", q)]
        lots = self.env["stock.lot"].search(domain, order="id desc", limit=20)
        return [
            {
                "id": l.id,
                "name": l.name,
                "cert_number": l.gem_cert_number or "",
                "shape": l.gem_shape or l.gem_subfamily or "",
                "carat": l.gem_carat or 0.0,
                "gem_state": l.gem_state or "available",
            }
            for l in lots
        ]

    @api.model
    def action_logistics_search_partners(self, query=""):
        q = (query or "").strip()
        domain = [("active", "=", True)]
        if q:
            domain += ["|", ("name", "ilike", q), ("email", "ilike", q)]
        partners = self.env["res.partner"].search(domain, order="name asc", limit=20)
        return [{"id": p.id, "name": p.display_name, "email": p.email or ""} for p in partners]

    @api.model
    def action_logistics_search_users(self, query=""):
        q = (query or "").strip()
        domain = [("active", "=", True), ("share", "=", False)]
        if q:
            domain += ["|", ("name", "ilike", q), ("login", "ilike", q)]
        users = self.env["res.users"].sudo().search(domain, order="name asc", limit=25)
        return [{"id": u.id, "name": u.name, "login": u.login or ""} for u in users]
