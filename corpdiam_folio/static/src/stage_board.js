// Desarrollado por Carolina Ruiz (Corpdiam).
/** Tablero por etapa con botones por empresa (DIDI, DIDI CDMX, BORN, TALLER…): solo filtran. Cada botón pone un
 *  filtro normal en la búsqueda (se ve y se quita como cualquier otro); «Todas» lo quita. */
import { onWillStart, useState } from "@odoo/owl";
import { Domain } from "@web/core/domain";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { kanbanView } from "@web/views/kanban/kanban_view";

export class FolioStageBoardController extends KanbanController {
    static template = "corpdiam_folio.FolioStageBoardView";

    setup() {
        super.setup();
        this.boardOrm = useService("orm");
        this.boardCompanies = useState({ list: [] });
        onWillStart(async () => {
            this.boardCompanies.list = await this.boardOrm.call("folio.folio", "get_board_companies", []);
        });
    }

    _boardItems() {
        const searchModel = this.env.searchModel;
        return searchModel.query
            .map((entry) => searchModel.searchItems[entry.searchItemId])
            .filter((item) => item && item.cdBoardCompany);
    }

    get activeBoardCompany() {
        return this._boardItems()[0]?.cdBoardCompany || false;
    }

    onBoardCompany(company) {
        const searchModel = this.env.searchModel;
        const current = this.activeBoardCompany;
        for (const groupId of new Set(this._boardItems().map((item) => item.groupId))) {
            searchModel.deactivateGroup(groupId);
        }
        if (company && company.id !== current) {
            searchModel.createNewFilters([{
                description: company.label,
                domain: new Domain([["company_id", "=", company.id]]).toString(),
                cdBoardCompany: company.id,
            }]);
        }
    }
}

registry.category("views").add("folio_stage_board", {
    ...kanbanView,
    Controller: FolioStageBoardController,
});
