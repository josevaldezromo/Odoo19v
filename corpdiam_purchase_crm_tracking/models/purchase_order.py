from datetime import timedelta

from markupsafe import Markup, escape
from odoo import _, api, fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    purchase_crm_tracking_enabled = fields.Boolean(
        compute="_compute_purchase_crm_tracking_enabled",
    )
    purchase_stage_id = fields.Many2one(
        "corpdiam.purchase.stage",
        string="Etapa de Compra",
        tracking=True,
        copy=False,
        index=True,
        group_expand="_read_group_purchase_stage_ids",
    )
    purchase_substatus = fields.Selection(
        [
            ("waiting_supplier", "Esperando confirmación del proveedor"),
            ("quality_review", "En revisión de calidad"),
            ("pending_invoice", "Pendiente de factura"),
        ],
        string="Sub-estado",
        tracking=True,
        copy=False,
    )
    stage_entered_at = fields.Datetime(
        string="Fecha de entrada a etapa actual",
        tracking=True,
        copy=False,
    )
    last_stage_duration_hours = fields.Float(
        string="Duración en etapa anterior (horas)",
        digits=(16, 2),
        tracking=True,
        copy=False,
    )
    last_recorded_stage_id = fields.Many2one(
        "corpdiam.purchase.stage",
        string="Etapa registrada",
        copy=False,
    )
    purchase_stage_history_ids = fields.One2many(
        "corpdiam.purchase.stage.history",
        "purchase_order_id",
        string="Historial de Etapas",
    )
    purchase_stage_history_count = fields.Integer(
        string="Registros de Historial",
        compute="_compute_purchase_stage_history_count",
    )

    def _compute_purchase_crm_tracking_enabled(self):
        for order in self:
            order.purchase_crm_tracking_enabled = bool(
                order.company_id.sudo().purchase_crm_tracking_enabled
            )

    @api.depends("purchase_stage_history_ids")
    def _compute_purchase_stage_history_count(self):
        for order in self:
            order.purchase_stage_history_count = len(order.sudo().purchase_stage_history_ids)

    @api.model
    def _read_group_purchase_stage_ids(self, stages, domain, order=None):
        return self.env["corpdiam.purchase.stage"].search([], order=order or "sequence, id")

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        if not self.env.context.get("skip_purchase_stage_tracking"):
            now = fields.Datetime.now()
            for order, vals in zip(orders, vals_list):
                if not order.company_id.sudo().purchase_crm_tracking_enabled:
                    continue
                if order.purchase_stage_id:
                    order.sudo().with_context(skip_purchase_stage_tracking=True).write({
                        "stage_entered_at": vals.get("stage_entered_at") or now,
                        "last_recorded_stage_id": order.purchase_stage_id.id,
                    })
                if order.state == "purchase":
                    order._schedule_purchase_vendor_hold_activity()
        return orders

    def write(self, vals):
        track_stage = (
            "purchase_stage_id" in vals
            and not self.env.context.get("skip_purchase_stage_tracking")
        )
        track_confirm = vals.get("state") == "purchase"
        prev_stages = {po.id: po.purchase_stage_id for po in self} if track_stage else {}
        prev_states = {po.id: po.state for po in self} if track_confirm else {}

        res = super().write(vals)

        if track_stage:
            explicit_entered_at = vals.get("stage_entered_at")
            for order in self:
                if not order.company_id.sudo().purchase_crm_tracking_enabled:
                    continue
                prev_stage = prev_stages.get(order.id)
                if (
                    order.purchase_stage_id == prev_stage
                    and order.purchase_stage_id == order.last_recorded_stage_id
                ):
                    continue
                order._record_purchase_stage_transition(
                    prev_stage=prev_stage,
                    explicit_entered_at=explicit_entered_at,
                )

        if track_confirm:
            for order in self:
                if (
                    order.company_id.sudo().purchase_crm_tracking_enabled
                    and prev_states.get(order.id) != "purchase"
                    and order.state == "purchase"
                ):
                    order._schedule_purchase_vendor_hold_activity()

        return res

    def button_confirm(self):
        prev_states = {po.id: po.state for po in self}
        res = super().button_confirm()
        for order in self:
            if (
                order.company_id.sudo().purchase_crm_tracking_enabled
                and prev_states.get(order.id) != "purchase"
                and order.state == "purchase"
            ):
                order._schedule_purchase_vendor_hold_activity()
        return res

    def _record_purchase_stage_transition(self, prev_stage=None, explicit_entered_at=None):
        """Record elapsed time in previous stage and update current stage entry metadata (Anexo A.4)."""
        self.ensure_one()
        now = fields.Datetime.now()
        old_date = self.stage_entered_at
        old_stage = self.last_recorded_stage_id or prev_stage

        write_vals = {
            "stage_entered_at": (explicit_entered_at or now) if self.purchase_stage_id else False,
            "last_recorded_stage_id": self.purchase_stage_id.id if self.purchase_stage_id else False,
        }
        if old_date and old_stage and old_stage != self.purchase_stage_id:
            duration_hours = max(0.0, (now - old_date).total_seconds() / 3600.0)
            write_vals["last_stage_duration_hours"] = duration_hours
            self.env["corpdiam.purchase.stage.history"].sudo().create({
                "name": f"{self.name} - {old_stage.name}",
                "purchase_order_id": self.id,
                "stage_id": old_stage.id,
                "date_start": old_date,
                "date_end": now,
                "duration_hours": duration_hours,
                "partner_id": self.partner_id.id,
                "company_id": self.company_id.id,
            })

        self.sudo().with_context(skip_purchase_stage_tracking=True).write(write_vals)

    def _schedule_purchase_vendor_hold_activity(self):
        """Section 5.2.3: Create 'Confirmar Hold Proveedor' activity due in 1 day for buyer."""
        self.ensure_one()
        company = self.company_id.sudo()
        if not company.purchase_crm_tracking_enabled:
            return

        activity_type = self.env.ref(
            "corpdiam_purchase_crm_tracking.mail_activity_type_confirm_vendor_hold",
            raise_if_not_found=False,
        ) or self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)

        buyer = self.user_id if (self.user_id and self.user_id.active and not self.user_id.share) else False
        if not buyer and self.env.user.active and not self.env.user.share:
            buyer = self.env.user
        if not buyer:
            return

        summary = _("Confirmar Hold Proveedor")
        existing = self.sudo().activity_ids.filtered(
            lambda a: (
                (activity_type and a.activity_type_id == activity_type)
                or a.summary == summary
            )
            and a.user_id == buyer
        )
        if existing:
            return

        cutoff_note = company.purchase_hold_cutoff_note or _(
            "Corte: USA antes de 2:00 p.m. / India antes de 5:30 p.m."
        )
        deadline = fields.Date.context_today(self) + timedelta(days=1)
        act_vals = {
            "summary": summary,
            "note": Markup("<p>%s</p>") % escape(cutoff_note),
            "user_id": buyer.id,
            "date_deadline": deadline,
        }
        if activity_type:
            act_vals["activity_type_id"] = activity_type.id
        self.sudo().activity_schedule(**act_vals)

    def action_view_purchase_stage_history(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Historial de Etapas"),
            "res_model": "corpdiam.purchase.stage.history",
            "view_mode": "list,pivot,form",
            "domain": [("purchase_order_id", "=", self.id)],
            "context": {"default_purchase_order_id": self.id},
        }
