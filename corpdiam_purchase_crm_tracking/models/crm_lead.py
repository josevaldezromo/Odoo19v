from datetime import timedelta

from markupsafe import Markup, escape
from odoo import _, api, fields, models


class CrmLead(models.Model):
    _inherit = "crm.lead"

    purchase_crm_tracking_enabled = fields.Boolean(
        compute="_compute_purchase_crm_tracking_enabled",
    )

    def _compute_purchase_crm_tracking_enabled(self):
        for lead in self:
            company = lead.company_id or self.env.company
            lead.purchase_crm_tracking_enabled = bool(
                company.sudo().purchase_crm_tracking_enabled
            )

    @staticmethod
    def _stage_matches_name(stage, target_name):
        if not stage or not target_name:
            return False
        return (stage.name or "").strip().casefold() == target_name.strip().casefold()

    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        for lead in leads:
            company = (lead.company_id or self.env.company).sudo()
            if not company.purchase_crm_tracking_enabled or not lead.stage_id:
                continue
            hold_stage_name = company.crm_hold_stage_name or "Hold de Productos"
            if self._stage_matches_name(lead.stage_id, hold_stage_name):
                lead._schedule_crm_hold_activities(company)
        return leads

    def write(self, vals):
        check_stage = "stage_id" in vals
        prev_stages = {lead.id: lead.stage_id for lead in self} if check_stage else {}
        res = super().write(vals)

        if check_stage:
            for lead in self:
                company = (lead.company_id or self.env.company).sudo()
                if not company.purchase_crm_tracking_enabled or not lead.stage_id:
                    continue
                prev_stage = prev_stages.get(lead.id)
                if lead.stage_id == prev_stage:
                    continue

                followup_stage_name = company.crm_followup_stage_name or "Cotización Enviada"
                if (
                    self._stage_matches_name(lead.stage_id, followup_stage_name)
                    and prev_stage
                    and not self._stage_matches_name(prev_stage, followup_stage_name)
                ):
                    lead._schedule_crm_quotation_followup_activity(company)

                hold_stage_name = company.crm_hold_stage_name or "Hold de Productos"
                if (
                    self._stage_matches_name(lead.stage_id, hold_stage_name)
                    and not self._stage_matches_name(prev_stage, hold_stage_name)
                ):
                    lead._schedule_crm_hold_activities(company)

        return res

    def _schedule_crm_quotation_followup_activity(self, company):
        """Section 5.3.1: Schedule 'Dar seguimiento' activity for salesperson after configured days."""
        self.ensure_one()
        salesperson = self.user_id
        if not salesperson or not salesperson.active or salesperson.share:
            self.sudo().message_post(
                body=_(
                    "No se creó la actividad automática 'Dar seguimiento' porque la oportunidad "
                    "no tiene un vendedor interno activo asignado."
                )
            )
            return

        summary = _("Dar seguimiento")
        already_open = self.sudo().activity_ids.filtered(
            lambda a: a.summary == summary and a.user_id == salesperson
        )
        if already_open:
            return

        days = company.crm_followup_days if company.crm_followup_days is not None else 3
        deadline = fields.Date.context_today(self) + timedelta(days=days)
        todo_type = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        act_vals = {
            "summary": summary,
            "note": Markup("<p>%s</p>")
            % escape(
                _("Cotización enviada: dar seguimiento con el cliente (plazo configurado: %s día(s)).")
                % days
            ),
            "user_id": salesperson.id,
            "date_deadline": deadline,
        }
        if todo_type:
            act_vals["activity_type_id"] = todo_type.id
        self.sudo().activity_schedule(**act_vals)

    def _schedule_crm_hold_activities(self, company):
        """Section 5.3.2: Schedule 2 'Hold: producto por comprar' activities (Purchasing & Inventory)."""
        self.ensure_one()
        summary = _("Hold: producto por comprar")
        today = fields.Date.context_today(self)
        todo_type = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        targets = [
            ("Compras", company.crm_hold_purchase_user_id),
            ("Inventario", company.crm_hold_inventory_user_id),
        ]
        missing_roles = []
        existing_activities = self.sudo().activity_ids

        for role_label, target_user in targets:
            if not target_user or not target_user.active or target_user.share:
                missing_roles.append(role_label)
                continue
            role_marker = f"[{role_label}]"
            duplicate = existing_activities.filtered(
                lambda a: a.summary == summary
                and a.user_id == target_user
                and role_marker in (a.note or "")
            )
            if duplicate:
                continue
            act_vals = {
                "summary": summary,
                "note": Markup("<p>%s %s</p>")
                % (
                    escape(role_marker),
                    escape(_("Confirmar tiempo de apartado del producto por comprar.")),
                ),
                "user_id": target_user.id,
                "date_deadline": today,
            }
            if todo_type:
                act_vals["activity_type_id"] = todo_type.id
            self.sudo().activity_schedule(**act_vals)

        if missing_roles:
            self.sudo().message_post(
                body=_(
                    "Falta configurar el usuario responsable de %s en Ajustes para las actividades "
                    "automáticas de Hold de Productos."
                )
                % ", ".join(missing_roles)
            )
