# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import api, fields, models


class DinaWeeklySchedule(models.Model):
    _name = 'dina.production.weekly.schedule'
    _description = 'Weekly Production Schedule'
    _order = 'week_start desc, id desc'

    name = fields.Char(string='Week', compute='_compute_name', store=True)
    week_start = fields.Date(
        string='Select Week (Monday)',
        required=True,
        default=lambda self: fields.Date.today() - timedelta(days=fields.Date.today().weekday()),
    )
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    line_ids = fields.One2many('dina.production.weekly.schedule.line', 'schedule_id', string='Schedule Lines')

    total_orders_count = fields.Integer(string='Orders Planned', compute='_compute_order_stats')
    produced_orders_count = fields.Integer(string='Orders Produced', compute='_compute_order_stats')

    mon_total = fields.Float(string='Mon Total (MT)', compute='_compute_totals')
    tue_total = fields.Float(string='Tue Total (MT)', compute='_compute_totals')
    wed_total = fields.Float(string='Wed Total (MT)', compute='_compute_totals')
    thu_total = fields.Float(string='Thu Total (MT)', compute='_compute_totals')
    fri_total = fields.Float(string='Fri Total (MT)', compute='_compute_totals')
    sat_total = fields.Float(string='Sat Total (MT)', compute='_compute_totals')
    sun_total = fields.Float(string='Sun Total (MT)', compute='_compute_totals')
    weekly_total_mt = fields.Float(string='Weekly Total (MT)', compute='_compute_totals')

    @api.depends('week_start')
    def _compute_name(self):
        for rec in self:
            if rec.week_start:
                iso = rec.week_start.isocalendar()
                rec.name = f'Week {iso[1]} ({iso[0]})'
            else:
                rec.name = 'New Week'

    @api.depends('week_start', 'company_id')
    def _compute_order_stats(self):
        Mrp = self.env['mrp.production'].sudo()
        for rec in self:
            if not rec.week_start:
                rec.total_orders_count = 0
                rec.produced_orders_count = 0
                continue
            start_dt = fields.Datetime.to_datetime(rec.week_start)
            end_dt = start_dt + timedelta(days=7)
            mos = Mrp.search([
                ('company_id', '=', rec.company_id.id),
                ('date_start', '>=', start_dt),
                ('date_start', '<', end_dt),
                ('state', '!=', 'cancel'),
            ])
            rec.total_orders_count = len(mos)
            rec.produced_orders_count = len(mos.filtered(lambda m: m.state == 'done'))

    @api.depends(
        'line_ids.mon_qty', 'line_ids.tue_qty', 'line_ids.wed_qty',
        'line_ids.thu_qty', 'line_ids.fri_qty', 'line_ids.sat_qty',
        'line_ids.sun_qty', 'line_ids.weekly_total_mt',
    )
    def _compute_totals(self):
        for rec in self:
            rec.mon_total = sum(rec.line_ids.mapped('mon_qty'))
            rec.tue_total = sum(rec.line_ids.mapped('tue_qty'))
            rec.wed_total = sum(rec.line_ids.mapped('wed_qty'))
            rec.thu_total = sum(rec.line_ids.mapped('thu_qty'))
            rec.fri_total = sum(rec.line_ids.mapped('fri_qty'))
            rec.sat_total = sum(rec.line_ids.mapped('sat_qty'))
            rec.sun_total = sum(rec.line_ids.mapped('sun_qty'))
            rec.weekly_total_mt = sum(rec.line_ids.mapped('weekly_total_mt'))

    def action_load_from_orders(self):
        """Populate weekly schedule lines from Manufacturing Orders / Sales Orders in the selected week."""
        self.ensure_one()
        start_dt = fields.Datetime.to_datetime(self.week_start)
        end_dt = start_dt + timedelta(days=7)
        mos = self.env['mrp.production'].sudo().search([
            ('company_id', '=', self.company_id.id),
            ('date_start', '>=', start_dt),
            ('date_start', '<', end_dt),
            ('state', '!=', 'cancel'),
        ], order='date_start, id')

        day_map = {0: 'mon_qty', 1: 'tue_qty', 2: 'wed_qty', 3: 'thu_qty', 4: 'fri_qty', 5: 'sat_qty', 6: 'sun_qty'}
        lines_vals = []
        seq = 1
        for mo in mos:
            wd = mo.date_start.weekday() if mo.date_start else 0
            vals = {
                'sequence': seq,
                'product_id': mo.product_id.id,
                'production_id': mo.id,
                day_map.get(wd, 'mon_qty'): mo.product_qty,
            }
            lines_vals.append((0, 0, vals))
            seq += 1

        # Schedule users may create and edit lines but do not have direct unlink
        # access. Replacing generated rows is part of this controlled action.
        self.line_ids.sudo().unlink()
        if lines_vals:
            self.write({'line_ids': lines_vals})
        return True

    @api.model
    def action_open_current_week(self):
        """Open this company's current week, loading its MOs when it is empty."""
        today = fields.Date.context_today(self)
        week_start = today - timedelta(days=today.weekday())
        schedule = self.search([
            ('company_id', '=', self.env.company.id),
            ('week_start', '=', week_start),
        ], limit=1)
        if not schedule:
            schedule = self.create({
                'company_id': self.env.company.id,
                'week_start': week_start,
            })
        if not schedule.line_ids:
            schedule.action_load_from_orders()
        form = self.env.ref('dina_food_processing.view_dina_weekly_schedule_form')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Weekly Production Schedule',
            'res_model': self._name,
            'res_id': schedule.id,
            'view_mode': 'form',
            'views': [(form.id, 'form')],
            'target': 'current',
        }


class DinaWeeklyScheduleLine(models.Model):
    _name = 'dina.production.weekly.schedule.line'
    _description = 'Weekly Production Schedule Line'
    _order = 'sequence, id'

    schedule_id = fields.Many2one('dina.production.weekly.schedule', required=True, ondelete='cascade')
    sequence = fields.Integer(string='#', default=1)
    product_id = fields.Many2one('product.product', string='Product')
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order')
    sale_order_id = fields.Many2one('sale.order', string='Sales Order')
    mon_qty = fields.Float(string='Mon')
    tue_qty = fields.Float(string='Tue')
    wed_qty = fields.Float(string='Wed')
    thu_qty = fields.Float(string='Thu')
    fri_qty = fields.Float(string='Fri')
    sat_qty = fields.Float(string='Sat')
    sun_qty = fields.Float(string='Sun')
    weekly_total_mt = fields.Float(string='Weekly Total (MT)', compute='_compute_weekly_total', store=True)
    produced_qty = fields.Float(
        string='Produced Qty',
        compute='_compute_production_result',
        digits='Product Unit of Measure',
    )
    production_status = fields.Selection([
        ('pending', 'Pending'),
        ('in_progress', 'In Progress'),
        ('not_produced', 'Not Produced'),
        ('below_plan', 'Below Plan'),
        ('met_plan', 'Plan Met'),
        ('above_plan', 'Above Plan'),
    ], string='Production Result', compute='_compute_production_result')

    @api.depends(
        'weekly_total_mt',
        'production_id.state',
        'production_id.qty_produced',
    )
    def _compute_production_result(self):
        for line in self:
            production = line.production_id
            produced = production.qty_produced if production else 0.0
            line.produced_qty = produced
            if not production or production.state in ('draft', 'confirmed'):
                line.production_status = 'pending'
            elif production.state in ('progress', 'to_close'):
                line.production_status = 'in_progress'
            elif production.state == 'done':
                if produced <= 0:
                    line.production_status = 'not_produced'
                elif produced < line.weekly_total_mt:
                    line.production_status = 'below_plan'
                elif produced > line.weekly_total_mt:
                    line.production_status = 'above_plan'
                else:
                    line.production_status = 'met_plan'
            else:
                line.production_status = 'pending'

    @api.model_create_multi
    def create(self, vals_list):
        next_sequence = {}
        for vals in vals_list:
            schedule_id = vals.get('schedule_id')
            if schedule_id and not vals.get('sequence'):
                if schedule_id not in next_sequence:
                    schedule = self.env['dina.production.weekly.schedule'].browse(schedule_id)
                    next_sequence[schedule_id] = max(schedule.line_ids.mapped('sequence') or [0])
                next_sequence[schedule_id] += 1
                vals['sequence'] = next_sequence[schedule_id]
        return super().create(vals_list)

    @api.depends('mon_qty', 'tue_qty', 'wed_qty', 'thu_qty', 'fri_qty', 'sat_qty', 'sun_qty')
    def _compute_weekly_total(self):
        for line in self:
            line.weekly_total_mt = (
                line.mon_qty + line.tue_qty + line.wed_qty +
                line.thu_qty + line.fri_qty + line.sat_qty + line.sun_qty
            )
