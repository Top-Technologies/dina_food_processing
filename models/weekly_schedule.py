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

    @api.model
    def action_open_current_week(self):
        """Open this company's current week for manual schedule entry."""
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
    sale_order_id = fields.Many2one('sale.order', string='Sales Order')
    week_name = fields.Char(related='schedule_id.name', string='Week', store=True, readonly=True)
    week_start = fields.Date(related='schedule_id.week_start', string='Week Start', store=True, readonly=True)
    company_id = fields.Many2one(related='schedule_id.company_id', string='Company', store=True, readonly=True)
    mon_qty = fields.Float(string='Mon')
    tue_qty = fields.Float(string='Tue')
    wed_qty = fields.Float(string='Wed')
    thu_qty = fields.Float(string='Thu')
    fri_qty = fields.Float(string='Fri')
    sat_qty = fields.Float(string='Sat')
    sun_qty = fields.Float(string='Sun')
    weekly_total_mt = fields.Float(string='Weekly Total (MT)', compute='_compute_weekly_total', store=True)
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
