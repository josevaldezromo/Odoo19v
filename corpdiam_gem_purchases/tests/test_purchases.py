from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCorpdiamGemPurchases(TransactionCase):
    def test_01_commitment_requisition_replacement_cost_and_sourcing(self):
        v = self.env["purchase.order"].action_gem_purchase_create_vendor("Sheetal Test", "sales@sheetal.test", "555-1234")
        created = self.env["purchase.order"].action_gem_purchase_create_quick_po({
            "partner_id": v["id"],
            "kind": "diamond_lab",
            "qty": 1.0,
            "price_unit": 35000.0,
            "description": "Radiant 2.00ct E VVS2",
            "confirm_now": True,
        })
        po = self.env["purchase.order"].browse(created["order_id"])

        self.env["purchase.order"].action_gem_purchase_set_commitment(po.id, "2026-12-18")
        self.assertEqual(str(po.gem_commitment_date), "2026-12-18")

        self.env["purchase.order"].action_gem_purchase_toggle_requisition(po.id)
        self.assertTrue(po.gem_is_requisition)

        self.env["purchase.order"].action_gem_purchase_mark_replacement(po.id, "Piedra vendida por proveedor")
        self.assertTrue(po.gem_is_replacement)

        self.env["purchase.order"].action_gem_purchase_update_line_cost(po.order_line[0].id, 38500.0)
        self.assertEqual(po.order_line[0].price_unit, 38500.0)

        self.env["purchase.order"].action_gem_purchase_post_comment(po.id, "Seguimiento con proveedor confirmado")
        queue = self.env["purchase.order"].action_gem_purchase_sourcing_queue()
        self.assertIsInstance(queue, list)
        bills = self.env["purchase.order"].action_gem_purchase_vendor_bills("all")
        self.assertIsInstance(bills, list)

    def test_02_rfq_memo_consignment_and_vendor_return_rma(self):
        PO = self.env["purchase.order"]
        Memo = self.env["corpdiam.vendor.memo"]
        RMA = self.env["corpdiam.vendor.return"]

        vendor = PO.action_gem_purchase_create_vendor("KGK Diamonds Memo", "memo@kgk.test", "555-9999")
        vid = vendor["id"]

        # 1. RFQ flow: create draft -> mark sent -> confirm to PO
        rfq_res = PO.action_gem_purchase_create_rfq({
            "partner_id": vid,
            "kind": "diamond_nat",
            "qty": 1.0,
            "price_unit": 42000.0,
            "description": "Oval 1.50ct D IF GIA RFQ",
        })
        rfq = PO.browse(rfq_res["order_id"])
        self.assertEqual(rfq.state, "draft")
        PO.action_gem_purchase_mark_rfq_sent(rfq.id)
        self.assertEqual(rfq.state, "sent")
        rfq_list = PO.action_gem_purchase_rfq_list("Oval 1.50ct")
        self.assertTrue(any(r["id"] == rfq.id for r in rfq_list))
        PO.action_gem_purchase_confirm_rfq(rfq.id)
        self.assertEqual(rfq.state, "purchase")

        # 2. Vendor Memo / Consignment flow: create with indirects + 2 pieces -> 1 sold, 1 returned -> 1-click settlement PO
        memo_res = Memo.action_purchase_create_memo({
            "partner_id": vid,
            "memo_ref": "MEMO-KGK-2026-01",
            "requester_name": "Paulina",
            "term_days": 90,
            "indirect_cost_mxn": 4500.0,
            "indirect_cost_notes": "Shipping FedEx + Chivero",
            "first_vendor_folio": "KGK-101",
            "first_stock_folio": "V-MEMO-101",
            "first_description": "Emerald 2.10ct F VVS1",
            "first_kind": "diamond_nat",
            "first_vendor_cost": 50000.0,
            "activate_now": True,
        })
        memo = Memo.browse(memo_res["id"])
        self.assertTrue(memo.name.startswith("MEMO-"))
        self.assertEqual(memo.state, "active")
        self.assertEqual(memo.consignment_pieces, 1)
        self.assertTrue(memo.line_ids[0].lot_id.gem_is_memo)

        # Add second piece
        add_res = Memo.action_purchase_add_memo_line(memo.id, {
            "vendor_folio": "KGK-102",
            "stock_folio": "V-MEMO-102",
            "description": "Cushion 1.20ct G VS1",
            "kind": "diamond_nat",
            "vendor_cost": 28000.0,
        })
        self.assertEqual(memo.total_pieces, 2)
        line1 = memo.line_ids.filtered(lambda l: l.vendor_folio == "KGK-101")
        line2 = memo.line_ids.filtered(lambda l: l.vendor_folio == "KGK-102")

        # Mark line1 Sold and line2 Returned
        Memo.action_purchase_memo_line_status(line1.id, "sold")
        Memo.action_purchase_memo_line_status(line2.id, "returned", "Sin movimiento en 30 días")
        self.assertEqual(memo.sold_unbilled_pieces, 1)
        self.assertEqual(memo.returned_pieces, 1)

        # 1-click monthly settlement PO -> ONLY bills line1 (50,000), closes memo!
        settle = Memo.action_purchase_memo_settle(memo.id)
        settlement_po = PO.browse(settle["po_id"])
        self.assertEqual(settlement_po.state, "purchase")
        self.assertEqual(len(settlement_po.order_line), 1)
        self.assertEqual(settlement_po.order_line[0].price_unit, 50000.0)
        self.assertEqual(memo.state, "closed")

        # 3. Vendor Return (RMA) for defective / wrong gold color piece
        rma_res = RMA.action_purchase_create_return({
            "partner_id": vid,
            "folio_ref": "J-00987",
            "purchase_order_id": rfq.id,
            "reason": "wrong_gold_color",
            "description": "Se pidió en oro rosa 18k y llegó en oro amarillo.",
        })
        rma = RMA.browse(rma_res["id"])
        self.assertTrue(rma.name.startswith("DEV-"))
        self.assertEqual(rma.state, "reported")
        RMA.action_purchase_return_transition(rma.id, "ship", "FDX-RET-999")
        self.assertEqual(rma.state, "shipped")
        self.assertEqual(rma.tracking_return, "FDX-RET-999")
        RMA.action_purchase_return_transition(rma.id, "replacement", "Proveedor envió reemplazo correcto")
        self.assertEqual(rma.state, "resolved")
        self.assertEqual(rma.resolution_type, "replacement")
