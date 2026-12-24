from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class CorpdiamIntercompanyPayment(models.Model):
    _name = "corpdiam.intercompany.payment"
    _description = "Pago Cruzado Intercompañía con Asientos Espejo (01679)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "payment_date desc, id desc"

    name = fields.Char(string="Referencia Única", required=True, copy=False, readonly=True, default="Nuevo")
    state = fields.Selection(
        [
            ("draft", "Borrador"),
            ("posted", "Asientos Espejo Contabilizados"),
            ("compensated", "Compensado / Neteado"),
            ("cancelled", "Cancelado"),
        ],
        string="Estado",
        default="draft",
        tracking=True,
    )
    payment_date = fields.Date(string="Fecha de Pago", required=True, default=fields.Date.context_today, tracking=True)

    # Company A (Owner of external vendor bill)
    bill_company_id = fields.Many2one(
        "res.company",
        string="Empresa Titular Factura (A)",
        required=True,
        default=lambda self: self.env.company,
        tracking=True,
    )
    vendor_bill_id = fields.Many2one(
        "account.move",
        string="Factura Proveedor Externo (en A)",
        required=True,
        domain="[('move_type', '=', 'in_invoice'), ('state', '=', 'posted'), ('company_id', '=', bill_company_id), ('amount_residual', '>', 0)]",
        tracking=True,
    )
    vendor_id = fields.Many2one("res.partner", string="Proveedor Externo", related="vendor_bill_id.partner_id", store=True, readonly=True)
    bill_currency_id = fields.Many2one("res.currency", string="Moneda Factura", related="vendor_bill_id.currency_id", store=True, readonly=True)
    bill_residual = fields.Monetary(string="Saldo Factura", currency_field="bill_currency_id", related="vendor_bill_id.amount_residual", readonly=True)

    # Company B (Paying company with real bank account)
    paying_company_id = fields.Many2one(
        "res.company",
        string="Empresa Pagadora (B)",
        required=True,
        tracking=True,
    )
    paying_journal_id = fields.Many2one(
        "account.journal",
        string="Banco Real de Empresa Pagadora (B)",
        required=True,
        domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', paying_company_id)]",
        tracking=True,
    )

    amount_foreign = fields.Monetary(string="Monto Pagado (Moneda Factura)", currency_field="bill_currency_id", required=True, tracking=True)
    fx_rate = fields.Float(string="Tipo de Cambio Efectivo (MXN / Divisa)", digits=(12, 6), default=1.0, required=True, tracking=True)
    company_currency_id = fields.Many2one("res.currency", string="Moneda Funcional", related="bill_company_id.currency_id", readonly=True)
    amount_mxn = fields.Monetary(string="Equivalente Funcional (MXN)", currency_field="company_currency_id", compute="_compute_amount_mxn", store=True)
    bank_fee_mxn = fields.Monetary(string="Comisión Bancaria (MXN)", currency_field="company_currency_id", default=0.0)
    bank_reference = fields.Char(string="Referencia Bancaria / Comprobante")

    # Generated Mirror Entries
    move_a_id = fields.Many2one("account.move", string="Asiento Espejo en A (Cancela Prov. / CxP B)", readonly=True, copy=False)
    move_b_id = fields.Many2one("account.move", string="Asiento Espejo en B (CxC A / Banco B)", readonly=True, copy=False)
    fx_payment_id = fields.Many2one("corpdiam.vendor.fx.payment", string="Registro TC Ponderado (01683)", readonly=True, copy=False)

    # Optional Authorized Compensation / Netting
    intercompany_invoice_a_id = fields.Many2one(
        "account.move",
        string="Factura Comercial Intercompañía (A → B)",
        domain="[('move_type', '=', 'out_invoice'), ('state', '=', 'posted'), ('company_id', '=', bill_company_id), ('amount_residual', '>', 0)]",
    )
    intercompany_bill_b_id = fields.Many2one(
        "account.move",
        string="Factura Compra Intercompañía (en B)",
        domain="[('move_type', '=', 'in_invoice'), ('state', '=', 'posted'), ('company_id', '=', paying_company_id), ('amount_residual', '>', 0)]",
    )
    comp_move_a_id = fields.Many2one("account.move", string="Asiento Compensación A", readonly=True, copy=False)
    comp_move_b_id = fields.Many2one("account.move", string="Asiento Compensación B", readonly=True, copy=False)

    @api.depends("amount_foreign", "fx_rate", "bill_currency_id", "company_currency_id")
    def _compute_amount_mxn(self):
        for rec in self:
            if rec.bill_currency_id and rec.company_currency_id and rec.bill_currency_id == rec.company_currency_id:
                rec.amount_mxn = round(rec.amount_foreign or 0.0, 2)
            else:
                rec.amount_mxn = round((rec.amount_foreign or 0.0) * (rec.fx_rate or 1.0), 2)

    @api.onchange("vendor_bill_id")
    def _onchange_vendor_bill_id(self):
        if self.vendor_bill_id:
            self.amount_foreign = self.vendor_bill_id.amount_residual
            if self.vendor_bill_id.currency_id == self.vendor_bill_id.company_currency_id:
                self.fx_rate = 1.0
            else:
                usd = self.vendor_bill_id.currency_id
                mxn = self.vendor_bill_id.company_currency_id
                self.fx_rate = round(usd._convert(1.0, mxn, self.vendor_bill_id.company_id, self.payment_date or fields.Date.context_today(self)), 6)

    @api.constrains("bill_company_id", "paying_company_id", "amount_foreign", "fx_rate")
    def _check_intercompany_rules(self):
        for rec in self:
            if rec.bill_company_id == rec.paying_company_id:
                raise ValidationError(_("La empresa pagadora (B) debe ser distinta a la empresa titular de la factura (A)."))
            if rec.amount_foreign <= 0:
                raise ValidationError(_("El monto pagado debe ser mayor a 0."))
            if rec.fx_rate <= 0:
                raise ValidationError(_("El tipo de cambio debe ser mayor a 0."))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "Nuevo") == "Nuevo":
                vals["name"] = seq.next_by_code("corpdiam.intercompany.payment") or "ICPAY/NEW"
        return super().create(vals_list)

    def _get_ic_account(self, company, field_name, fallback_prefix):
        comp_su = company.sudo()
        acc = comp_su[field_name]
        if acc:
            return acc
        Account = self.env["account.account"].with_company(comp_su).sudo()
        acc = Account.search([("code", "=like", fallback_prefix)], limit=1)
        if not acc:
            raise UserError(_("No se encontró cuenta SAT (%s) en %s. Configúrala en Ajustes de la empresa.") % (fallback_prefix, comp_su.name))
        return acc

    def action_post_mirror_entries(self):
        """Generate mirror entries in Company B (Paying) and Company A (Bill Owner), reconcile external vendor bill, and log FX (01683)."""
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("Solo se pueden contabilizar pagos intercompañía en estado Borrador."))
        if self.paying_journal_id.company_id != self.paying_company_id:
            raise UserError(_("El banco seleccionado no pertenece a la Empresa Pagadora (%s).") % self.paying_company_id.name)
        if not self.paying_journal_id.default_account_id:
            raise UserError(_("El diario bancario %s no tiene cuenta contable configurada.") % self.paying_journal_id.name)

        comp_a = self.bill_company_id.sudo()
        comp_b = self.paying_company_id.sudo()
        bill = self.vendor_bill_id.sudo()
        amt_mxn = round(self.amount_mxn, 2)
        is_foreign = bill.currency_id != comp_a.currency_id

        # Find payable line on external vendor bill in A
        bill_pay_lines = bill.line_ids.filtered(lambda l: l.account_id.account_type == "liability_payable" and not l.reconciled)
        if not bill_pay_lines:
            raise UserError(_("La factura %s ya no tiene partidas por pagar abiertas.") % bill.name)
        vendor_pay_acc = bill_pay_lines[0].account_id

        cxp_b_acc = self._get_ic_account(comp_a, "ic_cxp_financial_account_id", "202.05%")
        cxc_a_acc = self._get_ic_account(comp_b, "ic_cxc_financial_account_id", "106.03%")

        journal_a = self.env["account.journal"].sudo().search([("company_id", "=", comp_a.id), ("type", "=", "general")], limit=1)
        if not journal_a:
            raise UserError(_("No se encontró diario de Operaciones Varias en %s.") % comp_a.name)

        ref_txt = f"{self.name} | Pago {comp_b.name} por cuenta de {comp_a.name} | Fact. {bill.name}"

        # 1. Mirror Entry in B (Paying Company): Dr CxC Financiera a A / Cr Banco Propio B
        mv_b = self.env["account.move"].with_company(comp_b).sudo().create({
            "move_type": "entry",
            "date": self.payment_date,
            "journal_id": self.paying_journal_id.id,
            "ref": ref_txt,
            "line_ids": [
                (0, 0, {
                    "account_id": cxc_a_acc.id,
                    "partner_id": comp_a.partner_id.id,
                    "name": f"{self.name} · CxC Financiera a {comp_a.name} ({bill.partner_id.name})",
                    "debit": amt_mxn,
                    "credit": 0.0,
                }),
                (0, 0, {
                    "account_id": self.paying_journal_id.default_account_id.id,
                    "partner_id": bill.partner_id.id,
                    "name": f"{self.name} · Pago directo a {bill.partner_id.name} ({bill.name})",
                    "debit": 0.0,
                    "credit": amt_mxn,
                }),
            ],
        })
        mv_b.action_post()

        # 2. Mirror Entry in A (Bill Owner): Dr Proveedores Externos / Cr CxP Financiera a B
        debit_line_vals = {
            "account_id": vendor_pay_acc.id,
            "partner_id": bill.partner_id.id,
            "name": f"{self.name} · Cancelación prov. pagado por {comp_b.name} ({bill.name})",
            "debit": amt_mxn,
            "credit": 0.0,
        }
        credit_line_vals = {
            "account_id": cxp_b_acc.id,
            "partner_id": comp_b.partner_id.id,
            "name": f"{self.name} · CxP Financiera a {comp_b.name}",
            "debit": 0.0,
            "credit": amt_mxn,
        }
        if is_foreign:
            debit_line_vals.update({"currency_id": bill.currency_id.id, "amount_currency": round(self.amount_foreign, 2)})

        mv_a = self.env["account.move"].with_company(comp_a).sudo().create({
            "move_type": "entry",
            "date": self.payment_date,
            "journal_id": journal_a.id,
            "ref": ref_txt,
            "line_ids": [(0, 0, debit_line_vals), (0, 0, credit_line_vals)],
        })
        mv_a.action_post()

        # 3. Auto-reconcile Entry A debit line with external Vendor Bill payable line
        a_pay_line = mv_a.line_ids.filtered(lambda l: l.account_id == vendor_pay_acc and l.debit > 0)
        if a_pay_line and bill_pay_lines:
            (a_pay_line + bill_pay_lines).reconcile()

        # 4. Integrate with Ticket 01683 (Weighted FX Average) if foreign currency bill
        fx_rec = False
        if is_foreign:
            fx_rec = self.env["corpdiam.vendor.fx.payment"].sudo().create({
                "move_id": bill.id,
                "paying_company_id": comp_b.id,
                "payment_date": self.payment_date,
                "journal_id": self.paying_journal_id.id,
                "principal_foreign": self.amount_foreign,
                "effective_fx_rate": self.fx_rate,
                "bank_fee_mxn": self.bank_fee_mxn,
                "reference": f"{self.name} ({self.bank_reference or comp_b.name})",
            })
            fx_rec.action_confirm()

        self.write({
            "state": "posted",
            "move_a_id": mv_a.id,
            "move_b_id": mv_b.id,
            "fx_payment_id": fx_rec.id if fx_rec else False,
        })
        self.message_post(
            body=_(
                "✅ Asientos espejo contabilizados y proveedor conciliado:<br/>"
                "• <b>%s</b>: %s (Cancela proveedor %s / CxP a %s)<br/>"
                "• <b>%s</b>: %s (CxC a %s / Banco %s)<br/>"
                "• Monto: <b>$%s MXN</b>"
            ) % (comp_a.name, mv_a.name, bill.partner_id.name, comp_b.name, comp_b.name, mv_b.name, comp_a.name, self.paying_journal_id.name, f"{amt_mxn:,.2f}")
        )
        return True

    def action_compensate_intercompany(self):
        """Authorized compensation/netting between Financial CxP/CxC and Commercial Intercompany Invoices."""
        self.ensure_one()
        if self.state != "posted":
            raise UserError(_("Primero contabiliza los asientos espejo antes de compensar."))
        if not self.intercompany_invoice_a_id or not self.intercompany_bill_b_id:
            raise UserError(_("Selecciona ambas facturas intercompañía (Factura Comercial en A y Factura Compra en B) para compensar."))

        comp_a = self.bill_company_id.sudo()
        comp_b = self.paying_company_id.sudo()
        inv_a = self.intercompany_invoice_a_id.sudo()
        bill_b = self.intercompany_bill_b_id.sudo()

        comp_amt = min(self.amount_mxn, inv_a.amount_residual, bill_b.amount_residual)
        if comp_amt <= 0:
            raise UserError(_("No hay saldo abierto suficiente en las facturas intercompañía para compensar."))

        cxp_b_acc = self._get_ic_account(comp_a, "ic_cxp_financial_account_id", "202.05%")
        cxc_a_acc = self._get_ic_account(comp_b, "ic_cxc_financial_account_id", "106.03%")
        j_a = self.env["account.journal"].sudo().search([("company_id", "=", comp_a.id), ("type", "=", "general")], limit=1)
        j_b = self.env["account.journal"].sudo().search([("company_id", "=", comp_b.id), ("type", "=", "general")], limit=1)

        inv_a_rec = inv_a.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable" and not l.reconciled)[:1]
        bill_b_pay = bill_b.line_ids.filtered(lambda l: l.account_id.account_type == "liability_payable" and not l.reconciled)[:1]
        if not inv_a_rec or not bill_b_pay:
            raise UserError(_("Alguna de las facturas intercompañía ya está conciliada."))

        # Compensation in A: Dr CxP Financiera a B / Cr Clientes Intercompañía B
        cm_a = self.env["account.move"].with_company(comp_a).sudo().create({
            "move_type": "entry",
            "date": fields.Date.context_today(self),
            "journal_id": j_a.id,
            "ref": f"Compensación {self.name} vs {inv_a.name}",
            "line_ids": [
                (0, 0, {"account_id": cxp_b_acc.id, "partner_id": comp_b.partner_id.id, "name": f"Compensación {self.name}", "debit": comp_amt, "credit": 0.0}),
                (0, 0, {"account_id": inv_a_rec.account_id.id, "partner_id": inv_a.partner_id.id, "name": f"Compensación {inv_a.name}", "debit": 0.0, "credit": comp_amt}),
            ],
        })
        cm_a.action_post()
        (cm_a.line_ids.filtered(lambda l: l.account_id == inv_a_rec.account_id) + inv_a_rec).reconcile()

        # Compensation in B: Dr Proveedores Intercompañía A / Cr CxC Financiera a A
        cm_b = self.env["account.move"].with_company(comp_b).sudo().create({
            "move_type": "entry",
            "date": fields.Date.context_today(self),
            "journal_id": j_b.id,
            "ref": f"Compensación {self.name} vs {bill_b.name}",
            "line_ids": [
                (0, 0, {"account_id": bill_b_pay.account_id.id, "partner_id": bill_b.partner_id.id, "name": f"Compensación {bill_b.name}", "debit": comp_amt, "credit": 0.0}),
                (0, 0, {"account_id": cxc_a_acc.id, "partner_id": comp_a.partner_id.id, "name": f"Compensación {self.name}", "debit": 0.0, "credit": comp_amt}),
            ],
        })
        cm_b.action_post()
        (cm_b.line_ids.filtered(lambda l: l.account_id == bill_b_pay.account_id) + bill_b_pay).reconcile()

        self.write({"state": "compensated", "comp_move_a_id": cm_a.id, "comp_move_b_id": cm_b.id})
        self.message_post(body=_("🤝 Compensación intercompañía autorizada por <b>$%s MXN</b> (%s / %s).") % (f"{comp_amt:,.2f}", cm_a.name, cm_b.name))
        return True
