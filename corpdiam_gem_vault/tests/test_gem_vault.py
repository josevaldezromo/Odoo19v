from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCorpdiamGemVault(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.wh = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.stock_loc = cls.wh.lot_stock_id
        cls.customer = cls.env["res.partner"].create({
            "name": "Cliente Gemas Vault Test",
            "email": "cliente.gemas@example.com",
        })
        cls.prod_diam_nat = cls.env.ref("corpdiam_gem_vault.product_master_diamond_natural").product_variant_id
        cls.prod_melee = cls.env.ref("corpdiam_gem_vault.product_master_melee").product_variant_id

    def _create_gem_with_stock(self, product, vals, qty=1.0, cost=0.0):
        lot_vals = {
            "product_id": product.id,
            "company_id": self.company.id,
            "standard_price": cost,
            **vals,
        }
        lot = self.env["stock.lot"].create(lot_vals)
        quant = self.env["stock.quant"].with_context(inventory_mode=True).create({
            "product_id": product.id,
            "location_id": self.stock_loc.id,
            "lot_id": lot.id,
            "inventory_quantity": qty,
        })
        quant.action_apply_inventory()
        if cost:
            lot.sudo().write({"standard_price": cost})
        lot.invalidate_recordset(["product_qty"])
        return lot

    def test_01_double_identification_and_unique_cert(self):
        """Searching by stock folio OR certificate finds the exact lot; duplicate certs are rejected."""
        lot = self._create_gem_with_stock(
            self.prod_diam_nat,
            {
                "name": "F9001",
                "gem_cert_number": "GIA99887766",
                "gem_lab": "GIA",
                "gem_shape": "Oval",
                "gem_carat": 1.52,
                "gem_color": "E",
                "gem_clarity": "VVS1",
                "gem_length_mm": 8.95,
                "gem_width_mm": 6.42,
                "gem_depth_mm": 4.01,
                "gem_price_oro": 145000.0,
            },
            qty=1.0,
            cost=95000.0,
        )
        self.assertTrue(lot.is_gem_vault)
        self.assertAlmostEqual(lot.gem_ratio, 1.39, places=2)
        self.assertIn("F9001", lot.display_name)
        self.assertIn("GIA99887766", lot.display_name)

        # Search via name_search by Folio and by Certificate
        by_folio = self.env["stock.lot"].name_search("F9001")
        by_cert = self.env["stock.lot"].name_search("GIA99887766")
        self.assertIn(lot.id, [r[0] for r in by_folio])
        self.assertIn(lot.id, [r[0] for r in by_cert])

        # Duplicate certificate must fail
        with self.assertRaises(ValidationError):
            self.env["stock.lot"].create({
                "name": "F9002",
                "product_id": self.prod_diam_nat.id,
                "company_id": self.company.id,
                "gem_cert_number": "GIA99887766",
            })

    def test_02_individual_lot_valuation_sale_delivery_and_return(self):
        """Two diamonds under the SAME master product keep distinct lot costs; delivery marks sold, return restores available."""
        lot_a = self._create_gem_with_stock(
            self.prod_diam_nat,
            {
                "name": "F9101",
                "gem_cert_number": "GIA11110001",
                "gem_shape": "Round",
                "gem_carat": 1.00,
                "gem_color": "D",
                "gem_clarity": "IF",
                "gem_price_oro": 120000.0,
            },
            qty=1.0,
            cost=80000.0,
        )
        lot_b = self._create_gem_with_stock(
            self.prod_diam_nat,
            {
                "name": "F9102",
                "gem_cert_number": "GIA11110002",
                "gem_shape": "Oval",
                "gem_carat": 2.00,
                "gem_color": "F",
                "gem_clarity": "VS1",
                "gem_price_oro": 210000.0,
            },
            qty=1.0,
            cost=150000.0,
        )
        self.assertEqual(lot_a.standard_price, 80000.0)
        self.assertEqual(lot_b.standard_price, 150000.0)

        # Create sale order and add lot_a via Catalog RPC
        so = self.env["sale.order"].create({
            "partner_id": self.customer.id,
            "company_id": self.company.id,
        })
        res = so.action_add_gem_lots_from_catalog([{"lot_id": lot_a.id, "qty": 1.0}])
        self.assertEqual(res["added"], 1)
        self.assertEqual(lot_a.gem_state, "reserved")
        self.assertEqual(lot_a.gem_reserved_sale_id, so)

        # Anti-double-sale guard on another order
        so2 = self.env["sale.order"].create({
            "partner_id": self.customer.id,
            "company_id": self.company.id,
        })
        with self.assertRaises(UserError):
            so2.action_add_gem_lots_from_catalog([{"lot_id": lot_a.id, "qty": 1.0}])

        # Confirm SO and validate outgoing delivery -> auto marks lot_a as 'sold'
        so.action_confirm()
        picking = so.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")[:1]
        # Bypass finance gate in test if finance_gates is active on company
        if "finance_delivery_authorized" in picking._fields:
            picking.sudo().write({"finance_delivery_authorized": True})
        picking.move_ids.write({"picked": True})
        for ml in picking.move_line_ids:
            ml.write({"quantity": 1.0, "lot_id": lot_a.id})
        picking.button_validate()

        self.assertEqual(picking.state, "done")
        self.assertEqual(lot_a.gem_state, "sold")
        self.assertEqual(lot_a.gem_sold_sale_id, so)
        lot_a.invalidate_recordset(["product_qty"])
        self.assertEqual(lot_a.product_qty, 0.0)

        # Return picking -> restores stock to 1 and gem_state back to 'available' automatically!
        ret_wiz = self.env["stock.return.picking"].with_context(
            active_id=picking.id,
            active_model="stock.picking",
        ).create({})
        ret_wiz.product_return_moves.write({"quantity": 1.0})
        ret_action = ret_wiz.action_create_returns()
        ret_picking = self.env["stock.picking"].browse(ret_action["res_id"])
        ret_picking.move_ids.write({"picked": True})
        for ml in ret_picking.move_line_ids:
            ml.write({"quantity": 1.0, "lot_id": lot_a.id})
        ret_picking.button_validate()

        self.assertEqual(ret_picking.state, "done")
        self.assertEqual(lot_a.gem_state, "available")
        self.assertFalse(lot_a.gem_sold_sale_id)
        lot_a.invalidate_recordset(["product_qty"])
        self.assertEqual(lot_a.product_qty, 1.0)

    def test_03_cancel_before_delivery_releases_reservation(self):
        """Canceling an unshipped sale order releases the reserved gem back to available."""
        lot = self._create_gem_with_stock(
            self.prod_diam_nat,
            {"name": "F9201", "gem_cert_number": "IGI5550001", "gem_price_oro": 90000.0},
            qty=1.0,
            cost=50000.0,
        )
        so = self.env["sale.order"].create({"partner_id": self.customer.id, "company_id": self.company.id})
        so.action_add_gem_lots_from_catalog([{"lot_id": lot.id, "qty": 1.0}])
        self.assertEqual(lot.gem_state, "reserved")
        so._action_cancel()
        self.assertEqual(lot.gem_state, "available")
        self.assertFalse(lot.gem_reserved_sale_id)

    def test_04_melee_partial_carat_sale_and_catalog_api(self):
        """Melee bag M901 supports partial carat sale (0.35 ct of 2.00 ct) and stays available with 1.65 ct."""
        melee_lot = self._create_gem_with_stock(
            self.prod_melee,
            {"name": "M901", "gem_carat": 2.00, "gem_color": "D-F", "gem_clarity": "VVS", "gem_price_oro": 18000.0},
            qty=2.0,
            cost=10000.0,
        )
        so = self.env["sale.order"].create({"partner_id": self.customer.id, "company_id": self.company.id})
        so.action_add_gem_lots_from_catalog([{"lot_id": melee_lot.id, "qty": 0.35}])
        so.action_confirm()
        picking = so.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")[:1]
        if "finance_delivery_authorized" in picking._fields:
            picking.sudo().write({"finance_delivery_authorized": True})
        picking.move_ids.write({"picked": True})
        for ml in picking.move_line_ids:
            ml.write({"quantity": 0.35, "lot_id": melee_lot.id})
        picking.button_validate()

        melee_lot.invalidate_recordset(["product_qty"])
        self.assertAlmostEqual(melee_lot.product_qty, 1.65, places=2)
        self.assertEqual(melee_lot.gem_state, "available")

        # Catalog visual RPC returns M901 under melee filter
        data = self.env["stock.lot"].get_gem_catalog_data({"kind": "melee", "search": "M901"})
        self.assertEqual(len(data["items"]), 1)
        self.assertAlmostEqual(data["items"][0]["qty_available"], 1.65, places=2)

    def test_05_csv_bulk_import_wizard(self):
        """CSV bulk import creates Vault lots with auto-folio, individual cost, and initial stock."""
        csv_payload = (
            "tipo,folio,certificado,lab,forma,quilates,color,claridad,largo_mm,ancho_mm,alto_mm,costo_mxn,precio_oro,ubicacion,cantidad,memo\n"
            "diamond_lab,,LG777001,IGI,Emerald,2.10,E,VVS2,8.50,6.10,4.05,42000,78000,Caja Fuerte 2,1,0\n"
            "melee,M955,,NONE,Round,5.00,D-E,VS,1.50,1.50,0.90,9000,16000,Caja Melee,5.0,0\n"
        )
        wiz = self.env["corpdiam.gem.import.wizard"].create({
            "csv_text": csv_payload,
            "location_id": self.stock_loc.id,
        })
        wiz.action_import_gems()

        lab_lot = self.env["stock.lot"].search([("gem_cert_number", "=", "LG777001")], limit=1)
        self.assertTrue(lab_lot)
        self.assertTrue(lab_lot.name.startswith("F"))
        self.assertEqual(lab_lot.standard_price, 42000.0)
        self.assertEqual(lab_lot.product_qty, 1.0)

        m_lot = self.env["stock.lot"].search([("name", "=", "M955")], limit=1)
        self.assertTrue(m_lot)
        self.assertEqual(m_lot.product_qty, 5.0)

    def test_06_block_a_advanced_filters_pricing_and_direct_cart_checkout(self):
        """Block A: multi-select filters, price tiers, cert verify URL, partner search, direct Cart->Quotation."""
        lot = self.env["stock.lot"].create({
            "product_id": self.prod_diam_nat.id,
            "company_id": self.company.id,
            "gem_cert_number": "GIA9901234",
            "gem_lab": "GIA",
            "gem_shape": "Emerald",
            "gem_carat": 2.05,
            "gem_color": "E",
            "gem_clarity": "VVS1",
            "gem_cut": "EX",
            "gem_fluorescence": "None",
            "gem_length_mm": 8.40,
            "gem_width_mm": 6.00,
            "gem_depth_mm": 4.10,
            "gem_price_oro": 185000.0,
            "gem_price_aaa": 172000.0,
            "gem_video_url": "https://example.com/360/gia9901234",
        })

        # Multi-select filters + media + price_tier AAA
        data = self.env["stock.lot"].get_gem_catalog_data({
            "shapes": ["Emerald", "Oval"],
            "colors": ["E", "F"],
            "clarities": ["VVS1"],
            "cuts": ["EX"],
            "fluorescences": ["None"],
            "only_with_media": True,
            "price_tier": "aaa",
            "price_min": 150000,
            "price_max": 180000,
            "ratio_min": 1.30,
            "ratio_max": 1.50,
            "sort_by": "price_asc",
        })
        found = [i for i in data["items"] if i["id"] == lot.id]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["price_display"], 172000.0)
        self.assertIn("gia.edu/report-check?reportno=GIA9901234", found[0]["cert_verify_url"])
        self.assertGreaterEqual(data["shape_counts"].get("Emerald", 0), 1)

        # Partner search for Cart Drawer
        partners = self.env["stock.lot"].search_gem_catalog_partners(self.customer.name)
        self.assertTrue(any(p["id"] == self.customer.id for p in partners))

        # Direct Cart -> Quotation creation
        res = self.env["sale.order"].action_create_quotation_from_gem_catalog(
            self.customer.id,
            [{"lot_id": lot.id, "qty": 1.0, "price_unit": 172000.0}],
            company_id=self.company.id,
            note="Paquete armado desde Catálogo Vault v2",
        )
        self.assertEqual(res["added"], 1)
        order = self.env["sale.order"].browse(res["order_id"])
        self.assertEqual(order.state, "draft")
        self.assertEqual(order.partner_id, self.customer)
        self.assertEqual(order.order_line[0].gem_lot_id, lot)
        self.assertEqual(order.order_line[0].price_unit, 172000.0)
        self.assertEqual(lot.gem_state, "reserved")
        self.assertEqual(lot.gem_reserved_sale_id, order)

    def test_07_block_b_pos_reception_alerts_stock_and_quick_create(self):
        """Block B: POS scanner lookup, consistency alerts, proportions update, stock receipt, and quick create."""
        # Create a natural diamond with suspicious LG cert + IGI lab + missing proportions + 0 stock
        lot = self.env["stock.lot"].create({
            "product_id": self.prod_diam_nat.id,
            "company_id": self.company.id,
            "gem_cert_number": "LG555999",
            "gem_lab": "IGI",
            "gem_shape": "Oval",
            "gem_carat": 1.50,
        })

        lookup = self.env["stock.lot"].action_pos_lookup_gem("LG555999")
        self.assertTrue(lookup["found"])
        item = lookup["item"]
        alert_codes = {a["code"] for a in item["alerts"]}
        self.assertIn("NAT_LG_CERT", alert_codes)
        self.assertIn("NAT_IGI_MISMATCH", alert_codes)
        self.assertIn("MISSING_PROPORTIONS", alert_codes)
        self.assertIn("ZERO_STOCK", alert_codes)
        self.assertFalse(item["is_complete"])
        self.assertIn("/report/barcode/QR/", item["qr_url"])

        # Confirm reception: fix cert/lab, fill proportions, and add physical stock
        upd = self.env["stock.lot"].action_pos_receive_and_update(
            lot.id,
            {
                "cert_number": "GIA555999",
                "lab": "GIA",
                "length_mm": 9.00,
                "width_mm": 6.00,
                "depth_mm": 3.80,
                "table_pct": 58.0,
                "depth_pct": 62.5,
                "location": "Bóveda Caja A-1",
                "state": "available",
                "add_stock": True,
                "receive_qty": 1.0,
                "cost_unit": 95000.0,
            },
        )
        upd_item = upd["item"]
        self.assertTrue(upd_item["is_complete"])
        self.assertEqual(upd_item["ratio"], 1.5)
        self.assertEqual(upd_item["qty_available"], 1.0)
        self.assertEqual(upd_item["alerts"], [])

        # Lookup unknown code -> not found -> quick create & receive
        miss = self.env["stock.lot"].action_pos_lookup_gem("IGI888777666")
        self.assertFalse(miss["found"])

        created = self.env["stock.lot"].action_pos_quick_create_gem({
            "kind": "diamond_lab",
            "cert_number": "IGI888777666",
            "lab": "IGI",
            "shape": "Radiant",
            "carat": 2.20,
            "color": "E",
            "clarity": "VVS2",
            "location": "Bóveda Lab B-3",
            "cost_unit": 24000.0,
            "price_oro": 58000.0,
            "receive_qty": 1.0,
        })
        self.assertTrue(created["found"])
        c_item = created["item"]
        self.assertTrue(c_item["name"].startswith("F"))
        self.assertEqual(c_item["qty_available"], 1.0)
        self.assertEqual(c_item["location"], "Bóveda Lab B-3")

    def test_08_block_c_shipment_tracking_eta_and_indirect_cost_proration(self):
        """Block C: shipment timeline, ETA Monterrey auto-propagation, and proportional indirect cost proration."""
        lot_a = self._create_gem_with_stock(
            self.prod_diam_nat,
            {"gem_cert_number": "GIA7001", "gem_shape": "Round", "gem_carat": 1.0},
            qty=1.0,
            cost=60000.0,
        )
        lot_b = self._create_gem_with_stock(
            self.prod_diam_nat,
            {"gem_cert_number": "GIA7002", "gem_shape": "Oval", "gem_carat": 2.0},
            qty=1.0,
            cost=140000.0,
        )

        shipment = self.env["corpdiam.gem.shipment"].create({
            "carrier": "fedex",
            "tracking_number": "FDX-998877",
            "origin_hub": "usa",
            "eta_monterrey": "2026-12-15",
            "lot_ids": [Command.set([lot_a.id, lot_b.id])],
            "exchange_rate": 20.0,
            "cost_wire_usd": 50.0,
            "cost_shipping_usd": 100.0,
            "cost_transport_usd": 50.0,
            "cost_logistics_usd": 200.0,
            "cost_strategy_usd": 100.0,
            "cost_other_mxn": 0.0,
            "split_method": "by_value",
        })
        self.assertTrue(shipment.name.startswith("GUIA-"))
        self.assertEqual(shipment.total_indirect_usd, 500.0)
        self.assertEqual(shipment.total_indirect_mxn, 10000.0)

        # Advance timeline: in_transit -> customs -> lpe -> received
        shipment.action_mark_in_transit()
        self.assertEqual(lot_a.gem_transit_state, "in_transit")
        self.assertEqual(str(lot_a.gem_eta_monterrey), "2026-12-15")

        shipment.action_mark_customs()
        self.assertEqual(lot_b.gem_transit_state, "customs")
        self.assertTrue(shipment.date_customs)

        # Verify catalog exposes transit state & ETA Monterrey
        cat = self.env["stock.lot"].get_gem_catalog_data({"search": "GIA7001"})
        found = [i for i in cat["items"] if i["id"] == lot_a.id]
        self.assertEqual(found[0]["transit_state"], "customs")
        self.assertEqual(found[0]["eta_monterrey"], "2026-12-15")

        # Prorate 10,000 MXN proportionally by value: 60k (30% = 3,000) and 140k (70% = 7,000)
        shipment.action_apply_indirect_costs()
        self.assertTrue(shipment.indirect_applied)
        self.assertEqual(len(shipment.allocation_ids), 2)
        self.assertAlmostEqual(lot_a.standard_price, 63000.0, places=2)
        self.assertAlmostEqual(lot_b.standard_price, 147000.0, places=2)
        self.assertAlmostEqual(lot_a.gem_indirect_cost_mxn, 3000.0, places=2)
        self.assertAlmostEqual(lot_b.gem_indirect_cost_mxn, 7000.0, places=2)

        # Double-apply must be blocked
        with self.assertRaises(UserError):
            shipment.action_apply_indirect_costs()

        shipment.action_mark_lpe()
        shipment.action_mark_received()
        self.assertEqual(lot_a.gem_transit_state, "received")
        self.assertTrue(shipment.date_received)

    def test_09_pos_v2_location_routing_po_picking_and_shipment_completion(self):
        """POS v2: choosing destination stock.location validates incoming PO picking and completes shipment."""
        boveda_loc = self.env["stock.location"].create({
            "name": "Bóveda Principal Test",
            "usage": "internal",
            "location_id": self.stock_loc.id,
            "company_id": self.company.id,
        })
        vendor = self.env["res.partner"].create({"name": "Proveedor Diamantes Test"})
        po = self.env["purchase.order"].create({
            "partner_id": vendor.id,
            "company_id": self.company.id,
            "order_line": [
                Command.create({
                    "product_id": self.prod_diam_nat.id,
                    "product_qty": 1.0,
                    "price_unit": 80000.0,
                })
            ],
        })
        po.button_confirm()
        picking = po.picking_ids[:1]
        self.assertTrue(picking)
        self.assertNotEqual(picking.state, "done")

        lot = self.env["stock.lot"].create({
            "product_id": self.prod_diam_nat.id,
            "company_id": self.company.id,
            "gem_cert_number": "GIA909090",
            "gem_lab": "GIA",
            "gem_shape": "Round",
            "gem_carat": 1.25,
        })
        shipment = self.env["corpdiam.gem.shipment"].create({
            "carrier": "dhl",
            "tracking_number": "DHL-554433",
            "lot_ids": [Command.set([lot.id])],
            "purchase_order_ids": [Command.set([po.id])],
        })
        shipment.action_mark_in_transit()

        init = self.env["stock.lot"].action_pos_get_init_data()
        self.assertTrue(any(l["id"] == boveda_loc.id for l in init["locations"]))
        self.assertTrue(any(s["id"] == shipment.id for s in init["active_shipments"]))

        # Confirm reception via POS into Bóveda Principal
        res = self.env["stock.lot"].action_pos_receive_and_update(
            lot.id,
            {
                "location_id": boveda_loc.id,
                "shipment_id": shipment.id,
                "add_stock": True,
                "receive_qty": 1.0,
                "state": "available",
            },
        )
        self.assertEqual(res["receipt_info"]["mode"], "picking")
        self.assertEqual(res["receipt_info"]["picking_name"], picking.name)
        self.assertEqual(picking.state, "done")

        # Verify stock landed in the exact chosen sub-location
        quant = self.env["stock.quant"].search([
            ("lot_id", "=", lot.id),
            ("location_id", "=", boveda_loc.id),
        ], limit=1)
        self.assertEqual(quant.quantity, 1.0)
        self.assertEqual(shipment.state, "received")

    def test_10_purchase_cockpit_advance_undo_shipment_and_vendor_scorecard(self):
        """Purchase Cockpit: quick PO, stage advance + undo, group into shipment, shipment sync, vendor scorecard."""
        vendor = self.env["res.partner"].create({
            "name": "Maitri Diamonds Test",
            "email": "sales@maitri.example.com",
        })
        created = self.env["purchase.order"].action_gem_purchase_create_quick_po({
            "partner_id": vendor.id,
            "kind": "diamond_nat",
            "qty": 1.0,
            "price_unit": 72000.0,
            "description": "Oval 1.50ct E VVS1 GIA 88112233",
            "partner_ref": "INV-MT-01",
            "confirm_now": True,
        })
        po = self.env["purchase.order"].browse(created["order_id"])
        self.assertEqual(po.state, "purchase")
        self.assertEqual(po.gem_purchase_stage, "requested")

        # Advance to invoiced, then Undo back to requested
        adv = self.env["purchase.order"].action_gem_purchase_advance_stage([po.id], "invoiced")
        self.assertEqual(adv["updated"], 1)
        self.assertEqual(po.gem_purchase_stage, "invoiced")
        self.assertTrue(po.gem_date_invoiced)

        undo = self.env["purchase.order"].action_gem_purchase_undo_stage(adv["prev_entries"])
        self.assertEqual(undo["reverted"], 1)
        self.assertEqual(po.gem_purchase_stage, "requested")

        # Group PO into a brand-new Traffic Shipment
        grp = self.env["purchase.order"].action_gem_purchase_group_to_shipment(
            [po.id],
            new_shipment_vals={
                "carrier": "fedex",
                "tracking_number": "FDX-777888",
                "origin_hub": "india",
                "eta_monterrey": "2026-12-20",
            },
        )
        self.assertEqual(grp["grouped_count"], 1)
        self.assertEqual(po.gem_purchase_stage, "shipped")
        shipment = self.env["corpdiam.gem.shipment"].browse(grp["shipment_id"])
        shipment.action_mark_customs()
        self.assertEqual(po.gem_purchase_stage, "customs")

        # Verify Cockpit data & 3-tab Vendor Scorecard
        cockpit = self.env["purchase.order"].action_gem_purchase_cockpit_data({"stage": "active"})
        self.assertTrue(any(o["id"] == po.id for o in cockpit["orders"]))
        self.assertTrue(any(v["id"] == vendor.id for v in cockpit["vendors"]))

        vdetail = self.env["purchase.order"].action_gem_purchase_vendor_detail(vendor.id)
        self.assertEqual(vdetail["vendor"]["name"], vendor.name)
        self.assertGreaterEqual(vdetail["summary"]["total_orders"], 1)
        self.assertGreaterEqual(vdetail["summary"]["total_purchased"], 72000.0)
