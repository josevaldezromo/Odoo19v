from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    commissions_role = fields.Selection(
        [
            ("none", "Sin acceso"),
            ("user", "Vendedor (Solo sus comisiones)"),
            ("finance", "Finanzas (Ver todo, aprobar y pagar)"),
            ("manager", "Administrador de Comisiones"),
        ],
        string="Rol en Comisiones",
        compute="_compute_commissions_role",
        inverse="_inverse_commissions_role",
        help="Nivel de acceso del usuario dentro del Motor de Comisiones por Margen Neto.",
    )

    def _compute_commissions_role(self):
        grp_user = self.env.ref("corpdiam_commissions.group_commissions_user", raise_if_not_found=False)
        grp_fin = self.env.ref("corpdiam_commissions.group_commissions_finance", raise_if_not_found=False)
        grp_mgr = self.env.ref("corpdiam_commissions.group_commissions_manager", raise_if_not_found=False)
        for user in self:
            user_groups = user.sudo().group_ids
            if grp_mgr and grp_mgr in user_groups:
                user.commissions_role = "manager"
            elif grp_fin and grp_fin in user_groups:
                user.commissions_role = "finance"
            elif grp_user and grp_user in user_groups:
                user.commissions_role = "user"
            else:
                user.commissions_role = "none"

    def _inverse_commissions_role(self):
        grp_user = self.env.ref("corpdiam_commissions.group_commissions_user", raise_if_not_found=False)
        grp_fin = self.env.ref("corpdiam_commissions.group_commissions_finance", raise_if_not_found=False)
        grp_mgr = self.env.ref("corpdiam_commissions.group_commissions_manager", raise_if_not_found=False)
        all_grps = self.env["res.groups"]
        for grp in (grp_user, grp_fin, grp_mgr):
            if grp:
                all_grps |= grp
        role_map = {
            "user": grp_user,
            "finance": grp_fin,
            "manager": grp_mgr,
        }
        for user in self:
            commands = [(3, g.id) for g in all_grps]
            target_grp = role_map.get(user.commissions_role)
            if target_grp:
                commands.append((4, target_grp.id))
            if commands:
                user.sudo().write({"group_ids": commands})
