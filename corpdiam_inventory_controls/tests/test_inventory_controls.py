import base64
from datetime import timedelta

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged


@tagged("post_install", "-at_install")
class TestCorpdiamInventoryControls(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin_user = cls.env.ref("base.user_admin")
        cls.company_enabled = cls._create_company(name="CorpDiam Inventario Activo")
        cls.company_disabled = cls._create_company(name="CorpDiam Inventario Inactivo")

        cls.admin_user.write({
            "company_ids": [
                Command.link(cls.company_enabled.id),
                Command.link(cls.company_disabled.id),
            ],
        })
        cls.company_data_enabled = cls.collect_company_accounting_data(cls.company_enabled)
        cls.company_data_disabled = cls.collect_company_accounting_data(cls.company_disabled)

        grp_ic_user = cls.env.ref("corpdiam_inventory_controls.group_inventory_controls_user")
        grp_ic_mgr = cls.env.ref("corpdiam_inventory_controls.group_inventory_controls_manager")
        grp_stock_user = cls.env.ref("stock.group_stock_user")
        grp_lot = cls.env.ref("stock.group_production_lot")
        grp_owner = cls.env.ref("stock.group_tracking_owner")
        grp_sale = cls.env.ref("sales_team.group_sale_salesman")
        grp_acct_inv = cls.env.ref("account.group_account_invoice")

        cls.warehouse_operator = cls.env["res.users"].create({
            "name": "Operador Inventario Test",
            "login": "ic_operator_test",
            "email": "ic_operator@example.com",
            "notification_type": "inbox",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id, cls.company_disabled.id])],
            "group_ids": [
                Command.set([
                    grp_ic_user.id,
                    grp_stock_user.id,
                    grp_lot.id,
                    grp_owner.id,
                    grp_sale.id,
                ])
            ],
        })
        cls.consignment_buyer = cls.env["res.users"].create({
            "name": "Responsable Consignación Compras",
            "login": "ic_buyer_test",
            "email": "ic_buyer@example.com",
            "notification_type": "inbox",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id])],
            "group_ids": [Command.set([grp_ic_mgr.id, grp_stock_user.id, grp_lot.id, grp_owner.id])],
        })
        cls.neg_alert_user = cls.env["res.users"].create({
            "name": "Alerta Stock Negativo Test",
            "login": "ic_neg_alert_test",
            "email": "ic_neg_alert@example.com",
            "notification_type": "email",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id])],
            "group_ids": [Command.set([grp_ic_user.id, grp_stock_user.id])],
        })
        cls.other_company_user = cls.env["res.users"].create({
            "name": "Usuario Otra Empresa Test",
            "login": "ic_other_co_test",
            "email": "ic_other@example.com",
            "notification_type": "inbox",
            "company_id": cls.company_disabled.id,
            "company_ids": [Command.set([cls.company_disabled.id])],
            "group_ids": [Command.set([grp_ic_mgr.id, grp_stock_user.id, grp_acct_inv.id])],
        })
        cls.notify_group = cls.env["res.groups"].sudo().create({
            "name": "Grupo Notificación Stock Negativo Test",
            "user_ids": [Command.set([cls.neg_alert_user.id])],
        })

        cls.company_enabled.write({
            "inventory_controls_enabled": True,
            "inventory_delivery_controls_enabled": True,
            "inventory_consignment_enabled": True,
            "inventory_consignment_default_days": 30,
            "inventory_consignment_warning_days": 7,
            "inventory_negative_stock_alert": True,
            "inventory_consignment_notify_user_ids": [Command.set([cls.consignment_buyer.id])],
            "inventory_negative_stock_notify_group_ids": [Command.set([cls.notify_group.id])],
            "inventory_negative_stock_notify_user_ids": [Command.set([cls.warehouse_operator.id])],
        })

        cls.customer = cls.env["res.partner"].create({
            "name": "Cliente Joyería Test",
            "email": "cliente_ic@example.com",
        })
        cls.vendor = cls.env["res.partner"].create({
            "name": "Proveedor Consignante Test",
            "email": "proveedor_ic@example.com",
        })

        cls.product_diamond = cls.env["product.product"].create({
            "name": "Diamante Certificado Test",
            "type": "consu",
            "is_storable": True,
            "tracking": "serial",
            "list_price": 2000.0,
            "standard_price": 1000.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })
        cls.product_standard = cls.env["product.product"].create({
            "name": "Argolla Lisa Oro Test",
            "type": "consu",
            "is_storable": True,
            "tracking": "none",
            "list_price": 500.0,
            "standard_price": 200.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })

        cls.wh_enabled = cls.env["stock.warehouse"].sudo().search(
            [("company_id", "=", cls.company_enabled.id)], limit=1
        )
        cls.wh_disabled = cls.env["stock.warehouse"].sudo().search(
            [("company_id", "=", cls.company_disabled.id)], limit=1
        )
        cls.supplier_loc = cls.env.ref("stock.stock_location_suppliers")
        cls.customer_loc = cls.env.ref("stock.stock_location_customers")

    def _create_so_with_product(self, company, product, qty=1.0, price=1000.0):
        so = self.env["sale.order"].with_company(company).with_user(self.admin_user).create({
            "partner_id": self.customer.id,
            "company_id": company.id,
            "order_line": [
                Command.create({
                    "product_id": product.id,
                    "product_uom_qty": qty,
                    "price_unit": price,
                })
            ],
        })
        so.action_confirm()
        return so

    def _create_and_post_invoice(self, so):
        inv = so.with_company(so.company_id).with_user(self.admin_user)._create_invoices()
        inv.with_company(so.company_id).with_user(self.admin_user).action_post()
        return inv

    def _register_payment(self, invoice, amount, journal):
        wizard = self.env["account.payment.register"].with_user(self.admin_user).with_company(
            invoice.company_id
        ).with_context(
            active_model="account.move",
            active_ids=invoice.ids,
        ).create({
            "amount": amount,
            "journal_id": journal.id,
        })
        return wizard._create_payments()

    def _receive_serial_lot(self, company, warehouse, lot_name, owner=False, consignment_days=0, scheduled_date=None):
        vals = {
            "picking_type_id": warehouse.in_type_id.id,
            "partner_id": (owner or self.vendor).id,
            "owner_id": owner.id if owner else False,
            "location_id": self.supplier_loc.id,
            "location_dest_id": warehouse.lot_stock_id.id,
            "company_id": company.id,
            "consignment_days": consignment_days,
        }
        if scheduled_date:
            vals["scheduled_date"] = scheduled_date
        picking = self.env["stock.picking"].with_company(company).with_user(self.warehouse_operator).create(vals)
        self.env["stock.move"].with_company(company).with_user(self.warehouse_operator).create({
            "product_id": self.product_diamond.id,
            "product_uom_qty": 1.0,
            "product_uom": self.product_diamond.uom_id.id,
            "picking_id": picking.id,
            "location_id": self.supplier_loc.id,
            "location_dest_id": warehouse.lot_stock_id.id,
            "company_id": company.id,
        })
        picking.action_confirm()
        if picking.move_line_ids:
            picking.move_line_ids.write({
                "lot_name": lot_name,
                "quantity": 1.0,
                "picked": True,
                "owner_id": owner.id if owner else False,
            })
        else:
            self.env["stock.move.line"].with_company(company).create({
                "move_id": picking.move_ids[0].id,
                "picking_id": picking.id,
                "product_id": self.product_diamond.id,
                "product_uom_id": self.product_diamond.uom_id.id,
                "location_id": self.supplier_loc.id,
                "location_dest_id": warehouse.lot_stock_id.id,
                "lot_name": lot_name,
                "quantity": 1.0,
                "picked": True,
                "owner_id": owner.id if owner else False,
                "company_id": company.id,
            })
        picking.with_user(self.warehouse_operator).button_validate()
        return picking, picking.move_line_ids.mapped("lot_id")

    def test_01_company_isolation_settings_cron_and_roles(self):
        """Defaults, res.config.settings company toggle, cron activation, constraints, and security roles."""
        fresh_company = self.env["res.company"].create({"name": "Fresh Default Off"})
        self.assertFalse(fresh_company.inventory_controls_enabled)
        self.assertEqual(fresh_company.inventory_consignment_default_days, 30)
        self.assertEqual(fresh_company.inventory_consignment_warning_days, 7)
        self.assertFalse(self.company_disabled.inventory_controls_enabled)

        cron = self.env.ref("corpdiam_inventory_controls.ir_cron_consignment_expiry_alerts")
        self.assertTrue(cron.active)

        # Turning off all companies must deactivate the daily cron automatically.
        settings_off = self.env["res.config.settings"].with_user(self.admin_user).with_company(
            self.company_enabled
        ).create({
            "inventory_controls_company_ids": [Command.clear()],
        })
        settings_off.set_values()
        self.assertFalse(self.company_enabled.inventory_controls_enabled)
        self.assertFalse(cron.active)

        # Re-enabling via settings turns the company and cron back on.
        settings_on = self.env["res.config.settings"].with_user(self.admin_user).with_company(
            self.company_enabled
        ).create({
            "inventory_controls_company_ids": [Command.set([self.company_enabled.id])],
        })
        settings_on.set_values()
        self.assertTrue(self.company_enabled.inventory_controls_enabled)
        self.assertTrue(cron.active)

        # Validation constraints.
        with self.assertRaises(ValidationError):
            self.company_disabled.write({"inventory_consignment_default_days": 0})
        with self.assertRaises(ValidationError):
            self.company_disabled.write({"inventory_consignment_warning_days": -1})

        # User role sync and base.group_system inheritance.
        self.assertTrue(self.admin_user.has_group("corpdiam_inventory_controls.group_inventory_controls_manager"))
        role_user = self.env["res.users"].create({
            "name": "Rol Inventario Sync Test",
            "login": "ic_role_sync_test",
            "company_id": self.company_enabled.id,
            "company_ids": [Command.set([self.company_enabled.id])],
            "inventory_controls_role": "user",
        })
        self.assertTrue(role_user.has_group("corpdiam_inventory_controls.group_inventory_controls_user"))
        self.assertFalse(role_user.has_group("corpdiam_inventory_controls.group_inventory_controls_manager"))
        role_user.inventory_controls_role = "manager"
        self.assertTrue(role_user.has_group("corpdiam_inventory_controls.group_inventory_controls_manager"))
        role_user.inventory_controls_role = "none"
        self.assertFalse(role_user.has_group("corpdiam_inventory_controls.group_inventory_controls_user"))

        # Disabled company remains completely unaffected across all flows.
        _, lot_dis = self._receive_serial_lot(
            self.company_disabled, self.wh_disabled, "GIA-DIS-001", owner=self.vendor
        )
        self.assertFalse(lot_dis.is_consignment)
        self.assertFalse(lot_dis.consignment_state)

        so_dis = self._create_so_with_product(self.company_disabled, self.product_standard, qty=1.0, price=500.0)
        picking_dis = so_dis.picking_ids[:1]
        picking_dis.move_ids.write({"quantity": 1.0, "picked": True})
        picking_dis.button_validate()
        self.assertEqual(picking_dis.state, "done")
        self.assertEqual(picking_dis.shipping_delivery_state, "pending")

    def test_02_outgoing_delivery_appointment_and_parcel_with_consignment_sale(self):
        """Section 5.5.2 & A.26: certificate check, appointment settlement vs parcel tracking/cost, and consignment sold."""
        # Receive two consignment serial diamonds in enabled company.
        _, lot_appt = self._receive_serial_lot(
            self.company_enabled, self.wh_enabled, "GIA-APPT-001", owner=self.vendor
        )
        _, lot_parcel = self._receive_serial_lot(
            self.company_enabled, self.wh_enabled, "GIA-PARCEL-001", owner=self.vendor
        )
        self.assertTrue(lot_appt.is_consignment)
        self.assertEqual(lot_appt.consignment_state, "active")

        # --- Case A: Appointment delivery (blocked until certificate verified + 100% paid) ---
        so_appt = self._create_so_with_product(self.company_enabled, self.product_diamond, qty=1.0, price=2000.0)
        pk_appt = so_appt.picking_ids[:1]
        pk_appt.action_assign()
        pk_appt.move_line_ids.write({"lot_id": lot_appt.id, "quantity": 1.0, "picked": True})

        # Missing certificate verification.
        pk_appt.write({"certificate_verified": False, "is_appointment_delivery": True})
        with self.assertRaises(UserError):
            pk_appt.with_user(self.warehouse_operator).button_validate()

        # Certificate verified, but no invoice / 0% paid.
        pk_appt.write({"certificate_verified": True})
        with self.assertRaises(UserError):
            pk_appt.with_user(self.warehouse_operator).button_validate()

        # Invoice posted and partially paid (50%) -> still blocked.
        inv_appt = self._create_and_post_invoice(so_appt)
        journal_bank = self.company_data_enabled["default_journal_bank"]
        self._register_payment(inv_appt, 1000.0, journal_bank)
        with self.assertRaises(UserError):
            pk_appt.with_user(self.warehouse_operator).button_validate()

        # Remaining 50% paid (100% settled) -> validates successfully!
        self._register_payment(inv_appt, 1000.0, journal_bank)
        pk_appt.with_user(self.warehouse_operator).button_validate()
        self.assertEqual(pk_appt.state, "done")
        self.assertEqual(pk_appt.shipping_delivery_state, "delivered")
        self.assertIn("Entrega en cita liberada", " ".join(so_appt.message_ids.mapped("body")))
        self.assertFalse(lot_appt.is_consignment)
        self.assertEqual(lot_appt.consignment_state, "sold")
        self.assertIn("Liquidar al proveedor", " ".join(lot_appt.message_ids.mapped("body")))

        # --- Case B: Parcel delivery (requires certificate + tracking + real cost) ---
        so_parcel = self._create_so_with_product(self.company_enabled, self.product_diamond, qty=1.0, price=2000.0)
        pk_parcel = so_parcel.picking_ids[:1]
        pk_parcel.action_assign()
        pk_parcel.move_line_ids.write({"lot_id": lot_parcel.id, "quantity": 1.0, "picked": True})
        pk_parcel.write({"certificate_verified": True, "is_appointment_delivery": False})

        # Blocked without tracking and cost.
        with self.assertRaises(UserError):
            pk_parcel.with_user(self.warehouse_operator).button_validate()

        # Blocked with tracking only (cost = 0).
        pk_parcel.write({"shipping_tracking_number": "DHL-778899", "shipping_real_cost": 0.0})
        with self.assertRaises(UserError):
            pk_parcel.with_user(self.warehouse_operator).button_validate()

        # With tracking and cost > 0 -> succeeds!
        pk_parcel.write({"shipping_real_cost": 450.0})
        pk_parcel.with_user(self.warehouse_operator).button_validate()
        self.assertEqual(pk_parcel.state, "done")
        self.assertEqual(pk_parcel.shipping_delivery_state, "delivered")
        so_bodies = " ".join(so_parcel.message_ids.mapped("body"))
        self.assertIn("DHL-778899", so_bodies)
        self.assertIn("450.0", so_bodies)
        self.assertFalse(lot_parcel.is_consignment)
        self.assertEqual(lot_parcel.consignment_state, "sold")

    def test_03_consignment_receipt_cron_and_extension(self):
        """Section 5.5.3, A.23 & A.24: receipt, daily cron expiring/expired, no hardcoded emails, and extension."""
        today = fields.Date.context_today(self.company_enabled)

        # Receipt with default 30 days -> active (Vigente).
        _, lot_long = self._receive_serial_lot(
            self.company_enabled, self.wh_enabled, "GIA-CONS-30D", owner=self.vendor
        )
        self.assertTrue(lot_long.is_consignment)
        self.assertEqual(lot_long.consignment_partner_id, self.vendor)
        self.assertEqual(lot_long.consignment_state, "active")
        self.assertEqual(lot_long.consignment_expiry_date, lot_long.consignment_received_date + timedelta(days=30))

        # Receipt with <= warning_days (5 <= 7) -> expiring (Por vencer).
        _, lot_short = self._receive_serial_lot(
            self.company_enabled, self.wh_enabled, "GIA-CONS-5D", owner=self.vendor, consignment_days=5
        )
        self.assertTrue(lot_short.is_consignment)
        self.assertEqual(lot_short.consignment_state, "expiring")

        # Receipt WITHOUT owner -> NOT consignment.
        _, lot_owned = self._receive_serial_lot(
            self.company_enabled, self.wh_enabled, "GIA-OWNED-01", owner=False
        )
        self.assertFalse(lot_owned.is_consignment)
        self.assertFalse(lot_owned.consignment_state)

        # Simulate lot_long approaching expiry (today + 4 days <= 7 days) and run daily cron.
        lot_long.with_context(skip_corpdiam_consignment_extension=True).write({
            "consignment_expiry_date": today + timedelta(days=4),
        })
        lot_expired_target = self.env["stock.lot"].create({
            "name": "GIA-CONS-EXP",
            "product_id": self.product_diamond.id,
            "is_consignment": True,
            "consignment_partner_id": self.vendor.id,
            "consignment_company_id": self.company_enabled.id,
            "consignment_received_date": today - timedelta(days=35),
            "consignment_expiry_date": today - timedelta(days=2),
            "consignment_state": "expiring",
        })

        updated = self.env["stock.lot"]._cron_consignment_expiry_alerts()
        self.assertGreaterEqual(updated, 2)
        self.assertEqual(lot_long.consignment_state, "expiring")
        self.assertEqual(lot_expired_target.consignment_state, "expired")

        # Verify configured recipient notified and disabled-company user NOT notified.
        expiring_msgs = lot_long.message_ids.filtered(lambda m: "por vencer" in (m.body or "").lower())
        self.assertTrue(expiring_msgs)
        self.assertIn(self.consignment_buyer.partner_id, expiring_msgs[0].partner_ids)
        self.assertNotIn(self.other_company_user.partner_id, expiring_msgs[0].partner_ids)

        expired_msgs = lot_expired_target.message_ids.filtered(lambda m: "vencida" in (m.body or "").lower())
        self.assertTrue(expired_msgs)
        self.assertIn(self.consignment_buyer.partner_id, expired_msgs[0].partner_ids)

        # Re-running cron immediately does not duplicate alerts for unchanged states.
        msg_count_before = len(lot_long.message_ids)
        self.env["stock.lot"]._cron_consignment_expiry_alerts()
        self.assertEqual(len(lot_long.message_ids), msg_count_before)

        # Extending expiry date to future on both expiring and expired lots returns them to 'active' (Vigente).
        lot_long.with_user(self.warehouse_operator).write({
            "consignment_expiry_date": today + timedelta(days=25),
        })
        self.assertEqual(lot_long.consignment_state, "active")
        self.assertIn("Consignación extendida", " ".join(lot_long.message_ids.mapped("body")))

        # Moving an expired lot to another past date must NOT reactivate it.
        lot_expired_target.with_user(self.warehouse_operator).write({
            "consignment_expiry_date": today - timedelta(days=1),
        })
        self.assertEqual(lot_expired_target.consignment_state, "expired")

        # Extending the expired lot into the future DOES reactivate it to 'active'.
        lot_expired_target.with_user(self.warehouse_operator).write({
            "consignment_expiry_date": today + timedelta(days=20),
        })
        self.assertEqual(lot_expired_target.consignment_state, "active")
        self.assertIn("Consignación extendida", " ".join(lot_expired_target.message_ids.mapped("body")))

    def test_04_consignment_supplier_return_with_evidence_and_tracking(self):
        """Section 5.5.3 & A.25: supplier return requires reason, attachment evidence, tracking, and cost."""
        _, lot_cons = self._receive_serial_lot(
            self.company_enabled, self.wh_enabled, "GIA-RET-001", owner=self.vendor
        )
        _, lot_owned = self._receive_serial_lot(
            self.company_enabled, self.wh_enabled, "GIA-RET-OWNED", owner=False
        )

        # Consignment supplier return transfer.
        return_type = self.wh_enabled.in_type_id.return_picking_type_id or self.wh_enabled.out_type_id
        pk_ret = self.env["stock.picking"].with_company(self.company_enabled).with_user(
            self.warehouse_operator
        ).create({
            "picking_type_id": return_type.id,
            "partner_id": self.vendor.id,
            "location_id": self.wh_enabled.lot_stock_id.id,
            "location_dest_id": self.supplier_loc.id,
            "company_id": self.company_enabled.id,
        })
        self.env["stock.move"].with_company(self.company_enabled).with_user(self.warehouse_operator).create({
            "product_id": self.product_diamond.id,
            "product_uom_qty": 1.0,
            "product_uom": self.product_diamond.uom_id.id,
            "picking_id": pk_ret.id,
            "location_id": self.wh_enabled.lot_stock_id.id,
            "location_dest_id": self.supplier_loc.id,
            "company_id": self.company_enabled.id,
        })
        pk_ret.action_confirm()
        pk_ret.action_assign()
        pk_ret.move_line_ids.write({"lot_id": lot_cons.id, "quantity": 1.0, "picked": True})

        # 1. Blocked without reason.
        with self.assertRaises(UserError):
            pk_ret.with_user(self.warehouse_operator).button_validate()

        # 2. Blocked without attachment evidence.
        pk_ret.write({"consignment_return_reason": "not_sold"})
        with self.assertRaises(UserError):
            pk_ret.with_user(self.warehouse_operator).button_validate()

        # 3. Blocked without tracking and cost even with attachment.
        self.env["ir.attachment"].sudo().create({
            "name": "acuse_devolucion.pdf",
            "datas": base64.b64encode(b"PDF-EVIDENCIA-TEST"),
            "res_model": "stock.picking",
            "res_id": pk_ret.id,
            "company_id": self.company_enabled.id,
        })
        with self.assertRaises(UserError):
            pk_ret.with_user(self.warehouse_operator).button_validate()

        # 4. Complete return succeeds and marks lot Devuelta + is_consignment=False.
        pk_ret.write({"shipping_tracking_number": "FEDEX-RET-991", "shipping_real_cost": 280.0})
        pk_ret.with_user(self.warehouse_operator).button_validate()
        self.assertEqual(pk_ret.state, "done")
        self.assertFalse(lot_cons.is_consignment)
        self.assertEqual(lot_cons.consignment_state, "returned")
        self.assertIn("FEDEX-RET-991", " ".join(lot_cons.message_ids.mapped("body")))
        self.assertIn("Devolución de consignación cerrada", " ".join(pk_ret.message_ids.mapped("body")))

        # Non-consignment lot returned to supplier is NOT blocked by consignment gates.
        pk_ret_owned = self.env["stock.picking"].with_company(self.company_enabled).with_user(
            self.warehouse_operator
        ).create({
            "picking_type_id": return_type.id,
            "partner_id": self.vendor.id,
            "location_id": self.wh_enabled.lot_stock_id.id,
            "location_dest_id": self.supplier_loc.id,
            "company_id": self.company_enabled.id,
        })
        self.env["stock.move"].with_company(self.company_enabled).with_user(self.warehouse_operator).create({
            "product_id": self.product_diamond.id,
            "product_uom_qty": 1.0,
            "product_uom": self.product_diamond.uom_id.id,
            "picking_id": pk_ret_owned.id,
            "location_id": self.wh_enabled.lot_stock_id.id,
            "location_dest_id": self.supplier_loc.id,
            "company_id": self.company_enabled.id,
        })
        pk_ret_owned.action_confirm()
        pk_ret_owned.action_assign()
        pk_ret_owned.move_line_ids.write({"lot_id": lot_owned.id, "quantity": 1.0, "picked": True})
        pk_ret_owned.with_user(self.warehouse_operator).button_validate()
        self.assertEqual(pk_ret_owned.state, "done")

    def test_05_negative_stock_alert(self):
        """Section 5.5.4: notify configured users/groups and send template mail when internal active stock < 0."""
        Quant = self.env["stock.quant"].sudo()
        Mail = self.env["mail.mail"].sudo()

        # Load positive stock = 1.0 -> no alert.
        Quant.with_context(inventory_mode=True).create({
            "product_id": self.product_standard.id,
            "location_id": self.wh_enabled.lot_stock_id.id,
            "inventory_quantity": 1.0,
        }).action_apply_inventory()

        quant = Quant.search([
            ("product_id", "=", self.product_standard.id),
            ("location_id", "=", self.wh_enabled.lot_stock_id.id),
        ], limit=1)
        self.assertEqual(quant.quantity, 1.0)
        self.assertFalse(Mail.search([("model", "=", "stock.quant"), ("res_id", "=", quant.id)]))

        # Cross from >= 0 (1.0) to < 0 (-1.0) -> triggers 1 template mail + 1 chatter notification.
        Quant._update_available_quantity(self.product_standard, self.wh_enabled.lot_stock_id, -2.0)
        self.assertEqual(quant.quantity, -1.0)

        mails = Mail.search([("model", "=", "stock.quant"), ("res_id", "=", quant.id)])
        self.assertEqual(len(mails), 1)
        self.assertIn(self.neg_alert_user.partner_id, mails.recipient_ids)
        self.assertIn(self.warehouse_operator.partner_id, mails.recipient_ids)
        self.assertNotIn(self.other_company_user.partner_id, mails.recipient_ids)

        tmpl_msgs = self.product_standard.product_tmpl_id.message_ids.filtered(
            lambda m: "stock negativo" in (m.subject or "").lower()
        )
        self.assertEqual(len(tmpl_msgs), 1)
        self.assertIn(self.neg_alert_user.partner_id, tmpl_msgs.partner_ids)

        # Dropping further negative (-1.0 -> -3.0) must NOT repeat the alert.
        Quant._update_available_quantity(self.product_standard, self.wh_enabled.lot_stock_id, -2.0)
        self.assertEqual(quant.quantity, -3.0)
        self.assertEqual(Mail.search_count([("model", "=", "stock.quant"), ("res_id", "=", quant.id)]), 1)

        # Direct negative quant creation (no prior quant -> -2.0) triggers alert once.
        product_direct_neg = self.env["product.product"].create({
            "name": "Producto Directo Negativo Test",
            "type": "consu",
            "is_storable": True,
            "tracking": "none",
        })
        Quant._update_available_quantity(product_direct_neg, self.wh_enabled.lot_stock_id, -2.0)
        direct_quant = Quant.search([
            ("product_id", "=", product_direct_neg.id),
            ("location_id", "=", self.wh_enabled.lot_stock_id.id),
        ], limit=1)
        self.assertEqual(
            Mail.search_count([("model", "=", "stock.quant"), ("res_id", "=", direct_quant.id)]),
            1,
        )

        # Inactive product must NOT trigger alert.
        product_inactive = self.env["product.product"].create({
            "name": "Producto Inactivo Test",
            "type": "consu",
            "is_storable": True,
            "tracking": "none",
            "active": False,
        })
        Quant._update_available_quantity(product_inactive, self.wh_enabled.lot_stock_id, -1.0)
        inactive_quant = Quant.with_context(active_test=False).search([
            ("product_id", "=", product_inactive.id),
            ("location_id", "=", self.wh_enabled.lot_stock_id.id),
        ], limit=1)
        self.assertEqual(
            Mail.search_count([("model", "=", "stock.quant"), ("res_id", "=", inactive_quant.id)]),
            0,
        )

        # Disabled company must NOT trigger alert.
        Quant._update_available_quantity(self.product_standard, self.wh_disabled.lot_stock_id, -1.0)
        dis_quant = Quant.search([
            ("product_id", "=", self.product_standard.id),
            ("location_id", "=", self.wh_disabled.lot_stock_id.id),
        ], limit=1)
        self.assertEqual(
            Mail.search_count([("model", "=", "stock.quant"), ("res_id", "=", dis_quant.id)]),
            0,
        )

    def test_06_ui_form_views_and_real_picking_negative_stock(self):
        """Render inherited UI forms and verify negative stock alert via real outgoing transfer & sub-switch."""
        # 1. Real outgoing picking driving stock negative (1.0 -> -1.0).
        product_real = self.env["product.product"].create({
            "name": "Cadena Oro Real Negativo Test",
            "type": "consu",
            "is_storable": True,
            "tracking": "none",
            "list_price": 800.0,
            "standard_price": 300.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })
        Quant = self.env["stock.quant"].sudo()
        Quant.with_context(inventory_mode=True).create({
            "product_id": product_real.id,
            "location_id": self.wh_enabled.lot_stock_id.id,
            "inventory_quantity": 1.0,
        }).action_apply_inventory()

        so = self._create_so_with_product(self.company_enabled, product_real, qty=2.0, price=800.0)
        pk = so.picking_ids[:1]
        pk.move_ids.write({"quantity": 2.0, "picked": True})
        pk.write({
            "certificate_verified": True,
            "shipping_tracking_number": "UPS-NEG-100",
            "shipping_real_cost": 150.0,
        })
        pk.with_user(self.warehouse_operator).button_validate()
        self.assertEqual(pk.state, "done")

        neg_quant = Quant.search([
            ("product_id", "=", product_real.id),
            ("location_id", "=", self.wh_enabled.lot_stock_id.id),
        ], limit=1)
        self.assertEqual(neg_quant.quantity, -1.0)
        self.assertEqual(
            self.env["mail.mail"].sudo().search_count(
                [("model", "=", "stock.quant"), ("res_id", "=", neg_quant.id)]
            ),
            1,
        )

        # 2. Sub-switch inventory_negative_stock_alert = False disables alert on enabled company.
        self.company_enabled.write({"inventory_negative_stock_alert": False})
        try:
            product_muted = self.env["product.product"].create({
                "name": "Producto Silenciado Test",
                "type": "consu",
                "is_storable": True,
                "tracking": "none",
            })
            Quant._update_available_quantity(product_muted, self.wh_enabled.lot_stock_id, -1.0)
            muted_quant = Quant.search([
                ("product_id", "=", product_muted.id),
                ("location_id", "=", self.wh_enabled.lot_stock_id.id),
            ], limit=1)
            self.assertEqual(
                self.env["mail.mail"].sudo().search_count(
                    [("model", "=", "stock.quant"), ("res_id", "=", muted_quant.id)]
                ),
                0,
            )
        finally:
            self.company_enabled.write({"inventory_negative_stock_alert": True})

        # 3. Render inherited Form views (stock.picking, stock.lot, res.users, res.config.settings).
        lot_form = Form(
            self.env["stock.lot"].with_company(self.company_enabled).with_user(self.warehouse_operator)
        )
        lot_form.name = "GIA-UI-001"
        lot_form.product_id = self.product_diamond
        lot_rec = lot_form.save()
        self.assertTrue(lot_rec.exists())

        pk_form = Form(pk.with_company(self.company_enabled).with_user(self.warehouse_operator))
        self.assertEqual(pk_form.shipping_delivery_state, "delivered")

        user_form = Form(
            self.warehouse_operator.with_user(self.admin_user),
            view="base.view_users_form",
        )
        self.assertEqual(user_form.inventory_controls_role, "user")

        settings_form = Form(
            self.env["res.config.settings"].with_company(self.company_enabled).with_user(self.admin_user)
        )
        self.assertEqual(settings_form.inventory_consignment_default_days, 30)
        self.assertEqual(settings_form.inventory_consignment_warning_days, 7)

