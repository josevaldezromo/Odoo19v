from datetime import timedelta

from odoo import _, api, fields, models

CONSIGNMENT_STATE_SELECTION = [
    ("active", "Vigente"),
    ("expiring", "Por vencer"),
    ("expired", "Vencida"),
    ("returned", "Devuelta"),
    ("sold", "Vendida"),
]


class StockLot(models.Model):
    _inherit = "stock.lot"

    inventory_controls_enabled = fields.Boolean(
        compute="_compute_inventory_controls_enabled",
    )
    is_consignment = fields.Boolean(
        string="En consignación",
        default=False,
        copy=False,
        tracking=True,
        index=True,
        help="Indica si este lote/serie se encuentra actualmente en consignación.",
    )
    consignment_state = fields.Selection(
        CONSIGNMENT_STATE_SELECTION,
        string="Estado de consignación",
        copy=False,
        tracking=True,
        index=True,
    )
    consignment_partner_id = fields.Many2one(
        "res.partner",
        string="Proveedor consignante",
        copy=False,
        tracking=True,
        index=True,
    )
    consignment_company_id = fields.Many2one(
        "res.company",
        string="Empresa consignación",
        copy=False,
        index=True,
        help="Empresa propietaria de la operación de consignación (soporta productos compartidos sin empresa).",
    )
    consignment_received_date = fields.Date(
        string="Fecha de recepción en consignación",
        copy=False,
        tracking=True,
    )
    consignment_expiry_date = fields.Date(
        string="Vencimiento de consignación",
        copy=False,
        tracking=True,
        index=True,
    )

    def _compute_inventory_controls_enabled(self):
        for lot in self:
            company = lot._resolve_consignment_company().sudo()
            lot.inventory_controls_enabled = bool(company and company.inventory_controls_enabled)

    def _resolve_consignment_company(self):
        """Resolve owning company even when product.company_id is empty in multi-company catalogs."""
        self.ensure_one()
        return (
            self.consignment_company_id
            or self.company_id
            or self.location_id.company_id
            or self.quant_ids.filtered(lambda q: q.quantity > 0 and q.company_id)[:1].company_id
            or self.env.company
        )

    @api.model_create_multi
    def create(self, vals_list):
        lots = super().create(vals_list)
        for lot in lots:
            if lot.is_consignment and not lot.consignment_company_id:
                company = lot.company_id or lot.location_id.company_id or self.env.company
                if company:
                    lot.sudo().with_context(skip_corpdiam_consignment_extension=True).write(
                        {"consignment_company_id": company.id}
                    )
        return lots

    def write(self, vals):
        track_extension = (
            "consignment_expiry_date" in vals
            and not self.env.context.get("skip_corpdiam_consignment_extension")
        )
        prev_data = (
            {lot.id: (lot.consignment_state, lot.consignment_expiry_date) for lot in self}
            if track_extension
            else {}
        )
        res = super().write(vals)
        if track_extension:
            for lot in self:
                company = lot._resolve_consignment_company().sudo()
                if not (company and company.inventory_controls_enabled and company.inventory_consignment_enabled):
                    continue
                old_state, old_date = prev_data.get(lot.id, (False, False))
                new_date = lot.consignment_expiry_date
                today = fields.Date.context_today(lot)
                if (
                    lot.is_consignment
                    and old_state in ("expiring", "expired")
                    and new_date
                    and new_date > today
                    and (not old_date or new_date > old_date)
                ):
                    lot.sudo().with_context(skip_corpdiam_consignment_extension=True).write(
                        {"consignment_state": "active"}
                    )
                    lot.sudo().message_post(
                        body=_("Consignación extendida. Nuevo vencimiento: %s.") % new_date,
                        subtype_xmlid="mail.mt_note",
                    )
        return res

    @api.model
    def _cron_consignment_expiry_alerts(self):
        """Section 5.5.3 & A.24: mark expiring/expired consignment lots and notify configured recipients."""
        enabled_companies = self.env["res.company"].sudo().search(
            [
                ("inventory_controls_enabled", "=", True),
                ("inventory_consignment_enabled", "=", True),
            ]
        )
        if not enabled_companies:
            return 0

        enabled_company_ids = set(enabled_companies.ids)
        lots = self.sudo().search(
            [
                ("is_consignment", "=", True),
                ("consignment_expiry_date", "!=", False),
                ("consignment_state", "in", [False, "active", "expiring"]),
            ]
        )
        updated_count = 0
        for lot in lots:
            company = lot._resolve_consignment_company().sudo()
            if not company or company.id not in enabled_company_ids:
                continue
            today = fields.Date.context_today(company)
            warning_days = max(0, company.inventory_consignment_warning_days or 0)
            warning_limit = today + timedelta(days=warning_days)
            partners = company._get_inventory_control_partners("consignment")
            partner_name = lot.consignment_partner_id.display_name or _("(sin proveedor)")

            if lot.consignment_expiry_date < today:
                if lot.consignment_state != "expired":
                    lot.sudo().with_context(skip_corpdiam_consignment_extension=True).write(
                        {"consignment_state": "expired"}
                    )
                    lot.sudo().message_post(
                        body=_(
                            "Consignación vencida: %s (%s), proveedor %s (venció el %s). "
                            "Devolver la pieza o regularizar la extensión."
                        )
                        % (
                            lot.name,
                            lot.product_id.display_name,
                            partner_name,
                            lot.consignment_expiry_date,
                        ),
                        partner_ids=partners.ids,
                        subtype_xmlid="mail.mt_comment",
                        message_type="comment",
                    )
                    updated_count += 1
            elif lot.consignment_expiry_date <= warning_limit:
                if lot.consignment_state in (False, "active"):
                    lot.sudo().with_context(skip_corpdiam_consignment_extension=True).write(
                        {"consignment_state": "expiring"}
                    )
                    lot.sudo().message_post(
                        body=_(
                            "Consignación por vencer: %s (%s), proveedor %s, vence el %s. "
                            "Decidir: solicitar extensión al proveedor o devolver la pieza."
                        )
                        % (
                            lot.name,
                            lot.product_id.display_name,
                            partner_name,
                            lot.consignment_expiry_date,
                        ),
                        partner_ids=partners.ids,
                        subtype_xmlid="mail.mt_comment",
                        message_type="comment",
                    )
                    updated_count += 1

        return updated_count
