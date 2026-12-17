/** @odoo-module **/
// Desarrollado por Carolina Ruiz (Corpdiam).
// Botón «Nueva venta» siempre visible en la barra de arriba (vendedoras y asistentes).
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { user } from "@web/core/user";
import { session } from "@web/session";

export class NewSaleSystray extends Component {
    static template = "corpdiam_sales_desk.NewSaleSystray";
    static props = {};

    setup() {
        this.action = useService("action");
        this.state = useState({ visible: false });
        onWillStart(async () => {
            const enabled = (session.corpdiam_desk_company_ids || []).includes(user.activeCompany?.id);
            this.state.visible = enabled && (await user.hasGroup("sales_team.group_sale_salesman"));
        });
    }

    onClick() {
        this.action.doAction("corpdiam_sales_desk.action_desk_quick_sale");
    }
}

registry.category("systray").add("corpdiam_sales_desk.new_sale", { Component: NewSaleSystray }, { sequence: 120 });
