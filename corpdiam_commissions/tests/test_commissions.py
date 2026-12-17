from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestCorpdiamCommissions(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin_user = cls.env.ref("base.user_admin")
        cls.mxn_currency = cls.env.ref("base.MXN")
        cls.usd_currency = cls.env.ref("base.USD")

        cls.company_enabled = cls._create_company(
            name="CorpDiam Comisiones Test",
            currency_id=cls.mxn_currency.id,
        )
        cls.company_disabled = cls._create_company(
            name="Empresa Sin Comisiones Test",
            currency_id=cls.mxn_currency.id,
        )
        cls.admin_user.write({
            "company_ids": [
                Command.link(cls.company_enabled.id),
                Command.link(cls.company_disabled.id),
            ],
        })
        cls.company_data_enabled = cls.collect_company_accounting_data(cls.company_enabled)
        cls.company_data_disabled = cls.collect_company_accounting_data(cls.company_disabled)

        cls.company_enabled.write({
            "commissions_enabled": True,
            "commissions_bank_tax_rate": 16.0,
        })

        # Ensure deterministic USD -> MXN conversion rate (1 USD = 20 MXN).
        cls.env["res.currency.rate"].sudo().create({
            "name": "2020-01-01",
            "currency_id": cls.usd_currency.id,
            "company_id": cls.company_enabled.id,
            "inverse_company_rate": 20.0,
        })

        grp_comm_user = cls.env.ref("corpdiam_commissions.group_commissions_user")
        grp_comm_fin = cls.env.ref("corpdiam_commissions.group_commissions_finance")
        grp_sale = cls.env.ref("sales_team.group_sale_salesman")
        grp_stock = cls.env.ref("stock.group_stock_user")
        grp_acct_inv = cls.env.ref("account.group_account_invoice")

        cls.salesperson_a = cls.env["res.users"].create({
            "name": "Vendedor Alpha",
            "login": "comm_salesperson_a",
            "email": "alpha@example.com",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id, cls.company_disabled.id])],
            "group_ids": [Command.set([grp_comm_user.id, grp_sale.id, grp_stock.id])],
        })
        cls.salesperson_b = cls.env["res.users"].create({
            "name": "Vendedor Beta",
            "login": "comm_salesperson_b",
            "email": "beta@example.com",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id])],
            "group_ids": [Command.set([grp_comm_user.id, grp_sale.id, grp_stock.id])],
        })
        cls.finance_user = cls.env["res.users"].create({
            "name": "Finanzas Comisiones",
            "login": "comm_finance_user",
            "email": "fin_comm@example.com",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id])],
            "group_ids": [Command.set([grp_comm_fin.id, grp_acct_inv.id])],
        })

        cls.job_vendedor = cls.env["hr.job"].sudo().create({
            "name": "Ejecutivo de Ventas",
            "company_id": cls.company_enabled.id,
        })
        cls.emp_a = cls.env["hr.employee"].sudo().create({
            "name": "Vendedor Alpha",
            "user_id": cls.salesperson_a.id,
            "company_id": cls.company_enabled.id,
            "job_id": cls.job_vendedor.id,
        })
        cls.emp_b = cls.env["hr.employee"].sudo().create({
            "name": "Vendedor Beta",
            "user_id": cls.salesperson_b.id,
            "company_id": cls.company_enabled.id,
            "job_id": cls.job_vendedor.id,
        })

        cls.categ_diam_lab = cls.env["product.category"].sudo().create({
            "name": "Diamantes Lab Test",
        })
        cls.product_diamond = cls.env["product.product"].sudo().create({
            "name": "Diamante Lab 1ct",
            "type": "consu",
            "is_storable": True,
            "categ_id": cls.categ_diam_lab.id,
            "list_price": 1000.0,
            "standard_price": 500.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })

        # Load initial inventory in both test companies.
        for comp in (cls.company_enabled, cls.company_disabled):
            wh = cls.env["stock.warehouse"].sudo().search([("company_id", "=", comp.id)], limit=1)
            if wh:
                cls.env["stock.quant"].with_context(inventory_mode=True).sudo().create({
                    "product_id": cls.product_diamond.id,
                    "location_id": wh.lot_stock_id.id,
                    "inventory_quantity": 100.0,
                }).action_apply_inventory()

        cls.customer = cls.env["res.partner"].sudo().create({
            "name": "Cliente Joyería Test",
            "email": "cliente_comm@example.com",
        })

        # Commission brackets for Ejecutivo de Ventas × Diamantes Lab Test.
        cls.bracket_low = cls.env["corpdiam.commission.bracket"].sudo().create({
            "name": "DiamLab Tramo Bajo (0.01 - 20%)",
            "company_ids": [Command.set([cls.company_enabled.id])],
            "job_id": cls.job_vendedor.id,
            "categ_id": cls.categ_diam_lab.id,
            "min_margin_pct": 0.01,
            "max_margin_pct": 20.0,
            "rate_pct": 1.0,
        })
        cls.bracket_high = cls.env["corpdiam.commission.bracket"].sudo().create({
            "name": "DiamLab Tramo Alto (20.01 - 999%)",
            "company_ids": [Command.set([cls.company_enabled.id])],
            "job_id": cls.job_vendedor.id,
            "categ_id": cls.categ_diam_lab.id,
            "min_margin_pct": 20.01,
            "max_margin_pct": 999.0,
            "rate_pct": 3.0,
        })

        # Bank journals & bank commission rules.
        cls.journal_cash = cls.company_data_enabled["default_journal_cash"]
        cls.journal_bank_pct = cls.company_data_enabled["default_journal_bank"]
        cls.journal_bank_usd = cls.env["account.journal"].sudo().create({
            "name": "Banco USD Wire Test",
            "code": "BWUS",
            "type": "bank",
            "company_id": cls.company_enabled.id,
        })

        cls.bank_rule_pct = cls.env["corpdiam.bank.commission"].sudo().create({
            "name": "BBVA Terminal Test (2.5% + IVA)",
            "journal_id": cls.journal_bank_pct.id,
            "apply_tax": True,
            "fee_pct": 2.5,
        })
        cls.bank_rule_usd = cls.env["corpdiam.bank.commission"].sudo().create({
            "name": "Wire Fee USD Test ($10 USD)",
            "journal_id": cls.journal_bank_usd.id,
            "apply_tax": False,
            "fee_pct": 0.0,
            "fixed_fee_usd": 10.0,
        })

    def _create_so(self, company, salesperson, price_unit=1000.0, qty=1.0, cost=None):
        line_vals = {
            "product_id": self.product_diamond.id,
            "product_uom_qty": qty,
            "price_unit": price_unit,
        }
        if cost is not None:
            line_vals["purchase_price"] = cost
        so = self.env["sale.order"].with_user(salesperson).with_company(company).create({
            "partner_id": self.customer.id,
            "company_id": company.id,
            "user_id": salesperson.id,
            "order_line": [Command.create(line_vals)],
        })
        so.with_user(salesperson).action_confirm()
        if cost is not None:
            so.order_line.sudo().write({"purchase_price": cost})
        return so

    def _deliver_so(self, so):
        for picking in so.sudo().picking_ids.filtered(lambda p: p.picking_type_code == "outgoing" and p.state != "done"):
            for move in picking.move_ids:
                move.write({"quantity": move.product_uom_qty, "picked": True})
            picking.with_user(self.admin_user).button_validate()

    def _invoice_and_post(self, so):
        inv = so.with_user(self.admin_user).with_company(so.company_id)._create_invoices()
        inv.invoice_date = fields.Date.context_today(self.admin_user)
        inv.with_user(self.admin_user).with_company(so.company_id).action_post()
        return inv

    def _pay_invoice(self, invoice, journal, amount=None):
        pay_amount = invoice.amount_residual if amount is None else amount
        wizard = self.env["account.payment.register"].with_user(self.admin_user).with_context(
            active_model="account.move",
            active_ids=invoice.ids,
        ).with_company(invoice.company_id).create({
            "amount": pay_amount,
            "journal_id": journal.id,
        })
        return wizard._create_payments()

    def _create_and_post_credit_note(self, invoice, qty=None, price_unit=None):
        ctx_date = fields.Date.context_today(self.admin_user)
        reversal = self.env["account.move.reversal"].with_user(self.admin_user).with_company(
            invoice.company_id
        ).with_context(
            active_model="account.move",
            active_ids=invoice.ids,
        ).create({
            "reason": "Devolución cliente prueba",
            "journal_id": invoice.journal_id.id,
            "date": ctx_date,
        })
        action = reversal.refund_moves()
        credit_note = self.env["account.move"].sudo().browse(action["res_id"])
        if credit_note.state == "posted":
            return credit_note
        prod_lines = credit_note.invoice_line_ids.filtered(lambda l: l.display_type == "product")
        vals = {}
        if qty is not None:
            vals["quantity"] = qty
        if price_unit is not None:
            vals["price_unit"] = price_unit
        if vals and prod_lines:
            prod_lines[0].write(vals)
        credit_note.auto_post = "no"
        credit_note.with_user(self.admin_user).with_company(invoice.company_id).action_post()
        return credit_note

    def test_01_company_settings_and_disabled_isolation(self):
        """New companies default to False; settings toggle cleanly; disabled companies create no commissions."""
        admin_env = self.env(user=self.admin_user)
        fresh_company = admin_env["res.company"].create({"name": "Fresh Company Default"})
        self.assertFalse(fresh_company.commissions_enabled)
        self.assertFalse(self.company_disabled.commissions_enabled)

        # Toggle company_disabled ON and OFF via res.config.settings (explicit M2M table).
        settings_on = admin_env["res.config.settings"].with_company(self.company_disabled).create({
            "commissions_company_ids": [Command.set([self.company_enabled.id, self.company_disabled.id])],
        })
        settings_on.set_values()
        self.assertTrue(self.company_disabled.commissions_enabled)

        settings_off = admin_env["res.config.settings"].with_company(self.company_disabled).create({
            "commissions_company_ids": [Command.set([self.company_enabled.id])],
        })
        settings_off.set_values()
        self.assertFalse(self.company_disabled.commissions_enabled)

        # Role sync via res.users.group_ids.
        test_user = admin_env["res.users"].create({
            "name": "Rol Comisiones Test",
            "login": "comm_role_sync_test",
            "company_id": self.company_enabled.id,
            "company_ids": [Command.set([self.company_enabled.id])],
            "commissions_role": "finance",
        })
        self.assertEqual(test_user.commissions_role, "finance")
        self.assertTrue(test_user.has_group("corpdiam_commissions.group_commissions_finance"))
        test_user.commissions_role = "none"
        self.assertFalse(test_user.has_group("corpdiam_commissions.group_commissions_user"))

        # Disabled company full sale + delivery + payment + credit note creates zero commissions.
        so_dis = self._create_so(self.company_disabled, self.salesperson_a, price_unit=1000.0, cost=500.0)
        self._deliver_so(so_dis)
        inv_dis = self._invoice_and_post(so_dis)
        self._pay_invoice(inv_dis, self.company_data_disabled["default_journal_cash"])
        self._create_and_post_credit_note(inv_dis)
        comm_count = self.env["corpdiam.sale.commission"].sudo().search_count([
            ("company_id", "=", self.company_disabled.id),
        ])
        self.assertEqual(comm_count, 0)

    def test_02_positive_margin_bank_fee_iva_and_usd_conversion(self):
        """Positive margin with % bank fee + 16% IVA, plus fixed USD fee conversion, without duplicates."""
        # Case A: % bank fee with +16% IVA.
        # Price = 1000, Cost = 770 -> Gross Margin = 230 (23%).
        # Bank fee = 1000 * 2.5% * 1.16 = 29.00.
        # Net Margin = 230 - 29 = 201.00 -> Net Margin % = 20.10% (> 20.01% -> bracket_high 3%).
        # Commission = 201 * 3% = 6.03.
        so = self._create_so(self.company_enabled, self.salesperson_a, price_unit=1000.0, qty=1.0, cost=770.0)
        self._deliver_so(so)
        inv = self._invoice_and_post(so)
        self._pay_invoice(inv, self.journal_bank_pct)
        self.assertEqual(inv.payment_state, "paid")

        comms = self.env["corpdiam.sale.commission"].sudo().search([
            ("sale_line_id", "=", so.order_line[0].id),
        ])
        self.assertEqual(len(comms), 1)
        comm = comms[0]
        self.assertEqual(comm.commission_type, "commission")
        self.assertEqual(comm.state, "calculated")
        self.assertEqual(comm.salesperson_id, self.salesperson_a)
        self.assertEqual(comm.invoice_id, inv)
        self.assertEqual(comm.bracket_id, self.bracket_high)
        self.assertAlmostEqual(comm.gross_margin, 230.0, places=2)
        self.assertAlmostEqual(comm.bank_fee, 29.0, places=2)
        self.assertAlmostEqual(comm.net_margin, 201.0, places=2)
        self.assertAlmostEqual(comm.applied_rate_pct, 3.0, places=2)
        self.assertAlmostEqual(comm.commission_amount, 6.03, places=2)

        # Re-triggering hooks must NEVER duplicate.
        inv.sudo()._invoice_paid_hook()
        self.env["corpdiam.sale.commission"].sudo()._create_commissions_for_paid_invoices(inv)
        self.assertEqual(
            self.env["corpdiam.sale.commission"].sudo().search_count([("sale_line_id", "=", so.order_line[0].id)]),
            1,
        )

        # Case B: Fixed USD fee ($10 USD @ 20 MXN/USD = 200 MXN) pushes margin into lower bracket!
        # Price = 1000, Cost = 650 -> Gross Margin = 350.
        # Bank fee = 200.00 MXN -> Net Margin = 150.00 (15.00% -> bracket_low 1%).
        # Commission = 150 * 1% = 1.50.
        so_usd = self._create_so(self.company_enabled, self.salesperson_a, price_unit=1000.0, qty=1.0, cost=650.0)
        self._deliver_so(so_usd)
        inv_usd = self._invoice_and_post(so_usd)
        self._pay_invoice(inv_usd, self.journal_bank_usd)

        comm_usd = self.env["corpdiam.sale.commission"].sudo().search([
            ("sale_line_id", "=", so_usd.order_line[0].id),
        ])
        self.assertEqual(len(comm_usd), 1)
        self.assertEqual(comm_usd.bracket_id, self.bracket_low)
        self.assertAlmostEqual(comm_usd.gross_margin, 350.0, places=2)
        self.assertAlmostEqual(comm_usd.bank_fee, 200.0, places=2)
        self.assertAlmostEqual(comm_usd.net_margin, 150.0, places=2)
        self.assertAlmostEqual(comm_usd.applied_rate_pct, 1.0, places=2)
        self.assertAlmostEqual(comm_usd.commission_amount, 1.50, places=2)

        # Case C: Multi-line taxed invoice splits bank fee proportionally by line subtotal share.
        tax_16 = self.env["account.tax"].sudo().create({
            "name": "IVA 16% Venta Test",
            "type_tax_use": "sale",
            "amount_type": "percent",
            "amount": 16.0,
            "company_id": self.company_enabled.id,
        })
        so_multi = self.env["sale.order"].with_user(self.salesperson_a).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson_a.id,
            "order_line": [
                Command.create({
                    "product_id": self.product_diamond.id,
                    "product_uom_qty": 1.0,
                    "price_unit": 1000.0,
                    "purchase_price": 500.0,
                    "tax_ids": [Command.set([tax_16.id])],
                }),
                Command.create({
                    "product_id": self.product_diamond.id,
                    "product_uom_qty": 1.0,
                    "price_unit": 3000.0,
                    "purchase_price": 1500.0,
                    "tax_ids": [Command.set([tax_16.id])],
                }),
            ],
        })
        so_multi.with_user(self.salesperson_a).action_confirm()
        so_multi.order_line[0].sudo().write({"purchase_price": 500.0})
        so_multi.order_line[1].sudo().write({"purchase_price": 1500.0})
        self._deliver_so(so_multi)
        inv_multi = self._invoice_and_post(so_multi)
        # amount_untaxed = 4000, amount_total = 4640.
        self._pay_invoice(inv_multi, self.journal_bank_pct)

        comm_l1 = self.env["corpdiam.sale.commission"].sudo().search([
            ("sale_line_id", "=", so_multi.order_line[0].id),
        ])
        comm_l2 = self.env["corpdiam.sale.commission"].sudo().search([
            ("sale_line_id", "=", so_multi.order_line[1].id),
        ])
        self.assertEqual(len(comm_l1), 1)
        self.assertEqual(len(comm_l2), 1)
        # Line 1 share = 1000/4000 = 0.25 -> paid_line = 4640 * 0.25 = 1160 -> fee = 1160 * 0.025 * 1.16 = 33.64
        # Line 2 share = 3000/4000 = 0.75 -> paid_line = 4640 * 0.75 = 3480 -> fee = 3480 * 0.025 * 1.16 = 100.92
        self.assertAlmostEqual(comm_l1.bank_fee, 33.64, places=2)
        self.assertAlmostEqual(comm_l2.bank_fee, 100.92, places=2)
        self.assertAlmostEqual(comm_l1.net_margin, 500.0 - 33.64, places=2)
        self.assertAlmostEqual(comm_l2.net_margin, 1500.0 - 100.92, places=2)

    def test_03_loss_sale_forces_zero_commission(self):
        """Sales with negative or zero net margin force commission_amount = 0 and rate = 0."""
        # Case A: Gross loss (Price 800, Cost 1000 -> Gross -200).
        so_loss = self._create_so(self.company_enabled, self.salesperson_a, price_unit=800.0, qty=1.0, cost=1000.0)
        self._deliver_so(so_loss)
        inv_loss = self._invoice_and_post(so_loss)
        self._pay_invoice(inv_loss, self.journal_cash)

        comm_loss = self.env["corpdiam.sale.commission"].sudo().search([
            ("sale_line_id", "=", so_loss.order_line[0].id),
        ])
        self.assertEqual(len(comm_loss), 1)
        self.assertAlmostEqual(comm_loss.gross_margin, -200.0, places=2)
        self.assertAlmostEqual(comm_loss.net_margin, -200.0, places=2)
        self.assertAlmostEqual(comm_loss.applied_rate_pct, 0.0, places=2)
        self.assertAlmostEqual(comm_loss.commission_amount, 0.0, places=2)
        self.assertFalse(comm_loss.bracket_id)

        # Case B: Positive gross margin (+20), bank fee (+29) makes net margin negative (-9).
        so_net_loss = self._create_so(self.company_enabled, self.salesperson_a, price_unit=1000.0, qty=1.0, cost=980.0)
        self._deliver_so(so_net_loss)
        inv_net_loss = self._invoice_and_post(so_net_loss)
        self._pay_invoice(inv_net_loss, self.journal_bank_pct)

        comm_net_loss = self.env["corpdiam.sale.commission"].sudo().search([
            ("sale_line_id", "=", so_net_loss.order_line[0].id),
        ])
        self.assertEqual(len(comm_net_loss), 1)
        self.assertAlmostEqual(comm_net_loss.gross_margin, 20.0, places=2)
        self.assertAlmostEqual(comm_net_loss.bank_fee, 29.0, places=2)
        self.assertAlmostEqual(comm_net_loss.net_margin, -9.0, places=2)
        self.assertAlmostEqual(comm_net_loss.applied_rate_pct, 0.0, places=2)
        self.assertAlmostEqual(comm_net_loss.commission_amount, 0.0, places=2)

    def test_04_reverse_order_payment_before_delivery(self):
        """Paying before delivery creates nothing; validating outgoing delivery triggers mirror hook once."""
        so = self._create_so(self.company_enabled, self.salesperson_b, price_unit=1000.0, qty=1.0, cost=500.0)
        inv = self._invoice_and_post(so)
        self._pay_invoice(inv, self.journal_cash)
        self.assertEqual(inv.payment_state, "paid")

        # Delivery is still pending -> zero commissions created yet.
        Commission = self.env["corpdiam.sale.commission"].sudo()
        self.assertEqual(Commission.search_count([("sale_line_id", "=", so.order_line[0].id)]), 0)

        # Now confirm delivery -> mirror hook on stock.picking generates commission.
        self._deliver_so(so)
        comms = Commission.search([("sale_line_id", "=", so.order_line[0].id)])
        self.assertEqual(len(comms), 1)
        self.assertEqual(comms.salesperson_id, self.salesperson_b)
        self.assertAlmostEqual(comms.net_margin, 500.0, places=2)
        self.assertAlmostEqual(comms.applied_rate_pct, 3.0, places=2)
        self.assertAlmostEqual(comms.commission_amount, 15.0, places=2)

        # Re-running picking hook must not duplicate.
        so.picking_ids._process_commissions_on_delivery()
        self.assertEqual(Commission.search_count([("sale_line_id", "=", so.order_line[0].id)]), 1)

    def test_05_partial_and_total_credit_note_reversals(self):
        """Credit notes create proportional negative reversals and cancel original when reaching 100%."""
        Commission = self.env["corpdiam.sale.commission"].sudo()

        # Order with qty=2, price=1000, cost=500 -> subtotal 2000, cost 1000 -> net margin 1000 (50% -> 3% -> 30.0).
        so = self._create_so(self.company_enabled, self.salesperson_a, price_unit=1000.0, qty=2.0, cost=500.0)
        self._deliver_so(so)
        inv = self._invoice_and_post(so)
        self._pay_invoice(inv, self.journal_cash)

        orig = Commission.search([
            ("sale_line_id", "=", so.order_line[0].id),
            ("commission_type", "=", "commission"),
        ])
        self.assertEqual(len(orig), 1)
        self.assertAlmostEqual(orig.commission_amount, 30.0, places=2)
        self.assertEqual(orig.state, "calculated")

        # 1. Partial credit note (1 of 2 units = 50% reversal).
        cn_partial = self._create_and_post_credit_note(inv, qty=1.0)
        refund_1 = Commission.search([
            ("related_commission_id", "=", orig.id),
            ("invoice_id", "=", cn_partial.id),
        ])
        self.assertEqual(len(refund_1), 1)
        self.assertEqual(refund_1.commission_type, "refund")
        self.assertEqual(refund_1.state, "approved")
        self.assertAlmostEqual(refund_1.gross_margin, -500.0, places=2)
        self.assertAlmostEqual(refund_1.net_margin, -500.0, places=2)
        self.assertAlmostEqual(refund_1.commission_amount, -15.0, places=2)
        self.assertEqual(orig.state, "calculated")

        # Re-posting/re-evaluating same credit note must NOT duplicate.
        Commission._create_refunds_for_credit_notes(cn_partial)
        self.assertEqual(
            Commission.search_count([("related_commission_id", "=", orig.id), ("invoice_id", "=", cn_partial.id)]),
            1,
        )

        # 2. Second partial credit note (remaining 1 unit -> cumulative 100%).
        cn_rest = self._create_and_post_credit_note(inv, qty=1.0)
        refund_2 = Commission.search([
            ("related_commission_id", "=", orig.id),
            ("invoice_id", "=", cn_rest.id),
        ])
        self.assertEqual(len(refund_2), 1)
        self.assertAlmostEqual(refund_2.commission_amount, -15.0, places=2)
        self.assertEqual(orig.state, "cancelled_refund")

        # Verify pivot aggregation nets to 0.0 for this sale line.
        grouped = Commission._read_group(
            [("sale_line_id", "=", so.order_line[0].id)],
            ["salesperson_id"],
            ["commission_amount:sum"],
        )
        self.assertEqual(len(grouped), 1)
        self.assertAlmostEqual(grouped[0][1], 0.0, places=2)

        # 3. Single 100% credit note on another order cancels original immediately.
        so_full = self._create_so(self.company_enabled, self.salesperson_b, price_unit=1000.0, qty=1.0, cost=500.0)
        self._deliver_so(so_full)
        inv_full = self._invoice_and_post(so_full)
        self._pay_invoice(inv_full, self.journal_cash)
        orig_full = Commission.search([
            ("sale_line_id", "=", so_full.order_line[0].id),
            ("commission_type", "=", "commission"),
        ])
        self.assertAlmostEqual(orig_full.commission_amount, 15.0, places=2)

        self._create_and_post_credit_note(inv_full)
        self.assertEqual(orig_full.state, "cancelled_refund")
        refund_full = Commission.search([
            ("related_commission_id", "=", orig_full.id),
            ("commission_type", "=", "refund"),
        ])
        self.assertEqual(len(refund_full), 1)
        self.assertAlmostEqual(refund_full.commission_amount, -15.0, places=2)

    def test_06_security_isolation_and_bulk_finance_actions(self):
        """Salespeople see only their own commissions (read-only); Finance sees all and can approve/pay."""
        so_a = self._create_so(self.company_enabled, self.salesperson_a, price_unit=1000.0, qty=1.0, cost=500.0)
        self._deliver_so(so_a)
        inv_a = self._invoice_and_post(so_a)
        self._pay_invoice(inv_a, self.journal_cash)

        so_b = self._create_so(self.company_enabled, self.salesperson_b, price_unit=1000.0, qty=1.0, cost=500.0)
        self._deliver_so(so_b)
        inv_b = self._invoice_and_post(so_b)
        self._pay_invoice(inv_b, self.journal_cash)

        CommissionSu = self.env["corpdiam.sale.commission"].sudo()
        comm_a = CommissionSu.search([("sale_line_id", "=", so_a.order_line[0].id)])
        comm_b = CommissionSu.search([("sale_line_id", "=", so_b.order_line[0].id)])
        self.assertEqual(len(comm_a), 1)
        self.assertEqual(len(comm_b), 1)

        # Salesperson A isolation & read-only enforcement.
        visible_a = self.env["corpdiam.sale.commission"].with_user(self.salesperson_a).search([])
        self.assertIn(comm_a, visible_a)
        self.assertNotIn(comm_b, visible_a)

        with self.assertRaises(AccessError):
            comm_b.with_user(self.salesperson_a).read(["commission_amount"])

        with self.assertRaises(AccessError):
            comm_a.with_user(self.salesperson_a).action_approve()

        with self.assertRaises(AccessError):
            comm_a.with_user(self.salesperson_a).write({"state": "paid"})

        # Salesperson B isolation.
        visible_b = self.env["corpdiam.sale.commission"].with_user(self.salesperson_b).search([])
        self.assertIn(comm_b, visible_b)
        self.assertNotIn(comm_a, visible_b)

        # Finance user sees all in company_enabled and can bulk approve & mark paid.
        fin_comms = self.env["corpdiam.sale.commission"].with_user(self.finance_user).with_company(
            self.company_enabled
        ).search([])
        self.assertIn(comm_a, fin_comms)
        self.assertIn(comm_b, fin_comms)

        both = (comm_a | comm_b).with_user(self.finance_user).with_company(self.company_enabled)
        both.action_approve()
        self.assertEqual(comm_a.state, "approved")
        self.assertEqual(comm_b.state, "approved")

        both.action_mark_paid()
        self.assertEqual(comm_a.state, "paid")
        self.assertEqual(comm_b.state, "paid")

        # Views sanity check (all module views load cleanly in Odoo 19).
        views_res = self.env["corpdiam.sale.commission"].with_user(self.finance_user).get_views(
            [(False, "list"), (False, "form"), (False, "pivot"), (False, "search")]
        )
        self.assertIn("pivot", views_res["views"])
        self.assertIn("list", views_res["views"])
        self.assertIn("form", views_res["views"])
        self.env["corpdiam.commission.bracket"].with_user(self.finance_user).get_views(
            [(False, "list"), (False, "form"), (False, "search")]
        )
        self.env["corpdiam.bank.commission"].with_user(self.finance_user).get_views(
            [(False, "list"), (False, "form"), (False, "search")]
        )
        self.env["res.config.settings"].with_user(self.admin_user).get_views([(False, "form")])
        self.env["res.users"].with_user(self.admin_user).get_views([(False, "form")])
