from datetime import timedelta

from odoo import Command, _, api, fields, models


class ProjectProject(models.Model):
    _inherit = "project.project"

    workshop_flow_enabled = fields.Boolean(
        compute="_compute_workshop_flow_enabled",
    )

    def _compute_workshop_flow_enabled(self):
        for project in self:
            project.workshop_flow_enabled = bool(project.company_id.sudo().workshop_flow_enabled)

    @api.model_create_multi
    def create(self, vals_list):
        projects = super().create(vals_list)
        projects.filtered(
            lambda p: p.stage_id and not p.is_template and p.company_id.sudo().workshop_flow_enabled
        )._workshop_notify_stage_entry()
        return projects

    def write(self, vals):
        prev_stages = {p.id: p.stage_id for p in self} if "stage_id" in vals else {}
        res = super().write(vals)
        if "stage_id" in vals:
            moved = self.filtered(
                lambda p: p.stage_id
                and p.stage_id != prev_stages.get(p.id)
                and not p.is_template
                and p.company_id.sudo().workshop_flow_enabled
            )
            moved._workshop_notify_stage_entry()
        return res

    def _workshop_notify_stage_entry(self):
        """Section 5.4.4: schedule activity and optional email when project enters configured stage."""
        NotifyRule = self.env["corpdiam.workshop.stage.notify"].sudo()
        todo_type = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)

        for project in self:
            company = project.company_id.sudo()
            if not (company.workshop_flow_enabled and project.stage_id) or project.is_template:
                continue

            rules = NotifyRule.search([
                ("active", "=", True),
                ("company_id", "=", company.id),
                ("stage_id", "=", project.stage_id.id),
            ])
            if not rules:
                continue

            today = fields.Date.context_today(project)
            for rule in rules:
                if rule.create_activity and rule.user_id:
                    summary = (
                        rule.activity_summary
                        or _("Nuevo Registro en la Etapa %s") % project.stage_id.name
                    )
                    note = (
                        rule.activity_note
                        or _("El proyecto de Taller '%s' ingresó a la etapa %s.")
                        % (project.name, project.stage_id.name)
                    )
                    act_vals = {
                        "date_deadline": today + timedelta(days=rule.activity_deadline_days or 0),
                        "summary": summary,
                        "note": note,
                        "user_id": rule.user_id.id,
                    }
                    if todo_type:
                        act_vals["activity_type_id"] = todo_type.id
                    project.sudo().activity_schedule(**act_vals)

                if rule.send_email and rule.mail_template_id and rule.user_id.partner_id:
                    project.sudo().message_post_with_source(
                        rule.mail_template_id,
                        message_type="comment",
                        subtype_xmlid="mail.mt_comment",
                        partner_ids=[Command.set(rule.user_id.partner_id.ids)],
                    )
