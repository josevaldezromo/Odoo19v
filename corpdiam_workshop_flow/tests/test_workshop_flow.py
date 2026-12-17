import base64
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestCorpdiamWorkshopFlow(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin_user = cls.env.ref("base.user_admin")
        cls.company_commercial = cls.env["res.company"].create({"name": "Comercial Joyería Test"})
        cls.company_taller = cls.env["res.company"].create({"name": "Taller Test"})
        cls.company_disabled = cls.env["res.company"].create({"name": "Empresa Deshabilitada Test"})

        cls.admin_user.write({
            "company_ids": [
                Command.link(cls.company_commercial.id),
                Command.link(cls.company_taller.id),
                Command.link(cls.company_disabled.id),
            ],
        })

        grp_req = cls.env.ref("corpdiam_workshop_flow.group_workshop_requester")
        grp_mgr = cls.env.ref("corpdiam_workshop_flow.group_workshop_manager")
        grp_sale = cls.env.ref("sales_team.group_sale_salesman")
        grp_purchase = cls.env.ref("purchase.group_purchase_user")
        grp_project_mgr = cls.env.ref("project.group_project_manager")
        grp_project_stages = cls.env.ref("project.group_project_stages")

        cls.requester_user = cls.env["res.users"].create({
            "name": "Vendedora Solicitante",
            "login": "wf_requester_test",
            "email": "requester@example.com",
            "company_id": cls.company_commercial.id,
            "company_ids": [Command.set([cls.company_commercial.id, cls.company_disabled.id])],
            "group_ids": [Command.set([grp_req.id, grp_sale.id])],
        })
        cls.plain_sales_user = cls.env["res.users"].create({
            "name": "Vendedor Sin Rol Taller",
            "login": "wf_plain_sales_test",
            "email": "plain@example.com",
            "company_id": cls.company_commercial.id,
            "company_ids": [Command.set([cls.company_commercial.id])],
            "group_ids": [Command.set([grp_sale.id])],
        })
        cls.taller_manager = cls.env["res.users"].create({
            "name": "Gerente Taller",
            "login": "wf_taller_mgr_test",
            "email": "tallermgr@example.com",
            "company_id": cls.company_taller.id,
            "company_ids": [Command.set([cls.company_taller.id, cls.company_commercial.id])],
            "group_ids": [Command.set([grp_mgr.id, grp_project_mgr.id, grp_project_stages.id, grp_sale.id, grp_purchase.id])],
        })
        cls.costing_user = cls.env["res.users"].create({
            "name": "Responsable Costeo",
            "login": "wf_costing_test",
            "email": "costeo@example.com",
            "notification_type": "email",
            "company_id": cls.company_taller.id,
            "company_ids": [Command.set([cls.company_taller.id])],
            "group_ids": [Command.set([grp_project_mgr.id])],
        })
        cls.dra_user = cls.env["res.users"].create({
            "name": "Responsable CHECK DRA",
            "login": "wf_dra_test",
            "email": "dra@example.com",
            "notification_type": "email",
            "company_id": cls.company_taller.id,
            "company_ids": [Command.set([cls.company_taller.id])],
            "group_ids": [Command.set([grp_project_mgr.id])],
        })

        # Enable Workshop Flow only for commercial and taller companies (disabled remains off).
        (cls.company_commercial | cls.company_taller).write({
            "workshop_flow_enabled": True,
            "workshop_notify_insufficient_stock": True,
        })

        cls.taller_partner = cls.env["res.partner"].create({
            "name": "Taller",
            "email": "taller@example.com",
            "company_id": False,
        })
        cls.customer = cls.env["res.partner"].create({
            "name": "Cliente Final Test",
            "email": "cliente_wf@example.com",
        })

        cls.product_ring = cls.env["product.product"].create({
            "name": "Anillo Halo Solitario",
            "type": "consu",
            "is_storable": True,
            "list_price": 12000.0,
            "standard_price": 5000.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })
        cls.product_fabric_service = cls.env["product.product"].create({
            "name": "Fabricación Taller Anillo",
            "type": "service",
            "service_tracking": "task_in_project",
            "list_price": 4500.0,
            "standard_price": 4500.0,
            "taxes_id": False,
            "supplier_taxes_id": False,
        })

        # Stock = 2.0 for product_ring in company_commercial.
        wh = cls.env["stock.warehouse"].sudo().search(
            [("company_id", "=", cls.company_commercial.id)], limit=1
        )
        if wh:
            cls.env["stock.quant"].with_context(inventory_mode=True).sudo().create({
                "product_id": cls.product_ring.id,
                "location_id": wh.lot_stock_id.id,
                "inventory_quantity": 2.0,
            }).action_apply_inventory()

        # Project stages & task stages for Taller tests.
        StageProject = cls.env["project.project.stage"].sudo()
        cls.proj_stage_plan = StageProject.search([("name", "=", "Planeación")], limit=1) or StageProject.create({
            "name": "Planeación",
            "sequence": 10,
            "company_id": cls.company_taller.id,
        })
        cls.proj_stage_costing = StageProject.search([("name", "=", "Costeo y revisión")], limit=1) or StageProject.create({
            "name": "Costeo y revisión",
            "sequence": 20,
            "company_id": cls.company_taller.id,
        })
        cls.proj_stage_dra = StageProject.search([("name", "=", "CHECK DRA")], limit=1) or StageProject.create({
            "name": "CHECK DRA",
            "sequence": 30,
            "company_id": cls.company_taller.id,
        })

        TaskStage = cls.env["project.task.type"].sudo()
        cls.task_stage_eval = TaskStage.create({"name": "Evaluación", "sequence": 10})
        cls.task_stage_design = TaskStage.create({"name": "Diseño / Render", "sequence": 20})
        cls.task_stage_delivery = TaskStage.create({"name": "Entrega", "sequence": 30})

    def test_01_company_isolation_settings_sequences_and_roles(self):
        """Defaults, settings toggle, cron activation, sales sequences (5.1.1), and res.users group_ids."""
        fresh_company = self.env["res.company"].create({"name": "Fresh Default Taller Off"})
        self.assertFalse(fresh_company.workshop_flow_enabled)
        self.assertFalse(fresh_company.workshop_notify_insufficient_stock)
        self.assertEqual(fresh_company.workshop_task_inactivity_days, 3)
        self.assertFalse(self.company_disabled.workshop_flow_enabled)

        cron = self.env.ref("corpdiam_workshop_flow.ir_cron_workshop_task_inactivity")
        self.assertTrue(cron.active)
        self.assertEqual(cron.interval_type, "days")
        self.assertEqual(cron.interval_number, 1)

        # Turning off all companies automatically deactivates the inactivity cron.
        (self.company_commercial | self.company_taller).write({"workshop_flow_enabled": False})
        self.assertFalse(cron.active)

        # Re-enable via res.config.settings Many2many with explicit rel table.
        settings = self.env["res.config.settings"].with_user(self.admin_user).with_company(
            self.company_taller
        ).create({
            "workshop_flow_company_ids": [
                Command.set([self.company_commercial.id, self.company_taller.id])
            ],
            "workshop_sale_sequence_prefix": "TLR",
            "workshop_sale_sequence_padding": 5,
            "workshop_sale_sequence_next": 1,
        })
        settings.set_values()
        self.assertTrue(self.company_commercial.workshop_flow_enabled)
        self.assertTrue(self.company_taller.workshop_flow_enabled)
        self.assertFalse(self.company_disabled.workshop_flow_enabled)
        self.assertTrue(cron.active)

        # Sequence provisioned for Taller company generates TLR00001 instead of '/'.
        settings.action_ensure_workshop_sale_sequence()
        self.assertTrue(self.company_taller.workshop_sale_sequence_id)
        so_tlr = self.env["sale.order"].with_user(self.taller_manager).with_company(
            self.company_taller
        ).create({
            "partner_id": self.customer.id,
            "company_id": self.company_taller.id,
        })
        self.assertTrue(so_tlr.name.startswith("TLR"))

        # res.users role sync via group_ids and base.group_system inheritance.
        self.assertTrue(self.admin_user.has_group("corpdiam_workshop_flow.group_workshop_manager"))
        sync_user = self.env["res.users"].create({
            "name": "Sync Taller Role",
            "login": "wf_sync_role",
            "company_id": self.company_commercial.id,
            "company_ids": [Command.set([self.company_commercial.id])],
            "workshop_flow_role": "requester",
        })
        self.assertTrue(sync_user.has_group("corpdiam_workshop_flow.group_workshop_requester"))
        self.assertFalse(sync_user.has_group("corpdiam_workshop_flow.group_workshop_manager"))
        sync_user.workshop_flow_role = "manager"
        self.assertTrue(sync_user.has_group("corpdiam_workshop_flow.group_workshop_manager"))
        sync_user.workshop_flow_role = "none"
        self.assertFalse(sync_user.has_group("corpdiam_workshop_flow.group_workshop_requester"))

        # Smoke-check inherited views render cleanly.
        self.env["res.config.settings"].with_user(self.admin_user).get_view(view_type="form")
        self.env["res.users"].with_user(self.admin_user).get_view(view_type="form")
        self.env["purchase.order"].with_user(self.taller_manager).get_view(view_type="form")
        self.env["corpdiam.workshop.stage.notify"].with_user(self.taller_manager).get_view(view_type="list")

    def test_02_sdc_taller_button_notes_sections_attachments_and_double_send_block(self):
        """Section 5.1.3 & A.1/A.11: lines+notes+sections in exact order, attachments, chatters, double-send & ACL."""
        so = self.env["sale.order"].with_user(self.requester_user).with_company(
            self.company_commercial
        ).create({
            "partner_id": self.customer.id,
            "company_id": self.company_commercial.id,
            "order_line": [
                Command.create({
                    "sequence": 10,
                    "display_type": "line_section",
                    "name": "Armado y Montaje",
                }),
                Command.create({
                    "sequence": 20,
                    "product_id": self.product_ring.id,
                    "product_uom_qty": 1.0,
                    "name": "Anillo Halo Solitario - Oro Blanco 14k Talla 6",
                    "price_unit": 12000.0,
                }),
                Command.create({
                    "sequence": 30,
                    "display_type": "line_note",
                    "name": "Cuidar altura baja de la canasta",
                }),
                Command.create({
                    "sequence": 40,
                    "display_type": "line_section",
                    "name": "Mano de Obra Taller",
                }),
                Command.create({
                    "sequence": 50,
                    "product_id": self.product_fabric_service.id,
                    "product_uom_qty": 1.0,
                    "name": "Fabricación Taller Anillo - Grabado interno 'A&M'",
                    "price_unit": 4500.0,
                }),
                Command.create({
                    "sequence": 60,
                    "display_type": "line_note",
                    "name": "Enviar fotos antes de pulido final",
                }),
            ],
        })

        att1 = self.env["ir.attachment"].sudo().create({
            "name": "diseno_render.png",
            "datas": base64.b64encode(b"fake-png-content"),
            "mimetype": "image/png",
            "res_model": "sale.order",
            "res_id": so.id,
            "company_id": self.company_commercial.id,
        })
        att2 = self.env["ir.attachment"].sudo().create({
            "name": "medidas.pdf",
            "datas": base64.b64encode(b"fake-pdf-content"),
            "mimetype": "application/pdf",
            "res_model": "sale.order",
            "res_id": so.id,
            "company_id": self.company_commercial.id,
        })

        # User without group_workshop_requester is blocked.
        with self.assertRaises(AccessError):
            so.with_user(self.plain_sales_user).action_send_workshop_rfq()

        # Disabled company is blocked.
        so_dis = self.env["sale.order"].with_user(self.requester_user).with_company(
            self.company_disabled
        ).create({
            "partner_id": self.customer.id,
            "company_id": self.company_disabled.id,
            "order_line": [Command.create({
                "product_id": self.product_ring.id,
                "product_uom_qty": 1.0,
            })],
        })
        with self.assertRaises(UserError):
            so_dis.with_user(self.requester_user).action_send_workshop_rfq()

        # Execute SdC Taller button.
        res = so.with_user(self.requester_user).action_send_workshop_rfq()
        self.assertEqual(res["tag"], "display_notification")

        po = so.workshop_purchase_order_id.sudo()
        self.assertTrue(po)
        self.assertEqual(po.company_id, self.company_commercial)
        self.assertEqual(po.partner_id, self.taller_partner)
        self.assertEqual(po.workshop_source_sale_id, so)
        self.assertEqual(po.origin, so.name)

        # Verify exact line order, display_type, and descriptions.
        po_lines = po.order_line.sorted(key=lambda l: (l.sequence, l.id))
        self.assertEqual(len(po_lines), 6)
        expected = [
            ("line_section", False, "Armado y Montaje"),
            (False, self.product_ring.id, "Anillo Halo Solitario - Oro Blanco 14k Talla 6"),
            ("line_note", False, "Cuidar altura baja de la canasta"),
            ("line_section", False, "Mano de Obra Taller"),
            (False, self.product_fabric_service.id, "Fabricación Taller Anillo - Grabado interno 'A&M'"),
            ("line_note", False, "Enviar fotos antes de pulido final"),
        ]
        for line, (exp_type, exp_prod_id, exp_name) in zip(po_lines, expected):
            self.assertEqual(line.display_type, exp_type)
            self.assertEqual(line.product_id.id, exp_prod_id)
            self.assertEqual(line.name, exp_name)

        # Verify attachments copied to purchase.order.
        po_atts = self.env["ir.attachment"].sudo().search([
            ("res_model", "=", "purchase.order"),
            ("res_id", "=", po.id),
            ("res_field", "=", False),
        ])
        self.assertEqual(set(po_atts.mapped("name")), {att1.name, att2.name})

        # Verify chatter notices in both documents.
        self.assertIn(po.name, " ".join(so.message_ids.mapped("body")))
        self.assertIn(so.name, " ".join(po.message_ids.mapped("body")))

        # Double-send MUST raise UserError.
        with self.assertRaises(UserError):
            so.with_user(self.requester_user).action_send_workshop_rfq()

        # Salesperson without purchase access can still open the SO form view cleanly via Form().
        with Form(so.with_user(self.requester_user)) as so_form:
            self.assertTrue(so_form.workshop_sent)
            self.assertEqual(so_form.workshop_purchase_order_name, po.name)

    def test_03_insufficient_stock_warning_non_repeating(self):
        """Section 5.1.4 & Annex A.13: warn on draft storable shortage without spamming on unrelated saves."""
        # Storable product has 2.0 available; requesting 5.0 triggers 1 note.
        so = self.env["sale.order"].with_user(self.requester_user).with_company(
            self.company_commercial
        ).create({
            "partner_id": self.customer.id,
            "company_id": self.company_commercial.id,
            "order_line": [Command.create({
                "product_id": self.product_ring.id,
                "product_uom_qty": 5.0,
                "price_unit": 12000.0,
            })],
        })
        notes_1 = so.message_ids.filtered(lambda m: "compra bajo pedido" in (m.body or ""))
        self.assertEqual(len(notes_1), 1)
        self.assertIn("2.0 disponible", notes_1[0].body)
        self.assertIn("se piden 5.0", notes_1[0].body)

        # Saving unrelated fields or identical qty does NOT repeat the note.
        line = so.order_line[0]
        line.write({"price_unit": 12500.0, "name": "Descripción editada"})
        line.write({"product_uom_qty": 5.0})
        notes_2 = so.message_ids.filtered(lambda m: "compra bajo pedido" in (m.body or ""))
        self.assertEqual(len(notes_2), 1)

        # Changing requested qty to another insufficient value posts an updated note.
        line.write({"product_uom_qty": 7.0})
        notes_3 = so.message_ids.filtered(lambda m: "compra bajo pedido" in (m.body or ""))
        self.assertEqual(len(notes_3), 2)
        self.assertIn("se piden 7.0", notes_3[0].body)

        # Non-storable service product never triggers stock warning.
        self.env["sale.order.line"].with_user(self.requester_user).create({
            "order_id": so.id,
            "product_id": self.product_fabric_service.id,
            "product_uom_qty": 10.0,
        })
        notes_4 = so.message_ids.filtered(lambda m: "compra bajo pedido" in (m.body or ""))
        self.assertEqual(len(notes_4), 2)

        # Disabled company or disabled switch never triggers warning.
        so_dis = self.env["sale.order"].with_user(self.requester_user).with_company(
            self.company_disabled
        ).create({
            "partner_id": self.customer.id,
            "company_id": self.company_disabled.id,
            "order_line": [Command.create({
                "product_id": self.product_ring.id,
                "product_uom_qty": 99.0,
            })],
        })
        self.assertFalse(so_dis.message_ids.filtered(lambda m: "compra bajo pedido" in (m.body or "")))

    def test_04_task_stage_and_deadline_propagation_to_po_and_origin_so(self):
        """Section 5.4.1 & Annex A.3/A.5: master task stage and deadline propagate to PO and origin SO."""
        so_origen = self.env["sale.order"].with_user(self.requester_user).with_company(
            self.company_commercial
        ).create({
            "partner_id": self.customer.id,
            "company_id": self.company_commercial.id,
            "order_line": [Command.create({
                "product_id": self.product_fabric_service.id,
                "product_uom_qty": 1.0,
            })],
        })
        so_origen.with_user(self.requester_user).action_send_workshop_rfq()
        po = so_origen.workshop_purchase_order_id.sudo()

        # Internal Taller SO linked to PO via partner_ref fallback (and real link when intercompany installed).
        so_taller = self.env["sale.order"].with_user(self.taller_manager).with_company(
            self.company_taller
        ).create({
            "partner_id": self.company_commercial.partner_id.id,
            "company_id": self.company_taller.id,
            "client_order_ref": po.name,
            "order_line": [Command.create({
                "product_id": self.product_fabric_service.id,
                "product_uom_qty": 1.0,
            })],
        })
        po.sudo().write({"partner_ref": so_taller.name})
        so_taller.sudo().action_confirm()

        sol_taller = so_taller.order_line[0]
        master_task = sol_taller.task_id
        project = master_task.project_id
        self.assertTrue(master_task)
        self.assertTrue(project)
        project.sudo().write({
            "type_ids": [Command.set([
                self.task_stage_eval.id,
                self.task_stage_design.id,
                self.task_stage_delivery.id,
            ])],
            "stage_id": self.proj_stage_plan.id,
        })
        master_task.sudo().write({"stage_id": self.task_stage_eval.id})

        # Non-master task sharing the same sale_line_id must NOT propagate messages.
        sibling_task = self.env["project.task"].sudo().create({
            "name": "Sub-proceso secundario",
            "project_id": project.id,
            "company_id": self.company_taller.id,
            "sale_line_id": sol_taller.id,
            "stage_id": self.task_stage_eval.id,
        })
        po_count_before = len(po.message_ids)
        so_count_before = len(so_origen.message_ids)
        sibling_task.sudo().write({
            "stage_id": self.task_stage_design.id,
            "date_deadline": fields.Datetime.to_datetime("2026-12-20 12:00:00"),
        })
        self.assertEqual(len(po.message_ids), po_count_before)
        self.assertEqual(len(so_origen.message_ids), so_count_before)

        # Master task stage change propagates to both PO and origin SO.
        master_task.with_user(self.taller_manager).write({"stage_id": self.task_stage_design.id})
        expected_stage_msg = f"El proyecto de Taller '{project.name}' cambió a la etapa Diseño / Render"
        self.assertIn(expected_stage_msg, " ".join(po.message_ids.mapped("body")))
        self.assertIn(expected_stage_msg, " ".join(so_origen.message_ids.mapped("body")))

        # Master task deadline change propagates to both PO and origin SO.
        master_task.with_user(self.taller_manager).write({
            "date_deadline": fields.Datetime.to_datetime("2026-12-24 12:00:00"),
        })
        expected_date_msg = f"La fecha compromiso del proyecto de Taller '{project.name}' cambió a 24/12/2026"
        self.assertIn(expected_date_msg, " ".join(po.message_ids.mapped("body")))
        self.assertIn(expected_date_msg, " ".join(so_origen.message_ids.mapped("body")))

    def test_05_project_auto_advance_and_stage_notifications(self):
        """Sections 5.4.3, 5.4.4 & Annex A.12: auto-advance on master task Entrega + configurable stage alerts."""
        template = self.env.ref("corpdiam_workshop_flow.mail_template_workshop_stage_entry")
        NotifyRule = self.env["corpdiam.workshop.stage.notify"].sudo()
        NotifyRule.create({
            "company_id": self.company_taller.id,
            "stage_id": self.proj_stage_costing.id,
            "user_id": self.costing_user.id,
            "mail_template_id": template.id,
            "create_activity": True,
            "send_email": True,
        })
        NotifyRule.create({
            "company_id": self.company_taller.id,
            "stage_id": self.proj_stage_dra.id,
            "user_id": self.dra_user.id,
            "mail_template_id": False,
            "create_activity": True,
            "activity_summary": "Revisar CHECK DRA",
            "send_email": True,
        })

        so_taller = self.env["sale.order"].with_user(self.taller_manager).with_company(
            self.company_taller
        ).create({
            "partner_id": self.customer.id,
            "company_id": self.company_taller.id,
            "order_line": [Command.create({
                "product_id": self.product_fabric_service.id,
                "product_uom_qty": 1.0,
            })],
        })
        so_taller.sudo().action_confirm()
        sol = so_taller.order_line[0]
        master_task = sol.task_id
        project = master_task.project_id
        project.sudo().write({
            "type_ids": [Command.set([
                self.task_stage_eval.id,
                self.task_stage_delivery.id,
            ])],
            "stage_id": self.proj_stage_plan.id,
        })
        master_task.sudo().write({"stage_id": self.task_stage_eval.id})

        # Non-master task reaching Entrega MUST NOT advance project.
        non_master = self.env["project.task"].sudo().create({
            "name": "Tarea auxiliar",
            "project_id": project.id,
            "company_id": self.company_taller.id,
            "sale_line_id": sol.id,
            "stage_id": self.task_stage_eval.id,
        })
        non_master.sudo().write({"stage_id": self.task_stage_delivery.id})
        self.assertEqual(project.stage_id, self.proj_stage_plan)

        # Master task reaching Entrega auto-advances project to Costeo y revisión AND triggers 5.4.4 alert!
        master_task.with_user(self.taller_manager).write({"stage_id": self.task_stage_delivery.id})
        self.assertEqual(project.stage_id, self.proj_stage_costing)

        costing_acts = project.activity_ids.filtered(lambda a: a.user_id == self.costing_user)
        self.assertEqual(len(costing_acts), 1)
        self.assertEqual(costing_acts.summary, "Nuevo Registro en la Etapa Costeo y revisión")

        # Verify email notification was sent ONLY to configured user (never leaked to external customer).
        stage_msgs = project.message_ids.filtered(
            lambda m: self.costing_user.partner_id in m.partner_ids
        )
        self.assertTrue(stage_msgs)
        self.assertNotIn(self.customer, stage_msgs[0].partner_ids)
        mails = self.env["mail.mail"].sudo().search([
            ("mail_message_id", "in", stage_msgs.ids),
        ])
        self.assertTrue(mails)
        self.assertIn(self.costing_user.partner_id, mails.mapped("recipient_ids"))

        # Entering stage without mail template creates activity cleanly without failing.
        project.sudo().write({"stage_id": self.proj_stage_dra.id})
        dra_acts = project.activity_ids.filtered(lambda a: a.user_id == self.dra_user)
        self.assertEqual(len(dra_acts), 1)
        self.assertEqual(dra_acts.summary, "Revisar CHECK DRA")

    def test_06_task_inactivity_daily_cron_and_cutoff(self):
        """Section 5.4.2: daily cron alerts open non-sale-line tasks older than N days & respects cutoff."""
        now = fields.Datetime.now()
        cutoff = now - timedelta(days=10)
        self.company_taller.sudo().write({
            "workshop_task_inactivity_days": 3,
            "workshop_task_inactivity_cutoff": cutoff,
        })

        project = self.env["project.project"].sudo().create({
            "name": "Proyecto Inactividad Test",
            "company_id": self.company_taller.id,
            "user_id": self.taller_manager.id,
        })
        Task = self.env["project.task"].sudo()
        task_alert = Task.create({
            "name": "Tarea inactiva elegible",
            "project_id": project.id,
            "company_id": self.company_taller.id,
        })
        task_recent = Task.create({
            "name": "Tarea actualizada recientemente",
            "project_id": project.id,
            "company_id": self.company_taller.id,
        })
        task_historical = Task.create({
            "name": "Tarea histórica anterior al corte",
            "project_id": project.id,
            "company_id": self.company_taller.id,
        })
        task_closed = Task.create({
            "name": "Tarea cerrada vieja",
            "project_id": project.id,
            "company_id": self.company_taller.id,
            "state": "1_done",
        })

        so_dummy = self.env["sale.order"].sudo().create({
            "partner_id": self.customer.id,
            "company_id": self.company_taller.id,
            "order_line": [Command.create({
                "product_id": self.product_fabric_service.id,
                "product_uom_qty": 1.0,
            })],
        })
        task_with_sol = Task.create({
            "name": "Tarea ligada a línea de venta",
            "project_id": project.id,
            "company_id": self.company_taller.id,
            "sale_line_id": so_dummy.order_line[0].id,
        })

        # Adjust timestamps directly to simulate aging and historical cutoff.
        old_write = now - timedelta(days=5)
        recent_create = now - timedelta(days=6)
        historical_create = now - timedelta(days=20)
        recent_write = now - timedelta(days=1)

        self.env.cr.execute(
            "UPDATE project_task SET create_date = %s, write_date = %s WHERE id IN %s",
            (recent_create, old_write, tuple((task_alert | task_closed | task_with_sol).ids)),
        )
        self.env.cr.execute(
            "UPDATE project_task SET create_date = %s, write_date = %s WHERE id = %s",
            (recent_create, recent_write, task_recent.id),
        )
        self.env.cr.execute(
            "UPDATE project_task SET create_date = %s, write_date = %s WHERE id = %s",
            (historical_create, old_write, task_historical.id),
        )
        Task.invalidate_model(["create_date", "write_date"])

        created_1 = Task._cron_workshop_task_inactivity_alerts()
        self.assertEqual(created_1, 1)
        self.assertEqual(len(task_alert.activity_ids), 1)
        self.assertEqual(task_alert.activity_ids.summary, "Revisar avance — sin movimiento reciente")
        self.assertEqual(task_alert.activity_ids.user_id, self.taller_manager)
        self.assertFalse(task_recent.activity_ids)
        self.assertFalse(task_historical.activity_ids)
        self.assertFalse(task_closed.activity_ids)
        self.assertFalse(task_with_sol.activity_ids)

        # Second cron run does NOT duplicate open alert on task_alert.
        created_2 = Task._cron_workshop_task_inactivity_alerts()
        self.assertEqual(created_2, 0)
        self.assertEqual(len(task_alert.activity_ids), 1)
