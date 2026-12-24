from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    gem_cart_request_id = fields.Many2one(
        "corpdiam.gem.cart.request",
        string="Folio Carrito Hold/Cotiz.",
        readonly=True,
        copy=False,
        index=True,
    )
    has_accounting_entry = fields.Boolean(
        string="Con Asiento Contable",
        compute="_compute_has_accounting_entry",
        help="True si existe al menos una factura publicada (posted) o un pago registrado. Facturas en Borrador NO bloquean.",
    )
    accounting_lock_state = fields.Selection(
        [
            ("unlocked", "Sin Asiento Contable (Reemplazo Permitido)"),
            ("locked", "Con Asiento Contable (Bloqueado)"),
        ],
        string="Estado Contable",
        compute="_compute_has_accounting_entry",
    )
    gem_replacement_log = fields.Text(
        string="Bitácora de Reemplazos",
        readonly=True,
        copy=False,
    )

    @api.depends("invoice_ids", "invoice_ids.state", "invoice_ids.payment_state")
    def _compute_has_accounting_entry(self):
        for order in self:
            posted_or_paid = any(
                inv.state == "posted" or (inv.payment_state and inv.payment_state != "not_paid")
                for inv in order.invoice_ids
            )
            order.has_accounting_entry = posted_or_paid
            order.accounting_lock_state = "locked" if posted_or_paid else "unlocked"

    def action_open_gem_replace_wizard(self):
        self.ensure_one()
        if self.has_accounting_entry:
            raise UserError(
                _(
                    "⛔ Esta orden (%s) ya cuenta con un Asiento Contable (factura publicada o pago registrado).\n\n"
                    "No es posible reemplazar piezas sin afectar contabilidad. Debes cancelar / emitir Nota de Crédito."
                )
                % self.name
            )
        gem_lines = self.order_line.filtered(lambda l: l.gem_lot_id)
        if not gem_lines:
            raise UserError(_("Esta orden no contiene piezas del Catálogo de Gemas para reemplazar."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Reemplazar Pieza — %s") % self.name,
            "res_model": "corpdiam.gem.replace.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_order_id": self.id,
                "default_order_line_id": gem_lines[0].id,
            },
        }

    def action_open_gem_catalog(self):
        """Open the Vault-style OWL Visual Gem Catalog bound to this Sale Order."""
        self.ensure_one()
        return {
            "type": "ir.actions.client",
            "tag": "corpdiam_gem_vault.catalog_action",
            "name": _("Catálogo de Gemas — %s") % self.name,
            "context": {
                "active_sale_order_id": self.id,
                "active_sale_order_name": self.name,
            },
        }

    @api.model
    def action_create_quotation_from_gem_catalog(self, partner_id, lot_entries, company_id=False, note="", auto_confirm=False):
        """Create a draft Sale Order directly from the Visual Gem Catalog Cart Drawer and bind selected gems."""
        if not partner_id:
            raise UserError(_("Selecciona un cliente para crear la cotización."))
        if not lot_entries:
            raise UserError(_("Agrega al menos una pieza al carrito antes de crear la cotización."))

        partner = self.env["res.partner"].browse(int(partner_id))
        if not partner.exists():
            raise UserError(_("El cliente seleccionado no existe."))

        vals = {
            "partner_id": partner.id,
        }
        if company_id:
            cid = int(company_id)
            if cid in self.env.companies.ids:
                vals["company_id"] = cid
        if note and note.strip():
            vals["note"] = note.strip()

        order = self.create(vals)
        res = order.action_add_gem_lots_from_catalog(lot_entries)
        if not res.get("added"):
            order.unlink()
            raise UserError(_("No se pudo agregar ninguna pieza válida a la cotización."))
        if auto_confirm and order.state in ("draft", "sent"):
            order.action_confirm()
        res["order_state"] = order.state
        return res

    def action_add_gem_lots_from_catalog(self, lot_entries):
        """Add selected stock.lot gems (or melee carat quantities) from the OWL Catalog into this Sale Order."""
        self.ensure_one()
        if self.state in ("cancel",):
            raise UserError(_("No puedes agregar gemas a una orden cancelada."))

        Lot = self.env["stock.lot"]
        added = 0
        for entry in lot_entries:
            lot_id = entry.get("lot_id")
            qty = float(entry.get("qty") or 1.0)
            lot = Lot.browse(lot_id)
            if not lot.exists() or not lot.is_gem_vault:
                continue
            if lot.gem_kind != "melee":
                qty = 1.0
                lot_sudo = lot.sudo()
                if lot_sudo.gem_state == "sold":
                    raise UserError(_("La pieza %s ya fue vendida.") % lot.name)
                if lot_sudo.gem_reserved_sale_id and lot_sudo.gem_reserved_sale_id != self and lot_sudo.gem_state == "reserved":
                    raise UserError(
                        _("La pieza %s ya está reservada en la orden %s.")
                        % (lot.name, lot_sudo.gem_reserved_sale_id.name)
                    )
                existing_line = self.order_line.filtered(lambda l: l.gem_lot_id == lot)
                if existing_line:
                    continue
            else:
                if qty <= 0:
                    raise UserError(_("La cantidad en quilates para %s debe ser mayor a 0.") % lot.name)
                if lot.product_qty > 0 and qty > lot.product_qty + 0.0001:
                    raise UserError(
                        _("Saldo insuficiente en la bolsa %s (disponible: %.3f ct, solicitado: %.3f ct).")
                        % (lot.name, lot.product_qty, qty)
                    )

            price_unit = float(entry.get("price_unit")) if entry.get("price_unit") not in (None, "") else lot._get_effective_sale_price()
            self.env["sale.order.line"].create({
                "order_id": self.id,
                "product_id": lot.product_id.id,
                "gem_lot_id": lot.id,
                "name": lot.get_vault_line_description(),
                "product_uom_qty": qty,
                "price_unit": price_unit,
            })
            if lot.gem_kind != "melee" and lot.gem_state in ("available", "memo", "hold"):
                lot.sudo().write({
                    "gem_state": "reserved",
                    "gem_reserved_sale_id": self.id,
                })
            added += 1

        return {"added": added, "order_id": self.id, "order_name": self.name}

    def action_confirm(self):
        # Validate Vault gems: price > 0, unique piece qty == 1, melee qty > 0, and not sold/reserved.
        for order in self:
            for line in order.order_line.filtered(lambda l: l.gem_lot_id):
                lot = line.gem_lot_id.sudo()
                if (line.price_unit or 0.0) <= 0.0:
                    raise UserError(
                        _("No se puede confirmar: la pieza %s tiene precio unitario en $0. Asigna un precio de venta antes de confirmar.")
                        % lot.name
                    )
                if lot.gem_kind == "melee":
                    if (line.product_uom_qty or 0.0) <= 0.0:
                        raise UserError(
                            _("No se puede confirmar: la cantidad de melee %s debe ser mayor a 0.")
                            % lot.name
                        )
                else:
                    if abs((line.product_uom_qty or 0.0) - 1.0) > 0.0001:
                        raise UserError(
                            _("No se puede confirmar: la pieza única %s solo puede venderse con cantidad 1 (actual: %s).")
                            % (lot.name, line.product_uom_qty)
                        )
                    if lot.gem_state == "sold":
                        raise UserError(_("No se puede confirmar: la pieza %s ya fue vendida.") % lot.name)
                    if lot.gem_reserved_sale_id and lot.gem_reserved_sale_id != order and lot.gem_state == "reserved":
                        raise UserError(
                            _("No se puede confirmar: la pieza %s ya está reservada en %s.")
                            % (lot.name, lot.gem_reserved_sale_id.name)
                        )

        res = super().action_confirm()

        for order in self:
            gem_lines = order.order_line.filtered(lambda l: l.gem_lot_id)
            for line in gem_lines:
                lot = line.gem_lot_id.sudo()
                if lot.gem_kind != "melee" and lot.gem_state != "sold":
                    lot.write({
                        "gem_state": "reserved",
                        "gem_reserved_sale_id": order.id,
                    })
                # Pre-bind the EXACT sold lot/serial on the outgoing stock moves (replacing FIFO auto-reservation).
                for move in line.move_ids.filtered(lambda m: m.state not in ("done", "cancel")):
                    move_sudo = move.sudo()
                    move_sudo._do_unreserve()
                    quant = self.env["stock.quant"].sudo().search([
                        ("lot_id", "=", lot.id),
                        ("location_id.usage", "=", "internal"),
                        ("quantity", ">", 0),
                    ], order="quantity desc", limit=1)
                    src_loc_id = quant.location_id.id if quant else move_sudo.location_id.id
                    self.env["stock.move.line"].sudo().create({
                        "move_id": move_sudo.id,
                        "picking_id": move_sudo.picking_id.id,
                        "product_id": move_sudo.product_id.id,
                        "product_uom_id": move_sudo.product_uom.id,
                        "location_id": src_loc_id,
                        "location_dest_id": move_sudo.location_dest_id.id,
                        "lot_id": lot.id,
                        "quantity": move_sudo.product_uom_qty,
                    })
        return res

    def _action_cancel(self):
        res = super()._action_cancel()
        for order in self:
            reserved_lots = self.env["stock.lot"].sudo().search([
                ("gem_reserved_sale_id", "=", order.id),
                ("gem_state", "in", ("reserved", "hold")),
            ])
            for lot in reserved_lots:
                restored_state = "memo" if lot.gem_is_memo else "available"
                lot.write({
                    "gem_state": restored_state,
                    "gem_reserved_sale_id": False,
                })
                lot.message_post(
                    body=_("Reserva liberada automáticamente por cancelación de la orden %s (estado → %s).")
                    % (order.name, restored_state)
                )
        return res


    @api.model
    def action_get_my_gem_sales(self, filters=None):
        """Consolidated Mis Ventas view for the Visual Gem Catalog (orders with Total, Paid, Due, Status, and Voucher data)."""
        filters = filters or {}
        is_manager = self.env.is_superuser() or self.env.user.has_group("corpdiam_gem_vault.group_gem_vault_manager")
        domain = [
            ("company_id", "=", self.env.company.id),
            ("order_line.gem_lot_id", "!=", False),
        ]
        include_draft = bool(filters.get("include_draft", False))
        if include_draft:
            domain.append(("state", "in", ("draft", "sent", "sale", "done")))
        else:
            domain.append(("state", "in", ("sale", "done")))

        if not is_manager:
            domain.append(("user_id", "=", self.env.user.id))
        elif filters.get("user_id"):
            try:
                domain.append(("user_id", "=", int(filters["user_id"])))
            except (TypeError, ValueError):
                pass

        if filters.get("partner_id"):
            try:
                domain.append(("partner_id", "=", int(filters["partner_id"])))
            except (TypeError, ValueError):
                pass

        q = (filters.get("search") or "").strip()
        if q:
            domain.extend([
                "|", "|", "|",
                ("name", "ilike", q),
                ("partner_id.name", "ilike", q),
                ("order_line.gem_lot_id.name", "ilike", q),
                ("order_line.gem_lot_id.gem_cert_number", "ilike", q),
            ])

        orders = self.sudo().search(domain, order="date_order desc, id desc", limit=120)
        status_filter = (filters.get("status") or "all").strip().lower()

        pending_proofs_by_so = {}
        if "approval.request" in self.env and orders:
            pending_reqs_all = self.env["approval.request"].sudo().search([
                ("finance_sale_order_id", "in", orders.ids),
                ("finance_gate_type", "=", "payment_proof"),
                ("request_status", "in", ("new", "pending")),
            ])
            for pr in pending_reqs_all:
                pending_proofs_by_so.setdefault(pr.finance_sale_order_id.id, []).append(pr)

        rows = []
        total_amount = 0.0
        total_paid = 0.0
        total_due = 0.0

        for o in orders:
            gem_lines = o.order_line.filtered(lambda l: l.gem_lot_id)
            if not gem_lines:
                continue

            # Payment calculation from posted customer invoices (out_invoice)
            posted_invs = o.invoice_ids.filtered(lambda inv: inv.move_type == "out_invoice" and inv.state == "posted")
            draft_invs = o.invoice_ids.filtered(lambda inv: inv.move_type == "out_invoice" and inv.state == "draft")
            amount_total = round(o.amount_total or 0.0, 2)
            if posted_invs:
                invoiced_total = sum(posted_invs.mapped("amount_total"))
                invoiced_residual = sum(posted_invs.mapped("amount_residual"))
                reconciled_paid = max(0.0, invoiced_total - invoiced_residual)
                # Odoo 19: bank payments start in state="in_process" (inv.payment_state="in_payment")
                matched_pays = posted_invs.mapped("matched_payment_ids").filtered(
                    lambda p: p.state in ("in_process", "paid")
                )
                matched_paid = sum(matched_pays.mapped("amount"))
                amount_paid = round(min(amount_total, max(reconciled_paid, matched_paid)), 2)
            else:
                amount_paid = 0.0
            amount_due = round(max(0.0, amount_total - amount_paid), 2)

            pending_reqs = pending_proofs_by_so.get(o.id, [])
            pending_val_amt = round(sum((getattr(pr, "finance_payment_amount", 0.0) or 0.0) for pr in pending_reqs), 2)
            cname_up = (o.company_id.name or "").upper()
            if "CORPDIAM" in cname_up:
                validator_name = "Brenda"
            elif "DIDIAMANT" in cname_up or "BORNM" in cname_up:
                validator_name = "Alberto"
            else:
                validator_name = "Finanzas"
                if pending_reqs:
                    non_admin = [
                        ap.user_id.name.split()[0]
                        for ap in pending_reqs[0].approver_ids
                        if ap.user_id and ap.user_id.id != 2
                    ]
                    if non_admin:
                        validator_name = non_admin[0]

            if amount_total > 0 and amount_due <= 0.01:
                pay_status, pay_label = "paid", "Liquidado"
            elif pending_reqs:
                pay_status = "pending_validation"
                pay_label = f"Pago Cargado · Pend. Validación ({validator_name})"
            elif amount_paid > 0.01:
                pay_status, pay_label = "partial", "Pendiente de Liquidación"
            else:
                pay_status, pay_label = "pending_payment", "Pendiente Pago"

            # Delivery status
            out_picks = o.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing" and p.state != "cancel")
            if out_picks and all(p.state == "done" for p in out_picks):
                deliv_status, deliv_label = "delivered", "Entregado"
            elif out_picks and any(p.state == "done" for p in out_picks):
                deliv_status, deliv_label = "partial", "Entrega Parcial"
            else:
                deliv_status, deliv_label = "pending", "En Proceso"

            if status_filter == "pending_payment" and pay_status != "pending_payment":
                continue
            if status_filter == "pending_validation" and pay_status != "pending_validation":
                continue
            if status_filter == "partial" and pay_status != "partial":
                continue
            if status_filter == "paid" and pay_status != "paid":
                continue
            if status_filter == "delivered" and deliv_status != "delivered":
                continue

            lines_out = []
            for ln in gem_lines:
                lot = ln.gem_lot_id.sudo()
                specs = []
                if lot.gem_shape or lot.gem_subfamily:
                    specs.append(lot.gem_shape or lot.gem_subfamily)
                if lot.gem_carat:
                    specs.append(f"{lot.gem_carat:.2f} ct")
                if lot.gem_color:
                    specs.append(lot.gem_color)
                if lot.gem_clarity:
                    specs.append(lot.gem_clarity)
                po = ln.gem_purchase_order_id.sudo() if getattr(ln, "gem_purchase_order_id", False) else False
                po_active = po if (po and po.state != "cancel") else False
                po_stage = (getattr(po_active, "gem_purchase_stage", "") or getattr(po_active, "gem_stage", "")) if po_active else ""
                if po_active and not po_stage:
                    in_picks = po_active.picking_ids.filtered(lambda p: p.picking_type_code == "incoming" and p.state != "cancel")
                    if in_picks and all(p.state == "done" for p in in_picks):
                        po_stage = "received"
                    elif po_active.state in ("purchase", "done"):
                        po_stage = "ordered"
                    else:
                        po_stage = "draft"
                po_stage_labels = {
                    "draft": "Requisición",
                    "pending": "Requisición",
                    "requested": "Requisición",
                    "sourcing": "En Compra",
                    "ordered": "En Compra",
                    "production": "En Producción",
                    "invoiced": "Preparando Envío",
                    "supplier_ready": "Preparando Envío",
                    "shipped": "En Tránsito",
                    "in_transit": "En Tránsito",
                    "customs": "En Aduana",
                    "lpe": "En Camino a Oficina",
                    "received": "Recibido en Oficina",
                }
                po_eta = ""
                if po_active:
                    ship = getattr(po_active, "gem_shipment_id", False)
                    if ship and ship.eta_monterrey:
                        po_eta = str(ship.eta_monterrey)
                    elif getattr(po_active, "gem_eta_monterrey", False):
                        po_eta = str(po_active.gem_eta_monterrey)
                    elif po_active.date_planned:
                        po_eta = po_active.date_planned.strftime("%Y-%m-%d")
                po_commit = ""
                line_st = "normal"
                line_st_lbl = ""
                line_prod_eta = ""
                if po_active:
                    if getattr(po_active, "gem_commitment_date", False):
                        po_commit = str(po_active.gem_commitment_date)
                    match_pol = po_active.order_line.filtered(
                        lambda pl: (lot and pl.gem_restock_source_lot_id.id == lot.id) or (o.name in (pl.name or ""))
                    )[:1]
                    if match_pol:
                        line_st = getattr(match_pol, "gem_line_status", "normal") or "normal"
                        if line_st != "normal":
                            line_st_lbl = dict(match_pol._fields["gem_line_status"].selection).get(line_st, "")
                        line_prod_eta = getattr(match_pol, "gem_line_prod_eta", "") or ""
                lines_out.append({
                    "id": ln.id,
                    "po_name": po_active.name if po_active else "",
                    "po_stage": po_stage,
                    "po_stage_label": line_st_lbl or po_stage_labels.get(po_stage, "En Stock / Local" if not po_active else "Comprado"),
                    "po_eta": line_prod_eta or po_commit or po_eta,
                    "po_commitment_date": po_commit,
                    "line_status": line_st,
                    "line_prod_eta": line_prod_eta,
                    "lot_id": lot.id,
                    "lot_name": lot.name,
                    "cert_number": lot.gem_cert_number or "",
                    "lab": lot.gem_lab or "",
                    "specs": " · ".join(specs),
                    "measurements": lot.gem_measurements_text or "",
                    "qty": ln.product_uom_qty,
                    "price_unit": round(ln.price_unit or 0.0, 2),
                    "price_subtotal": round(ln.price_subtotal or 0.0, 2),
                    "gem_state": lot.gem_state or "available",
                })

            total_amount += amount_total
            total_paid += amount_paid
            total_due += amount_due

            rows.append({
                "id": o.id,
                "name": o.name,
                "state": o.state,
                "date_order": o.date_order.strftime("%d/%m/%Y %H:%M") if o.date_order else "",
                "partner_id": o.partner_id.id,
                "partner_name": o.partner_id.name or "",
                "user_id": o.user_id.id,
                "user_name": o.user_id.name or "",
                "company_name": o.company_id.name or "",
                "cart_name": o.gem_cart_request_id.name if o.gem_cart_request_id else "",
                "pdv_final": round(sum(
                    (ln.gem_pdv_final * ln.product_uom_qty) if ln.gem_pdv_final > 0
                    else (ln.price_total if any(t.amount > 0 for t in ln.tax_ids) else (ln.price_unit * ln.product_uom_qty))
                    for ln in o.order_line.filtered(lambda l: not l.display_type)
                ), 2),
                "amount_untaxed": round(o.amount_untaxed or 0.0, 2),
                "has_posted_inv": bool(o.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted")),
                "amount_total": amount_total,
                "amount_paid": amount_paid,
                "amount_due": amount_due,
                "payment_status": pay_status,
                "payment_label": pay_label,
                "pending_validation_amount": pending_val_amt,
                "pending_validation_count": len(pending_reqs),
                "pending_validator": validator_name,
                "tracking": o._get_gem_tracking_payload(),
                "delivery_status": deliv_status,
                "delivery_label": deliv_label,
                "invoice_draft_count": len(draft_invs),
                "invoice_posted_count": len(posted_invs),
                "line_count": len(lines_out),
                "lines": lines_out,
                "pdf_url": f"/report/pdf/sale.report_saleorder/{o.id}",
            })

        sellers = []
        if is_manager:
            seen_u = {}
            for r in rows:
                seen_u[r["user_id"]] = r["user_name"]
            sellers = [{"id": uid, "name": uname} for uid, uname in sorted(seen_u.items(), key=lambda x: x[1])]

        return {
            "orders": rows,
            "is_manager": is_manager,
            "sellers": sellers,
            "summary": {
                "count": len(rows),
                "total_amount": round(total_amount, 2),
                "total_paid": round(total_paid, 2),
                "total_due": round(total_due, 2),
            },
        }

    @api.model
    def action_get_catalog_payment_journals(self):
        """Return bank/cash journals enabled for Catalog / Mis Ventas payment proof uploads."""
        Journal = self.env["account.journal"].sudo()
        domain = [("company_id", "=", self.env.company.id), ("type", "in", ("bank", "cash")), ("active", "=", True)]
        enabled = Journal.search(domain + [("gem_show_in_catalog", "=", True)], order="id asc")
        journals = enabled if enabled else Journal.search(domain, order="type asc, id asc")
        is_admin_iva = bool(
            self.env.is_superuser()
            or self.env.user.has_group("base.group_system")
            or self.env.user.has_group("account.group_account_manager")
        )
        return {
            "is_admin_iva": is_admin_iva,
            "journals": [
                {
                    "id": j.id,
                    "code": j.code or "",
                    "name": j.gem_catalog_label or j.name,
                    "raw_name": j.name,
                    "type": j.type,
                    "auto_iva": bool(j.gem_auto_iva),
                }
                for j in journals
            ],
        }

    @api.model
    def action_submit_payment_proof_from_catalog(
        self,
        order_id,
        journal_id,
        amount,
        reference="",
        file_name="",
        file_b64="",
        force_iva=None,
    ):
        """Upload payment proof from Mis Ventas: apply IVA rule by bank account/origin, create DRAFT invoice (0 accounting entries), attach proof, and trigger Brenda's Finance Gate."""
        order = self.sudo().browse(int(order_id))
        if not order.exists():
            raise UserError(_("Orden de venta no encontrada."))
        if order.state not in ("sale", "done"):
            raise UserError(_("La orden %s debe estar confirmada antes de cargar un comprobante de pago.") % order.name)

        amt = float(amount or 0.0)
        if amt <= 0:
            raise UserError(_("Ingresa un monto de pago mayor a $0."))

        journal = self.env["account.journal"].sudo().browse(int(journal_id or 0))
        if not journal.exists():
            raise UserError(_("Selecciona una cuenta bancaria válida."))

        company = order.company_id.sudo()
        iva_tax = company._get_gem_iva_tax()
        is_admin_iva = bool(
            self.env.is_superuser()
            or self.env.user.has_group("base.group_system")
            or self.env.user.has_group("account.group_account_manager")
        )

        # Apply IVA rule on order lines BEFORE creating/updating draft invoice
        has_posted_inv = bool(order.invoice_ids.filtered(lambda m: m.move_type == 'out_invoice' and m.state == 'posted'))
        if iva_tax and not has_posted_inv:
            apply_all_iva = None
            if force_iva is not None and is_admin_iva:
                apply_all_iva = bool(force_iva)
            elif journal.gem_auto_iva:
                apply_all_iva = True
            else:
                apply_all_iva = False

            for ln in order.order_line.filtered(lambda l: not l.display_type):
                pdv = ln.gem_pdv_final
                if not pdv:
                    if any(t.amount == 16.0 and not t.price_include for t in ln.tax_ids):
                        pdv = round((ln.price_unit or 0.0) * 1.16, 2)
                    else:
                        pdv = round(ln.price_unit or 0.0, 2)
                use_iva = apply_all_iva
                if use_iva is None:
                    use_iva = bool(ln.gem_lot_id and company._lot_has_default_iva(ln.gem_lot_id.sudo()))
                if use_iva:
                    ln.write({
                        "gem_pdv_final": pdv,
                        "price_unit": pdv,
                        "tax_ids": [(6, 0, [iva_tax.id])],
                    })
                else:
                    discounted_unit = round(pdv / 1.16, 2) if pdv > 0 else 0.0
                    ln.write({
                        "gem_pdv_final": pdv,
                        "price_unit": discounted_unit,
                        "tax_ids": [(5, 0, 0)],
                    })

        # Reuse existing draft invoice, or an open posted invoice with residual balance (for 2nd/final payments), or create a new DRAFT invoice (0 accounting entries!)
        draft_inv = order.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state == "draft")[:1]
        if not draft_inv:
            open_posted = order.invoice_ids.filtered(
                lambda m: m.move_type == "out_invoice" and m.state == "posted" and m.amount_residual > 0.01
            )[:1]
            if open_posted:
                draft_inv = open_posted
            else:
                invs = order.with_company(company)._create_invoices(final=False)
                draft_inv = invs[:1]
        elif draft_inv.state == "draft":
            # Sync taxes/totals on draft invoice lines if IVA changed
            for inv_ln in draft_inv.invoice_line_ids:
                so_ln = inv_ln.sale_line_ids[:1]
                if so_ln:
                    inv_ln.write({"tax_ids": [(6, 0, so_ln.tax_ids.ids)]})

        # Save uploaded proof attachment on BOTH Sale Order and Draft Invoice
        att_ids = []
        if file_b64 and file_name:
            clean_b64 = file_b64.split(",", 1)[1] if "," in file_b64 else file_b64
            att_so = self.env["ir.attachment"].sudo().create({
                "name": file_name,
                "datas": clean_b64,
                "res_model": "sale.order",
                "res_id": order.id,
            })
            att_ids.append(att_so.id)
            if draft_inv:
                self.env["ir.attachment"].sudo().create({
                    "name": file_name,
                    "datas": clean_b64,
                    "res_model": "account.move",
                    "res_id": draft_inv.id,
                })

        j_label = journal.gem_catalog_label or journal.name
        iva_note = "Con IVA 16%" if (force_iva is True or (force_iva is None and journal.gem_auto_iva)) else "Sin IVA"
        msg_body = _(
            "📎 <b>Comprobante de pago cargado por %s</b><br/>"
            "• Cuenta: <b>%s</b> (%s)<br/>"
            "• Monto reportado: <b>$%.2f</b><br/>"
            "• Referencia: %s<br/>"
            "• Factura en Borrador: <b>%s</b> (sin asiento contable hasta validación de Finanzas)"
        ) % (
            self.env.user.name,
            j_label,
            iva_note,
            amt,
            (reference or "—"),
            draft_inv.name if draft_inv else "Pendiente",
        )
        order.message_post(body=msg_body, attachment_ids=att_ids)
        if draft_inv:
            draft_inv.message_post(body=msg_body)

        # Trigger Brenda's Finance Gate (Systray 🛡️) if corpdiam_finance_gates is installed & enabled
        gate_req_id = False
        if "approval.request" in self.env and getattr(company, "finance_gates_enabled", False):
            Approval = self.env["approval.request"].sudo()
            Cat = self.env["approval.category"].sudo()
            cat = Cat.search([("company_id", "=", company.id)], order="id asc", limit=1)
            if not cat:
                cat = Cat.search([], order="id asc", limit=1)
            if cat:
                approvers = company._get_finance_gate_users("approver").filtered(lambda u: u.active and not u.share)
                req_vals = {
                    "name": _("Validar Pago %s — %s ($%.2f)") % (order.name, j_label, amt),
                    "category_id": cat.id,
                    "company_id": company.id,
                    "request_owner_id": self.env.user.id,
                    "finance_sale_order_id": order.id,
                    "finance_draft_invoice_id": draft_inv.id if draft_inv else False,
                    "finance_payment_journal_id": journal.id,
                    "finance_payment_amount": amt,
                    "finance_gate_type": "payment_proof",
                    "finance_gate_key": f"payment_proof:{order.id}:{draft_inv.id if draft_inv else 0}",
                    "reason": (
                        f"Comprobante de pago cargado desde Mis Ventas por {self.env.user.name}.\n"
                        f"Cliente: {order.partner_id.name}\n"
                        f"Cuenta: {j_label} ({iva_note})\n"
                        f"Monto: ${amt:,.2f} · Ref: {reference or '-'}\n"
                        f"Al aprobar, la factura borrador se confirmará automáticamente y generará el asiento contable."
                    ),
                }
                req = Approval.create(req_vals)
                if approvers:
                    existing_uids = set(req.approver_ids.mapped("user_id").ids)
                    for u in approvers:
                        if u.id not in existing_uids:
                            self.env["approval.approver"].sudo().create({
                                "request_id": req.id,
                                "user_id": u.id,
                                "status": "new",
                            })
                if file_b64 and file_name:
                    clean_b64 = file_b64.split(",", 1)[1] if "," in file_b64 else file_b64
                    self.env["ir.attachment"].sudo().create({
                        "name": file_name,
                        "datas": clean_b64,
                        "res_model": "approval.request",
                        "res_id": req.id,
                    })
                req.action_confirm()
                req._notify_finance_approvers_realtime(
                    title=_("Comprobante de Pago por Validar: %s") % order.name,
                    message=_("%s cargó comprobante por $%.2f en %s (%s).") % (self.env.user.name, amt, j_label, order.partner_id.name),
                )
                self.env["corpdiam.notification"].notify_users(
                    approvers,
                    title=f"Validar Pago: {order.name} (${amt:,.2f})",
                    body=f"{self.env.user.name} cargó comprobante en {j_label} para {order.partner_id.name}.",
                    category="finance",
                    level="warning",
                    icon="fa-money",
                    res_model="sale.order",
                    res_id=order.id,
                    company=company,
                )
                gate_req_id = req.id

        return {
            "ok": True,
            "order_id": order.id,
            "order_name": order.name,
            "amount_total": round(order.amount_total or 0.0, 2),
            "draft_invoice_id": draft_inv.id if draft_inv else False,
            "draft_invoice_state": draft_inv.state if draft_inv else "",
            "gate_request_id": gate_req_id,
        }


    @api.model
    def action_get_logistics_pending_deliveries(self, search=""):
        """Return confirmed Sale Orders with pending outgoing deliveries for Logística."""
        domain = [
            ("state", "in", ("sale", "done")),
            ("company_id", "in", self.env.companies.ids or [self.env.company.id]),
        ]
        q = (search or "").strip()
        if q:
            domain.extend([
                "|", "|", "|", "|", "|",
                ("name", "ilike", q),
                ("partner_id.name", "ilike", q),
                ("user_id.name", "ilike", q),
                ("company_id.name", "ilike", q),
                ("order_line.gem_lot_id.name", "ilike", q),
                ("order_line.gem_lot_id.gem_cert_number", "ilike", q),
            ])
        orders = self.sudo().search(domain, order="date_order desc, id desc", limit=120)
        Quant = self.env["stock.quant"].sudo()
        rows = []
        for o in orders:
            out_picks = o.picking_ids.filtered(
                lambda p: p.picking_type_code == "outgoing" and p.state not in ("done", "cancel")
            )
            if not out_picks:
                continue
            gem_lines = o.order_line.filtered(lambda l: l.gem_lot_id)
            if not gem_lines:
                continue
            pk = out_picks[0]
            posted_invs = o.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted")
            amount_total = round(o.amount_total or 0.0, 2)
            if posted_invs:
                inv_tot = sum(posted_invs.mapped("amount_total"))
                inv_res = sum(posted_invs.mapped("amount_residual"))
                matched_pays = posted_invs.mapped("matched_payment_ids").filtered(lambda p: p.state in ("in_process", "paid"))
                amount_paid = round(min(amount_total, max(max(0.0, inv_tot - inv_res), sum(matched_pays.mapped("amount")))), 2)
            else:
                amount_paid = 0.0
            amount_due = round(max(0.0, amount_total - amount_paid), 2)
            is_paid = (amount_total > 0 and amount_due <= 0.01)
            deliv_auth = bool(is_paid or getattr(o, "finance_delivery_authorized", False))

            lines_out = []
            box_names = []
            any_in_stock = False
            for ln in gem_lines:
                lot = ln.gem_lot_id.sudo()
                # Check real physical internal location (box) of this lot
                q_rec = Quant.search([
                    ("lot_id", "=", lot.id),
                    ("location_id.usage", "=", "internal"),
                    ("quantity", ">", 0),
                ], limit=1)
                box_name = q_rec.location_id.name if q_rec else ""
                if q_rec:
                    any_in_stock = True
                    if box_name and box_name not in box_names:
                        box_names.append(box_name)
                specs = " · ".join(filter(None, [
                    lot.gem_shape or lot.gem_subfamily or (ln.product_id.name if ln.product_id else ""),
                    f"{lot.gem_carat:.2f}ct" if lot.gem_carat else "",
                    lot.gem_color,
                    lot.gem_clarity,
                ]))
                lines_out.append({
                    "id": ln.id,
                    "lot_name": lot.name,
                    "cert_number": lot.gem_cert_number or "",
                    "specs": specs,
                    "location": box_name or (getattr(lot, "gem_location", "") or ""),
                    "box_name": box_name,
                    "in_stock": bool(q_rec),
                    "qty": ln.product_uom_qty,
                })
            stock_ready = bool(pk.state == "assigned" or any_in_stock)
            primary_box = ", ".join(box_names) if box_names else ("En Oficina" if pk.state == "assigned" else "Sin recibir en oficina")
            summary_parts = []
            for item in lines_out[:3]:
                lbl = item["lot_name"]
                if item["specs"]:
                    lbl += f" ({item['specs']})"
                summary_parts.append(lbl)
            if len(lines_out) > 3:
                summary_parts.append(f"+{len(lines_out) - 3} más")
            salesperson = o.user_id.name or ""
            rows.append({
                "id": o.id,
                "name": o.name,
                "partner_name": o.partner_id.name or "",
                "user_name": salesperson,
                "salesperson_name": salesperson,
                "company_name": o.company_id.name or "",
                "date_order": o.date_order.strftime("%d/%m/%Y") if o.date_order else "",
                "picking_id": pk.id,
                "picking_name": pk.name,
                "picking_state": pk.state,
                "stock_ready": stock_ready,
                "stock_label": "En Oficina" if stock_ready else "Esperando Stock",
                "box_name": primary_box,
                "piece_count": len(lines_out),
                "lines_summary": " | ".join(summary_parts),
                "amount_total": amount_total,
                "amount_paid": amount_paid,
                "amount_due": amount_due,
                "is_paid": is_paid,
                "delivery_authorized": deliv_auth,
                "lines": lines_out,
            })
        return {"deliveries": rows, "count": len(rows)}

    @api.model
    def action_confirm_logistics_delivery(self, picking_id):
        """Validate an outgoing delivery picking directly from Logística."""
        pk = self.env["stock.picking"].sudo().browse(int(picking_id or 0))
        if not pk.exists() or pk.picking_type_code != "outgoing":
            raise UserError(_("Entrega no encontrada."))
        if pk.state == "done":
            return {"ok": True, "picking_name": pk.name, "already_done": True}
        for mv in pk.move_ids.filtered(lambda m: m.state not in ("done", "cancel")):
            if not mv.move_line_ids and mv.sale_line_id and mv.sale_line_id.gem_lot_id:
                self.env["stock.move.line"].sudo().create({
                    "move_id": mv.id,
                    "picking_id": pk.id,
                    "product_id": mv.product_id.id,
                    "lot_id": mv.sale_line_id.gem_lot_id.id,
                    "location_id": mv.location_id.id,
                    "location_dest_id": mv.location_dest_id.id,
                    "quantity": mv.product_uom_qty or 1.0,
                    "product_uom_id": mv.product_uom.id,
                })
            else:
                for ml in mv.move_line_ids:
                    if not ml.quantity:
                        ml.quantity = mv.product_uom_qty or 1.0
        res = pk.with_user(self.env.user).button_validate()
        if isinstance(res, dict) and res.get("res_model") == "stock.backorder.confirmation":
            wiz = self.env["stock.backorder.confirmation"].sudo().with_context(res.get("context", {})).create({})
            wiz.process_cancel_backorder()
        if pk.sale_id:
            so = pk.sale_id.sudo()
            Notif = self.env["corpdiam.notification"] if "corpdiam.notification" in self.env else False
            if Notif is not False and so.user_id:
                Notif.notify_users(
                    so.user_id,
                    title=f"Pedido {so.name}: Entregado a Cliente",
                    body=f"Cliente: {so.partner_id.name or '—'} · Entrega confirmada por Logística ({pk.name}).",
                    category="sales",
                    level="success",
                    icon="fa-gift",
                    res_model="sale.order",
                    res_id=so.id,
                    company=so.company_id,
                )
            if hasattr(so, "_desk_refresh_stage"):
                try:
                    so._desk_refresh_stage()
                except Exception:
                    pass
        return {"ok": True, "picking_name": pk.name, "sale_name": pk.sale_id.name if pk.sale_id else ""}



    gem_tracking_banner_html = fields.Html(
        string="Seguimiento en Vivo",
        compute="_compute_gem_tracking_banner_html",
        sanitize=False,
    )

    def _get_gem_tracking_payload(self):
        """Return anonymized live tracking stepper data for both sale.order form and Mis Ventas modal."""
        self.ensure_one()
        PO = self.env["purchase.order"].sudo()
        steps = [
            ("requested", "Requisición"),
            ("sourcing", "En Compra"),
            ("production", "Producción"),
            ("in_transit", "En Tránsito"),
            ("customs", "Aduana"),
            ("lpe", "En Camino a Oficina"),
            ("received", "Recibido en Oficina"),
            ("ready", "Listo p/ Entrega"),
            ("delivered", "Entregado"),
        ]
        order_map = {k: idx for idx, (k, _) in enumerate(steps)}
        stage_alias = {"pending": "requested", "draft": "requested", "ordered": "sourcing", "invoiced": "production", "shipped": "in_transit"}

        if self.state == "cancel":
            return None
        pos = self.order_line.sudo().mapped("gem_purchase_order_id").filtered(lambda p: p.state != "cancel")
        if not pos and "desk_purchase_order_id" in self._fields and self.desk_purchase_order_id:
            pos = self.desk_purchase_order_id.sudo().filtered(lambda p: p.state != "cancel")
        if not pos and self.name:
            pos = PO.search([("origin", "ilike", self.name), ("state", "!=", "cancel")], limit=5)

        out_picks = self.picking_ids.sudo().filtered(lambda p: p.picking_type_code == "outgoing" and p.state != "cancel")
        all_delivered = bool(out_picks) and all(p.state == "done" for p in out_picks)
        all_ready = bool(out_picks) and all(p.state in ("assigned", "done") for p in out_picks)

        if not pos and not all_delivered and not all_ready:
            return None

        cur_key = "requested"
        eta_info = ""
        if all_delivered:
            cur_key = "delivered"
        elif pos:
            best_idx = -1
            for po in pos:
                raw = po.gem_purchase_stage or "requested"
                mapped = stage_alias.get(raw, raw)
                idx = order_map.get(mapped, 0)
                if idx > best_idx:
                    best_idx = idx
                    cur_key = mapped
                ship = getattr(po, "gem_shipment_id", False)
                if ship and ship.eta_monterrey and not eta_info:
                    hub_lbl = "Apodaca" if getattr(ship, "eta_hub", "laredo") == "apodaca" else "Laredo"
                    eta_info = f"ETA {hub_lbl}: {ship.eta_laredo or '—'} · ETA Oficina MTY: {ship.eta_monterrey}"
            if cur_key == "received" and all_ready:
                cur_key = "ready"
        elif all_ready:
            cur_key = "ready"

        cur_idx = order_map.get(cur_key, 0)
        return {
            "current_key": cur_key,
            "current_index": cur_idx,
            "current_label": dict(steps).get(cur_key, cur_key),
            "eta_info": eta_info,
            "steps": [
                {
                    "key": k,
                    "label": lbl,
                    "status": "done" if idx < cur_idx else ("current" if idx == cur_idx else "pending"),
                }
                for idx, (k, lbl) in enumerate(steps)
            ],
        }

    def _compute_gem_tracking_banner_html(self):
        from markupsafe import escape
        PO = self.env["purchase.order"].sudo()
        steps = [
            ("requested", "Requisición"),
            ("sourcing", "En Compra"),
            ("production", "Producción"),
            ("in_transit", "En Tránsito"),
            ("customs", "Aduana"),
            ("lpe", "En Camino a Oficina"),
            ("received", "Recibido en Oficina"),
            ("ready", "Listo p/ Entrega"),
            ("delivered", "Entregado"),
        ]
        order_map = {k: idx for idx, (k, _) in enumerate(steps)}
        stage_alias = {"pending": "requested", "invoiced": "production", "shipped": "in_transit"}

        for so in self:
            if so.state == "cancel":
                so.gem_tracking_banner_html = False
                continue
            pos = so.order_line.sudo().mapped("gem_purchase_order_id").filtered(lambda p: p.state != "cancel")
            if not pos and "desk_purchase_order_id" in so._fields and so.desk_purchase_order_id:
                pos = so.desk_purchase_order_id.sudo().filtered(lambda p: p.state != "cancel")
            if not pos and so.name:
                pos = PO.search([("origin", "ilike", so.name), ("state", "!=", "cancel")], limit=5)

            out_picks = so.picking_ids.sudo().filtered(lambda p: p.picking_type_code == "outgoing" and p.state != "cancel")
            all_delivered = bool(out_picks) and all(p.state == "done" for p in out_picks)
            all_ready = bool(out_picks) and all(p.state in ("assigned", "done") for p in out_picks)

            if not pos and not all_delivered and not all_ready:
                so.gem_tracking_banner_html = False
                continue

            cur_key = "requested"
            eta_info = ""
            if all_delivered:
                cur_key = "delivered"
            elif pos:
                best_idx = -1
                for po in pos:
                    raw = po.gem_purchase_stage or "requested"
                    mapped = stage_alias.get(raw, raw)
                    idx = order_map.get(mapped, 0)
                    if idx > best_idx:
                        best_idx = idx
                        cur_key = mapped
                    ship = getattr(po, "gem_shipment_id", False)
                    if ship and ship.eta_monterrey and not eta_info:
                        hub_lbl = "Apodaca" if getattr(ship, "eta_hub", "laredo") == "apodaca" else "Laredo"
                        eta_info = f"ETA {hub_lbl}: {ship.eta_laredo or '—'} · ETA Oficina MTY: {ship.eta_monterrey}"
                if cur_key == "received" and all_ready:
                    cur_key = "ready"
            elif all_ready:
                cur_key = "ready"

            cur_idx = order_map.get(cur_key, 0)
            cur_label = dict(steps).get(cur_key, cur_key)
            pills = []
            for idx, (_k, lbl) in enumerate(steps):
                if idx < cur_idx:
                    cls = "background:#198754;color:#fff;border:1px solid #198754;"
                    ico = "✓ "
                elif idx == cur_idx:
                    cls = "background:#714B67;color:#fff;border:1px solid #714B67;font-weight:700;box-shadow:0 0 0 2px rgba(113,75,103,.25);"
                    ico = "● "
                else:
                    cls = "background:transparent;color:var(--o-main-text-color,#6c757d);border:1px solid rgba(128,128,128,.35);opacity:.7;"
                    ico = ""
                pills.append(
                    f'<span style="display:inline-block;padding:3px 9px;border-radius:999px;font-size:11px;margin:2px;{cls}">{ico}{escape(lbl)}</span>'
                )
            eta_html = f'<span style="font-size:12px;opacity:.85;margin-left:8px;">📅 {escape(eta_info)}</span>' if eta_info else ""
            so.gem_tracking_banner_html = (
                '<div style="padding:10px 14px;border-radius:10px;border:1px solid rgba(113,75,103,.3);'
                'background:rgba(113,75,103,.06);margin-bottom:12px;">'
                f'<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;margin-bottom:6px;">'
                f'<strong style="font-size:12px;text-transform:uppercase;letter-spacing:.05em;">📍 Seguimiento del Pedido · {escape(cur_label)}</strong>'
                f'{eta_html}</div>'
                f'<div style="display:flex;flex-wrap:wrap;align-items:center;">{"".join(pills)}</div>'
                '</div>'
            )



    # ==================== TICKET 01678: UTILIDAD REAL Y TRAZABILIDAD DE PAGOS ====================
    gem_real_cost_mxn = fields.Monetary(
        string="Costo Real (c/ Landed Costs)",
        currency_field="currency_id",
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_net_profit_mxn = fields.Monetary(
        string="Utilidad Real (sin IVA)",
        currency_field="currency_id",
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_net_margin_pct = fields.Float(
        string="Margen Real (%)",
        digits=(6, 2),
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_paid_amount_mxn = fields.Monetary(
        string="Total Cobrado",
        currency_field="currency_id",
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_payment_trace_html = fields.Html(
        string="Trazabilidad de Pagos y Utilidad",
        compute="_compute_gem_payment_trace_html",
        sanitize=False,
    )

    @api.depends(
        "amount_untaxed",
        "amount_total",
        "order_line.product_uom_qty",
        "order_line.gem_lot_id.standard_price",
        "order_line.product_id.standard_price",
        "invoice_ids.state",
        "invoice_ids.amount_total",
        "invoice_ids.amount_residual",
    )
    def _compute_gem_profit_and_payments(self):
        for order in self:
            cost = 0.0
            for ln in order.order_line.filtered(lambda l: not l.display_type and l.product_id):
                qty = ln.product_uom_qty or 0.0
                if ln.gem_lot_id and (ln.gem_lot_id.sudo().standard_price or 0.0) > 0:
                    unit_cost = ln.gem_lot_id.sudo().standard_price
                else:
                    unit_cost = ln.product_id.sudo().standard_price or 0.0
                cost += unit_cost * qty
            order.gem_real_cost_mxn = round(cost, 2)
            base_sale = order.amount_untaxed or 0.0
            profit = round(base_sale - cost, 2)
            order.gem_net_profit_mxn = profit
            order.gem_net_margin_pct = round((profit / base_sale * 100.0), 2) if base_sale > 0 else 0.0

            posted_invs = order.invoice_ids.sudo().filtered(lambda m: m.state == "posted" and m.move_type == "out_invoice")
            paid = sum(max(0.0, (m.amount_total or 0.0) - (m.amount_residual or 0.0)) for m in posted_invs)
            order.gem_paid_amount_mxn = round(paid, 2)

    def _compute_gem_payment_trace_html(self):
        from markupsafe import escape
        for order in self:
            invs = order.invoice_ids.sudo().filtered(lambda m: m.state == "posted" and m.move_type == "out_invoice")
            rows = []
            seen_moves = set()
            for inv in invs:
                rec_lines = inv.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable")
                for rl in rec_lines:
                    for part in (rl.matched_credit_ids | rl.matched_debit_ids):
                        cp = part.credit_move_id if part.debit_move_id == rl else part.debit_move_id
                        mv = cp.move_id
                        if not mv or mv.id in seen_moves or mv.id == inv.id:
                            continue
                        seen_moves.add(mv.id)
                        rows.append((
                            str(mv.date or ""),
                            mv.journal_id.name or "-",
                            mv.name or "-",
                            part.amount or 0.0,
                            inv.name or "-",
                        ))
            curr = order.currency_id.name or "MXN"
            margin_color = "#15803d" if order.gem_net_profit_mxn >= 0 else "#b91c1c"
            html = (
                f'<div style="border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px;background:#f8fafc;">'
                f'<div style="display:flex;flex-wrap:wrap;gap:18px;margin-bottom:10px;font-size:13px;">'
                f'<div><span style="color:#64748b;">Venta Neta (sin IVA):</span> <strong>${order.amount_untaxed:,.2f} {escape(curr)}</strong></div>'
                f'<div><span style="color:#64748b;">Costo Real (c/ Landed):</span> <strong>${order.gem_real_cost_mxn:,.2f} {escape(curr)}</strong></div>'
                f'<div><span style="color:#64748b;">Utilidad Real:</span> <strong style="color:{margin_color};">${order.gem_net_profit_mxn:,.2f} {escape(curr)} ({order.gem_net_margin_pct:.1f}%)</strong></div>'
                f'<div><span style="color:#64748b;">Cobrado:</span> <strong>${order.gem_paid_amount_mxn:,.2f} {escape(curr)}</strong></div>'
                f'</div>'
            )
            if rows:
                html += (
                    '<table class="table table-sm table-bordered mb-0 bg-white" style="font-size:12px;">'
                    '<thead><tr><th>Fecha</th><th>Diario / Cuenta</th><th>Movimiento</th><th>Factura</th><th class="text-end">Monto Aplicado</th></tr></thead><tbody>'
                )
                for dt, jrn, mv_name, amt, inv_name in sorted(rows):
                    html += f'<tr><td>{escape(dt)}</td><td>{escape(jrn)}</td><td><code>{escape(mv_name)}</code></td><td>{escape(inv_name)}</td><td class="text-end fw-bold">${amt:,.2f} {escape(curr)}</td></tr>'
                html += '</tbody></table>'
            else:
                html += '<div class="text-muted small">Sin pagos conciliados en facturas todavía.</div>'
            html += '</div>'
            order.gem_payment_trace_html = html


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    gem_sourcing_tag = fields.Selection(
        [
            ("production", "Producción"),
            ("loan", "En Préstamo"),
            ("urgent", "Urgente"),
            ("show", "Show"),
            ("waiting_vendor", "Esperando Prov."),
        ],
        string="Etiqueta Buzón Compras",
        copy=False,
    )
    gem_pdv_final = fields.Float(
        string="PDV Final (IVA Incl.)",
        digits="Product Price",
        copy=True,
    )
    gem_lot_id = fields.Many2one(
        "stock.lot",
        string="Gema (Folio / Cert.)",
        domain="[('is_gem_vault', '=', True), ('gem_state', 'in', ('available', 'memo', 'hold', 'reserved'))]",
        copy=False,
        index=True,
        help="Busca directamente por Folio de Stock (F0001/M001) o por Número de Certificado (GIA/IGI).",
    )
    gem_purchase_order_id = fields.Many2one(
        "purchase.order",
        string="OC de Compra Vinculada",
        copy=False,
        index=True,
    )
    gem_cert_number = fields.Char(
        related="gem_lot_id.gem_cert_number",
        string="Certificado",
        readonly=True,
    )

    @api.onchange("gem_lot_id")
    def _onchange_gem_lot_id(self):
        for line in self:
            if not line.gem_lot_id:
                continue
            lot = line.gem_lot_id
            line.product_id = lot.product_id
            line.name = lot.get_vault_line_description()
            line.price_unit = lot._get_effective_sale_price()
            if lot.gem_kind != "melee":
                line.product_uom_qty = 1.0

    def _prepare_procurement_values(self):
        vals = super()._prepare_procurement_values()
        if self.gem_lot_id:
            vals["restrict_lot_id"] = self.gem_lot_id.id
        return vals
