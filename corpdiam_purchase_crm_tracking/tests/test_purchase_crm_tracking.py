from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestCorpdiamPurchaseCrmTracking(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin_user = cls.env.ref("base.user_admin")
        cls.company_enabled = cls.env["res.company"].create({"name": "CorpDiam Tracking Activo"})
        cls.company_disabled = cls.env["res.company"].create({"name": "CorpDiam Tracking Inactivo"})

        cls.admin_user.write({
            "company_ids": [
                Command.link(cls.company_enabled.id),
                Command.link(cls.company_disabled.id),
            ],
        })

        grp_pct_user = cls.env.ref("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_user")
        grp_pct_mgr = cls.env.ref("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_manager")
        grp_purchase_user = cls.env.ref("purchase.group_purchase_user")
        grp_sales_user = cls.env.ref("sales_team.group_sale_salesman")
        grp_approval_user = cls.env.ref("approvals.group_approval_user")
        grp_stock_user = cls.env.ref("stock.group_stock_user")

        cls.buyer_user = cls.env["res.users"].create({
            "name": "Comprador Tracking Test",
            "login": "pct_buyer_test",
            "email": "pct_buyer@example.com",
            "notification_type": "inbox",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id, cls.company_disabled.id])],
            "group_ids": [Command.set([grp_pct_user.id, grp_purchase_user.id])],
        })
        cls.inventory_user = cls.env["res.users"].create({
            "name": "Inventario Tracking Test",
            "login": "pct_inventory_test",
            "email": "pct_inventory@example.com",
            "notification_type": "inbox",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id])],
            "group_ids": [Command.set([grp_pct_user.id, grp_stock_user.id])],
        })
        cls.salesperson_user = cls.env["res.users"].create({
            "name": "Vendedor CRM Tracking Test",
            "login": "pct_sales_test",
            "email": "pct_sales@example.com",
            "notification_type": "inbox",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id, cls.company_disabled.id])],
            "group_ids": [Command.set([grp_pct_user.id, grp_sales_user.id, grp_approval_user.id])],
        })
        cls.manager_user = cls.env["res.users"].create({
            "name": "Admin Tracking Test",
            "login": "pct_manager_test",
            "email": "pct_manager@example.com",
            "notification_type": "inbox",
            "company_id": cls.company_enabled.id,
            "company_ids": [Command.set([cls.company_enabled.id, cls.company_disabled.id])],
            "group_ids": [Command.set([grp_pct_mgr.id, grp_purchase_user.id, grp_sales_user.id])],
        })
        cls.other_company_user = cls.env["res.users"].create({
            "name": "Usuario Otra Empresa PCT",
            "login": "pct_other_co_test",
            "email": "pct_other@example.com",
            "notification_type": "inbox",
            "company_id": cls.company_disabled.id,
            "company_ids": [Command.set([cls.company_disabled.id])],
            "group_ids": [Command.set([grp_pct_user.id, grp_purchase_user.id])],
        })

        cls.company_enabled.write({
            "purchase_crm_tracking_enabled": True,
            "crm_followup_days": 3,
            "crm_followup_stage_name": "Cotización Enviada",
            "crm_hold_stage_name": "Hold de Productos",
            "crm_hold_purchase_user_id": cls.buyer_user.id,
            "crm_hold_inventory_user_id": cls.inventory_user.id,
            "purchase_hold_cutoff_note": "Corte: USA antes de 2:00 p.m. / India antes de 5:30 p.m.",
        })

        cls.vendor_a = cls.env["res.partner"].create({
            "name": "Proveedor Diamantes Test A",
            "email": "vendor_a_pct@example.com",
        })
        cls.vendor_b = cls.env["res.partner"].create({
            "name": "Proveedor Diamantes Test B",
            "email": "vendor_b_pct@example.com",
        })
        cls.customer = cls.env["res.partner"].create({
            "name": "Cliente Joyería PCT",
            "email": "customer_pct@example.com",
        })

        cls.product_diamond = cls.env["product.product"].create({
            "name": "Diamante Lab 1.5ct PCT",
            "type": "consu",
            "list_price": 25000.0,
            "standard_price": 12000.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })
        cls.product_mount = cls.env["product.product"].create({
            "name": "Montura Oro Blanco 18k PCT",
            "type": "consu",
            "list_price": 8000.0,
            "standard_price": 4000.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })

        cls.stage_solicitado = cls.env.ref("corpdiam_purchase_crm_tracking.purchase_stage_solicitado")
        cls.stage_negociacion = cls.env.ref("corpdiam_purchase_crm_tracking.purchase_stage_en_negociacion")
        cls.stage_confirmado = cls.env.ref("corpdiam_purchase_crm_tracking.purchase_stage_confirmado")

        CrmStage = cls.env["crm.stage"].sudo()
        cls.crm_stage_new = CrmStage.search([("name", "=", "Nuevo")], limit=1) or CrmStage.create({
            "name": "Nuevo",
            "sequence": 1,
        })
        cls.crm_stage_sent = CrmStage.search([("name", "=", "Cotización Enviada")], limit=1) or CrmStage.create({
            "name": "Cotización Enviada",
            "sequence": 20,
        })
        cls.crm_stage_hold = CrmStage.search([("name", "=", "Hold de Productos")], limit=1) or CrmStage.create({
            "name": "Hold de Productos",
            "sequence": 30,
        })
        cls.crm_stage_custom = CrmStage.create({
            "name": "Cotización Personalizada PCT",
            "sequence": 25,
        })

        cls.approval_category = cls.env["approval.category"].sudo().create({
            "name": "Crear solicitudes de cotización",
            "company_id": cls.company_enabled.id,
            "has_product": "optional",
            "approval_minimum": 1,
        })
        cls.approval_category_disabled = cls.env["approval.category"].sudo().create({
            "name": "Crear solicitudes de cotización",
            "company_id": cls.company_disabled.id,
            "has_product": "optional",
            "approval_minimum": 1,
        })

    def test_01_company_defaults_settings_data_and_security(self):
        """Defaults, res.config.settings toggle, seed data, and Odoo 19 res.groups hierarchy."""
        fresh_company = self.env["res.company"].create({"name": "Fresh PCT Off"})
        self.admin_user.write({"company_ids": [Command.link(fresh_company.id)]})
        self.assertFalse(fresh_company.purchase_crm_tracking_enabled)
        self.assertEqual(fresh_company.crm_followup_days, 3)
        self.assertEqual(fresh_company.crm_followup_stage_name, "Cotización Enviada")
        self.assertEqual(fresh_company.crm_hold_stage_name, "Hold de Productos")
        self.assertEqual(
            fresh_company.purchase_hold_cutoff_note,
            "Corte: USA antes de 2:00 p.m. / India antes de 5:30 p.m.",
        )
        self.assertFalse(self.company_disabled.purchase_crm_tracking_enabled)

        with self.assertRaises(ValidationError):
            fresh_company.write({"crm_followup_days": -1})

        # Verify res.config.settings Many2many company switcher.
        settings = self.env["res.config.settings"].with_user(self.admin_user).with_company(
            self.company_enabled
        ).create({
            "purchase_crm_tracking_company_ids": [Command.set([self.company_enabled.id, fresh_company.id])],
        })
        settings.set_values()
        self.assertTrue(fresh_company.purchase_crm_tracking_enabled)
        self.assertFalse(self.company_disabled.purchase_crm_tracking_enabled)

        settings_off = self.env["res.config.settings"].with_user(self.admin_user).with_company(
            self.company_enabled
        ).create({
            "purchase_crm_tracking_company_ids": [Command.set([self.company_enabled.id])],
        })
        settings_off.set_values()
        self.assertFalse(fresh_company.purchase_crm_tracking_enabled)

        # Verify 6 purchase stages & 3 mail activity types exist.
        stages = self.env["corpdiam.purchase.stage"].search([])
        stage_names = stages.mapped("name")
        for expected in (
            "Solicitado",
            "En negociación",
            "Confirmado",
            "En tránsito",
            "En aduana",
            "Recibido",
        ):
            self.assertIn(expected, stage_names)

        self.assertTrue(
            self.env.ref("corpdiam_purchase_crm_tracking.mail_activity_type_confirm_vendor_hold").exists()
        )
        self.assertTrue(
            self.env.ref("corpdiam_purchase_crm_tracking.mail_activity_type_confirm_shipping_sheet").exists()
        )
        self.assertTrue(
            self.env.ref("corpdiam_purchase_crm_tracking.mail_activity_type_appointment").exists()
        )

        # Verify security groups & res.users role selector.
        grp_user = self.env.ref("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_user")
        grp_mgr = self.env.ref("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_manager")
        self.assertTrue(self.buyer_user.has_group("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_user"))
        self.assertFalse(self.buyer_user.has_group("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_manager"))
        self.assertTrue(self.manager_user.has_group("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_manager"))
        self.assertTrue(self.manager_user.has_group("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_user"))
        self.assertTrue(self.admin_user.has_group("corpdiam_purchase_crm_tracking.group_purchase_crm_tracking_manager"))

        self.assertEqual(self.buyer_user.purchase_crm_tracking_role, "user")
        self.assertEqual(self.manager_user.purchase_crm_tracking_role, "manager")
        self.buyer_user.purchase_crm_tracking_role = "manager"
        self.assertIn(grp_mgr, self.buyer_user.group_ids)
        self.buyer_user.purchase_crm_tracking_role = "user"
        self.assertNotIn(grp_mgr, self.buyer_user.group_ids)
        self.assertIn(grp_user, self.buyer_user.group_ids)

        # Standard tracking user cannot create/unlink purchase stages.
        with self.assertRaises(AccessError):
            self.env["corpdiam.purchase.stage"].with_user(self.buyer_user).create({"name": "Prohibida"})

    def test_02_purchase_stage_history_duration_pivot_and_isolation(self):
        """Stage changes on enabled PO compute hours and create history rows; disabled company is untouched."""
        PurchaseOrder = self.env["purchase.order"].with_user(self.buyer_user).with_company(self.company_enabled)
        po = PurchaseOrder.create({
            "partner_id": self.vendor_a.id,
            "company_id": self.company_enabled.id,
            "user_id": self.buyer_user.id,
            "purchase_stage_id": self.stage_solicitado.id,
            "purchase_substatus": "waiting_supplier",
            "order_line": [
                Command.create({
                    "product_id": self.product_diamond.id,
                    "product_qty": 1.0,
                    "price_unit": 10000.0,
                })
            ],
        })
        self.assertTrue(po.stage_entered_at)
        self.assertEqual(po.last_recorded_stage_id, self.stage_solicitado)
        self.assertEqual(po.purchase_stage_history_count, 0)

        # Simulate 4.5 hours spent in 'Solicitado'.
        past_entered = fields.Datetime.now() - timedelta(hours=4, minutes=30)
        po.write({"stage_entered_at": past_entered})

        # Move to 'En negociación' -> creates 1st history record.
        po.write({
            "purchase_stage_id": self.stage_negociacion.id,
            "purchase_substatus": "quality_review",
        })
        self.assertEqual(po.purchase_stage_history_count, 1)
        hist1 = po.purchase_stage_history_ids[0]
        self.assertEqual(hist1.name, f"{po.name} - {self.stage_solicitado.name}")
        self.assertEqual(hist1.purchase_order_id, po)
        self.assertEqual(hist1.stage_id, self.stage_solicitado)
        self.assertEqual(hist1.partner_id, self.vendor_a)
        self.assertEqual(hist1.company_id, self.company_enabled)
        self.assertEqual(hist1.date_start, past_entered)
        self.assertAlmostEqual(hist1.duration_hours, 4.5, delta=0.1)
        self.assertAlmostEqual(po.last_stage_duration_hours, 4.5, delta=0.1)
        self.assertEqual(po.last_recorded_stage_id, self.stage_negociacion)

        # Re-writing the same stage or another field must NOT duplicate history.
        po.write({"purchase_stage_id": self.stage_negociacion.id, "partner_ref": "REF-SEG-01"})
        self.assertEqual(po.purchase_stage_history_count, 1)

        # Simulate 2.0 hours in 'En negociación' and move to 'Confirmado'.
        po.write({"stage_entered_at": fields.Datetime.now() - timedelta(hours=2)})
        po.write({
            "purchase_stage_id": self.stage_confirmado.id,
            "purchase_substatus": "pending_invoice",
        })
        self.assertEqual(po.purchase_stage_history_count, 2)
        latest_hist = po.purchase_stage_history_ids.filtered(
            lambda h: h.stage_id == self.stage_negociacion
        )
        self.assertEqual(len(latest_hist), 1)
        self.assertAlmostEqual(latest_hist.duration_hours, 2.0, delta=0.1)

        # Verify Kanban group_expand returns all stages in order.
        expanded_stages = self.env["purchase.order"]._read_group_purchase_stage_ids(
            self.env["corpdiam.purchase.stage"], []
        )
        self.assertIn(self.stage_solicitado, expanded_stages)
        self.assertIn(self.stage_confirmado, expanded_stages)

        # Verify Pivot read_group works across stages and partners.
        po_b = PurchaseOrder.create({
            "partner_id": self.vendor_b.id,
            "company_id": self.company_enabled.id,
            "purchase_stage_id": self.stage_solicitado.id,
        })
        po_b.write({"stage_entered_at": fields.Datetime.now() - timedelta(hours=3)})
        po_b.write({"purchase_stage_id": self.stage_negociacion.id})

        groups = self.env["corpdiam.purchase.stage.history"].sudo().read_group(
            [("company_id", "=", self.company_enabled.id), ("stage_id", "=", self.stage_solicitado.id)],
            ["duration_hours:sum"],
            ["partner_id"],
        )
        by_partner = {g["partner_id"][0]: g["duration_hours"] for g in groups if g.get("partner_id")}
        self.assertAlmostEqual(by_partner[self.vendor_a.id], 4.5, delta=0.1)
        self.assertAlmostEqual(by_partner[self.vendor_b.id], 3.0, delta=0.1)

        # Multi-company ir.rule isolation: user in company_disabled sees 0 history rows of company_enabled.
        hidden_rows = self.env["corpdiam.purchase.stage.history"].with_user(self.other_company_user).with_company(
            self.company_disabled
        ).search([("company_id", "=", self.company_enabled.id)])
        self.assertFalse(hidden_rows)

        # Disabled company PO must NOT record stage history.
        po_dis = self.env["purchase.order"].with_user(self.other_company_user).with_company(
            self.company_disabled
        ).create({
            "partner_id": self.vendor_a.id,
            "company_id": self.company_disabled.id,
            "purchase_stage_id": self.stage_solicitado.id,
        })
        po_dis.write({"purchase_stage_id": self.stage_negociacion.id})
        self.assertFalse(po_dis.stage_entered_at)
        self.assertFalse(po_dis.last_recorded_stage_id)
        self.assertEqual(po_dis.purchase_stage_history_count, 0)

    def test_03_purchase_vendor_hold_activity_on_confirm(self):
        """Confirming a PO in an enabled company creates 'Confirmar Hold Proveedor' due in 1 day."""
        hold_type = self.env.ref("corpdiam_purchase_crm_tracking.mail_activity_type_confirm_vendor_hold")
        po = self.env["purchase.order"].with_user(self.buyer_user).with_company(self.company_enabled).create({
            "partner_id": self.vendor_a.id,
            "company_id": self.company_enabled.id,
            "user_id": self.buyer_user.id,
            "order_line": [
                Command.create({
                    "product_id": self.product_diamond.id,
                    "product_qty": 1.0,
                    "price_unit": 9500.0,
                })
            ],
        })
        po.button_confirm()
        self.assertEqual(po.state, "purchase")

        hold_acts = po.activity_ids.filtered(lambda a: a.activity_type_id == hold_type)
        self.assertEqual(len(hold_acts), 1)
        self.assertEqual(hold_acts.user_id, self.buyer_user)
        self.assertEqual(hold_acts.date_deadline, fields.Date.context_today(po) + timedelta(days=1))
        self.assertIn("Corte: USA antes de 2:00 p.m. / India antes de 5:30 p.m.", hold_acts.note or "")

        # Re-writing state='purchase' must not duplicate open activity.
        po.write({"state": "purchase"})
        self.assertEqual(len(po.activity_ids.filtered(lambda a: a.activity_type_id == hold_type)), 1)

        # Disabled company creates no Confirmar Hold Proveedor activity.
        po_dis = self.env["purchase.order"].with_user(self.other_company_user).with_company(
            self.company_disabled
        ).create({
            "partner_id": self.vendor_a.id,
            "company_id": self.company_disabled.id,
            "user_id": self.other_company_user.id,
            "order_line": [
                Command.create({
                    "product_id": self.product_diamond.id,
                    "product_qty": 1.0,
                    "price_unit": 9500.0,
                })
            ],
        })
        po_dis.button_confirm()
        self.assertEqual(po_dis.state, "purchase")
        self.assertFalse(po_dis.activity_ids.filtered(lambda a: a.activity_type_id == hold_type))

    def test_04_crm_quotation_followup_72h_without_duplicates(self):
        """Moving opportunity to Cotización Enviada schedules 3-day follow-up once for salesperson."""
        lead = self.env["crm.lead"].with_user(self.salesperson_user).with_company(self.company_enabled).create({
            "name": "Anillo Compromiso Diamante",
            "partner_id": self.customer.id,
            "user_id": self.salesperson_user.id,
            "company_id": self.company_enabled.id,
            "stage_id": self.crm_stage_new.id,
            "type": "opportunity",
        })
        self.assertFalse(lead.activity_ids)

        # Move to Cotización Enviada -> creates 1 'Dar seguimiento' activity due in 3 days.
        lead.write({"stage_id": self.crm_stage_sent.id})
        followups = lead.activity_ids.filtered(lambda a: a.summary == "Dar seguimiento")
        self.assertEqual(len(followups), 1)
        self.assertEqual(followups.user_id, self.salesperson_user)
        self.assertEqual(followups.date_deadline, fields.Date.context_today(lead) + timedelta(days=3))

        # Editing lead or moving away and back while open does NOT duplicate.
        lead.write({"name": "Anillo Compromiso Diamante Editado"})
        lead.write({"stage_id": self.crm_stage_new.id})
        lead.write({"stage_id": self.crm_stage_sent.id})
        followups = lead.activity_ids.filtered(lambda a: a.summary == "Dar seguimiento")
        self.assertEqual(len(followups), 1)

        # Custom days & stage name per company.
        company_custom = self.env["res.company"].create({"name": "CorpDiam CRM Custom"})
        company_custom.write({
            "purchase_crm_tracking_enabled": True,
            "crm_followup_days": 5,
            "crm_followup_stage_name": "Cotización Personalizada PCT",
        })
        self.salesperson_user.write({"company_ids": [Command.link(company_custom.id)]})
        lead_custom = self.env["crm.lead"].with_user(self.salesperson_user).with_company(company_custom).create({
            "name": "Oportunidad Custom 5 días",
            "user_id": self.salesperson_user.id,
            "company_id": company_custom.id,
            "stage_id": self.crm_stage_new.id,
            "type": "opportunity",
        })
        lead_custom.write({"stage_id": self.crm_stage_custom.id})
        custom_acts = lead_custom.activity_ids.filtered(lambda a: a.summary == "Dar seguimiento")
        self.assertEqual(len(custom_acts), 1)
        self.assertEqual(custom_acts.date_deadline, fields.Date.context_today(lead_custom) + timedelta(days=5))

        # Disabled company creates no follow-up activity.
        lead_dis = self.env["crm.lead"].with_user(self.salesperson_user).with_company(self.company_disabled).create({
            "name": "Oportunidad Empresa Inactiva",
            "user_id": self.salesperson_user.id,
            "company_id": self.company_disabled.id,
            "stage_id": self.crm_stage_new.id,
            "type": "opportunity",
        })
        lead_dis.write({"stage_id": self.crm_stage_sent.id})
        self.assertFalse(lead_dis.activity_ids.filtered(lambda a: a.summary == "Dar seguimiento"))

    def test_05_crm_hold_products_two_activities(self):
        """Moving opportunity to Hold de Productos schedules 2 activities (Purchasing & Inventory)."""
        lead = self.env["crm.lead"].with_user(self.salesperson_user).with_company(self.company_enabled).create({
            "name": "Apartado Piedra 2ct",
            "partner_id": self.customer.id,
            "user_id": self.salesperson_user.id,
            "company_id": self.company_enabled.id,
            "stage_id": self.crm_stage_new.id,
            "type": "opportunity",
        })

        lead.write({"stage_id": self.crm_stage_hold.id})
        hold_acts = lead.activity_ids.filtered(lambda a: a.summary == "Hold: producto por comprar")
        self.assertEqual(len(hold_acts), 2)
        self.assertEqual(
            set(hold_acts.mapped("user_id").ids),
            {self.buyer_user.id, self.inventory_user.id},
        )
        for act in hold_acts:
            self.assertIn("tiempo de apartado", (act.note or "").lower())

        # Re-entering Hold while activities are still open must not duplicate.
        lead.write({"stage_id": self.crm_stage_new.id})
        lead.write({"stage_id": self.crm_stage_hold.id})
        self.assertEqual(
            len(lead.activity_ids.filtered(lambda a: a.summary == "Hold: producto por comprar")),
            2,
        )

        # Disabled company creates no Hold activities.
        lead_dis = self.env["crm.lead"].with_user(self.salesperson_user).with_company(self.company_disabled).create({
            "name": "Hold Empresa Inactiva",
            "user_id": self.salesperson_user.id,
            "company_id": self.company_disabled.id,
            "stage_id": self.crm_stage_new.id,
            "type": "opportunity",
        })
        lead_dis.write({"stage_id": self.crm_stage_hold.id})
        self.assertFalse(lead_dis.activity_ids.filtered(lambda a: a.summary == "Hold: producto por comprar"))

    def test_06_approval_request_autocomplete_from_sale_order(self):
        """Linking sale.order on approval.request copies real product lines, merges preceding notes, and avoids duplicates."""
        so = self.env["sale.order"].with_user(self.salesperson_user).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson_user.id,
            "order_line": [
                Command.create({
                    "display_type": "line_section",
                    "name": "Sección Piedra Central",
                    "sequence": 1,
                }),
                Command.create({
                    "display_type": "line_note",
                    "name": "Color D-E / VVS1",
                    "sequence": 2,
                }),
                Command.create({
                    "display_type": "line_note",
                    "name": "Certificado GIA obligatorio",
                    "sequence": 3,
                }),
                Command.create({
                    "product_id": self.product_diamond.id,
                    "name": "Diamante Lab 1.5ct Oval",
                    "product_uom_qty": 2.0,
                    "price_unit": 25000.0,
                    "sequence": 4,
                }),
                Command.create({
                    "product_id": self.product_mount.id,
                    "name": "Montura Oro Blanco 18k",
                    "product_uom_qty": 1.0,
                    "price_unit": 8000.0,
                    "sequence": 5,
                }),
                Command.create({
                    "display_type": "line_note",
                    "name": "Nota suelta final",
                    "sequence": 6,
                }),
            ],
        })

        so_alt = self.env["sale.order"].with_user(self.salesperson_user).with_company(self.company_enabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_enabled.id,
            "user_id": self.salesperson_user.id,
            "order_line": [
                Command.create({
                    "product_id": self.product_mount.id,
                    "name": "Montura Única Alternativa",
                    "product_uom_qty": 3.0,
                    "price_unit": 8000.0,
                }),
            ],
        })

        # 1) Create directly with source_sale_order_id.
        req = self.env["approval.request"].with_user(self.salesperson_user).with_company(
            self.company_enabled
        ).create({
            "name": "Cotizar piedras SO",
            "category_id": self.approval_category.id,
            "request_owner_id": self.salesperson_user.id,
            "company_id": self.company_enabled.id,
            "source_sale_order_id": so.id,
        })
        self.assertEqual(len(req.product_line_ids), 2)
        line_diamond = req.product_line_ids.filtered(lambda l: l.product_id == self.product_diamond)
        line_mount = req.product_line_ids.filtered(lambda l: l.product_id == self.product_mount)
        self.assertEqual(line_diamond.quantity, 2.0)
        self.assertEqual(
            line_diamond.description,
            "Diamante Lab 1.5ct Oval | Notas: Color D-E / VVS1 / Certificado GIA obligatorio",
        )
        self.assertEqual(line_mount.quantity, 1.0)
        self.assertEqual(line_mount.description, "Montura Oro Blanco 18k")

        # 2) Writing same source_sale_order_id again does NOT duplicate.
        req.write({"source_sale_order_id": so.id})
        self.assertEqual(len(req.product_line_ids), 2)

        # 3) Switching source_sale_order_id replaces copied lines with new SO's lines.
        req.write({"source_sale_order_id": so_alt.id})
        self.assertEqual(len(req.product_line_ids), 1)
        self.assertEqual(req.product_line_ids.product_id, self.product_mount)
        self.assertEqual(req.product_line_ids.quantity, 3.0)

        # 4) Form onchange + save populates lines once and avoids duplicates upon save.
        req_form = Form(
            self.env["approval.request"].with_user(self.salesperson_user).with_company(self.company_enabled)
        )
        req_form.name = "Aprobación desde Form"
        req_form.category_id = self.approval_category
        req_form.source_sale_order_id = so
        self.assertEqual(len(req_form.product_line_ids), 2)
        saved_req = req_form.save()
        self.assertEqual(len(saved_req.product_line_ids), 2)

        # 5) Disabled company does NOT auto-copy product lines.
        so_dis = self.env["sale.order"].with_user(self.salesperson_user).with_company(self.company_disabled).create({
            "partner_id": self.customer.id,
            "company_id": self.company_disabled.id,
            "order_line": [
                Command.create({
                    "product_id": self.product_diamond.id,
                    "product_uom_qty": 1.0,
                    "price_unit": 1000.0,
                }),
            ],
        })
        req_dis = self.env["approval.request"].with_user(self.salesperson_user).with_company(
            self.company_disabled
        ).create({
            "name": "Aprobación Empresa Inactiva",
            "category_id": self.approval_category_disabled.id,
            "request_owner_id": self.salesperson_user.id,
            "company_id": self.company_disabled.id,
            "source_sale_order_id": so_dis.id,
        })
        self.assertFalse(req_dis.product_line_ids)

    def test_07_views_render_cleanly(self):
        """Render inherited Purchase, Approval, ResUsers, Settings, Stage, and History views."""
        po_form = Form(self.env["purchase.order"].with_user(self.buyer_user).with_company(self.company_enabled))
        po_form.partner_id = self.vendor_a
        po_form.purchase_stage_id = self.stage_solicitado
        po_form.purchase_substatus = "waiting_supplier"
        po = po_form.save()
        self.assertEqual(po.purchase_stage_id, self.stage_solicitado)
        self.assertEqual(po.purchase_substatus, "waiting_supplier")

        user_form = Form(self.buyer_user.with_user(self.admin_user), view="base.view_users_form")
        self.assertEqual(user_form.purchase_crm_tracking_role, "user")

        settings_form = Form(
            self.env["res.config.settings"].with_user(self.admin_user).with_company(self.company_enabled)
        )
        self.assertIn(self.company_enabled, settings_form.purchase_crm_tracking_company_ids)

        # Ensure pivot, list, and kanban views exist and compile cleanly via get_views.
        self.env["corpdiam.purchase.stage.history"].get_views(
            [(False, "pivot"), (False, "list"), (False, "search")]
        )
        self.env["purchase.order"].get_views(
            [(False, "kanban"), (False, "form"), (False, "search")]
        )
        self.env["crm.lead"].get_views([(False, "search")])

