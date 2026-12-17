from odoo import Command, _, api, models


class StockQuant(models.Model):
    _inherit = "stock.quant"

    def _is_negative_stock_alert_target(self):
        """Return True when this quant represents an active product crossing into negative internal stock."""
        self.ensure_one()
        if self.location_id.usage != "internal" or not self.product_id.active:
            return False
        if self.product_uom_id.compare(self.quantity, 0.0) >= 0:
            return False
        company = (self.company_id or self.location_id.company_id).sudo()
        return bool(
            company
            and company.inventory_controls_enabled
            and company.inventory_negative_stock_alert
        )

    def _send_negative_stock_alert(self):
        """Section 5.5.4: notify configured recipients via custom mail template and product chatter."""
        default_template = self.env.ref(
            "corpdiam_inventory_controls.mail_template_negative_stock",
            raise_if_not_found=False,
        )
        for quant in self:
            company = (quant.company_id or quant.location_id.company_id).sudo()
            if not (
                company
                and company.inventory_controls_enabled
                and company.inventory_negative_stock_alert
            ):
                continue

            partners = company._get_inventory_control_partners("negative_stock")
            template = company.inventory_negative_stock_mail_template_id or default_template
            email_partners = partners.filtered(lambda p: p.email)
            if template and email_partners:
                template.sudo().send_mail(
                    quant.id,
                    force_send=False,
                    email_values={"recipient_ids": [Command.set(email_partners.ids)]},
                )

            product_tmpl = quant.product_id.product_tmpl_id
            if product_tmpl:
                lot_info = _(" (Lote/Serie: %s)") % quant.lot_id.name if quant.lot_id else ""
                product_tmpl.sudo().message_post(
                    body=_(
                        "Alerta de stock negativo en %(company)s: el producto %(product)s%(lot)s "
                        "quedó con existencia %(qty).2f %(uom)s en la ubicación %(loc)s."
                    )
                    % {
                        "company": company.name,
                        "product": quant.product_id.display_name,
                        "lot": lot_info,
                        "qty": quant.quantity,
                        "uom": quant.product_uom_id.name,
                        "loc": quant.location_id.complete_name,
                    },
                    subject=_("Alerta de Stock Negativo: %s") % quant.product_id.display_name,
                    partner_ids=partners.ids,
                    subtype_xmlid="mail.mt_comment",
                    message_type="comment",
                )

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get("skip_corpdiam_negative_stock_alert"):
            return super().create(vals_list)
        notified_ids = self.env.context.get("corpdiam_notified_neg_quant_ids")
        if notified_ids is None:
            notified_ids = set()
        quants = super(
            StockQuant, self.with_context(corpdiam_notified_neg_quant_ids=notified_ids)
        ).create(vals_list)
        newly_negative = quants.filtered(
            lambda q: q.id not in notified_ids and q._is_negative_stock_alert_target()
        )
        if newly_negative:
            notified_ids.update(newly_negative.ids)
            newly_negative._send_negative_stock_alert()
        return quants

    def write(self, vals):
        check_qty = (
            "quantity" in vals
            and not self.env.context.get("skip_corpdiam_negative_stock_alert")
        )
        prev_qty = {q.id: q.quantity for q in self} if check_qty else {}
        res = super().write(vals)
        if check_qty:
            notified_ids = self.env.context.get("corpdiam_notified_neg_quant_ids")
            if notified_ids is None:
                notified_ids = set()
            crossed = self.filtered(
                lambda q: q.id not in notified_ids
                and q.product_uom_id.compare(prev_qty.get(q.id, 0.0), 0.0) >= 0
                and q._is_negative_stock_alert_target()
            )
            if crossed:
                notified_ids.update(crossed.ids)
                crossed._send_negative_stock_alert()
        return res
