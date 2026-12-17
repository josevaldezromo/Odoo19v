from odoo import Command
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCorpdiamLogistics(TransactionCase):
    def test_01_merge_split_flags_and_incidents(self):
        prod = self.env.ref("corpdiam_gem_vault.product_master_diamond_natural").product_variant_id
        lot1 = self.env["stock.lot"].create({"product_id": prod.id, "company_id": self.env.company.id, "gem_cert_number": "LG-LOG-1"})
        lot2 = self.env["stock.lot"].create({"product_id": prod.id, "company_id": self.env.company.id, "gem_cert_number": "LG-LOG-2"})

        s1 = self.env["corpdiam.gem.shipment"].create({
            "carrier": "fedex",
            "tracking_number": "FDX-100",
            "lot_ids": [Command.set([lot1.id])],
            "cost_shipping_usd": 100.0,
        })
        s2 = self.env["corpdiam.gem.shipment"].create({
            "carrier": "fedex",
            "tracking_number": "FDX-200",
            "lot_ids": [Command.set([lot2.id])],
            "cost_shipping_usd": 50.0,
        })

        # Merge s1 + s2
        res_m = self.env["corpdiam.gem.shipment"].action_logistics_merge_shipments([s1.id, s2.id])
        self.assertEqual(res_m["primary_id"], s1.id)
        self.assertEqual(s2.state, "cancel")
        self.assertEqual(len(s1.lot_ids), 2)
        self.assertEqual(s1.cost_shipping_usd, 150.0)

        # Split lot2 out into a new shipment
        res_s = self.env["corpdiam.gem.shipment"].action_logistics_split_shipment(s1.id, [lot2.id], "FDX-SPLIT")
        new_s = self.env["corpdiam.gem.shipment"].browse(res_s["new_shipment_id"])
        self.assertEqual(len(s1.lot_ids), 1)
        self.assertEqual(new_s.lot_ids, lot2)
        self.assertEqual(new_s.tracking_number, "FDX-SPLIT")

        # Toggle direct_client & external flags
        self.env["corpdiam.gem.shipment"].action_logistics_toggle_flag(s1.id, "is_direct_client")
        self.assertTrue(s1.is_direct_client)

        # Create & resolve incident
        inc_res = self.env["corpdiam.gem.shipment"].action_logistics_create_incident({
            "shipment_id": s1.id,
            "incident_type": "customs_hold",
            "severity": "high",
            "description": "Paquete retenido en revisión aduanal",
        })
        inc = self.env["corpdiam.logistics.incident"].browse(inc_res["id"])
        self.assertTrue(inc.name.startswith("INC-"))
        self.assertEqual(s1.open_incident_count, 1)

        self.env["corpdiam.gem.shipment"].action_logistics_resolve_incident(inc.id, "Liberado de aduana")
        self.assertEqual(inc.state, "resolved")
        self.assertEqual(s1.open_incident_count, 0)

    def test_02_client_loan_with_certificate_custody(self):
        prod = self.env.ref("corpdiam_gem_vault.product_master_diamond_natural").product_variant_id
        lot1 = self.env["stock.lot"].create({"product_id": prod.id, "company_id": self.env.company.id, "gem_cert_number": "GIA-LOAN-1"})
        lot2 = self.env["stock.lot"].create({"product_id": prod.id, "company_id": self.env.company.id, "gem_cert_number": "GIA-LOAN-2"})
        customer = self.env["res.partner"].create({"name": "Cliente Préstamo VIP"})

        # 1. Create loan & validate security checkout -> certificate stays in vault
        Loan = self.env["corpdiam.gem.loan"]
        res1 = Loan.action_logistics_create_loan({
            "lot_id": lot1.id,
            "partner_id": customer.id,
            "certificate_vault_location": "Caja Bóveda #2",
            "authorize_now": True,
        })
        loan1 = Loan.browse(res1["id"])
        self.assertTrue(loan1.name.startswith("PREST-"))
        self.assertEqual(loan1.state, "out")
        self.assertTrue(loan1.certificate_in_vault)
        self.assertFalse(loan1.certificate_released)
        self.assertTrue(loan1.security_checked)
        self.assertEqual(lot1.gem_state, "hold")

        # Return to vault -> lot available again
        Loan.action_logistics_loan_transition(loan1.id, "return", "Regresó intacta")
        self.assertEqual(loan1.state, "returned")
        self.assertEqual(lot1.gem_state, "available")

        # 2. Convert second loan to Sale -> creates draft SO and releases certificate
        res2 = Loan.action_logistics_create_loan({
            "lot_id": lot2.id,
            "partner_id": customer.id,
            "authorize_now": True,
        })
        loan2 = Loan.browse(res2["id"])
        Loan.action_logistics_loan_transition(loan2.id, "sell")
        self.assertEqual(loan2.state, "sold")
        self.assertTrue(loan2.certificate_released)
        self.assertFalse(loan2.certificate_in_vault)
        self.assertTrue(loan2.sale_order_id)
        self.assertEqual(lot2.gem_state, "sold")

    def test_03_outbound_pedimento_vault_security_and_loan_replacement(self):
        prod = self.env.ref("corpdiam_gem_vault.product_master_diamond_natural").product_variant_id
        lot = self.env["stock.lot"].create({
            "product_id": prod.id,
            "company_id": self.env.company.id,
            "gem_cert_number": "GIA-BLKA-1",
            "gem_price_oro": 100000.0,
        })
        customer = self.env["res.partner"].create({"name": "Cliente Outbound MTY"})

        # 1. Loan replacement value = 100,000 * 1.15 = 115,000
        loan_res = self.env["corpdiam.gem.loan"].action_logistics_create_loan({
            "lot_id": lot.id,
            "partner_id": customer.id,
            "authorize_now": False,
        })
        self.assertEqual(loan_res["replacement_value_mxn"], 115000.0)

        # 2. Outbound Client Shipment (ENV- + auto FedEx URL + ship -> deliver)
        OB = self.env["corpdiam.client.shipment"]
        ob_res = OB.action_create_client_shipment({
            "partner_id": customer.id,
            "lot_id": lot.id,
            "carrier": "fedex",
            "tracking_number": "77889900",
            "shipping_cost_mxn": 950.0,
            "destination_city": "CDMX",
            "ship_now": True,
        })
        ob = OB.browse(ob_res["id"])
        self.assertTrue(ob.name.startswith("ENV-"))
        self.assertEqual(ob.state, "shipped")
        self.assertIn("77889900", ob.tracking_url)
        OB.action_client_shipment_transition(ob.id, "deliver", "Juan Pérez")
        self.assertEqual(ob.state, "delivered")

        # 3. Pedimento SAT linked to inbound shipment
        ship = self.env["corpdiam.gem.shipment"].create({"carrier": "fedex", "tracking_number": "FDX-PED-1"})
        Ped = self.env["corpdiam.customs.pedimento"]
        ped_res = Ped.action_create_pedimento({
            "name": "26 40 3120 6009999",
            "customs_office": "AICM",
            "shipment_id": ship.id,
            "igi_amount_mxn": 1000.0,
            "iva_amount_mxn": 3200.0,
            "dta_amount_mxn": 400.0,
            "broker_fee_mxn": 2500.0,
        })
        ped = Ped.browse(ped_res["id"])
        self.assertEqual(ped.total_customs_mxn, 7100.0)
        Ped.action_pedimento_validate(ped.id)
        self.assertEqual(ped.state, "validated")

        # 4. Vault Security Movement (NS-) + Return + Missing Incident
        VM = self.env["corpdiam.vault.movement"]
        vm_res = VM.action_create_vault_movement({
            "reason": "show_client",
            "lot_ids": [lot.id],
            "person_user_id": self.env.user.id,
            "notes": "Mostrar en sala 2",
        })
        vm = VM.browse(vm_res["id"])
        self.assertTrue(vm.name.startswith("NS-"))
        self.assertEqual(vm.state, "out")
        VM.action_vault_movement_return(vm.id, "Todo completo")
        self.assertEqual(vm.state, "returned")

        vm2_res = VM.action_create_vault_movement({
            "reason": "workshop",
            "lot_ids": [lot.id],
            "person_user_id": self.env.user.id,
        })
        VM.action_vault_movement_incident(vm2_res["id"], "Falta certificado")
        vm2 = VM.browse(vm2_res["id"])
        self.assertEqual(vm2.state, "incident")
        self.assertTrue(self.env["corpdiam.logistics.incident"].search([("description", "ilike", vm2.name)]))

    def test_04_itzel_full_logistics_suite(self):
        prod = self.env.ref("corpdiam_gem_vault.product_master_diamond_natural").product_variant_id
        lot_corp = self.env["stock.lot"].create({
            "name": "V-7001",
            "product_id": prod.id,
            "company_id": self.env.company.id,
            "gem_cert_number": "GIA-ITZEL-1",
            "standard_price": 40000.0,  # $2,000 USD @ 20
        })
        lot_didi = self.env["stock.lot"].create({
            "name": "D27001",
            "product_id": prod.id,
            "company_id": self.env.company.id,
            "gem_cert_number": "GIA-ITZEL-2",
            "standard_price": 40000.0,  # $2,000 USD @ 20
        })
        lot_born = self.env["stock.lot"].create({
            "name": "B7001",
            "product_id": prod.id,
            "company_id": self.env.company.id,
            "gem_cert_number": "GIA-ITZEL-3",
            "standard_price": 20000.0,  # $1,000 USD @ 20
        })

        # 1. Shipment with ETA Laredo -> auto ETA MTY + Move next delivery
        Ship = self.env["corpdiam.gem.shipment"]
        sh_res = Ship.action_logistics_quick_create_shipment({
            "carrier": "fedex",
            "tracking_number": "FDX-ITZEL-99",
            "origin_type": "usa_laredo",
            "eta_laredo": "2026-12-08",  # Tuesday -> next Wed = 2026-12-09
            "exchange_rate": 20.0,
        })
        sh = Ship.browse(sh_res["id"])
        sh.write({"lot_ids": [Command.set([lot_corp.id, lot_didi.id, lot_born.id])]})
        self.assertEqual(str(sh.eta_monterrey), "2026-12-09")
        self.assertEqual(sh.cost_pobox_usd, 10.0)

        # 2. Laredo Delivery (1.5% of $5,000 = $75 < $200 Wed minimum -> prorates $200 proportionally: 80/80/40!)
        Laredo = self.env["corpdiam.laredo.delivery"]
        lar_res = Laredo.action_laredo_generate_for_date("2026-12-09", 200.0, 150.0, 1.5)
        self.assertTrue(lar_res["applied_minimum"])
        self.assertEqual(lar_res["total_transport_usd"], 200.0)
        self.assertEqual(lar_res["total_corp_usd"], 80.0)
        self.assertEqual(lar_res["total_didi_usd"], 80.0)
        self.assertEqual(lar_res["total_born_usd"], 40.0)
        Laredo.action_laredo_transition(lar_res["id"], "notify")
        Laredo.action_laredo_transition(lar_res["id"], "paid")

        # 3. Carrier Event shifts active ETA +2d
        ev = self.env["corpdiam.logistics.event"].create({
            "name": "Tormenta FedEx Memphis",
            "carrier": "fedex",
            "origin_hub": "usa",
            "date_from": "2026-12-08",
            "date_to": "2026-12-10",
            "shift_days": 2,
        })
        ev.action_apply_event()
        self.assertEqual(str(sh.eta_monterrey), "2026-12-11")

        # 4. Batch Receive Guide (2 OK + 1 Incident) -> blocks incident lot & auto-creates Handover for Vale!
        rec_res = Ship.action_logistics_receive_guide_batch(sh.id, [
            {"lot_id": lot_corp.id, "status": "ok"},
            {"lot_id": lot_didi.id, "status": "ok"},
            {"lot_id": lot_born.id, "status": "incident", "incident_note": "Rayadura visible"},
        ])
        self.assertEqual(rec_res["ok_count"], 2)
        self.assertEqual(rec_res["incident_count"], 1)
        self.assertEqual(lot_born.gem_state, "hold")
        handovers = self.env["corpdiam.internal.handover"].search([("shipment_id", "=", sh.id)])
        self.assertTrue(any(h.destination == "vale_didi" for h in handovers))
        handovers[0].action_confirm_received()
        self.assertEqual(handovers[0].state, "confirmed")

        # 5. Holds (10 days + transfer between salespeople + release)
        Hold = self.env["corpdiam.gem.hold"]
        h_res = Hold.action_create_hold({"lot_id": lot_corp.id, "duration_days": 10})
        h = Hold.browse(h_res["id"])
        self.assertTrue(h.name.startswith("HOLD-"))
        self.assertEqual(lot_corp.gem_state, "hold")
        Hold.action_hold_transition(h.id, "transfer", self.env.user.id)
        self.assertTrue(bool(h.transfer_log))
        Hold.action_hold_transition(h.id, "release")
        self.assertEqual(lot_corp.gem_state, "available")

        # 6. Delivery Request / Appointment + DHL cost proration
        customer = self.env["res.partner"].create({"name": "Cliente Cita MTY"})
        DR = self.env["corpdiam.delivery.request"]
        dr_res = DR.action_create_delivery_request({
            "request_type": "dhl_shipping",
            "partner_id": customer.id,
            "lot_ids": [lot_corp.id, lot_didi.id],
            "dhl_tracking": "DHL-990011",
            "dhl_cost_mxn": 1000.0,
            "finance_authorized": True,
        })
        dr = DR.browse(dr_res["id"])
        dr.action_mark_ready()
        dr.action_dispatch()
        self.assertTrue(dr.cost_prorated)
        self.assertGreaterEqual(lot_corp.gem_indirect_cost_mxn, 500.0)

        # 7. Dashboards KPIs (10 Logistics + 10 Inventory)
        dash = Ship.action_logistics_dashboards_data()
        self.assertIn("logistics", dash)
        self.assertIn("inventory", dash)
        self.assertEqual(dash["logistics"]["laredo_total_usd"], 200.0)
