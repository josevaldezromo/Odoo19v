from odoo import Command, api, fields, models


class ApprovalProductLine(models.Model):
    _inherit = "approval.product.line"

    source_sale_line_id = fields.Many2one(
        "sale.order.line",
        string="Línea de Venta Origen",
        ondelete="set null",
        copy=False,
    )


class ApprovalRequest(models.Model):
    _inherit = "approval.request"

    purchase_crm_tracking_enabled = fields.Boolean(
        compute="_compute_purchase_crm_tracking_enabled",
    )
    source_sale_order_id = fields.Many2one(
        "sale.order",
        string="Orden de Venta Origen",
        copy=False,
        index=True,
        help="Al vincular una orden de venta, se copian automáticamente sus líneas reales "
        "de producto y se fusionan las notas previas en la descripción.",
    )
    copied_sale_order_id = fields.Many2one(
        "sale.order",
        string="Última Orden de Venta Copiada",
        copy=False,
    )

    def _compute_purchase_crm_tracking_enabled(self):
        for req in self:
            company = req.company_id or self.env.company
            req.purchase_crm_tracking_enabled = bool(
                company.sudo().purchase_crm_tracking_enabled
            )

    @api.model
    def _extract_sale_order_product_lines_vals(self, sale_order):
        """Build approval.product.line dicts from real sale lines, merging preceding notes (Anexo A.6)."""
        if not sale_order:
            return []
        has_uom = "product_uom_id" in self.env["approval.product.line"]._fields
        result = []
        pending_notes = []
        ordered_lines = sale_order.order_line.sorted(key=lambda l: (l.sequence, l.id))
        for line in ordered_lines:
            if line.display_type == "line_note":
                note_text = (line.name or "").strip()
                if note_text:
                    pending_notes.append(note_text)
                continue
            if line.display_type or not line.product_id:
                continue
            description = (line.name or line.product_id.display_name or "").strip()
            if not description:
                description = line.product_id.display_name
            if pending_notes:
                description = f"{description} | Notas: {' / '.join(pending_notes)}"
                pending_notes = []
            line_vals = {
                "product_id": line.product_id.id,
                "quantity": line.product_uom_qty,
                "description": description,
                "source_sale_line_id": line.id,
            }
            if has_uom and line.product_uom_id:
                line_vals["product_uom_id"] = line.product_uom_id.id
            result.append(line_vals)
        return result

    def _prepare_sale_order_sync_commands(self, target_so):
        """Return One2many commands to sync product_line_ids from target_so without duplicating."""
        self.ensure_one()
        if not target_so:
            auto_lines = self.product_line_ids.filtered(lambda pl: pl.source_sale_line_id)
            return [Command.delete(pl.id) for pl in auto_lines]

        foreign_lines = self.product_line_ids.filtered(
            lambda pl: pl.source_sale_line_id and pl.source_sale_line_id.order_id.id != target_so.id
        )
        commands = [Command.delete(pl.id) for pl in foreign_lines]

        kept_lines = self.product_line_ids - foreign_lines
        existing_sol_ids = set(kept_lines.mapped("source_sale_line_id").ids)
        existing_sigs = {
            (pl.product_id.id, float(pl.quantity), (pl.description or "").strip())
            for pl in kept_lines
        }

        for line_vals in self._extract_sale_order_product_lines_vals(target_so):
            sol_id = line_vals["source_sale_line_id"]
            sig = (line_vals["product_id"], float(line_vals["quantity"]), line_vals["description"])
            if sol_id in existing_sol_ids or sig in existing_sigs:
                continue
            commands.append(Command.create(line_vals))

        return commands

    @api.onchange("source_sale_order_id")
    def _onchange_source_sale_order_id(self):
        for req in self:
            company = (req.company_id or req.source_sale_order_id.company_id or self.env.company).sudo()
            if not company.purchase_crm_tracking_enabled:
                continue
            so = req.source_sale_order_id
            commands = req._prepare_sale_order_sync_commands(so)
            if commands:
                req.product_line_ids = commands
            req.copied_sale_order_id = so.id if so else False

    def _sync_product_lines_from_sale_order(self):
        """Persist product_line_ids from source_sale_order_id for enabled companies without duplicates."""
        for req in self:
            company = (req.company_id or req.source_sale_order_id.company_id or self.env.company).sudo()
            if not company.purchase_crm_tracking_enabled:
                continue
            so = req.source_sale_order_id
            if not so:
                if req.copied_sale_order_id:
                    commands = req._prepare_sale_order_sync_commands(False)
                    write_vals = {"copied_sale_order_id": False}
                    if commands:
                        write_vals["product_line_ids"] = commands
                    req.with_context(skip_approval_sale_sync=True).write(write_vals)
                continue

            if not so.order_line.filtered(lambda l: not l.display_type and l.product_id):
                continue

            if req.copied_sale_order_id == so and req.product_line_ids:
                continue

            commands = req._prepare_sale_order_sync_commands(so)
            write_vals = {"copied_sale_order_id": so.id}
            if commands:
                write_vals["product_line_ids"] = commands
            req.with_context(skip_approval_sale_sync=True).write(write_vals)

    @api.model_create_multi
    def create(self, vals_list):
        requests = super().create(vals_list)
        if not self.env.context.get("skip_approval_sale_sync"):
            requests.filtered("source_sale_order_id")._sync_product_lines_from_sale_order()
        return requests

    def write(self, vals):
        res = super().write(vals)
        if "source_sale_order_id" in vals and not self.env.context.get("skip_approval_sale_sync"):
            self._sync_product_lines_from_sale_order()
        return res
