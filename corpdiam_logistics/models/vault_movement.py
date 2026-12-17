from odoo import _, api, fields, models
from odoo.exceptions import UserError

VAULT_REASON_SELECTION = [
    ("show_client", "Mostrar a Cliente (Oficina)"),
    ("workshop", "Envío a Taller"),
    ("lab", "Laboratorio / Certificado"),
    ("branch", "Traspaso Sucursal"),
    ("photo", "Sesión Foto / Video"),
    ("other", "Otro"),
]

VAULT_STATE_SELECTION = [
    ("out", "Fuera de Bóveda"),
    ("returned", "Devuelto a Bóveda"),
    ("incident", "Incidencia / Faltante"),
]

VAULT_ALERT_SELECTION = [
    ("ok", "En Tiempo"),
    ("warn_24h", "Alerta ≥24h"),
    ("danger_72h", "Crítico ≥72h"),
]


class CorpdiamVaultMovement(models.Model):
    _name = "corpdiam.vault.movement"
    _description = "Control Seguridad Bóveda (Entradas / Salidas NS-)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Seguridad", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    reason = fields.Selection(VAULT_REASON_SELECTION, string="Motivo de Salida", required=True, default="show_client", tracking=True)
    lot_ids = fields.Many2many(
        "stock.lot",
        "corpdiam_vault_movement_lot_rel",
        "movement_id",
        "lot_id",
        string="Piezas Retiradas",
        required=True,
    )
    person_user_id = fields.Many2one(
        "res.users",
        string="Persona que Retira",
        required=True,
        domain=[("share", "=", False)],
        tracking=True,
    )
    guard_user_id = fields.Many2one(
        "res.users",
        string="Registrado por Seguridad",
        default=lambda self: self.env.user,
        readonly=True,
    )
    date_out = fields.Datetime(string="Hora Salida", required=True, default=fields.Datetime.now, readonly=True)
    date_return = fields.Datetime(string="Hora Regreso", readonly=True, tracking=True)
    hours_out = fields.Integer(string="Horas Fuera", compute="_compute_hours_and_alert")
    alert_level = fields.Selection(VAULT_ALERT_SELECTION, string="Alerta", compute="_compute_hours_and_alert")
    state = fields.Selection(VAULT_STATE_SELECTION, string="Estado", required=True, default="out", index=True, tracking=True)
    signature = fields.Binary(string="Firma Digital")
    photo = fields.Image(string="Foto Evidencia", max_width=1024, max_height=1024)
    notes = fields.Text(string="Observaciones")

    @api.depends("state", "date_out", "date_return")
    def _compute_hours_and_alert(self):
        now = fields.Datetime.now()
        for rec in self:
            if not rec.date_out:
                rec.hours_out = 0
                rec.alert_level = "ok"
                continue
            end_dt = rec.date_return if rec.state == "returned" and rec.date_return else now
            hrs = max(0, int((end_dt - rec.date_out).total_seconds() // 3600))
            rec.hours_out = hrs
            if rec.state != "out":
                rec.alert_level = "ok"
            elif hrs >= 72:
                rec.alert_level = "danger_72h"
            elif hrs >= 24:
                rec.alert_level = "warn_24h"
            else:
                rec.alert_level = "ok"

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.vault.movement") or "NS-0001"
        records = super().create(vals_list)
        for rec in records:
            reason_lbl = dict(VAULT_REASON_SELECTION).get(rec.reason, rec.reason)
            rec.message_post(
                body=_("🔐 Salida de Bóveda <b>%s</b> (%s) — %d pieza(s) retiradas por <b>%s</b>.")
                % (rec.name, reason_lbl, len(rec.lot_ids), rec.person_user_id.name)
            )
        return records

    def action_confirm_return(self, note=""):
        now = fields.Datetime.now()
        for rec in self:
            if rec.state != "out":
                raise UserError(_("Este movimiento ya fue cerrado."))
            vals = {"state": "returned", "date_return": now}
            if (note or "").strip():
                vals["notes"] = ((rec.notes + "\n") if rec.notes else "") + f"Regreso: {note.strip()}"
            rec.write(vals)
            rec.message_post(
                body=_("✅ Regreso a Bóveda confirmado para <b>%s</b> tras %d hora(s).") % (rec.name, rec.hours_out)
            )

    def action_report_missing(self, note=""):
        for rec in self:
            rec.write({"state": "incident"})
            desc = (note or "").strip() or f"Pieza(s) no retornada(s) o dañada(s) en salida de bóveda {rec.name}."
            self.env["corpdiam.logistics.incident"].create({
                "lot_id": rec.lot_ids[0].id if rec.lot_ids else False,
                "incident_type": "missing_piece",
                "severity": "critical",
                "description": f"[{rec.name}] {desc}",
            })
            rec.message_post(body=_("🚨 Incidencia CRÍTICA abierta por Seguridad: %s") % desc)

    def _serialize_movement(self):
        self.ensure_one()
        reason_labels = dict(VAULT_REASON_SELECTION)
        state_labels = dict(VAULT_STATE_SELECTION)
        alert_labels = dict(VAULT_ALERT_SELECTION)
        return {
            "id": self.id,
            "name": self.name,
            "reason": self.reason,
            "reason_label": reason_labels.get(self.reason, self.reason),
            "lot_names": [l.name for l in self.lot_ids],
            "lot_count": len(self.lot_ids),
            "person_name": self.person_user_id.name if self.person_user_id else "",
            "guard_name": self.guard_user_id.name if self.guard_user_id else "",
            "date_out": fields.Datetime.to_string(self.date_out)[:16] if self.date_out else "",
            "date_return": fields.Datetime.to_string(self.date_return)[:16] if self.date_return else "",
            "hours_out": self.hours_out,
            "alert_level": self.alert_level,
            "alert_label": alert_labels.get(self.alert_level, ""),
            "state": self.state,
            "state_label": state_labels.get(self.state, self.state),
            "has_signature": bool(self.signature),
            "notes": self.notes or "",
        }

    @api.model
    def action_vault_movements_data(self, state_filter="out"):
        company_ids = self.env.companies.ids
        recs = self.search([("company_id", "in", company_ids)], order="id desc", limit=150)
        filtered = recs if state_filter == "all" else recs.filtered(lambda r: r.state == state_filter)
        out_recs = recs.filtered(lambda r: r.state == "out")
        kpis = {
            "out_count": len(out_recs),
            "warn_count": len(out_recs.filtered(lambda r: r.alert_level in ("warn_24h", "danger_72h"))),
            "returned_count": len(recs.filtered(lambda r: r.state == "returned")),
        }
        return {"movements": [r._serialize_movement() for r in filtered[:80]], "kpis": kpis}

    @api.model
    def action_create_vault_movement(self, payload):
        payload = payload or {}
        lot_ids = [int(x) for x in (payload.get("lot_ids") or []) if x]
        person_id = int(payload.get("person_user_id") or 0)
        if not lot_ids or not person_id:
            raise UserError(_("Selecciona al menos una pieza y la persona que retira de bóveda."))
        rec = self.create({
            "reason": payload.get("reason") or "show_client",
            "lot_ids": [(6, 0, lot_ids)],
            "person_user_id": person_id,
            "signature": payload.get("signature") or False,
            "notes": (payload.get("notes") or "").strip() or False,
        })
        return rec._serialize_movement()

    @api.model
    def action_vault_movement_return(self, mov_id, note=""):
        rec = self.browse(int(mov_id))
        if not rec.exists():
            raise UserError(_("Movimiento de bóveda no encontrado."))
        rec.action_confirm_return(note=note)
        return rec._serialize_movement()

    @api.model
    def action_vault_movement_incident(self, mov_id, note=""):
        rec = self.browse(int(mov_id))
        if not rec.exists():
            raise UserError(_("Movimiento de bóveda no encontrado."))
        rec.action_report_missing(note=note)
        return rec._serialize_movement()
