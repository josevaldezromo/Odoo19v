from odoo import http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request


class CorpdiamFinanceGatesController(http.Controller):
    def _redirect_for_request(self, approval_req):
        req_su = approval_req.sudo()
        if req_su.finance_picking_id:
            return request.redirect(f"/odoo/stock.picking/{req_su.finance_picking_id.id}")
        if req_su.finance_sale_order_id:
            return request.redirect(f"/odoo/sales/{req_su.finance_sale_order_id.id}")
        if req_su.finance_purchase_order_id:
            return request.redirect(f"/odoo/purchase/{req_su.finance_purchase_order_id.id}")
        return request.redirect(f"/odoo/approvals/{req_su.id}")

    @http.route("/corpdiam_finance_gates/request/<int:req_id>/approve", type="http", auth="user", website=False)
    def approve_request(self, req_id, **kwargs):
        approval_req = request.env["approval.request"].browse(req_id)
        if not approval_req.exists():
            return request.redirect("/odoo")
        try:
            approval_req.action_finance_quick_approve()
        except (AccessError, UserError, ValidationError) as exc:
            approval_req.sudo().message_post(
                body=f"<p><em>Aviso al aprobar compuerta: {exc}</em></p>",
                subtype_xmlid="mail.mt_note",
            )
        return self._redirect_for_request(approval_req)

    @http.route("/corpdiam_finance_gates/request/<int:req_id>/refuse", type="http", auth="user", website=False)
    def refuse_request(self, req_id, **kwargs):
        approval_req = request.env["approval.request"].browse(req_id)
        if not approval_req.exists():
            return request.redirect("/odoo")
        try:
            approval_req.action_finance_quick_refuse()
        except (AccessError, UserError, ValidationError) as exc:
            approval_req.sudo().message_post(
                body=f"<p><em>Aviso al rechazar compuerta: {exc}</em></p>",
                subtype_xmlid="mail.mt_note",
            )
        return self._redirect_for_request(approval_req)
