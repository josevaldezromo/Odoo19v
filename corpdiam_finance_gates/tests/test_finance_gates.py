from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestCorpdiamFinanceGates(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin_user = cls.env.ref("base.user_admin")
        cls.company_enabled = cls._create_company(name="CorpDiam Enabled Test")
        cls.company_disabled = cls._create_company(name="Otra Empresa Disabled Test")
        cls.admin_user.write({
            "company_ids": [Command.link(cls.company_enabled.id), Command.link(cls.company_disabled.id)],
        })
        cls.company_data_enabled = cls.collect_company_accounting_data(cls.company_enabled)
        cls.company_data_disabled = cls.collect_company_accounting_data(cls.company_disabled)

        grp_user = cls.env.ref("corpdiam_finance_gates.group_finance_gates_user")
        grp_approver = cls.env.ref("corpdiam_finance_gates.group_finance_gates_approver")
        grp_sale = cls.env.ref("sales_team.group_sale_salesman")
        grp_purchase_user = cls.env.ref("purchase.group_purchase_user")
        grp_purchase_mgr = cls.env.ref("purchase.group_purchase_manager")
        grp_stock_user = cls.env.ref("stock.group_stock_user")
        grp_acct_inv = cls.env.ref("account.group_account_invoice")

        cls.salesperson = cls.env["res.users"].create({
            "name": "Vendedora Test",
            "login": "fg_salesperson_test",
            "email": "salesperson@example.com",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id, cls.company_disabled.id])],
            "group_ids": [Command.set([grp_user.id, grp_sale.id])],
        })
        cls.buyer = cls.env["res.users"].create({
            "name": "Comprador Test",
            "login": "fg_buyer_test",
            "email": "buyer@example.com",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id, cls.company_disabled.id])],
            "group_ids": [Command.set([grp_user.id, grp_purchase_user.id, grp_stock_user.id])],
        })
        cls.purchase_manager = cls.env["res.users"].create({
            "name": "Jefe Compras Test",
            "login": "fg_purch_mgr_test",
            "email": "purch_mgr@example.com",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id, cls.company_disabled.id])],
            "group_ids": [Command.set([grp_user.id, grp_purchase_mgr.id])],
        })
        cls.finance_approver = cls.env["res.users"].create({
            "name": "Aprobador Finanzas Test",
            "login": "fg_fin_approver_test",
            "email": "approver@example.com",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id])],
            "group_ids": [Command.set([grp_approver.id, grp_acct_inv.id])],
            "finance_gates_notify_payments": True,
        })
        cls.verifier_user = cls.env["res.users"].create({
            "name": "Verificadora Comprobantes Test",
            "login": "fg_verifier_test",
            "email": "verifier@example.com",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id])],
            "group_ids": [Command.set([grp_user.id, grp_acct_inv.id])],
            "finance_gates_verify_receipts": True,
        })

        cls.company_enabled.write({
            "finance_gates_enabled": True,
            "finance_gate_purchase_pct": 70.0,
            "finance_gate_delivery_stock_pct": 70.0,
            "finance_gate_delivery_purchased_pct": 100.0,
            "finance_gate_cost_tolerance_pct": 0.0,
            "finance_block_unapproved_po": True,
            "finance_block_unapproved_delivery": True,
            "finance_auto_approve_po": True,
            "finance_detect_po_cost_change": True,
            "finance_request_payment_receipt": True,
            "finance_notify_customer_payment": True,
            "finance_notify_applied_payment": True,
            "finance_notify_vendor_payment": True,
            "finance_notification_user_ids": [Command.set([cls.finance_approver.id])],
            "finance_purchase_user_ids": [Command.set([cls.buyer.id])],
            "finance_inventory_user_ids": [Command.set([cls.buyer.id])],
            "finance_receipt_verifier_user_ids": [Command.set([cls.verifier_user.id])],
            "finance_approval_approver_user_ids": [Command.set([cls.finance_approver.id])],
        })
        cls.company_enabled.action_ensure_finance_approval_categories()

        cls.customer = cls.env["res.partner"].create({
            "name": "Cliente Diamante",
            "email": "cliente@example.com",
        })
        cls.vendor = cls.env["res.partner"].create({
            "name": "Proveedor Diamante",
            "email": "proveedor@example.com",
        })

        cls.product_stock = cls.env["product.product"].create({
            "name": "Anillo en Stock",
            "type": "consu",
            "is_storable": True,
            "list_price": 1000.0,
            "standard_price": 400.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })
        cls.product_buy = cls.env["product.product"].create({
            "name": "Diamante Por Comprar",
            "type": "consu",
            "is_storable": True,
            "purchase_method": "purchase",
            "list_price": 1000.0,
            "standard_price": 500.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })

        # Load stock only for product_stock in company_enabled and company_disabled.
        for comp in (cls.company_enabled, cls.company_disabled):
            wh = cls.env["stock.warehouse"].sudo().search([("company_id", "=", comp.id)], limit=1)
            if wh:
                cls.env["stock.quant"].with_context(inventory_mode=True).sudo().create({
                    "product_id": cls.product_stock.id,
                    "location_id": wh.lot_stock_id.id,
                    "inventory_quantity": 10.0,
                }).action_apply_inventory()

    def _register_payment(self, invoice, amount, journal, user=None):
        ctx_env = self.env(user=user or self.admin_user)
        wizard = ctx_env["account.payment.register"].with_context(
            active_model="account.move",
            active_ids=invoice.ids,
        ).with_company(invoice.company_id).create({
            "amount": amount,
            "journal_id": journal.id,
        })
        return wizard._create_payments()

    def _create_and_post_so_invoice(self, so):
        inv = so.with_user(self.admin_user).with_company(so.company_id)._create_invoices()
        inv.with_user(self.admin_user).with_company(so.company_id).action_post()
        return inv

    def _approve_all_pending(self, requests):
        for req in requests:
            if req.request_status in ("new", "pending"):
                req.with_user(self.finance_approver).action_approve()

    def test_01_company_isolation_settings_and_user_roles(self):
        """Disabled companies default to False and remain completely unaffected."""
        admin_env = self.env(user=self.admin_user)
        new_company = admin_env["res.company"].create({"name": "Fresh Company Default"})
        self.assertFalse(new_company.finance_gates_enabled)
        self.assertFalse(self.company_disabled.finance_gates_enabled)

        # Settings wizard toggles company activation cleanly.
        self.admin_user.write({
            "company_ids": [Command.link(self.company_enabled.id), Command.link(self.company_disabled.id)],
        })
        settings = admin_env["res.config.settings"].with_company(self.company_disabled).create({
            "finance_gates_company_ids": [Command.set([self.company_enabled.id, self.company_disabled.id])],
        })
        settings.set_values()
        self.assertTrue(self.company_disabled.finance_gates_enabled)
        # Turn back off via settings.
        settings2 = admin_env["res.config.settings"].with_company(self.company_disabled).create({
            "finance_gates_company_ids": [Command.set([self.company_enabled.id])],
        })
        settings2.set_values()
        self.assertFalse(self.company_disabled.finance_gates_enabled)

        # Verify res.users role synchronization via group_ids.
        test_user = admin_env["res.users"].create({
            "name": "Usuario Rol Test",
            "login": "fg_role_sync_test",
            "company_id": self.company_enabled.id,
            "company_ids": [Command.set([self.company_enabled.id])],
            "finance_gates_role": "approver",
        })
        self.assertEqual(test_user.finance_gates_role, "approver")
        self.assertTrue(test_user.has_group("corpdiam_finance_gates.group_finance_gates_approver"))
        test_user.finance_gates_role = "none"
        self.assertFalse(test_user.has_group("corpdiam_finance_gates.group_finance_gates_user"))

        # Disabled company flow: payment, PO, and delivery must NOT be blocked or create gates.
        so_dis = self.env["sale.order"].with_user(self.salesperson).with_company(self.company_disabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_disabled.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so_dis.action_confirm()
        inv_dis = self._create_and_post_so_invoice(so_dis)
        pay_dis = self._register_payment(inv_dis, 1000.0, self.company_data_disabled["default_journal_bank"])
        self.assertFalse(pay_dis.finance_receipt_activity_created)
        self.assertFalse(pay_dis.finance_payment_notified)
        self.assertFalse(so_dis.finance_approval_request_ids)

        po_dis = self.env["purchase.order"].with_user(self.buyer).with_company(self.company_disabled).create({
            "partner_id": self.vendor.id,
            "company_id": self.company_disabled.id,
            "finance_origin_sale_order_id": so_dis.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_qty": 1.0,
                "price_unit": 500.0,
            })],
        })
        po_dis.button_confirm()
        self.assertEqual(po_dis.state, "purchase")

        picking_dis = so_dis.sudo().picking_ids[:1].with_user(self.buyer)
        picking_dis.move_ids.write({"quantity": 1.0, "picked": True})
        picking_dis.button_validate()
        self.assertEqual(picking_dis.state, "done")

    def test_02_receipt_activities_and_customer_payment_notifications(self):
        """Sections 5.6 & 8.5: receipt activities, verifier follower, % paid/remaining, customer mail."""
        so = self.env["sale.order"].with_company(self.company_enabled).with_user(self.salesperson).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.with_user(self.salesperson).action_confirm()
        inv = self._create_and_post_so_invoice(so)

        journal_cash = self.company_data_enabled["default_journal_cash"]
        pay1 = self._register_payment(inv, 700.0, journal_cash, user=self.finance_approver)

        # 5.6 activities and verifier follower.
        self.assertTrue(pay1.finance_receipt_activity_created)
        self.assertIn(self.verifier_user.partner_id, pay1.message_partner_ids)
        summaries = pay1.activity_ids.mapped("summary")
        self.assertIn("Anexar comprobante de pago", summaries)
        self.assertIn("Verificar comprobante de pago", summaries)

        # 8.5 fields and % progress.
        self.assertTrue(pay1.finance_payment_notified)
        self.assertEqual(pay1.finance_sale_order_ref, so.name)
        self.assertAlmostEqual(pay1.finance_paid_pct, 70.0, places=1)
        self.assertAlmostEqual(pay1.finance_remaining_pct, 30.0, places=1)
        self.assertAlmostEqual(pay1.finance_remaining_balance, 300.0, places=2)

        so_bodies = " ".join(so.message_ids.mapped("body"))
        self.assertIn("70.0%", so_bodies)
        self.assertIn("30.0%", so_bodies)

        # Customer + salesperson email/message generated by template.
        mail_msgs = pay1.message_ids.filtered(lambda m: self.customer in m.partner_ids)
        self.assertTrue(mail_msgs)
        self.assertIn(self.salesperson.partner_id, mail_msgs[0].partner_ids)

        # Second payment 30% -> 100%.
        pay2 = self._register_payment(inv, 300.0, journal_cash, user=self.finance_approver)
        self.assertAlmostEqual(pay2.finance_paid_pct, 30.0, places=1)
        self.assertAlmostEqual(pay2.finance_remaining_pct, 0.0, places=1)
        self.assertAlmostEqual(pay2.finance_remaining_balance, 0.0, places=2)
        self.assertAlmostEqual(so.finance_paid_pct, 100.0, places=1)

    def test_03_gates_70_purchase_and_100_delivery_purchased(self):
        """Section 8.6.1: 70% triggers purchase gate; 100% triggers delivery gate for purchased items."""
        so = self.env["sale.order"].with_user(self.salesperson).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()
        inv = self._create_and_post_so_invoice(so)
        journal = self.company_data_enabled["default_journal_cash"]

        # 50%: below 70% threshold -> zero gates.
        self._register_payment(inv, 500.0, journal, user=self.finance_approver)
        self.assertEqual(len(so.finance_approval_request_ids), 0)

        # +20% -> 70%: creates ONLY purchase gate ('compra').
        self._register_payment(inv, 200.0, journal, user=self.finance_approver)
        reqs = so.finance_approval_request_ids
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs.finance_gate_key, "compra")
        self.assertEqual(reqs.request_status, "pending")

        # +10% -> 80%: must NOT duplicate 'compra' and NOT yet create 'entrega-100'.
        self._register_payment(inv, 100.0, journal, user=self.finance_approver)
        self.assertEqual(len(so.finance_approval_request_ids), 1)

        # Approve purchase gate -> authorizes SO purchase.
        self._approve_all_pending(reqs)
        self.assertTrue(so.finance_purchase_authorized)
        self.assertFalse(so.finance_delivery_authorized)

        # +20% -> 100%: creates 'entrega-100' without duplicating 'compra'.
        self._register_payment(inv, 200.0, journal, user=self.finance_approver)
        reqs = so.finance_approval_request_ids
        self.assertEqual(len(reqs), 2)
        self.assertEqual(set(reqs.mapped("finance_gate_key")), {"compra", "entrega-100"})

        delivery_req = reqs.filtered(lambda r: r.finance_gate_key == "entrega-100")
        self._approve_all_pending(delivery_req)
        self.assertTrue(so.finance_delivery_authorized)

    def test_04_gates_70_delivery_stock_and_mixed_lines(self):
        """Section 8.6.1: in-stock items trigger delivery at 70%; mixed orders create both gates."""
        so = self.env["sale.order"].with_user(self.salesperson).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [
                Command.create({
                    "product_id": self.product_stock.id,
                    "product_uom_qty": 1.0,
                    "price_unit": 1000.0,
                }),
                Command.create({
                    "product_id": self.product_buy.id,
                    "product_uom_qty": 1.0,
                    "price_unit": 1000.0,
                }),
            ],
        })
        so.action_confirm()
        inv = self._create_and_post_so_invoice(so)
        journal = self.company_data_enabled["default_journal_cash"]

        # 70% of 2000 = 1400 -> creates 'compra' (for product_buy) AND 'entrega-stock' (for product_stock).
        self._register_payment(inv, 1400.0, journal, user=self.finance_approver)
        keys_at_70 = set(so.finance_approval_request_ids.mapped("finance_gate_key"))
        self.assertEqual(keys_at_70, {"compra", "entrega-stock"})

        # 100% -> adds 'entrega-100'.
        self._register_payment(inv, 600.0, journal, user=self.finance_approver)
        keys_at_100 = set(so.finance_approval_request_ids.mapped("finance_gate_key"))
        self.assertEqual(keys_at_100, {"compra", "entrega-stock", "entrega-100"})

    def test_05_po_blocking_auto_approval_and_configurable_strictness(self):
        """Section 8.6.2: PO block, 2-step auto-approval on Finance approval, non-strict warning, bypass."""
        so = self.env["sale.order"].with_user(self.salesperson).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()

        po = self.env["purchase.order"].with_user(self.buyer).with_company(self.company_enabled).create({
            "partner_id": self.vendor.id,
            "company_id": self.company_enabled.id,
            "user_id": self.buyer.id,
            "finance_origin_sale_order_id": so.id,
            "origin": so.name,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_qty": 1.0,
                "price_unit": 500.0,
            })],
        })

        # 1. One-step strict block raises UserError.
        with self.assertRaises(UserError):
            po.with_user(self.buyer).button_confirm()

        # 2. User with per-user bypass can confirm.
        self.buyer.sudo().finance_gates_bypass_po_block = True
        po_bypass = po.copy({"finance_origin_sale_order_id": so.id, "origin": so.name})
        po_bypass.with_user(self.buyer).button_confirm()
        self.assertEqual(po_bypass.state, "purchase")
        self.buyer.sudo().finance_gates_bypass_po_block = False

        # 3. Disabling strict block allows confirmation with chatter warning.
        self.company_enabled.sudo().finance_block_unapproved_po = False
        po_warn = po.copy({"finance_origin_sale_order_id": so.id, "origin": so.name})
        po_warn.with_user(self.buyer).button_confirm()
        self.assertEqual(po_warn.state, "purchase")
        self.assertIn("sin autorización previa de Finanzas", " ".join(po_warn.message_ids.mapped("body")))
        self.company_enabled.sudo().finance_block_unapproved_po = True

        # 4. Two-step approval: buyer sends PO to 'to approve', manager blocked from approving,
        #    then Finance approves 70% gate -> PO auto-approved automatically!
        self.company_enabled.sudo().write({
            "po_double_validation": "two_step",
            "po_double_validation_amount": 100.0,
        })
        po.with_user(self.buyer).button_confirm()
        self.assertEqual(po.state, "to approve")
        with self.assertRaises(UserError):
            po.with_user(self.purchase_manager).button_approve()

        inv = self._create_and_post_so_invoice(so)
        self._register_payment(inv, 700.0, self.company_data_enabled["default_journal_cash"], user=self.finance_approver)
        compra_req = so.finance_approval_request_ids.filtered(lambda r: r.finance_gate_key == "compra")
        self._approve_all_pending(compra_req)
        self.assertTrue(so.finance_purchase_authorized)
        self.assertEqual(po.state, "purchase")
        self.assertAlmostEqual(po.finance_approved_total, po.amount_total, places=2)

    def test_06_delivery_blocking_and_unlocking(self):
        """Section 8.6.2: Outgoing delivery blocked until Finance approves delivery or strictness off."""
        so = self.env["sale.order"].with_user(self.salesperson).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_stock.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()
        picking = so.sudo().picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")[:1].with_user(self.buyer)
        self.assertTrue(picking)
        self.assertFalse(picking.finance_delivery_authorized)
        picking.move_ids.write({"quantity": 1.0, "picked": True})

        # Strict blocking raises UserError.
        with self.assertRaises(UserError):
            picking.with_user(self.buyer).button_validate()

        # Non-strict mode allows validation with chatter warning.
        so_nonstrict = so.with_user(self.salesperson).copy()
        so_nonstrict.action_confirm()
        pk_nonstrict = so_nonstrict.sudo().picking_ids[:1].with_user(self.buyer)
        pk_nonstrict.move_ids.write({"quantity": 1.0, "picked": True})
        self.company_enabled.sudo().finance_block_unapproved_delivery = False
        pk_nonstrict.with_user(self.buyer).button_validate()
        self.assertEqual(pk_nonstrict.state, "done")
        self.company_enabled.sudo().finance_block_unapproved_delivery = True

        # Pay 70% for in-stock item -> Finance approves -> picking unlocked and validates!
        inv = self._create_and_post_so_invoice(so)
        self._register_payment(inv, 700.0, self.company_data_enabled["default_journal_cash"], user=self.finance_approver)
        deliv_req = so.finance_approval_request_ids.filtered(lambda r: r.finance_gate_key == "entrega-stock")
        self._approve_all_pending(deliv_req)
        self.assertTrue(so.finance_delivery_authorized)
        self.assertTrue(picking.finance_delivery_authorized)
        picking.with_user(self.buyer).button_validate()
        self.assertEqual(picking.state, "done")

    def test_07_po_cost_change_reapproval_and_refusal(self):
        """Section 8.6.3: Detect cost/line changes after confirmation, update pending, approve & refuse."""
        self.company_enabled.sudo().po_double_validation = "one_step"
        so = self.env["sale.order"].with_user(self.salesperson).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "finance_purchase_authorized": True,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()

        po = self.env["purchase.order"].with_user(self.buyer).with_company(self.company_enabled).create({
            "partner_id": self.vendor.id,
            "company_id": self.company_enabled.id,
            "user_id": self.buyer.id,
            "finance_origin_sale_order_id": so.id,
            "origin": so.name,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_qty": 1.0,
                "price_unit": 500.0,
            })],
        })
        po.with_user(self.buyer).button_confirm()
        self.assertEqual(po.state, "purchase")
        self.assertAlmostEqual(po.finance_approved_total, 500.0, places=2)

        # Increase price from 500 -> 650: creates re-approval request.
        po.order_line[0].write({"price_unit": 650.0})
        self.assertEqual(po.finance_reapproval_count, 1)
        reapp1 = po.finance_reapproval_ids[0]
        self.assertEqual(reapp1.request_status, "pending")
        self.assertIn("500.0", reapp1.reason)
        self.assertIn("650.0", reapp1.reason)

        # Modify quantity while pending -> updates existing pending request without duplicating.
        po.order_line[0].write({"product_qty": 2.0})
        self.assertEqual(po.finance_reapproval_count, 1)
        self.assertIn("1300.0", reapp1.name.replace(",", ""))

        # Approve re-approval -> updates finance_approved_total and snapshot.
        reapp1.with_user(self.finance_approver).action_approve()
        self.assertEqual(reapp1.request_status, "approved")
        self.assertAlmostEqual(po.finance_approved_total, 1300.0, places=2)

        # Tolerance test: 10% tolerance allows small increase without new request.
        self.company_enabled.sudo().finance_gate_cost_tolerance_pct = 10.0
        po.order_line[0].write({"price_unit": 670.0})  # 1340 vs 1300 (~3.1% < 10%)
        self.assertEqual(po.finance_reapproval_count, 1)

        # Exceed tolerance (back to 0%) -> creates 2nd re-approval; Finance refuses -> keeps old total!
        self.company_enabled.sudo().finance_gate_cost_tolerance_pct = 0.0
        po.order_line[0].write({"price_unit": 800.0})
        self.assertEqual(po.finance_reapproval_count, 2)
        reapp2 = po.finance_reapproval_ids.filtered(lambda r: r.request_status == "pending")
        reapp2.with_user(self.finance_approver).action_refuse()
        self.assertEqual(reapp2.request_status, "refused")
        self.assertAlmostEqual(po.finance_approved_total, 1300.0, places=2)
        self.assertIn("rechazó el cambio de costo", " ".join(po.message_ids.mapped("body")))

        # Adding a new line after confirmation also triggers re-approval.
        new_line = self.env["purchase.order.line"].with_user(self.buyer).create({
            "order_id": po.id,
            "product_id": self.product_stock.id,
            "product_qty": 1.0,
            "price_unit": 250.0,
        })
        self.assertEqual(po.finance_reapproval_count, 3)
        reapp3 = po.finance_reapproval_ids.filtered(lambda r: r.request_status == "pending")
        self.assertIn("Línea nueva", reapp3.reason)
        reapp3.with_user(self.finance_approver).action_approve()
        self.assertAlmostEqual(po.finance_approved_total, po.amount_total, places=2)

        # Swapping product on a confirmed line triggers re-approval too.
        new_line.with_user(self.buyer).write({"product_id": self.product_buy.id, "price_unit": 250.0})
        self.assertEqual(po.finance_reapproval_count, 4)
        reapp4 = po.finance_reapproval_ids.filtered(lambda r: r.request_status == "pending")
        self.assertIn("Producto:", reapp4.reason)

    def test_08_vendor_bill_payment_notification(self):
        """Section 8.5.1: Paying vendor bill notifies Buyer and Purchase group on PO with % paid/remaining."""
        self.company_enabled.sudo().po_double_validation = "one_step"
        po = self.env["purchase.order"].with_user(self.buyer).with_company(self.company_enabled).create({
            "partner_id": self.vendor.id,
            "company_id": self.company_enabled.id,
            "user_id": self.buyer.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        po.with_user(self.buyer).button_confirm()
        self.assertEqual(po.state, "purchase")

        bill_action = po.with_user(self.admin_user).with_company(self.company_enabled).action_create_invoice()
        bill = self.env["account.move"].with_user(self.admin_user).with_company(self.company_enabled).browse(bill_action["res_id"])
        bill.invoice_date = self.env.cr.now().date()
        bill.action_post()

        journal = self.company_data_enabled["default_journal_cash"]
        # Partial payment 40%
        self._register_payment(bill, 400.0, journal, user=self.finance_approver)
        bodies_40 = " ".join(po.message_ids.mapped("body"))
        self.assertIn("40.0%", bodies_40)
        self.assertIn("60.0%", bodies_40)

        # Final payment 60%
        self._register_payment(bill, 600.0, journal, user=self.finance_approver)
        bodies_100 = " ".join(po.message_ids.mapped("body"))
        self.assertIn("100.0%", bodies_100)
        self.assertIn("0.0%", bodies_100)

    def test_09_one_click_approvals_systray_and_discuss_alerts(self):
        """1-click approvals from Payment/Invoice/PO/Picking, live Systray payload, and ACL checks."""
        self.company_enabled.sudo().write({
            "finance_realtime_notifications_enabled": True,
            "finance_auto_authorize_on_payment": False,
            "po_double_validation": "two_step",
            "po_double_validation_amount": 100.0,
        })

        # Non-approver does NOT see Systray widget and cannot quick-approve.
        buyer_systray = self.env["approval.request"].with_user(self.buyer).with_company(
            self.company_enabled
        ).get_finance_gates_systray_data()
        self.assertFalse(buyer_systray["visible"])

        so = self.env["sale.order"].with_user(self.salesperson).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()

        po = self.env["purchase.order"].with_user(self.buyer).with_company(self.company_enabled).create({
            "partner_id": self.vendor.id,
            "company_id": self.company_enabled.id,
            "user_id": self.buyer.id,
            "finance_origin_sale_order_id": so.id,
            "origin": so.name,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_qty": 1.0,
                "price_unit": 500.0,
            })],
        })
        po.with_user(self.buyer).button_confirm()
        self.assertEqual(po.state, "to approve")

        inv = self._create_and_post_so_invoice(so)
        journal = self.company_data_enabled["default_journal_cash"]
        pay1 = self._register_payment(inv, 700.0, journal, user=self.finance_approver)

        # Systray sees the pending purchase gate for finance_approver.
        systray = self.env["approval.request"].with_user(self.finance_approver).with_company(
            self.company_enabled
        ).get_finance_gates_systray_data()
        self.assertTrue(systray["visible"])
        self.assertEqual(systray["count"], 1)
        self.assertEqual(systray["items"][0]["doc_name"], so.name)
        self.assertEqual(systray["items"][0]["gate_type"], "purchase")

        # Inbox Discuss notification with 1-click links was sent to finance_approver.
        inbox_msgs = self.env["mail.message"].sudo().search([
            ("model", "=", "sale.order"),
            ("res_id", "=", so.id),
            ("message_type", "=", "user_notification"),
        ])
        self.assertTrue(inbox_msgs)
        self.assertIn("/corpdiam_finance_gates/request/", inbox_msgs[0].body)

        # Non-approver cannot quick-approve from payment or SO.
        with self.assertRaises(AccessError):
            so.with_user(self.salesperson).action_finance_quick_approve_purchase()

        # Approve in 1 click directly from Payment!
        self.assertEqual(pay1.finance_pending_approval_count, 1)
        action = pay1.with_user(self.finance_approver).action_finance_quick_approve_from_payment()
        self.assertEqual(action["tag"], "display_notification")
        self.assertEqual(action["params"]["next"]["tag"], "soft_reload")
        self.assertTrue(so.finance_purchase_authorized)
        self.assertEqual(po.state, "purchase")

        # Cost change on PO -> quick approve directly from PO!
        po.order_line[0].write({"price_unit": 600.0})
        self.assertTrue(po.finance_reapproval_pending)
        po.with_user(self.finance_approver).action_finance_quick_approve_reapproval()
        self.assertFalse(po.finance_reapproval_pending)
        self.assertAlmostEqual(po.finance_approved_total, 600.0, places=2)

        # Pay remaining 30% -> approve delivery gate directly from Picking!
        self._register_payment(inv, 300.0, journal, user=self.finance_approver)
        self.assertEqual(inv.finance_pending_approval_count, 1)
        picking = so.sudo().picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")[:1]
        self.assertTrue(picking.finance_delivery_blocked_alert)
        picking.with_user(self.finance_approver).action_finance_quick_approve_delivery()
        self.assertTrue(picking.finance_delivery_authorized)
        self.assertFalse(picking.finance_delivery_blocked_alert)

    def test_10_auto_authorize_on_payment_mode(self):
        """Optional per-company auto-authorize mode liberates 70%/100% automatically while keeping cost re-approval manual."""
        self.company_enabled.sudo().write({
            "finance_auto_authorize_on_payment": True,
            "finance_auto_authorize_only_paid": False,
            "po_double_validation": "two_step",
            "po_double_validation_amount": 100.0,
        })

        so = self.env["sale.order"].with_user(self.salesperson).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()
        po = self.env["purchase.order"].with_user(self.buyer).with_company(self.company_enabled).create({
            "partner_id": self.vendor.id,
            "company_id": self.company_enabled.id,
            "user_id": self.buyer.id,
            "finance_origin_sale_order_id": so.id,
            "origin": so.name,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_qty": 1.0,
                "price_unit": 500.0,
            })],
        })
        po.with_user(self.buyer).button_confirm()
        self.assertEqual(po.state, "to approve")

        inv = self._create_and_post_so_invoice(so)
        journal = self.company_data_enabled["default_journal_cash"]

        # 70% payment -> automatically authorizes purchase AND approves waiting PO!
        self._register_payment(inv, 700.0, journal, user=self.finance_approver)
        self.assertTrue(so.finance_purchase_authorized)
        self.assertEqual(po.state, "purchase")
        compra_req = so.finance_approval_request_ids.filtered(lambda r: r.finance_gate_key == "compra")
        self.assertEqual(compra_req.request_status, "approved")

        # 100% payment -> automatically authorizes delivery AND unlocks picking!
        self._register_payment(inv, 300.0, journal, user=self.finance_approver)
        self.assertTrue(so.finance_delivery_authorized)
        picking = so.sudo().picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")[:1]
        self.assertTrue(picking.finance_delivery_authorized)

        # PO cost change STILL requires manual Finance review (never auto-authorized)!
        po.order_line[0].write({"price_unit": 700.0})
        self.assertTrue(po.finance_reapproval_pending)
        reapp = po.finance_reapproval_ids.filtered(lambda r: r.request_status == "pending")
        self.assertEqual(len(reapp), 1)

    def test_16_delivery_exception_wizard_single_picking_partial(self):
        """Warehouse requests single-picking exception; approving unlocks ONLY that partial picking."""
        so = self.env["sale.order"].with_company(self.company_enabled).with_user(self.salesperson).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_stock.id,
                "product_uom_qty": 2.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()
        picking = so.sudo().picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")[:1]
        self.assertTrue(picking.finance_delivery_blocked_alert)
        self.assertFalse(picking.finance_has_pending_approval)

        # Trying to validate without approval raises actionable UserError.
        picking.with_user(self.buyer).move_ids.write({"quantity": 1.0, "picked": True})
        with self.assertRaises(UserError):
            picking.with_user(self.buyer).button_validate()

        # Warehouse opens exception wizard for single picking only.
        wiz_action = picking.with_user(self.buyer).action_open_finance_exception_wizard()
        wiz = self.env["corpdiam.finance.exception.wizard"].with_user(self.buyer).with_context(
            wiz_action["context"]
        ).create({
            "reason": "Entrega parcial de la primera pieza ya pagada",
        })
        wiz.action_submit_exception()

        picking.invalidate_recordset()
        self.assertTrue(picking.finance_has_pending_approval)
        req = picking.finance_pending_approval_id
        self.assertEqual(req.finance_picking_id, picking)
        self.assertEqual(req.request_status, "pending")

        # Systray shows this pending picking exception to Finance approver.
        systray = self.env["approval.request"].with_user(self.finance_approver).with_company(
            self.company_enabled
        ).get_finance_gates_systray_data()
        self.assertIn(req.id, [i["id"] for i in systray["items"]])

        # Finance approves in 1 click -> unlocks ONLY this picking, NOT the full SO!
        req.with_user(self.finance_approver).action_finance_quick_approve()
        self.assertTrue(picking.finance_delivery_authorized)
        self.assertFalse(so.finance_delivery_authorized)

        # Validate partial picking (1 of 2) with backorder -> succeeds, and new backorder stays blocked!
        res = picking.with_user(self.buyer).with_context(skip_backorder=False).button_validate()
        if isinstance(res, dict) and res.get("res_model") == "stock.backorder.confirmation":
            bo_wiz = self.env["stock.backorder.confirmation"].with_user(self.buyer).with_context(
                res.get("context", {})
            ).create({"pick_ids": [Command.set(picking.ids)]})
            bo_wiz.process()
        self.assertEqual(picking.state, "done")
        backorder = so.sudo().picking_ids.filtered(lambda p: p.id != picking.id and p.state != "cancel")[:1]
        if backorder:
            self.assertFalse(backorder.finance_delivery_authorized)
            self.assertTrue(backorder.finance_delivery_blocked_alert)

    def test_17_partner_credit_exempt_bypasses_gates(self):
        """Credit/trusted customer marked exempt bypasses purchase and delivery blocks automatically."""
        vip = self.env["res.partner"].create({
            "name": "Cliente Crédito Autorizado",
            "email": "vip@example.com",
            "finance_gates_exempt": True,
            "finance_gates_exempt_note": "Línea de crédito 30 días autorizada por Dirección",
        })
        so = self.env["sale.order"].with_company(self.company_enabled).with_user(self.salesperson).create({
            "partner_id": vip.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_stock.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()
        self.assertTrue(so.finance_purchase_authorized)
        self.assertTrue(so.finance_delivery_authorized)

        picking = so.sudo().picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")[:1]
        self.assertTrue(picking.finance_delivery_authorized)
        self.assertFalse(picking.finance_delivery_blocked_alert)
        picking.with_user(self.buyer).move_ids.write({"quantity": 1.0, "picked": True})
        picking.with_user(self.buyer).button_validate()
        self.assertEqual(picking.state, "done")

    def test_18_systray_blocked_documents_and_release(self):
        """Blocked transfers without a formal approval request appear in Systray 'Frenados' and release in 1 click."""
        so = self.env["sale.order"].with_company(self.company_enabled).with_user(self.salesperson).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_stock.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()
        picking = so.sudo().picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")[:1]

        systray = self.env["approval.request"].with_user(self.finance_approver).with_company(
            self.company_enabled
        ).get_finance_gates_systray_data()
        blocked_keys = [b["key"] for b in systray["blocked_items"]]
        self.assertIn(f"stock.picking:{picking.id}", blocked_keys)

        # Finance releases the blocked transfer in 1 click directly from Systray.
        self.env["approval.request"].with_user(self.finance_approver).action_systray_release_blocked(
            "stock.picking", picking.id
        )
        self.assertTrue(picking.finance_delivery_authorized)

        systray_after = self.env["approval.request"].with_user(self.finance_approver).with_company(
            self.company_enabled
        ).get_finance_gates_systray_data()
        self.assertNotIn(f"stock.picking:{picking.id}", [b["key"] for b in systray_after["blocked_items"]])

    def test_19_purchase_exception_wizard_and_remind(self):
        """Buyer can request a purchase exception from PO without duplicating requests on remind."""
        so = self.env["sale.order"].with_company(self.company_enabled).with_user(self.salesperson).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson.id,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_uom_qty": 1.0,
                "price_unit": 1000.0,
            })],
        })
        so.action_confirm()
        po = self.env["purchase.order"].with_user(self.buyer).with_company(self.company_enabled).create({
            "partner_id": self.vendor.id,
            "company_id": self.company_enabled.id,
            "user_id": self.buyer.id,
            "finance_origin_sale_order_id": so.id,
            "origin": so.name,
            "order_line": [Command.create({
                "product_id": self.product_buy.id,
                "product_qty": 1.0,
                "price_unit": 500.0,
            })],
        })
        self.assertFalse(po.finance_missing_has_pending_approval)

        wiz_action = po.with_user(self.buyer).action_open_finance_purchase_exception_wizard()
        wiz = self.env["corpdiam.finance.exception.wizard"].with_user(self.buyer).with_context(
            wiz_action["context"]
        ).create({
            "reason": "Proveedor requiere apartar diamante hoy; anticipo en transferencia",
        })
        wiz.action_submit_exception()
        po.invalidate_recordset()
        self.assertTrue(po.finance_missing_has_pending_approval)

        # Submitting again or reminding must NOT create a duplicate approval request.
        po.with_user(self.buyer).action_finance_remind_purchase_approvers()
        reqs = so.finance_approval_request_ids.filtered(
            lambda r: r.finance_gate_type == "purchase" and r.request_status == "pending"
        )
        self.assertEqual(len(reqs), 1)

        # Approving unlocks purchase authorization cleanly.
        reqs.with_user(self.finance_approver).action_finance_quick_approve()
        self.assertTrue(so.finance_purchase_authorized)
        self.assertTrue(po.finance_purchase_authorized_ok)
