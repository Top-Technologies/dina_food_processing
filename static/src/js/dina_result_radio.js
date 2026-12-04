/** @odoo-module **/

import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { Component, xml } from "@odoo/owl";

export class DinaResultRadio extends Component {
    static template = xml`
        <div class="dina_result_radio_group" t-att-class="{ 'dina_radio_readonly': isFieldReadonly }">
            <t t-foreach="options" t-as="opt" t-key="opt[0]">
                <div t-attf-class="dina_radio_option {{ isSelected(opt[0]) ? 'active ' + opt[0] : '' }}"
                     t-on-click="() => this.setResult(opt[0])"
                     t-att-title="opt[1]">
                    <span t-attf-class="dina_radio_circle {{ isSelected(opt[0]) ? 'checked ' + opt[0] : '' }}">
                        <span t-if="isSelected(opt[0])" class="dina_radio_inner_dot"/>
                    </span>
                    <span class="dina_radio_text" t-esc="opt[1]"/>
                </div>
            </t>
        </div>
    `;

    static props = {
        ...standardFieldProps,
    };

    get value() {
        return this.props.record ? this.props.record.data[this.props.name] : false;
    }

    isSelected(val) {
        return this.value === val;
    }

    get options() {
        const field = this.props.record && this.props.record.fields ? this.props.record.fields[this.props.name] : null;
        if (field && field.selection && field.selection.length) {
            return field.selection;
        }
        return [
            ['pass', 'Pass'],
            ['fail', 'Fail'],
            ['na', 'N/A'],
        ];
    }

    get isFieldReadonly() {
        if (!this.props.record) {
            return false;
        }
        // Check if the record is truly readonly by view/model modifiers
        if (typeof this.props.record.isReadonly === 'function') {
            try {
                if (this.props.record.isReadonly(this.props.name)) {
                    return true;
                }
            } catch (e) {}
        }
        // Also check if the parent inspection/record is in a closed/submitted state
        const root = this.props.record.model && this.props.record.model.root;
        if (root && root.data) {
            const st = root.data.state;
            if (st && ['done', 'submitted', 'completed'].includes(st)) {
                return true;
            }
        }
        return false;
    }

    async setResult(val) {
        if (this.isFieldReadonly) {
            return;
        }
        if (!this.props.record) {
            return;
        }
        try {
            await this.props.record.update({ [this.props.name]: val });
        } catch (e) {
            console.error("DinaResultRadio update error:", e);
        }
    }
}

export const dinaResultRadio = {
    component: DinaResultRadio,
    supportedTypes: ["selection"],
};

registry.category("fields").add("dina_result_radio", dinaResultRadio);
registry.category("fields").add("radio_result", dinaResultRadio);
