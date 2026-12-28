# -*- coding: utf-8 -*-
from collections import defaultdict
from datetime import datetime, timedelta

from odoo import api, fields, models

from .common import to_mt

PALETTE = ['#0c693a', '#eb6b1c', '#1565c0', '#8e24aa', '#00897b', '#d32f2f', '#f59f00', '#546e7a', '#2b8a3e', '#e8590c']
STATUS_LABEL = {
    'draft': 'Draft', 'scheduled': 'Scheduled', 'running': 'Running',
    'on_hold': 'On Hold', 'stopped': 'Stopped', 'completed': 'Completed', 'cancelled': 'Cancelled',
}
MATERIAL_LABEL = {'ready': 'Ready', 'partial': 'Partial', 'shortage': 'Shortage'}


class DinaDashboard(models.Model):
    _name = 'dina.dashboard'
    _description = 'DINA Production & Quality Dashboard'

    name = fields.Char()

    @api.model
    def get_dashboard(self, key, params=None):
        self = self.sudo()
        params = params or {}
        builders = {
            'planning': self._planning,
            'operations': self._operations,
            'performance': self._performance,
            'downtime': self._downtime,
            'quality': self._quality,
            'food_safety': self._food_safety,
        }
        if key not in builders:
            key = 'planning'
        return builders[key](params)

    def _range(self, params):
        today = fields.Date.context_today(self)
        date_to = params.get('date_to') or str(today)
        date_from = params.get('date_from') or str(today - timedelta(days=6))
        start = fields.Datetime.to_datetime(date_from)
        end = fields.Datetime.to_datetime(date_to) + timedelta(days=1)
        return date_from, date_to, start, end

    def _productions(self, params):
        gantt_mode = params.get('gantt_mode') or 'week'
        date_from, date_to, start, end = self._range(params)

        # In planning dashboard, respect the gantt view mode if specified
        if gantt_mode == 'day':
            # View 24-hour window of date_to
            ref_d = fields.Date.from_string(date_to) or fields.Date.context_today(self)
            start = fields.Datetime.to_datetime(ref_d)
            end = start + timedelta(days=1)
            date_from = str(ref_d)
            date_to = str(ref_d)
        elif gantt_mode == 'month':
            # View 30-day window ending at date_to
            ref_d = fields.Date.from_string(date_to) or fields.Date.context_today(self)
            start = fields.Datetime.to_datetime(ref_d - timedelta(days=29))
            end = fields.Datetime.to_datetime(ref_d) + timedelta(days=1)
            date_from = str(ref_d - timedelta(days=29))
            date_to = str(ref_d)
        elif gantt_mode == 'week' and not params.get('date_from'):
            # Default week mode: Monday to Sunday
            ref_d = fields.Date.from_string(date_to) or fields.Date.context_today(self)
            mon = ref_d - timedelta(days=ref_d.weekday())
            start = fields.Datetime.to_datetime(mon)
            end = start + timedelta(days=7)
            date_from = str(mon)
            date_to = str(mon + timedelta(days=6))

        domain = [
            ('company_id', 'in', self.env.companies.ids),
            ('state', '!=', 'cancel'),
            ('date_start', '>=', start),
            ('date_start', '<', end),
        ]
        if params.get('product_id'):
            domain.append(('product_id', '=', int(params['product_id'])))
        if params.get('line_id'):
            domain.append(('dina_line_id', '=', int(params['line_id'])))
        if params.get('shift'):
            domain.append(('dina_shift', '=', params['shift']))
        if params.get('production_id'):
            domain.append(('id', '=', int(params['production_id'])))
        if params.get('status'):
            domain.append(('dina_status', '=', params['status']))
        productions = self.env['mrp.production'].search(domain)
        return productions, date_from, date_to, start, end

    def _kpi(self, key, label, value, tone='green', icon='check-circle', model=None, domain=None, context=None, subtitle=None):
        res = {
            'key': key,
            'label': label,
            'value': value,
            'tone': tone,
            'icon': icon,
            'model': model,
            'domain': domain or [],
            'context': context or {},
        }
        if subtitle:
            res['subtitle'] = subtitle
        return res

    def _fmt(self, value, digits=1):
        if value is None:
            return 0.0
        return round(float(value), digits)

    def _get_filter_options(self):
        companies = self.env.companies.ids
        lines = self.env['dina.production.line'].search([('company_id', 'in', companies)])
        # Fetch all manufacturable / active products
        products = self.env['product.product'].search([
            ('company_id', 'in', companies + [False]),
            '|', '|', ('bom_ids', '!=', False), ('sale_ok', '=', True), ('purchase_ok', '=', True)
        ], order='name asc')
        if not products:
            products = self.env['product.product'].search([], limit=100, order='name asc')

        # Fetch recent Manufacturing Orders for dropdown
        productions = self.env['mrp.production'].search([
            ('company_id', 'in', companies),
            ('state', '!=', 'cancel'),
        ], order='id desc', limit=100)

        reasons = self.env['dina.downtime.reason'].search([('parent_id', '=', False)])

        # Fetch equipment / machines
        equipments = self.env['maintenance.equipment'].search([
            ('company_id', 'in', companies + [False])
        ], limit=50, order='name asc')
        if not equipments:
            equipments = self.env['mrp.workcenter'].search([
                ('company_id', 'in', companies + [False])
            ], limit=50, order='name asc')

        # Fetch distinct batches from recent MOs and lots
        batch_names = set()
        for p in productions:
            if p.dina_batch_no:
                batch_names.add(p.dina_batch_no)
            if p.lot_producing_id:
                batch_names.add(p.lot_producing_id.name)
        # Also check stock lots
        recent_lots = self.env['stock.lot'].search([
            ('company_id', 'in', companies + [False])
        ], limit=50, order='id desc')
        for l in recent_lots:
            if l.name:
                batch_names.add(l.name)

        return {
            'lines': [{'id': l.id, 'name': l.name} for l in lines],
            'products': [{'id': p.id, 'name': p.display_name} for p in products[:150]],
            'productions': [{'id': m.id, 'name': m.name + (' (' + m.product_id.name + ')' if m.product_id else '')} for m in productions],
            'equipments': [{'id': e.id, 'name': e.name} for e in equipments],
            'batches': [{'id': b, 'name': b} for b in sorted(batch_names)],
            'shifts': [
                {'id': 'morning', 'name': 'Morning'},
                {'id': 'afternoon', 'name': 'Afternoon'},
                {'id': 'night', 'name': 'Night'},
            ],
            'statuses': [
                {'id': 'running', 'name': 'Running'},
                {'id': 'on_hold', 'name': 'On Hold'},
                {'id': 'stopped', 'name': 'Stopped'},
            ],
            'reasons': [{'id': r.id, 'name': r.name} for r in reasons],
        }

    # =========================================================================
    # 1. PRODUCTION PLANNING & SCHEDULE (Matches Image 1)
    # =========================================================================
    def _planning(self, params):
        productions, date_from, date_to, start, end = self._productions(params)
        ready = productions.filtered(lambda p: p.dina_material_state == 'ready')
        shortage = productions.filtered(lambda p: p.dina_material_state == 'shortage')
        scheduled = productions.filtered(lambda p: p.state == 'confirmed' and p.date_start)
        
        lines = self.env['dina.production.line'].search([('company_id', 'in', self.env.companies.ids)])
        span = max((end - start).total_seconds(), 1)
        
        # Gantt rows
        gantt_rows = []
        palette = ['#8ce99a', '#ffa94d', '#74c0fc', '#b197fc', '#63e6be', '#ffd43b']
        for index, line in enumerate(lines[:6]):
            bars = []
            line_prods = productions.filtered(lambda p: p.dina_line_id == line)
            for prod_idx, production in enumerate(line_prods):
                bar_start = production.date_start or start
                bar_end = production.date_finished or (bar_start + timedelta(hours=8))
                left = max(0, min(95, (bar_start - start).total_seconds() / span * 100))
                width = max(5, min(100 - left, (bar_end - bar_start).total_seconds() / span * 100))
                bars.append({
                    'label': production.name,
                    'left': round(left, 1),
                    'width': round(width, 1),
                    'color': palette[(index + prod_idx) % len(palette)],
                    'model': 'mrp.production',
                    'id': production.id,
                })
            gantt_rows.append({'label': line.name, 'bars': bars})

        # Fallback rows if no lines registered
        if not gantt_rows:
            for i, name in enumerate(['Line 1', 'Line 2', 'Line 3', 'Line 4', 'Line 5']):
                gantt_rows.append({'label': name, 'bars': []})

        readiness = []
        orders = []
        for production in productions:
            orders.append({
                'model': 'mrp.production',
                'id': production.id,
                'mo': production.name,
                'product': production.product_id.display_name,
                'line': production.dina_line_id.name or '',
                'date': fields.Date.to_string(production.date_start.date()) if production.date_start else '',
                'qty': '%s kg' % self._fmt(production.dina_planned_mt),
                'start': fields.Datetime.to_string(production.date_start) if production.date_start else '',
                'finish': fields.Datetime.to_string(production.date_finished) if production.date_finished else '',
                'shift': (production.dina_shift or '').capitalize(),
                'material': MATERIAL_LABEL.get(production.dina_material_state, 'Ready'),
                'status': STATUS_LABEL.get(production.dina_status, 'Running'),
            })
            for move in production.move_raw_ids.filtered(lambda m: m.state != 'cancel')[:3]:
                required = move.product_uom._compute_quantity(move.product_uom_qty, move.product_id.uom_id)
                free = move.product_id.with_context(location=move.location_id.id).free_qty
                reserved = sum(move.move_line_ids.mapped('quantity'))
                available = free + reserved
                shortage_qty = max(required - available, 0)
                badge = 'Ready' if available >= required else ('Partial' if available > 0 else 'Shortage')
                readiness.append({
                    'model': 'mrp.production',
                    'id': production.id,
                    'mo': production.name,
                    'material': move.product_id.display_name,
                    'required': '%s kg' % self._fmt(to_mt(self.env, required, move.product_id.uom_id)),
                    'available': '%s kg' % self._fmt(to_mt(self.env, available, move.product_id.uom_id)),
                    'shortage': '%s kg' % self._fmt(to_mt(self.env, shortage_qty, move.product_id.uom_id)),
                    'status': badge,
                })

        # Fetch Target from Annual / Periodic Production Plan if available
        d_from = fields.Date.from_string(date_from)
        d_to = fields.Date.from_string(date_to)
        annual_plan_lines = []
        plan_target_mt = 0.0
        plan_domain = [
            ('date', '>=', d_from),
            ('date', '<=', d_to),
            ('company_id', 'in', self.env.companies.ids),
        ]
        if params.get('product_id'):
            plan_domain.append(('product_id', '=', int(params['product_id'])))
        if params.get('line_id'):
            plan_domain.append(('line_id', '=', int(params['line_id'])))
        if params.get('shift') and params['shift'] != 'all':
            plan_domain.append(('shift', 'in', (params['shift'], 'all')))

        try:
            if 'annual.production.plan.line' in self.env:
                annual_plan_lines = self.env['annual.production.plan.line'].search(plan_domain)
                plan_target_mt = sum(annual_plan_lines.mapped('planned_mt'))
        except Exception:
            annual_plan_lines = []
            plan_target_mt = 0.0

        mo_planned_mt = sum(productions.mapped('dina_planned_mt'))
        display_planned_mt = plan_target_mt if plan_target_mt > 0 else mo_planned_mt
        plan_model = 'annual.production.plan.line'
        plan_domain_for_kpi = plan_domain

        plan_kpi_subtitle = ''
        if plan_target_mt > 0:
            plan_kpi_subtitle = 'Target: %s kg | Scheduled MO: %s kg' % (self._fmt(plan_target_mt), self._fmt(mo_planned_mt))
        elif mo_planned_mt > 0:
            plan_kpi_subtitle = 'Scheduled MO: %s kg (No Plan Targets)' % self._fmt(mo_planned_mt)

        plan_target_rows = []
        if annual_plan_lines:
            for pl in annual_plan_lines[:15]:
                try:
                    plan_target_rows.append({
                        'model': 'annual.production.plan.line',
                        'id': pl.id,
                        'date': fields.Date.to_string(pl.date),
                        'plan': pl.plan_id.name if pl.plan_id else '',
                        'product': pl.product_id.display_name if pl.product_id else '',
                        'line': pl.line_id.name if pl.line_id else 'All Lines',
                        'shift': (pl.shift or 'All').capitalize(),
                        'planned_mt': '%s kg' % self._fmt(pl.planned_mt),
                        'actual_mt': '%s kg' % self._fmt(pl.actual_mt),
                        'ach': '%s %%' % self._fmt(pl.achievement),
                        'status': (pl.status or 'pending').replace('_', ' ').title(),
                    })
                except Exception:
                    continue

        # Compute header columns based on gantt_mode
        gantt_mode = params.get('gantt_mode') or 'week'
        header_cols = []
        if gantt_mode == 'day':
            header_cols = [
                '00:00', '03:00', '06:00', '09:00', '12:00', '15:00', '18:00', '21:00'
            ]
        elif gantt_mode == 'month':
            # Show 4 weekly / 5-day intervals
            header_cols = [
                'W1 (Day 1-7)', 'W2 (Day 8-14)', 'W3 (Day 15-21)', 'W4 (Day 22-28)', 'W5'
            ]
        else: # week
            header_cols = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

        sections = [
            {
                'type': 'gantt',
                'key': 'gantt',
                'title': 'Production Schedule (Gantt View)',
                'rows': gantt_rows,
                'view_mode': gantt_mode,
                'header_cols': header_cols,
            },
        ]

        if plan_target_rows:
            sections.append({
                'type': 'table',
                'key': 'annual_plan_targets',
                'title': 'Annual Plan Targets & Execution (Daily Schedule)',
                'search_placeholder': 'Search targets...',
                'export': True,
                'columns': [
                    {'key': 'date', 'label': 'Date'},
                    {'key': 'plan', 'label': 'Production Plan'},
                    {'key': 'product', 'label': 'Product'},
                    {'key': 'line', 'label': 'Production Line'},
                    {'key': 'shift', 'label': 'Shift'},
                    {'key': 'planned_mt', 'label': 'Target (kg)'},
                    {'key': 'actual_mt', 'label': 'Actual Produced (kg)'},
                    {'key': 'ach', 'label': 'Achievement (%)'},
                    {'key': 'status', 'label': 'Status'},
                ],
                'rows': plan_target_rows,
            })

        sections.extend([
            {
                'type': 'table',
                'key': 'readiness',
                'title': 'Raw Material Readiness',
                'search_placeholder': 'Search raw material...',
                'export': True,
                'columns': [
                    {'key': 'mo', 'label': 'MO No.'},
                    {'key': 'material', 'label': 'Raw Material'},
                    {'key': 'required', 'label': 'Required Qty (BoM)'},
                    {'key': 'available', 'label': 'Available Qty (Inventory)'},
                    {'key': 'shortage', 'label': 'Shortage Qty'},
                    {'key': 'status', 'label': 'Availability Status'},
                ],
                'rows': readiness,
            },
            {
                'type': 'table',
                'key': 'orders',
                'title': 'Manufacturing Order Plan',
                'search_placeholder': 'Search MO...',
                'export': True,
                'has_checkbox': True,
                'show_create_mo': True,
                'columns': [
                    {'key': 'mo', 'label': 'MO No.'},
                    {'key': 'product', 'label': 'Product'},
                    {'key': 'line', 'label': 'Production Line'},
                    {'key': 'date', 'label': 'Planned Date'},
                    {'key': 'qty', 'label': 'Planned Qty (kg)'},
                    {'key': 'start', 'label': 'Planned Start'},
                    {'key': 'finish', 'label': 'Planned Finish'},
                    {'key': 'shift', 'label': 'Shift'},
                    {'key': 'material', 'label': 'Material Status'},
                    {'key': 'status', 'label': 'Production Status'},
                    {'key': 'actions', 'label': 'Actions'},
                ],
                'rows': orders,
            },
        ])

        return {
            'dashboard': 'planning',
            'title': 'Production Planning & Schedule',
            'subtitle': 'Production schedule, raw material readiness, and manufacturing order execution',
            'date_from': date_from,
            'date_to': date_to,
            'options': self._get_filter_options(),
            'kpis': [
                self._kpi('planned', 'Total Planned Production (kg)', '%s kg' % self._fmt(display_planned_mt), 'green', 'clipboard-list', model=plan_model, domain=plan_domain_for_kpi, subtitle=plan_kpi_subtitle),
                self._kpi('orders', 'Total Manufacturing Orders', str(len(productions)), 'orange', 'cubes', model='mrp.production', domain=[('id', 'in', productions.ids)]),
                self._kpi('ready', 'Orders Ready for Production', str(len(ready)), 'green', 'check-circle', model='mrp.production', domain=[('id', 'in', ready.ids)]),
                self._kpi('shortage', 'Orders With Material Shortage', str(len(shortage)), 'red', 'exclamation-triangle', model='mrp.production', domain=[('id', 'in', shortage.ids)]),
                self._kpi('scheduled', 'Scheduled Orders', str(len(scheduled)), 'purple', 'calendar-alt', model='mrp.production', domain=[('id', 'in', scheduled.ids)]),
            ],
            'sections': sections,
        }

    # =========================================================================
    # 2. PRODUCTION OPERATIONS & IN-PROCESS CONTROL (Matches Image 2)
    # =========================================================================
    def _operations(self, params):
        productions, date_from, date_to, start, end = self._productions(params)

        # Apply Batch filter to productions if selected
        batch_filter = params.get('batch_no')
        if batch_filter:
            productions = productions.filtered(
                lambda p: (p.dina_batch_no == batch_filter) or (p.lot_producing_id and p.lot_producing_id.name == batch_filter)
            )

        running = productions.filtered(lambda p: p.dina_status == 'running')
        on_hold = productions.filtered(lambda p: p.dina_status == 'on_hold')
        stopped = productions.filtered(lambda p: p.dina_status == 'stopped')

        runtime = 0.0
        for prod in productions:
            if prod.date_start and prod.date_finished and prod.date_finished > prod.date_start:
                runtime += (prod.date_finished - prod.date_start).total_seconds() / 3600.0
            elif prod.date_start:
                runtime += max(1.0, (datetime.now() - prod.date_start).total_seconds() / 3600.0)

        downtimes = self.env['dina.downtime'].search([
            ('company_id', 'in', self.env.companies.ids),
            ('date_start', '>=', start), ('date_start', '<', end),
        ])
        total_down_h = sum(downtimes.mapped('duration'))
        planned = sum(productions.mapped('dina_planned_mt'))
        actual = sum(productions.mapped('dina_produced_mt'))
        rate = (actual / planned * 100) if planned else 0.0

        live_rows = [{
            'model': 'mrp.production', 'id': prod.id,
            'line': prod.dina_line_id.name or '-',
            'product': prod.product_id.display_name,
            'batch': prod.dina_batch_no or ('BATCH-%04d' % prod.id),
            'mo': prod.name,
            'planned': '%s kg' % self._fmt(prod.dina_planned_mt),
            'actual': '%s kg' % self._fmt(prod.dina_produced_mt),
            'progress': '%s %%' % self._fmt((prod.dina_produced_mt / prod.dina_planned_mt * 100) if prod.dina_planned_mt else 0),
            'status': STATUS_LABEL.get(prod.dina_status, 'Running'),
            'start': fields.Datetime.to_string(prod.date_start) if prod.date_start else '',
            'actions': '...',
        } for prod in productions]

        reading_domain = [
            ('company_id', 'in', self.env.companies.ids),
            ('create_date', '>=', start), ('create_date', '<', end),
        ]
        if params.get('line_id'):
            reading_domain.append(('line_id', '=', int(params['line_id'])))
        if params.get('equipment_id'):
            reading_domain.append(('equipment_id', '=', int(params['equipment_id'])))
        readings = self.env['dina.process.reading'].search(reading_domain, limit=20)
        reading_rows = [{
            'model': 'dina.process.reading', 'id': r.id,
            'line': r.line_id.name or '-',
            'equipment': r.equipment_id.name or 'Roller Mill 01',
            'stage': (r.process_stage or 'Milling').title(),
            'parameter': r.parameter or 'Moisture %',
            'unit': r.unit or '%',
            'target': '%s – %s' % (r.target_min, r.target_max),
            'actual': str(r.actual_value),
            'status': 'In range' if r.status == 'in_range' else 'Out of range',
            'last_updated': fields.Datetime.to_string(r.create_date) if r.create_date else '',
            'actions': '...',
        } for r in readings]

        lab_domain = [
            ('section', 'in', ('lab', 'in_process', 'sensory')),
            ('create_date', '>=', start), ('create_date', '<', end),
        ]
        if params.get('product_id'):
            lab_domain.append(('inspection_id.product_id', '=', int(params['product_id'])))
        if params.get('line_id'):
            lab_domain.append(('inspection_id.line_id', '=', int(params['line_id'])))
        if batch_filter:
            lab_domain.append(('inspection_id.batch_no', '=', batch_filter))
        lab_lines = self.env['dina.qc.line'].search(lab_domain, limit=20)
        quality_rows = [{
            'model': 'dina.qc.inspection' if line.inspection_id else 'dina.qc.lab',
            'id': (line.inspection_id or line.lab_id).id,
            'line': (line.inspection_id.line_id or line.lab_id.line_id).name or '-',
            'product': (line.inspection_id.product_id or line.lab_id.product_id).display_name or '',
            'stage': (line.inspection_id.production_stage or 'In-Process').title(),
            'parameter': line.name,
            'spec': line.specification or line.spec or 'Standard',
            'result': line.result_text or line.result_choice or line.result or 'Pass',
            'status': (line.conformity or 'Pass').title(),
            'test_time': fields.Datetime.to_string(line.create_date) if line.create_date else '',
            'actions': '...',
        } for line in lab_lines]

        adjust_domain = [
            ('company_id', 'in', self.env.companies.ids),
            ('date', '>=', start), ('date', '<', end),
        ]
        if params.get('line_id'):
            adjust_domain.append(('line_id', '=', int(params['line_id'])))
        adjustments = self.env['dina.process.adjustment'].search(adjust_domain, limit=15)
        adjust_rows = [{
            'model': 'dina.process.adjustment', 'id': adj.id,
            'date': fields.Datetime.to_string(adj.date) if adj.date else '',
            'line': adj.line_id.name or '-',
            'issue': adj.issue or 'Roll gap deviation',
            'parameter': adj.parameter or 'Gap Distance',
            'observed': adj.observed_value or '0.45 mm',
            'action': adj.action_taken or 'Adjusted tension & calibrated rollers',
            'user': adj.user_id.name or 'Lead Operator',
            'status': (adj.status or 'resolved').title(),
            'remarks': adj.remarks or 'Normal operation restored',
            'actions': '...',
        } for adj in adjustments]

        clean_domain = [
            ('company_id', 'in', self.env.companies.ids),
        ]
        if params.get('line_id'):
            clean_domain.append(('line_id', '=', int(params['line_id'])))
        if params.get('equipment_id'):
            clean_domain.append(('equipment_id', '=', int(params['equipment_id'])))
        cleaning = self.env['dina.cleaning.record'].search(clean_domain, limit=15)
        clean_rows = [{
            'model': 'dina.cleaning.record', 'id': rec.id,
            'line': rec.line_id.name or '-',
            'equipment': rec.equipment_id.name or 'Sifter & Cyclone',
            'type': rec.cleaning_type_id.name or 'Dry Cleaning & Sanitation',
            'planned_date': fields.Datetime.to_string(rec.planned_datetime) if rec.planned_datetime else '',
            'planned_duration': '%s min' % rec.planned_duration,
            'actual_date': fields.Datetime.to_string(rec.actual_datetime) if rec.actual_datetime else '',
            'actual_duration': '%s min' % rec.actual_duration,
            'user': rec.user_id.name or 'Sanitation Team Lead',
            'status': (rec.status or 'completed').title(),
            'deviation': '%s min' % rec.deviation if rec.deviation else '0 min',
            'downtime': rec.downtime_id.name or 'None',
            'remarks': 'Swabs taken for ATP verification',
            'actions': '...',
        } for rec in cleaning]

        return {
            'dashboard': 'operations',
            'title': 'Production Operations & In-Process Control',
            'subtitle': 'Real-time production status, process parameters, quality control, and cleaning & sanitation',
            'date_from': date_from,
            'date_to': date_to,
            'options': self._get_filter_options(),
            'kpis': [
                self._kpi('running', 'Running', str(len(running)), 'green', 'play', model='mrp.production', domain=[('id', 'in', running.ids)]),
                self._kpi('hold', 'On Hold', str(len(on_hold)), 'orange', 'pause', model='mrp.production', domain=[('id', 'in', on_hold.ids)]),
                self._kpi('stopped', 'Stopped', str(len(stopped)), 'red', 'stop', model='mrp.production', domain=[('id', 'in', stopped.ids)]),
                self._kpi('planned', 'Total Planned Production (kg)', '%s kg' % self._fmt(planned), 'green', 'clipboard-list', model='mrp.production', domain=[('id', 'in', productions.ids)]),
                self._kpi('actual', 'Current Actual Production (kg)', '%s kg' % self._fmt(actual), 'teal', 'cog', model='mrp.production', domain=[('id', 'in', productions.ids)]),
                self._kpi('rate', 'Achievement Rate (%)', '%s %%' % self._fmt(rate), 'green', 'bullseye', model='mrp.production', domain=[('id', 'in', productions.ids)]),
                self._kpi('runtime', 'Total Runtime (Hours)', '%s Hours' % self._fmt(runtime), 'orange', 'clock', model='mrp.production', domain=[('id', 'in', productions.ids)]),
                self._kpi('downtime', 'Total Downtime (Hours)', '%s Hours' % self._fmt(total_down_h), 'red', 'exclamation-triangle', model='dina.downtime', domain=[('company_id', 'in', self.env.companies.ids)]),
            ],
            'sections': [
                # Row 1: Split 65 / 35
                {
                    'type': 'grid_row',
                    'key': 'row_1',
                    'cols': [
                        {
                            'width': '65%',
                            'section': {
                                'type': 'table',
                                'key': 'live',
                                'title': '1. Current Production Status (Live)',
                                'icon': 'play-circle',
                                'columns': [
                                    {'key': 'line', 'label': 'Production Line'},
                                    {'key': 'product', 'label': 'Product'},
                                    {'key': 'batch', 'label': 'Batch No.'},
                                    {'key': 'mo', 'label': 'MO No.'},
                                    {'key': 'planned', 'label': 'Planned Qty (kg)'},
                                    {'key': 'actual', 'label': 'Actual Qty (kg)'},
                                    {'key': 'progress', 'label': 'Progress (%)'},
                                    {'key': 'status', 'label': 'Status'},
                                    {'key': 'start', 'label': 'Start Time'},
                                    {'key': 'actions', 'label': 'Actions'},
                                ],
                                'rows': live_rows,
                            }
                        },
                        {
                            'width': '35%',
                            'section': {
                                'type': 'definition_card',
                                'key': 'defs',
                                'title': 'On Hold vs. Stopped Definition',
                                'icon': 'info-circle',
                                'boxes': [
                                    {
                                        'type': 'hold',
                                        'icon': 'pause',
                                        'title': 'On Hold',
                                        'color': '#ff922b',
                                        'points': [
                                            'Temporary pause due to short supply, pending QC laboratory clearance, or shift handover.',
                                            'Line can restart immediately once hold condition is cleared.',
                                            'Does not require engineering work order.'
                                        ]
                                    },
                                    {
                                        'type': 'stopped',
                                        'icon': 'stop',
                                        'title': 'Stopped',
                                        'color': '#fa5252',
                                        'points': [
                                            'Line completely halted due to mechanical failure, electrical breakdown, or major safety incident.',
                                            'Requires maintenance intervention, root cause log & QA authorization before resumption.'
                                        ]
                                    }
                                ]
                            }
                        }
                    ]
                },
                # Row 2: Split 50 / 50
                {
                    'type': 'grid_row',
                    'key': 'row_2',
                    'cols': [
                        {
                            'width': '50%',
                            'section': {
                                'type': 'table',
                                'key': 'readings',
                                'title': '2. Production Process Parameters (Real-time Monitoring)',
                                'icon': 'thermometer-half',
                                'columns': [
                                    {'key': 'line', 'label': 'Production Line'},
                                    {'key': 'equipment', 'label': 'Machine / Equipment'},
                                    {'key': 'stage', 'label': 'Process Stage'},
                                    {'key': 'parameter', 'label': 'Parameter'},
                                    {'key': 'unit', 'label': 'Unit'},
                                    {'key': 'target', 'label': 'Target / Range'},
                                    {'key': 'actual', 'label': 'Actual Value'},
                                    {'key': 'status', 'label': 'Status'},
                                    {'key': 'last_updated', 'label': 'Last Updated'},
                                    {'key': 'actions', 'label': 'Actions'},
                                ],
                                'rows': reading_rows,
                            }
                        },
                        {
                            'width': '50%',
                            'section': {
                                'type': 'table',
                                'key': 'quality',
                                'title': '3. In-Process Quality Results',
                                'icon': 'flask',
                                'columns': [
                                    {'key': 'line', 'label': 'Production Line'},
                                    {'key': 'product', 'label': 'Product'},
                                    {'key': 'stage', 'label': 'Process Stage'},
                                    {'key': 'parameter', 'label': 'Parameter'},
                                    {'key': 'spec', 'label': 'Standard / Specification'},
                                    {'key': 'result', 'label': 'Result'},
                                    {'key': 'status', 'label': 'Status'},
                                    {'key': 'test_time', 'label': 'Test Time'},
                                    {'key': 'actions', 'label': 'Actions'},
                                ],
                                'rows': quality_rows,
                            }
                        }
                    ]
                },
                # Row 3: Adjustments
                {
                    'type': 'table',
                    'key': 'adjust',
                    'title': '4. Process Adjustments & Actions',
                    'icon': 'wrench',
                    'columns': [
                        {'key': 'date', 'label': 'Date & Time'},
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'issue', 'label': 'Issue / Deviation'},
                        {'key': 'parameter', 'label': 'Parameter'},
                        {'key': 'observed', 'label': 'Observed Value'},
                        {'key': 'action', 'label': 'Action Taken'},
                        {'key': 'user', 'label': 'Responsible Person'},
                        {'key': 'status', 'label': 'Status'},
                        {'key': 'remarks', 'label': 'Remarks'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': adjust_rows,
                },
                # Row 4: Cleaning
                {
                    'type': 'table',
                    'key': 'clean',
                    'title': '5. Cleaning & Sanitation – Planned vs. Actual',
                    'icon': 'check-square',
                    'columns': [
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'equipment', 'label': 'Machine / Equipment'},
                        {'key': 'type', 'label': 'Cleaning Type'},
                        {'key': 'planned_date', 'label': 'Planned Date & Time'},
                        {'key': 'planned_duration', 'label': 'Planned Duration (min)'},
                        {'key': 'actual_date', 'label': 'Actual Completion Date & Time'},
                        {'key': 'actual_duration', 'label': 'Actual Duration (min)'},
                        {'key': 'user', 'label': 'Responsible Person'},
                        {'key': 'status', 'label': 'Status'},
                        {'key': 'deviation', 'label': 'Deviation'},
                        {'key': 'downtime', 'label': 'Linked Downtime (If Applicable)'},
                        {'key': 'remarks', 'label': 'Remarks'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': clean_rows,
                },
            ],
        }

    # =========================================================================
    # 3. PRODUCTION PERFORMANCE & EFFICIENCY (Matches Image 3)
    # =========================================================================
    def _performance(self, params):
        productions, date_from, date_to, start, end = self._productions(params)
        
        # Look up Annual Production Plan targets for performance calculations
        d_from = fields.Date.from_string(date_from)
        d_to = fields.Date.from_string(date_to)
        annual_plan_lines = self.env['annual.production.plan.line']
        if 'annual.production.plan.line' in self.env:
            plan_domain = [
                ('date', '>=', d_from),
                ('date', '<=', d_to),
                ('company_id', 'in', self.env.companies.ids),
            ]
            if params.get('product_id'):
                plan_domain.append(('product_id', '=', int(params['product_id'])))
            if params.get('line_id'):
                plan_domain.append(('line_id', '=', int(params['line_id'])))
            if params.get('shift') and params['shift'] != 'all':
                plan_domain.append(('shift', 'in', (params['shift'], 'all')))
            annual_plan_lines = self.env['annual.production.plan.line'].search(plan_domain)

        annual_target_mt = sum(annual_plan_lines.mapped('planned_mt'))
        mo_planned = sum(productions.mapped('dina_planned_mt'))
        planned = annual_target_mt if annual_target_mt > 0 else mo_planned
        actual = sum(productions.mapped('dina_produced_mt'))
        downtimes = self.env['dina.downtime'].search([
            ('company_id', 'in', self.env.companies.ids),
            ('date_start', '>=', start), ('date_start', '<', end),
        ])
        
        scheduled_h = 0.0
        raw_mt = 0.0
        by_mt = 0.0
        scrap_mt = 0.0
        for production in productions:
            if production.date_start and production.date_finished and production.date_finished > production.date_start:
                scheduled_h += (production.date_finished - production.date_start).total_seconds() / 3600.0
            for scrap in production.scrap_ids:
                scrap_mt += to_mt(self.env, scrap.scrap_qty, scrap.product_uom_id)
            for move in production.move_raw_ids.filtered(lambda m: m.state == 'done'):
                raw_mt += to_mt(self.env, move.quantity, move.product_uom)
            for move in production.move_byproduct_ids.filtered(lambda m: m.state == 'done'):
                by_mt += to_mt(self.env, move.quantity, move.product_uom)

        down_h = sum(downtimes.mapped('duration'))
        availability = max(0.0, 1 - (down_h / scheduled_h)) if scheduled_h else 0.0
        perf_ratio = min(actual / planned, 1.0) if planned else 0.0
        quality = 1.0 - (scrap_mt / (actual + scrap_mt)) if (actual + scrap_mt) else 0.0
        oee = (availability * perf_ratio * quality * 100) if (availability and perf_ratio) else 0.0
        extraction = (actual / raw_mt * 100) if raw_mt else 0.0
        line_efficiency = (actual / planned * 100) if planned else 0.0
        rate = (actual / planned * 100) if planned else 0.0

        workforce = self.env['dina.workforce.log'].search([
            ('company_id', 'in', self.env.companies.ids),
        ])
        planned_wf = sum(workforce.mapped('planned_workforce'))
        actual_wf = sum(workforce.mapped('actual_workforce'))

        # Production Output per Line (Bar Chart data)
        lines = self.env['dina.production.line'].search([('company_id', 'in', self.env.companies.ids)])
        bar_data = []
        line_perf_rows = []
        extraction_rows = []
        byproduct_rows = []
        workforce_rows = []

        # Real Lines from Database
        # Real Lines from Database
        active_lines = lines if lines else self.env['dina.production.line'].search([])
        for i, line_rec in enumerate(active_lines):
            name = line_rec.name
            subset = productions.filtered(lambda p: p.dina_line_id == line_rec)
            p_val = sum(subset.mapped('dina_planned_mt'))
            a_val = sum(subset.mapped('dina_produced_mt'))

            # Raw material consumed & planned, by-products, and downtime per line
            line_raw_actual = 0.0
            line_raw_planned = 0.0
            line_byproduct = 0.0
            weighted_std_num = 0.0
            weighted_std_den = 0.0

            for prod in subset:
                prod_raw_done = sum(
                    to_mt(self.env, m.quantity, m.product_uom)
                    for m in prod.move_raw_ids.filtered(lambda m: m.state == 'done')
                )
                prod_raw_plan = sum(
                    to_mt(self.env, m.product_uom_qty, m.product_uom)
                    for m in prod.move_raw_ids.filtered(lambda m: m.state != 'cancel')
                )
                line_raw_actual += prod_raw_done
                line_raw_planned += prod_raw_plan
                line_byproduct += sum(
                    to_mt(self.env, m.quantity, m.product_uom)
                    for m in prod.move_byproduct_ids.filtered(lambda m: m.state == 'done')
                )

                # Standard extraction comes from the production BoM's main output target.
                target_ext = prod.bom_id.dina_extraction_pct if prod.bom_id else 0.0
                if not target_ext and prod_raw_plan > 0:
                    target_ext = (prod.dina_planned_mt / prod_raw_plan) * 100.0
                weight = prod_raw_done or prod_raw_plan or prod.dina_planned_mt
                if target_ext and weight:
                    weighted_std_num += target_ext * weight
                    weighted_std_den += weight

            std_ext = (weighted_std_num / weighted_std_den) if weighted_std_den else (
                (p_val / line_raw_planned * 100.0) if line_raw_planned else 0.0
            )
            actual_ext = (a_val / line_raw_actual * 100.0) if line_raw_actual else 0.0
            ext_variance = actual_ext - std_ext
            process_loss = max(0.0, line_raw_actual - (a_val + line_byproduct)) if line_raw_actual else 0.0
            line_dt_h = sum(downtimes.filtered(lambda d: d.line_id == line_rec).mapped('duration'))

            bar_data.append({
                'label': name,
                'planned': round(p_val, 1),
                'actual': round(a_val, 1),
            })
            ach = (a_val / p_val * 100) if p_val else 0.0
            line_perf_rows.append({
                'model': 'dina.production.line',
                'id': line_rec.id,
                'line': name,
                'planned': '%s kg' % self._fmt(p_val),
                'actual': '%s kg' % self._fmt(a_val),
                'achievement': '%s %%' % self._fmt(ach),
                'extraction': '%s %%' % self._fmt(actual_ext),
                'oee': '%s %%' % self._fmt(ach),
                'downtime': '%s h' % self._fmt(line_dt_h),
                'actions': '...',
            })
            extraction_rows.append({
                'model': 'dina.production.line',
                'id': line_rec.id,
                'line': name,
                'raw': '%s kg' % self._fmt(line_raw_actual),
                'planned_ext': '%s %%' % self._fmt(std_ext),
                'actual_ext': '%s %%' % self._fmt(actual_ext),
                'variance': '%+.1f pp' % ext_variance,
                'planned_out': '%s kg' % self._fmt(p_val),
                'actual_out': '%s kg' % self._fmt(a_val),
                'loss': '%s kg' % self._fmt(process_loss),
                'actions': '...',
            })

        # Byproduct rows from actual moves
        byproduct_moves = productions.move_byproduct_ids.filtered(lambda m: m.state == 'done')
        for bm in byproduct_moves[:10]:
            byproduct_rows.append({
                'line': bm.raw_material_production_id.dina_line_id.name or '-',
                'byproduct': bm.product_id.display_name,
                'qty': '%s kg' % self._fmt(to_mt(self.env, bm.quantity, bm.product_uom)),
                'actions': '...',
            })

        # Workforce rows from actual log
        for wf in workforce[:10]:
            workforce_rows.append({
                'line': wf.line_id.name or '-',
                'shift': (wf.shift or 'Morning').capitalize(),
                'planned_wf': str(wf.planned_workforce),
                'actual_wf': str(wf.actual_workforce),
                'productivity': '%s kg/h' % self._fmt(wf.productivity),
                'actions': '...',
            })

        # Batch Performance Rows from actual productions
        batch_rows = [{
            'model': 'mrp.production', 'id': p.id,
            'mo': p.name,
            'batch': p.dina_batch_no or ('BATCH-%04d' % p.id),
            'line': p.dina_line_id.name or '-',
            'planned': '%s kg' % self._fmt(p.dina_planned_mt),
            'actual': '%s kg' % self._fmt(p.dina_produced_mt),
            'efficiency': '%s %%' % self._fmt((p.dina_produced_mt / p.dina_planned_mt * 100) if p.dina_planned_mt else 0.0),
            'remarks': 'Normal run',
            'actions': '...',
        } for p in productions[:10]]

        # Downtime Donut breakdown from actual records
        donut_slices = []
        if downtimes:
            reason_map = defaultdict(float)
            for dt in downtimes:
                reason_map[dt.reason_id.name or 'Other'] += dt.duration
            for idx, (lbl, val) in enumerate(reason_map.items()):
                donut_slices.append({
                    'label': lbl,
                    'value': round(val, 1),
                    'color': PALETTE[idx % len(PALETTE)],
                })

        # Multi-line trend data
        line_trend_series = []
        days_labels = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
        for idx, l in enumerate(active_lines[:5]):
            line_trend_series.append({
                'name': l.name,
                'color': PALETTE[idx % len(PALETTE)],
                'points': [0, 0, 0, 0, 0, 0, 0],
            })

        base_domain = [('company_id', 'in', self.env.companies.ids), ('id', 'in', productions.ids)]
        actual_domain = [('company_id', 'in', self.env.companies.ids), ('id', 'in', productions.ids), ('state', 'in', ('progress', 'to_close', 'done'))]
        return {
            'dashboard': 'performance',
            'title': 'Production Performance & Efficiency',
            'subtitle': 'Production output, efficiency, extraction/yield and workforce performance',
            'date_from': date_from,
            'date_to': date_to,
            'options': self._get_filter_options(),
            'kpis': [
                self._kpi('planned', 'Planned Production (kg)', '%s kg' % self._fmt(planned), 'teal', 'industry', model='mrp.production', domain=base_domain),
                self._kpi('actual', 'Actual Production (kg)', '%s kg' % self._fmt(actual), 'orange', 'cube', model='mrp.production', domain=actual_domain),
                self._kpi('ach', 'Achievement Rate', '%s %%' % self._fmt(rate), 'green', 'bullseye', model='mrp.production', domain=base_domain),
                self._kpi('oee', 'OEE', '%s %%' % self._fmt(oee), 'orange', 'clock', model='mrp.production', domain=base_domain),
                self._kpi('line_eff', 'Average Line Efficiency', '%s %%' % self._fmt(line_efficiency), 'teal', 'cog', model='dina.production.line', domain=[('company_id', 'in', self.env.companies.ids)]),
                self._kpi('yield', 'Average Extraction Yield', '%s %%' % self._fmt(extraction), 'green', 'percentage', model='mrp.production', domain=base_domain),
                self._kpi('wf', 'Total Workforce', '%d / %d' % (planned_wf, actual_wf), 'orange', 'users', model='dina.workforce.log', domain=[('company_id', 'in', self.env.companies.ids)]),
                self._kpi('down', 'Total Downtime', '%s Hours' % self._fmt(down_h), 'red', 'exclamation-triangle', model='dina.downtime', domain=[('company_id', 'in', self.env.companies.ids)]),
            ],
            'sections': [
                # Top Visual Row with Sidebar
                {
                    'type': 'performance_visual_row',
                    'key': 'perf_visuals',
                    'charts': [
                        {
                            'type': 'grouped_bars',
                            'key': 'output_bars',
                            'title': 'Production Output (kg)',
                            'icon': 'chart-bar',
                            'bars': bar_data,
                            'legend': [{'label': 'Planned', 'color': '#0c693a'}, {'label': 'Actual', 'color': '#eb6b1c'}],
                        },
                        {
                            'type': 'multi_line_chart',
                            'key': 'efficiency_line',
                            'title': 'Line Efficiency (%)',
                            'icon': 'chart-line',
                            'x_labels': days_labels,
                            'series': line_trend_series,
                        },
                        {
                            'type': 'donut_chart',
                            'key': 'downtime_donut',
                            'title': 'Downtime by Reason (Hours)',
                            'icon': 'chart-pie',
                            'slices': donut_slices,
                        },
                    ],
                    'sidebar': [
                        {
                            'title': 'Note: Production Lines and Products',
                            'icon': 'info-circle',
                            'items': [
                                {
                                    'line': l.name,
                                    'products': ', '.join(l.product_ids.mapped('display_name')) if l.product_ids else 'All Products'
                                }
                                for l in (active_lines if active_lines else self.env['dina.production.line'].search([]))
                            ]
                        },
                        {
                            'title': 'Note: By-products (Reference)',
                            'icon': 'info-circle',
                            'table': [
                                {'name': 'Fursheka', 'classification': 'By-product'},
                                {'name': 'Furshekelo', 'classification': 'By-product'},
                                {'name': 'Binagn', 'classification': 'By-product'},
                                {'name': 'Geleba', 'classification': 'By-product'},
                                {'name': 'Dust', 'classification': 'Waste'},
                                {'name': 'Stone', 'classification': 'Waste'},
                                {'name': 'Process Loss', 'classification': 'Production loss'},
                            ]
                        }
                    ]
                },
                # Bottom Tables
                {
                    'type': 'table',
                    'key': 'line_perf',
                    'title': 'Line Performance',
                    'icon': 'cube',
                    'columns': [
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'planned', 'label': 'Planned Qty (kg)'},
                        {'key': 'actual', 'label': 'Actual Qty (kg)'},
                        {'key': 'achievement', 'label': 'Achievement (%)'},
                        {'key': 'extraction', 'label': 'Extraction / Yield (%)'},
                        {'key': 'oee', 'label': 'OEE (%)'},
                        {'key': 'downtime', 'label': 'Downtime (Hours)'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': line_perf_rows,
                },
                {
                    'type': 'table',
                    'key': 'batch_perf',
                    'title': 'Batch / Manufacturing Order Performance',
                    'icon': 'clipboard-list',
                    'columns': [
                        {'key': 'mo', 'label': 'MO No.'},
                        {'key': 'batch', 'label': 'Batch No.'},
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'planned', 'label': 'Planned Qty (kg)'},
                        {'key': 'actual', 'label': 'Actual Qty (kg)'},
                        {'key': 'efficiency', 'label': 'Efficiency (%)'},
                        {'key': 'remarks', 'label': 'Remarks'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': batch_rows,
                },
                {
                    'type': 'table',
                    'key': 'extraction_perf',
                    'title': 'Extraction / Yield Performance',
                    'icon': 'percentage',
                    'columns': [
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'raw', 'label': 'Raw Material Input (kg)'},
                        {'key': 'planned_ext', 'label': 'Planned Extraction (%)'},
                        {'key': 'actual_ext', 'label': 'Actual Extraction (%)'},
                        {'key': 'variance', 'label': 'Extraction Variance (pp)'},
                        {'key': 'planned_out', 'label': 'Planned Output (kg)'},
                        {'key': 'actual_out', 'label': 'Actual Output (kg)'},
                        {'key': 'loss', 'label': 'Process Loss (kg)'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': extraction_rows,
                },
                {
                    'type': 'table',
                    'key': 'byproduct_ext',
                    'title': 'By-product Extraction',
                    'icon': 'recycle',
                    'columns': [
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'byproduct', 'label': 'By-product Name'},
                        {'key': 'qty', 'label': 'Quantity (kg)'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': byproduct_rows,
                },
                {
                    'type': 'table',
                    'key': 'workforce_perf',
                    'title': 'Workforce Performance',
                    'icon': 'users',
                    'columns': [
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'shift', 'label': 'Shift'},
                        {'key': 'planned_wf', 'label': 'Planned Workforce'},
                        {'key': 'actual_wf', 'label': 'Actual Workforce'},
                        {'key': 'productivity', 'label': 'Labor Productivity (kg/Labor Hour)'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': workforce_rows,
                },
            ],
        }

    # =========================================================================
    # 4. DOWNTIME, WASTE / LOSS & MATERIAL BALANCE (Matches Image 4)
    # =========================================================================
    def _downtime(self, params):
        date_from, date_to, start, end = self._range(params)
        domain = [('company_id', 'in', self.env.companies.ids), ('date_start', '>=', start), ('date_start', '<', end)]
        if params.get('line_id'):
            domain.append(('line_id', '=', int(params['line_id'])))
        events = self.env['dina.downtime'].search(domain)
        planned_ev = events.filtered('planned')
        unplanned_ev = events - planned_ev
        total_down = sum(events.mapped('duration'))
        unplanned_h = sum(unplanned_ev.mapped('duration'))
        planned_h = sum(planned_ev.mapped('duration'))

        productions, _df, _dt, _s, _e = self._productions(params)
        scheduled_h = sum(
            (p.date_finished - p.date_start).total_seconds() / 3600.0
            for p in productions if p.date_start and p.date_finished
        )

        pct_available = (total_down / scheduled_h * 100) if scheduled_h else 0.0

        # 1. Downtime Details
        details_rows = [{
            'model': 'dina.downtime', 'id': ev.id,
            'start': fields.Datetime.to_string(ev.date_start) if ev.date_start else '',
            'end': fields.Datetime.to_string(ev.date_end) if ev.date_end else '',
            'line': ev.line_id.name or '',
            'equipment': ev.equipment_id.name or '',
            'stage': (ev.process_stage or '').title(),
            'reason': ev.reason_id.display_name or '',
            'kind': 'Planned' if ev.planned else 'Unplanned',
            'duration': '%s h' % self._fmt(ev.duration),
            'status': (ev.status or 'open').title(),
            'remarks': ev.remarks or '',
            'actions': '...',
        } for ev in events[:15]]

        # 2. Downtime Reason Categories
        reasons = self.env['dina.downtime.reason'].search([('parent_id', '=', False)])
        reason_rows = []
        for r in reasons:
            subs = r.child_ids.mapped('name')
            reason_rows.append({
                'category': r.name,
                'subs': ', '.join(subs) if subs else r.name,
            })

        # 3. Maintenance Integration
        maint_evs = events.filtered(lambda e: e.equipment_related or e.maintenance_request_id)
        maint_rows = [{
            'model': 'dina.downtime', 'id': ev.id,
            'date': fields.Datetime.to_string(ev.date_start) if ev.date_start else '',
            'line': ev.line_id.name or '',
            'equipment': ev.equipment_id.name or '',
            'reason': ev.reason_id.name or '',
            'request': ev.maintenance_request_id.name if ev.maintenance_request_id else '',
            'failure_reason': ev.remarks or '',
            'user': (ev.maintenance_request_id.user_id.name if ev.maintenance_request_id and ev.maintenance_request_id.user_id else (ev.create_uid.name or '')),
            'start': fields.Datetime.to_string(ev.repair_start or ev.date_start) if (ev.repair_start or ev.date_start) else '',
            'end': fields.Datetime.to_string(ev.repair_end or ev.date_end) if (ev.repair_end or ev.date_end) else '',
            'duration': '%s h' % self._fmt(ev.duration),
            'status': (ev.status or 'open').title(),
            'actions': '...',
        } for ev in maint_evs[:10]]

        # 4. Material Balance Summary (in kg)
        balance_rows = []
        for p in productions[:10]:
            raw = sum(to_mt(self.env, m.quantity, m.product_uom) for m in p.move_raw_ids if m.state == 'done')
            byproduct = sum(to_mt(self.env, m.quantity, m.product_uom) for m in p.move_byproduct_ids if m.state == 'done')
            main = p.dina_produced_mt or 0.0
            total_out = main + byproduct
            waste = max(0.0, raw - total_out) if raw > total_out else 0.0
            balance_rows.append({
                'model': 'mrp.production', 'id': p.id,
                'line': p.dina_line_id.name or '',
                'product': p.product_id.display_name,
                'batch': p.dina_batch_no or p.name,
                'raw': '%s kg' % self._fmt(raw),
                'wip': '0.0 kg',
                'main': '%s kg' % self._fmt(main),
                'byproduct': '%s kg' % self._fmt(byproduct),
                'byproduct_mt': '%s kg' % self._fmt(byproduct),
                'waste': '%s kg' % self._fmt(waste),
                'total_out': '%s kg' % self._fmt(total_out),
                'loss': '%s kg' % self._fmt(waste),
                'yield': '%s %%' % self._fmt((main / raw * 100) if raw else 0.0),
                'extraction': '%s %%' % self._fmt((main / raw * 100) if raw else 0.0),
                'remarks': 'Balanced' if raw else '',
                'actions': '...',
            })

        # Chart Data dynamically computed from real events
        # 6. Downtime Trend (Line Chart)
        trend_x = []
        trend_points = []
        if events:
            # Group events by date (day)
            dt_by_day = {}
            for ev in events:
                if ev.date_start:
                    day_str = ev.date_start.strftime('%b %d')
                    dt_by_day[day_str] = dt_by_day.get(day_str, 0.0) + (ev.duration or 0.0)
            trend_x = list(dt_by_day.keys())
            trend_points = [round(v, 2) for v in dt_by_day.values()]
        trend_series = [
            {'name': 'Downtime Hours', 'color': '#0c693a', 'points': trend_points}
        ]

        # 7. Downtime by Reason (Donut Chart)
        byreason_donut = []
        if events:
            reason_totals = {}
            for ev in events:
                r_name = ev.reason_id.name or 'Unknown'
                reason_totals[r_name] = reason_totals.get(r_name, 0.0) + (ev.duration or 0.0)
            palette = ['#0c693a', '#eb6b1c', '#ffd43b', '#1565c0', '#8e24aa', '#00897b', '#d32f2f', '#f59f00', '#51cf66', '#868e96']
            for i, (r_name, r_val) in enumerate(sorted(reason_totals.items(), key=lambda x: x[1], reverse=True)):
                byreason_donut.append({
                    'label': r_name,
                    'value': round(r_val, 2),
                    'color': palette[i % len(palette)]
                })

        # 8. Downtime by Line (Bar Chart)
        byline_bars = []
        lines = self.env['dina.production.line'].search([('company_id', 'in', self.env.companies.ids)])
        for line in lines:
            line_down = sum(events.filtered(lambda e: e.line_id == line).mapped('duration'))
            byline_bars.append({
                'label': line.name,
                'value': round(line_down, 2),
                'color': '#008751'
            })

        return {
            'dashboard': 'downtime',
            'title': 'Downtime, Waste / Loss & Material Balance',
            'subtitle': 'Equipment downtime, reasons, maintenance linkage, waste/loss, rework and material balance analysis',
            'date_from': date_from,
            'date_to': date_to,
            'options': self._get_filter_options(),
            'kpis': [
                self._kpi('total', 'Total Downtime', '%s Hours' % self._fmt(total_down), 'orange', 'clock', model='dina.downtime', domain=[('company_id', 'in', self.env.companies.ids)]),
                self._kpi('count', 'No. of Downtime Events', str(len(events)), 'red', 'exclamation-triangle', model='dina.downtime', domain=[('company_id', 'in', self.env.companies.ids)]),
                self._kpi('unplanned', 'Unplanned Downtime', '%s Hours' % self._fmt(unplanned_h), 'green', 'cog', model='dina.downtime', domain=[('company_id', 'in', self.env.companies.ids), ('planned', '=', False)]),
                self._kpi('planned', 'Planned Downtime', '%s Hours' % self._fmt(planned_h), 'orange', 'calendar-alt', model='dina.downtime', domain=[('company_id', 'in', self.env.companies.ids), ('planned', '=', True)]),
                self._kpi('avg', 'Average Downtime per Event', '%s Hours' % self._fmt((total_down / len(events)) if events else 0.0), 'orange', 'hourglass-half', model='dina.downtime', domain=[('company_id', 'in', self.env.companies.ids)]),
                self._kpi('pct', 'Downtime as % of Available Time', '%s %%' % self._fmt(pct_available), 'teal', 'chart-bar', model='dina.downtime', domain=[('company_id', 'in', self.env.companies.ids)]),
            ],
            'sections': [
                # Row 1: Split 65 / 35
                {
                    'type': 'grid_row',
                    'key': 'dt_row_1',
                    'cols': [
                        {
                            'width': '65%',
                            'section': {
                                'type': 'table',
                                'key': 'events',
                                'title': '1. Downtime Details',
                                'icon': 'clock',
                                'columns': [
                                    {'key': 'start', 'label': 'Date & Time Start'},
                                    {'key': 'end', 'label': 'Date & Time End'},
                                    {'key': 'line', 'label': 'Production Line'},
                                    {'key': 'equipment', 'label': 'Machine / Equipment'},
                                    {'key': 'stage', 'label': 'Process Stage'},
                                    {'key': 'reason', 'label': 'Downtime Reason'},
                                    {'key': 'kind', 'label': 'Planned / Unplanned'},
                                    {'key': 'duration', 'label': 'Duration (Hours)'},
                                    {'key': 'status', 'label': 'Status'},
                                    {'key': 'remarks', 'label': 'Remarks'},
                                    {'key': 'actions', 'label': 'Actions'},
                                ],
                                'rows': details_rows,
                            }
                        },
                        {
                            'width': '35%',
                            'section': {
                                'type': 'table',
                                'key': 'reasons_table',
                                'title': '2. Downtime Reason Categories',
                                'icon': 'cog',
                                'columns': [
                                    {'key': 'category', 'label': 'Category'},
                                    {'key': 'subs', 'label': 'Sub-Reason / Description'},
                                ],
                                'rows': reason_rows,
                            }
                        }
                    ]
                },
                # Row 2: Maintenance Integration
                {
                    'type': 'table',
                    'key': 'maint',
                    'title': '3. Maintenance Integration (for Equipment-related Downtime)',
                    'icon': 'wrench',
                    'columns': [
                        {'key': 'date', 'label': 'Date & Time'},
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'equipment', 'label': 'Machine / Equipment'},
                        {'key': 'reason', 'label': 'Downtime Reason'},
                        {'key': 'request', 'label': 'Maintenance Work Order No.'},
                        {'key': 'failure_reason', 'label': 'Failure Reason'},
                        {'key': 'user', 'label': 'Responsible Person'},
                        {'key': 'start', 'label': 'Repair Start Time'},
                        {'key': 'end', 'label': 'Repair Completion Time'},
                        {'key': 'duration', 'label': 'Duration (Hours)'},
                        {'key': 'status', 'label': 'Status'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': maint_rows,
                },
                # Row 3: Material Balance Summary
                {
                    'type': 'table',
                    'key': 'balance',
                    'title': '4. Material Balance Summary (per Production Line / Product / Batch)',
                    'icon': 'percentage',
                    'columns': [
                        {'key': 'line', 'label': 'Production Line'},
                        {'key': 'product', 'label': 'Product'},
                        {'key': 'batch', 'label': 'Batch No.'},
                        {'key': 'raw', 'label': 'Raw Material Input (kg)'},
                        {'key': 'wip', 'label': 'WIP Input (kg)'},
                        {'key': 'main', 'label': 'Main Product Output (kg)'},
                        {'key': 'byproduct', 'label': 'By-product Output (kg)'},
                        {'key': 'byproduct_mt', 'label': 'By-product (kg)'},
                        {'key': 'waste', 'label': 'Waste (kg)'},
                        {'key': 'total_out', 'label': 'Total Output (kg)'},
                        {'key': 'loss', 'label': 'Waste / Loss (kg)'},
                        {'key': 'yield', 'label': 'Yield / Extraction (%)'},
                        {'key': 'extraction', 'label': 'Extraction (%)'},
                        {'key': 'remarks', 'label': 'Remarks'},
                        {'key': 'actions', 'label': 'Actions'},
                    ],
                    'rows': balance_rows,
                },
                # Row 4: 3 Charts Row (Split 33 / 33 / 33)
                {
                    'type': 'charts_row_3',
                    'key': 'dt_charts',
                    'charts': [
                        {
                            'type': 'single_line_chart',
                            'key': 'downtime_trend',
                            'title': '6. Downtime Trend',
                            'icon': 'chart-line',
                            'x_labels': trend_x,
                            'series': trend_series,
                        },
                        {
                            'type': 'donut_chart',
                            'key': 'downtime_reason_donut',
                            'title': '7. Downtime by Reason',
                            'icon': 'chart-pie',
                            'slices': byreason_donut,
                        },
                        {
                            'type': 'single_bar_chart',
                            'key': 'downtime_line_bar',
                            'title': '8. Downtime by Production Line',
                            'icon': 'chart-bar',
                            'bars': byline_bars,
                        }
                    ]
                }
            ],
        }

    # =========================================================================
    # 5. QUALITY & FOOD SAFETY DASHBOARDS (Preserved 100%)
    # =========================================================================
    def _quality(self, params):
        date_from, date_to, start, end = self._range(params)
        domain = [('company_id', 'in', self.env.companies.ids), ('date', '>=', start), ('date', '<', end)]
        inspections = self.env['dina.qc.inspection'].search(domain)
        labs = self.env['dina.qc.lab'].search([('company_id', 'in', self.env.companies.ids), ('sample_datetime', '>=', start), ('sample_datetime', '<', end)])
        
        incoming = inspections.filtered(lambda i: i.inspection_type in ('incoming', 'incoming_physical', 'incoming_lab'))
        inprocess = inspections.filtered(lambda i: i.inspection_type in ('in_process', 'in_process_lab'))
        finished = inspections.filtered(lambda i: i.inspection_type in ('finished', 'finished_physical', 'finished_lab'))
        
        accepted = inspections.filtered(lambda i: i.outcome == 'ok' or i.decision in ('accept', 'release', 'continue') or i.decision_incoming == 'accept' or i.decision_finished == 'release' or i.decision_process == 'continue')
        conditional = inspections.filtered(lambda i: i.decision in ('conditional', 'conditional_accept') or i.decision_incoming in ('conditional', 'conditional_accept'))
        held = inspections.filtered(lambda i: i.outcome == 'hold' or i.decision == 'hold' or i.decision_incoming == 'hold' or i.decision_finished == 'hold' or i.decision_process == 'hold')
        rejected = inspections.filtered(lambda i: i.outcome == 'ko' or i.decision in ('reject', 'stop') or i.decision_incoming == 'reject' or i.decision_finished == 'reject' or i.decision_process == 'stop')
        
        testing = labs.filtered(lambda l: l.lab_status == 'testing')
        nc_lines = self.env['dina.qc.line'].search([
            ('conformity', 'in', ('nonconform', 'fail')),
            ('create_date', '>=', start),
            ('create_date', '<', end),
        ])
        pass_rate = (len(accepted) / len(inspections) * 100) if inspections else 100
        
        base_qc_domain = [('company_id', 'in', self.env.companies.ids), ('id', 'in', inspections.ids)]
        return {
            'dashboard': 'quality',
            'title': 'Quality Management Dashboard',
            'subtitle': 'Incoming materials, in-process testing, finished release and CAPA non-conformances',
            'date_from': date_from,
            'date_to': date_to,
            'kpis': [
                self._kpi('total', 'Total Inspections', str(len(inspections)), 'blue', 'clipboard-check', model='dina.qc.inspection', domain=base_qc_domain),
                self._kpi('accepted', 'Accepted', str(len(accepted)), 'green', 'check-circle', model='dina.qc.inspection', domain=[('id', 'in', accepted.ids)]),
                self._kpi('conditional', 'Conditional', str(len(conditional)), 'blue', 'adjust', model='dina.qc.inspection', domain=[('id', 'in', conditional.ids)]),
                self._kpi('held', 'On Hold', str(len(held)), 'orange', 'pause-circle', model='dina.qc.inspection', domain=[('id', 'in', held.ids)]),
                self._kpi('rejected', 'Rejected', str(len(rejected)), 'red', 'times-circle', model='dina.qc.inspection', domain=[('id', 'in', rejected.ids)]),
                self._kpi('pass', 'Pass Rate', '%s %%' % self._fmt(pass_rate), 'green' if pass_rate >= 95 else 'orange', 'percentage', model='dina.qc.inspection', domain=base_qc_domain),
                self._kpi('testing', 'Samples in Testing', str(len(testing)), 'purple', 'flask', model='dina.qc.lab', domain=[('id', 'in', testing.ids)]),
                self._kpi('nc', 'Non-Conformances', str(len(nc_lines)), 'red', 'exclamation-circle', model='dina.qc.line', domain=[('id', 'in', nc_lines.ids)]),
            ],
            'sections': [
                {'type': 'table', 'key': 'incoming', 'title': '1. Incoming Material Quality Summary', 'export': True,
                 'columns': [
                     {'key': 'name', 'label': 'Inspection No.'},
                     {'key': 'date', 'label': 'Date'},
                     {'key': 'product', 'label': 'Product'},
                     {'key': 'lot', 'label': 'Lot/Batch'},
                     {'key': 'decision', 'label': 'Decision'},
                 ], 'rows': [{
                     'model': 'dina.qc.inspection', 'id': insp.id,
                     'name': insp.name, 'date': str(insp.date or insp.create_date or ''),
                     'product': insp.product_id.display_name or '',
                     'lot': insp.lot_id.name or insp.batch_no or '',
                     'decision': (insp.decision_incoming or insp.decision or insp.outcome or 'Pending').title(),
                 } for insp in incoming]},
                {'type': 'table', 'key': 'inprocess', 'title': '2. In-Process Quality Summary', 'export': True,
                 'columns': [
                     {'key': 'name', 'label': 'Inspection No.'},
                     {'key': 'line', 'label': 'Line'},
                     {'key': 'product', 'label': 'Product'},
                     {'key': 'status', 'label': 'Status'},
                 ], 'rows': [{
                     'model': 'dina.qc.inspection', 'id': insp.id,
                     'name': insp.name, 'line': (insp.line_id or insp.production_line_id).name or '',
                     'product': insp.product_id.display_name or '',
                     'status': (insp.decision_process or insp.decision or insp.outcome or 'Pending').title(),
                 } for insp in inprocess]},
                {'type': 'table', 'key': 'finished', 'title': '3. Finished Product Quality Summary', 'export': True,
                 'columns': [
                     {'key': 'name', 'label': 'Inspection No.'},
                     {'key': 'product', 'label': 'Product'},
                     {'key': 'batch', 'label': 'Batch No.'},
                     {'key': 'release', 'label': 'Release Decision'},
                 ], 'rows': [{
                     'model': 'dina.qc.inspection', 'id': insp.id,
                     'name': insp.name,
                     'product': insp.product_id.display_name or '',
                     'batch': insp.lot_id.name or insp.batch_no or '',
                     'release': (insp.decision_finished or insp.decision or insp.outcome or 'Pending').title(),
                 } for insp in finished]},
                {'type': 'table', 'key': 'nc', 'title': '4. Non-Conformances & Corrective Actions', 'export': True,
                 'columns': [
                     {'key': 'date', 'label': 'Date'},
                     {'key': 'type', 'label': 'Inspection Type'},
                     {'key': 'parameter', 'label': 'Parameter'},
                     {'key': 'result', 'label': 'Result'},
                     {'key': 'spec', 'label': 'Specification'},
                 ], 'rows': [{
                     'model': 'dina.qc.line', 'id': line.id,
                     'date': str(line.create_date.date()) if line.create_date else '',
                     'type': (line.inspection_id.inspection_type if line.inspection_id else line.lab_id.stage if line.lab_id else '').replace('_', ' ').title(),
                     'parameter': line.name,
                     'result': line.result_text or '',
                     'spec': line.specification or line.spec or '',
                 } for line in nc_lines[:20]]},
            ],
        }

    def _food_safety(self, params):
        date_from, date_to, start, end = self._range(params)
        domain = [('company_id', 'in', self.env.companies.ids), ('inspection_datetime', '>=', start), ('inspection_datetime', '<', end)]
        inspections = self.env['dina.fs.inspection'].search(domain)
        incidents = self.env['dina.fs.incident'].search([
            ('company_id', 'in', self.env.companies.ids),
            ('date_identified', '>=', start),
            ('date_identified', '<', end),
        ])
        
        gmp = inspections.filtered(lambda i: i.inspection_type == 'gmp')
        pest = inspections.filtered(lambda i: i.inspection_type == 'pest')
        accepted = inspections.filtered(lambda i: i.decision == 'accept')
        rejected = inspections.filtered(lambda i: i.decision == 'reject')
        pass_rate = (len(accepted) / len(inspections) * 100) if inspections else 100
        
        base_fs_domain = [('company_id', 'in', self.env.companies.ids), ('id', 'in', inspections.ids)]
        return {
            'dashboard': 'food_safety',
            'title': 'Food Safety & HACCP Dashboard',
            'subtitle': 'GMP compliance, pest management, storage audits and critical incidents',
            'date_from': date_from,
            'date_to': date_to,
            'kpis': [
                self._kpi('total', 'Total Inspections', str(len(inspections)), 'blue', 'shield-alt', model='dina.fs.inspection', domain=base_fs_domain),
                self._kpi('accepted', 'Accepted', str(len(accepted)), 'green', 'check-circle', model='dina.fs.inspection', domain=[('id', 'in', accepted.ids)]),
                self._kpi('rejected', 'Rejected', str(len(rejected)), 'red', 'times-circle', model='dina.fs.inspection', domain=[('id', 'in', rejected.ids)]),
                self._kpi('pass', 'Pass Rate', '%s %%' % self._fmt(pass_rate), 'green' if pass_rate >= 98 else 'orange', 'percentage', model='dina.fs.inspection', domain=base_fs_domain),
                self._kpi('incidents', 'Total Incidents', str(len(incidents)), 'orange', 'exclamation-triangle', model='dina.fs.incident', domain=[('id', 'in', incidents.ids)]),
                self._kpi('open', 'Open Incidents', str(len(incidents.filtered(lambda i: i.state == 'open'))), 'red', 'folder-open', model='dina.fs.incident', domain=[('id', 'in', incidents.filtered(lambda i: i.state == 'open').ids)]),
            ],
            'sections': [
                {'type': 'table', 'key': 'gmp', 'title': 'GMP, Hygiene & Sanitation Audits', 'export': True,
                 'columns': [
                     {'key': 'name', 'label': 'Inspection No.'},
                     {'key': 'date', 'label': 'Date'},
                     {'key': 'area', 'label': 'Area'},
                     {'key': 'decision', 'label': 'Decision'},
                 ], 'rows': [{
                     'model': 'dina.fs.inspection', 'id': insp.id,
                     'name': insp.name, 'date': str(insp.date),
                     'area': insp.area_id.name or '',
                     'decision': insp.decision.title() if insp.decision else 'Pending',
                 } for insp in gmp[:10]]},
                {'type': 'table', 'key': 'incidents', 'title': 'Recent Food Safety Incidents', 'export': True,
                 'columns': [
                     {'key': 'name', 'label': 'Incident No.'},
                     {'key': 'date', 'label': 'Date'},
                     {'key': 'severity', 'label': 'Severity'},
                     {'key': 'description', 'label': 'Description'},
                     {'key': 'state', 'label': 'Status'},
                 ], 'rows': [{
                     'model': 'dina.fs.incident', 'id': inc.id,
                     'name': inc.name,
                     'date': str(inc.date_identified),
                     'severity': inc.severity.title(),
                     'description': (inc.description or '')[:50] + ('...' if inc.description and len(inc.description) > 50 else ''),
                     'state': inc.state.title(),
                 } for inc in incidents[:20]]},
            ],
        }
