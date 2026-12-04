import { registry } from "@web/core/registry";
import { useSubEnv } from "@odoo/owl";

import { AbstractSpreadsheetAction } from "@spreadsheet_edition/bundle/actions/abstract_spreadsheet_action";

export class DinaLabWorksheetAction extends AbstractSpreadsheetAction {
    static template = "dina_quality.LabWorksheetAction";
    static path = "dina-quality-lab-worksheet";

    resModel = "dina.qc.lab.worksheet";

    setup() {
        super.setup();
        useSubEnv({ makeCopy: this.makeCopy.bind(this) });
    }
}

registry
    .category("actions")
    .add("action_spreadsheet_dina_quality_lab_worksheet", DinaLabWorksheetAction, {
        force: true,
    });
