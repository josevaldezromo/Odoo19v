from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    purchase_crm_tracking_role = fields.Selection(
        [
            ("none", "Sin acceso"),
            ("user", "Usuario Seguimiento"),
            ("manager", "Administrador Seguimiento"),
        ],
        string="Rol en Seguimiento Compras y CRM",
        compute="_compute_purchase_crm_tracking_role",
        inverse="_inverse_purchase_crm_tracking_role",
        help="Nivel de acceso del usuario en el módulo de Seguimiento de Compras, CRM y Aprobaciones.",
    )

    def _compute_purchase_crm_tracking_role(self):
        grp_user = self.env.ref(
            "corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_user",
            raise_if_not_found=False,
        )
        grp_mgr = self.env.ref(
            "corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_manager",
            raise_if_not_found=False,
        )
        for user in self:
            user_groups = user.sudo().group_ids
            if grp_mgr and grp_mgr in user_groups:
                user.purchase_crm_tracking_role = "manager"
            elif grp_user and grp_user in user_groups:
                user.purchase_crm_tracking_role = "user"
            else:
                user.purchase_crm_tracking_role = "none"

    def _inverse_purchase_crm_tracking_role(self):
        grp_user = self.env.ref(
            "corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_user",
            raise_if_not_found=False,
        )
        grp_mgr = self.env.ref(
            "corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_manager",
            raise_if_not_found=False,
        )
        all_grps = self.env["res.groups"]
        for grp in (grp_user, grp_mgr):
            if grp:
                all_grps |= grp
        role_map = {
            "user": grp_user,
            "manager": grp_mgr,
        }
        for user in self:
            commands = [(3, grp.id) for grp in all_grps]
            target_grp = role_map.get(user.purchase_crm_tracking_role)
            if target_grp:
                commands.append((4, target_grp.id))
            if commands:
                user.sudo().write({"group_ids": commands})
