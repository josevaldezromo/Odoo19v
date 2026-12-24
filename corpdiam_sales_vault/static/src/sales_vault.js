/** @odoo-module **/
// Desarrollado por Carolina Ruiz (Corpdiam).
// Carrito del Catálogo → «Crear venta» abre «Nueva venta» (Mis ventas) ya llena, en las empresas con el puente encendido.
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { user } from "@web/core/user";
import { GemCatalogAction } from "@corpdiam_gem_vault/gem_catalog/gem_catalog_action";

patch(GemCatalogAction.prototype, {
    get cdSalesVault() {
        const companies = session.corpdiam_sales_vault_company_ids || [];
        const cid = Number(this.state.checkoutCompanyId || this.state.activeCompanyId || user.activeCompany?.id);
        return !this.saleOrderId && companies.includes(cid);
    },

    async createQuotationFromCart() {
        if (!this.cdSalesVault) {
            return super.createQuotationFromCart(...arguments);
        }
        if (this.selectedCount === 0 || this.state.submitting) {
            return;
        }
        this.state.submitting = true;
        try {
            const entries = this.selectedList.map((s) => ({ lot_id: s.lot_id, qty: s.qty, price_unit: s.price_unit }));
            const action = await this.orm.call("sales.desk.quick.sale", "cd_from_catalog_cart", [entries], {
                partner_id: this.state.selectedPartner?.id || false,
                company_id: this.state.checkoutCompanyId || this.state.activeCompanyId || false,
                note: this.state.checkoutNote || "",
            });
            this.state.showCartDrawer = false;
            await this.action.doAction(action, { onClose: () => this.loadCatalog() });
        } finally {
            this.state.submitting = false;
        }
    },
});
