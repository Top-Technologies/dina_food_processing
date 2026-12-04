import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useSubEnv } from "@odoo/owl";

import { AbstractSpreadsheetAction } from "@spreadsheet_edition/bundle/actions/abstract_spreadsheet_action";

export class DinaLabSpreadsheetAction extends AbstractSpreadsheetAction {
    static template = "dina_quality.LabSpreadsheetAction";
    static path = "dina-quality-lab-spreadsheet";

    resModel = "dina.qc.lab.spreadsheet";

    setup() {
        super.setup();
        useSubEnv({ makeCopy: false });
    }

    async saveToInspection() {
        const sheetId = this.model.getters.getSheetIds()[0];
        const payload = (this.data.lab_rows || []).map((info) => ({
            line_id: info.line_id,
            result_text: this.cellValue(sheetId, info.result_col ?? 4, info.row),
            result: this.cellValue(sheetId, info.conformity_col ?? 6, info.row),
            remarks: this.cellValue(sheetId, info.remarks_col ?? 7, info.row),
        }));
        await this.orm.call("dina.qc.inspection", "action_sync_lab_sheet", [
            this.data.inspection_id,
            payload,
        ]);
        this.notifications.add(
            _t("Laboratory results saved to the inspection."),
            { type: "success" }
        );
    }

    cellValue(sheetId, col, row) {
        const cell = this.model.getters.getEvaluatedCell({ sheetId, col, row });
        return cell && cell.value !== undefined && cell.value !== null
            ? String(cell.value)
            : "";
    }
}

registry
    .category("actions")
    .add("action_spreadsheet_dina_quality_lab", DinaLabSpreadsheetAction, { force: true });
