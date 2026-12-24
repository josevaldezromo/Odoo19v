# -*- coding: utf-8 -*-
from datetime import timedelta
import logging
from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)


class CorpdiamNotification(models.Model):
    _name = "corpdiam.notification"
    _description = "Centro de Notificaciones CorpDiam"
    _order = "id desc"

    user_id = fields.Many2one(
        "res.users",
        string="Destinatario",
        required=True,
        index=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    actor_id = fields.Many2one(
        "res.users",
        string="Ejecutado por",
        ondelete="set null",
    )
    category = fields.Selection(
        [
            ("holds", "Holds & Cotiz."),
            ("sales", "Ventas"),
            ("finance", "Finanzas"),
            ("purchases", "Compras"),
            ("logistics", "Logística"),
            ("system", "General"),
        ],
        string="Categoría",
        required=True,
        default="sales",
        index=True,
    )
    level = fields.Selection(
        [
            ("info", "Info"),
            ("success", "Éxito"),
            ("warning", "Alerta"),
            ("danger", "Crítico"),
        ],
        string="Nivel",
        required=True,
        default="info",
    )
    icon = fields.Char(string="Ícono", default="fa-bell")
    title = fields.Char(string="Título", required=True)
    body = fields.Text(string="Detalle")
    res_model = fields.Char(string="Modelo Destino")
    res_id = fields.Integer(string="ID Destino")
    action_tag = fields.Char(string="Acción Cliente")
    is_read = fields.Boolean(string="Leída", default=False, index=True)
    read_date = fields.Datetime(string="Fecha Lectura")

    @api.model
    def _get_role_users(self, role, company=None):
        """Resolve internal users for purchases/logistics/finance roles within a company."""
        comp = (company or self.env.company).sudo()
        users = self.env["res.users"].sudo()
        if role == "finance":
            if hasattr(comp, "_get_finance_gate_users"):
                users |= comp._get_finance_gate_users("approver")
            for xid in ("account.group_account_invoice", "account.group_account_manager"):
                grp = self.env.ref(xid, raise_if_not_found=False)
                if grp:
                    users |= grp.sudo().user_ids.filtered(
                        lambda u: u.active and not u.share and comp.id in u.company_ids.ids
                    )
        elif role == "purchases":
            if hasattr(comp, "_get_finance_gate_users"):
                users |= comp._get_finance_gate_users("purchase")
            grp = self.env.ref("purchase.group_purchase_user", raise_if_not_found=False)
            if grp:
                users |= grp.sudo().user_ids.filtered(
                    lambda u: u.active and not u.share and comp.id in u.company_ids.ids
                )
        elif role == "logistics":
            if hasattr(comp, "_get_finance_gate_users"):
                users |= comp._get_finance_gate_users("inventory")
            grp = self.env.ref("stock.group_stock_user", raise_if_not_found=False)
            if grp:
                users |= grp.sudo().user_ids.filtered(
                    lambda u: u.active and not u.share and comp.id in u.company_ids.ids
                )
        return users.filtered(lambda u: u.active and not u.share)

    @api.model
    def notify_users(
        self,
        users,
        title,
        body="",
        category="sales",
        level="info",
        icon="fa-bell",
        res_model="",
        res_id=0,
        action_tag="",
        company=None,
        actor=None,
        include_actor=False,
    ):
        """Create persistent notifications and push real-time bus.bus alerts."""
        try:
            comp = (company or self.env.company).sudo()
            act = (actor or self.env.user).sudo()
            target_users = self.env["res.users"].sudo()
            if users:
                target_users = users.sudo().filtered(lambda u: u.active and not u.share)
            if not include_actor and act and len(target_users) > 1:
                # Avoid spamming actor if other recipients exist; keep if actor is sole recipient (e.g. Admin testing)
                without_actor = target_users.filtered(lambda u: u.id != act.id)
                if without_actor:
                    target_users = without_actor
            if not target_users:
                return self.browse()

            vals_list = []
            for u in target_users:
                vals_list.append({
                    "user_id": u.id,
                    "company_id": comp.id,
                    "actor_id": act.id if act else False,
                    "category": category or "sales",
                    "level": level or "info",
                    "icon": icon or "fa-bell",
                    "title": (title or "")[:180],
                    "body": body or "",
                    "res_model": res_model or "",
                    "res_id": int(res_id or 0),
                    "action_tag": action_tag or "",
                })
            recs = self.sudo().create(vals_list)
            for rec in recs:
                try:
                    rec.user_id._bus_send(
                        "corpdiam_notification/new",
                        {
                            "id": rec.id,
                            "title": rec.title,
                            "body": rec.body or "",
                            "category": rec.category,
                            "level": rec.level,
                            "icon": rec.icon,
                        },
                    )
                except Exception as exc:
                    _logger.debug("corpdiam.notification bus_send skipped: %s", exc)
            return recs
        except Exception as exc:
            _logger.warning("corpdiam.notification notify_users error: %s", exc)
            return self.browse()

    @staticmethod
    def _format_relative_time(dt_val, now_dt):
        if not dt_val:
            return ""
        diff = max(0, int((now_dt - dt_val).total_seconds()))
        if diff < 60:
            return "Ahora"
        if diff < 3600:
            mins = diff // 60
            return f"Hace {mins} min"
        if diff < 86400:
            hrs = diff // 3600
            return f"Hace {hrs} h"
        days = diff // 86400
        if days == 1:
            return "Ayer " + dt_val.strftime("%H:%M")
        if days < 7:
            return f"Hace {days} d"
        return dt_val.strftime("%d/%m/%Y %H:%M")

    @api.model
    def get_my_notifications(self, category="all", unread_only=False, limit=40):
        """Return Facebook-style feed of notifications for the current user."""
        uid = self.env.user.id
        base_domain = [("user_id", "=", uid)]
        unread_count = self.sudo().search_count(base_domain + [("is_read", "=", False)])

        domain = list(base_domain)
        if category and category != "all":
            domain.append(("category", "=", category))
        if unread_only:
            domain.append(("is_read", "=", False))

        recs = self.sudo().search(domain, order="id desc", limit=int(limit or 40))
        now_dt = fields.Datetime.now()
        today_date = fields.Date.context_today(self)
        cat_labels = dict(self._fields["category"].selection)

        items = []
        for r in recs:
            local_dt = fields.Datetime.context_timestamp(self, r.create_date) if r.create_date else None
            is_today = bool(local_dt and local_dt.date() == today_date)
            items.append({
                "id": r.id,
                "title": r.title,
                "body": r.body or "",
                "category": r.category,
                "category_label": cat_labels.get(r.category, r.category),
                "level": r.level,
                "icon": r.icon or "fa-bell",
                "actor_name": r.actor_id.name if r.actor_id else "",
                "company_name": r.company_id.name if r.company_id else "",
                "res_model": r.res_model or "",
                "res_id": r.res_id or 0,
                "action_tag": r.action_tag or "",
                "is_read": bool(r.is_read),
                "time_ago": self._format_relative_time(r.create_date, now_dt),
                "date_str": local_dt.strftime("%d/%m/%Y %H:%M") if local_dt else "",
                "group": "today" if is_today else "earlier",
            })

        return {
            "unread_count": unread_count,
            "items": items,
        }

    @api.model
    def action_mark_read(self, notif_id):
        rec = self.sudo().search([("id", "=", int(notif_id)), ("user_id", "=", self.env.user.id)], limit=1)
        if rec and not rec.is_read:
            rec.write({"is_read": True, "read_date": fields.Datetime.now()})
        return {
            "unread_count": self.sudo().search_count([("user_id", "=", self.env.user.id), ("is_read", "=", False)]),
        }

    @api.model
    def action_mark_all_read(self, category="all"):
        domain = [("user_id", "=", self.env.user.id), ("is_read", "=", False)]
        if category and category != "all":
            domain.append(("category", "=", category))
        recs = self.sudo().search(domain)
        if recs:
            recs.write({"is_read": True, "read_date": fields.Datetime.now()})
        return {
            "unread_count": self.sudo().search_count([("user_id", "=", self.env.user.id), ("is_read", "=", False)]),
        }

    @api.model
    def action_delete_notification(self, notif_id):
        rec = self.sudo().search([("id", "=", int(notif_id)), ("user_id", "=", self.env.user.id)], limit=1)
        if rec:
            rec.unlink()
        return {
            "unread_count": self.sudo().search_count([("user_id", "=", self.env.user.id), ("is_read", "=", False)]),
        }

    @api.model
    def action_clear_notifications(self, mode="read", category="all"):
        domain = [("user_id", "=", self.env.user.id)]
        if mode == "read":
            domain.append(("is_read", "=", True))
        if category and category != "all":
            domain.append(("category", "=", category))
        recs = self.sudo().search(domain)
        deleted = len(recs)
        if recs:
            recs.unlink()
        return {
            "deleted": deleted,
            "unread_count": self.sudo().search_count([("user_id", "=", self.env.user.id), ("is_read", "=", False)]),
        }

    @api.model
    def _cron_cleanup_old_notifications(self):
        cutoff_read = fields.Datetime.now() - timedelta(days=60)
        cutoff_all = fields.Datetime.now() - timedelta(days=180)
        old = self.sudo().search([
            "|",
            "&", ("is_read", "=", True), ("create_date", "<", cutoff_read),
            ("create_date", "<", cutoff_all),
        ])
        if old:
            old.unlink()
