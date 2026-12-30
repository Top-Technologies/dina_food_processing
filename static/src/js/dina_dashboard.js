/** @odoo-module **/

import { Component, useState, onWillStart, onMounted } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class DinaDashboard extends Component {
    static template = "dina_food_processing.DinaDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({
            data: null,
            filters: {
                date_from: this._getDefaultDateFrom(),
                date_to: this._getDefaultDateTo(),
                product_id: null,
                line_id: null,
                shift: null,
                production_id: null,
                equipment_id: null,
                batch_no: null,
                status: null,
            },
            gantt_mode: 'week',
            productSearch: '',
            productDropdownOpen: false,
            loading: true,
        });

        onWillStart(async () => {
            await this.loadDashboard();
        });

        onMounted(() => {
            this._setupInteractivity();
        });
    }

    _getDefaultDateFrom() {
        const date = new Date();
        date.setDate(date.getDate() - 6);
        return date.toISOString().split('T')[0];
    }

    _getDefaultDateTo() {
        return new Date().toISOString().split('T')[0];
    }

    openUserManual() {
        window.open('/dina_food_processing/static/description/user_manual.docx', '_blank', 'noopener');
    }

    get dashboardKey() {
        let key = this.props.action?.params?.dashboard;
        if (!key && this.props.action?.context) {
            if (typeof this.props.action.context === 'object') {
                key = this.props.action.context.dashboard;
            } else if (typeof this.props.action.context === 'string') {
                const match = this.props.action.context.match(/['"]dashboard['"]\s*:\s*['"]([a-zA-Z0-9_]+)['"]/);
                if (match) key = match[1];
            }
        }
        if (!key) {
            key = this.props.action?.params?.default_dashboard;
        }
        const valid = ['planning', 'operations', 'performance', 'downtime', 'quality', 'food_safety'];
        return (valid.includes(key) && key) || 'planning';
    }

    async loadDashboard() {
        this.state.loading = true;
        try {
            const params = { ...this.state.filters, gantt_mode: this.state.gantt_mode };
            const data = await this.orm.call(
                "dina.dashboard",
                "get_dashboard",
                [this.dashboardKey, params]
            );
            this.state.data = data;
        } catch (error) {
            console.error("Failed to load dashboard:", error);
            const msg = error?.message || error?.data?.message || (typeof error === 'string' ? error : JSON.stringify(error));
            this.state.data = {
                title: 'Error Loading Dashboard',
                subtitle: msg,
                kpis: [],
                sections: []
            };
        } finally {
            this.state.loading = false;
        }
    }

    get filteredProducts() {
        const query = (this.state.productSearch || '').trim().toLowerCase();
        const products = this.state.data?.options?.products || [];
        const seen = new Set();
        const unique = [];
        for (const p of products) {
            const label = (p.name || '').trim();
            if (!seen.has(label)) {
                seen.add(label);
                unique.push(p);
            }
        }
        if (!query) {
            return unique;
        }
        return unique.filter((p) =>
            (p.name || '').toLowerCase().includes(query)
        );
    }

    onProductFocus() {
        this.state.productDropdownOpen = true;
    }

    async onProductInput(ev) {
        this.state.productSearch = ev.target.value;
        this.state.productDropdownOpen = true;
        if (!ev.target.value.trim() && this.state.filters.product_id) {
            this.state.filters.product_id = null;
            await this.loadDashboard();
        }
    }

    async selectProduct(product) {
        if (product) {
            this.state.filters.product_id = product.id;
            this.state.productSearch = product.name;
        } else {
            this.state.filters.product_id = null;
            this.state.productSearch = '';
        }
        this.state.productDropdownOpen = false;
        await this.loadDashboard();
    }

    async clearProductSearch() {
        await this.selectProduct(null);
    }

    onProductBlur() {
        setTimeout(() => {
            this.state.productDropdownOpen = false;
        }, 180);
    }

    async onApplyFilters() {
        await this.loadDashboard();
    }

    async onSetGanttMode(mode) {
        if (this.state.gantt_mode === mode) return;
        this.state.gantt_mode = mode;
        await this.loadDashboard();
    }

    async onCreateMO() {
        this.action.doAction({
            type: 'ir.actions.act_window',
            res_model: 'mrp.production',
            views: [[false, 'form']],
            target: 'new',
        });
    }

    async onKPIClick(kpi) {
        if (!kpi || !kpi.model) return;
        this.action.doAction({
            type: 'ir.actions.act_window',
            name: kpi.label || 'Details',
            res_model: kpi.model,
            views: [[false, 'list'], [false, 'form']],
            domain: kpi.domain || [],
            context: kpi.context || {},
            target: 'current',
        });
    }

    async onRowClick(model, id) {
        if (!model || !id) return;
        this.action.doAction({
            type: 'ir.actions.act_window',
            res_model: model,
            res_id: id,
            views: [[false, 'form']],
            target: 'current',
        });
    }

    onExportCSV(section) {
        if (!section.rows || !section.columns) return;

        const headers = section.columns.map(col => col.label);
        const rows = section.rows.map(row =>
            section.columns.map(col => row[col.key] || '')
        );

        let csv = headers.join(',') + '\n';
        rows.forEach(row => {
            csv += row.map(cell => `"${cell}"`).join(',') + '\n';
        });

        const blob = new Blob([csv], { type: 'text/csv' });
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${section.key}_${this.state.filters.date_from}_${this.state.filters.date_to}.csv`;
        a.click();
        window.URL.revokeObjectURL(url);
    }

    _setupInteractivity() {
        // Table search interactive filter
        document.addEventListener('input', (e) => {
            if (e.target && e.target.classList.contains('table_filter_search')) {
                const term = e.target.value.toLowerCase();
                const card = e.target.closest('.dina_card_section');
                if (card) {
                    const rows = card.querySelectorAll('tbody tr');
                    rows.forEach(row => {
                        const text = row.textContent.toLowerCase();
                        row.style.display = text.includes(term) ? '' : 'none';
                    });
                }
            }
        });
    }

    getToneClass(tone) {
        const tones = {
            'green': 'text-success',
            'red': 'text-danger',
            'orange': 'text-warning',
            'blue': 'text-info',
            'purple': 'text-primary',
            'teal': 'text-teal',
        };
        return tones[tone] || 'text-muted';
    }

    getStatusBadge(status) {
        const badges = {
            'Ready': 'badge-success',
            'Partial': 'badge-warning',
            'Shortage': 'badge-danger',
            'In range': 'badge-success',
            'Out of range': 'badge-danger',
            'Pass': 'badge-success',
            'Fail': 'badge-danger',
            'Running': 'badge-success',
            'On Hold': 'badge-warning',
            'Stopped': 'badge-danger',
            'Completed': 'badge-success',
            'Resolved': 'badge-success',
            'N/A': 'badge-secondary',
        };
        return badges[status] || 'badge-secondary';
    }
}

registry.category("actions").add("dina_dashboard", DinaDashboard);
