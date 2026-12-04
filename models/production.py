# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class DinaProductionLine(models.Model):
    _name = 'dina.production.line'
    _description = 'DINA Production Line'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    color = fields.Char(default='#2e7d32')
    workcenter_ids = fields.One2many('mrp.workcenter', 'dina_line_id')
    product_ids = fields.Many2many('product.product', string='Products')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    active = fields.Boolean(default=True)


class DinaDowntimeReason(models.Model):
    _name = 'dina.downtime.reason'
    _description = 'DINA Downtime Reason'
    _order = 'parent_id, name'
    _parent_store = True

    name = fields.Char(required=True)
    parent_id = fields.Many2one('dina.downtime.reason', index=True, ondelete='cascade')
    parent_path = fields.Char(index=True)
    child_ids = fields.One2many('dina.downtime.reason', 'parent_id')
    planned = fields.Boolean(string='Planned')
    equipment_related = fields.Boolean()
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)


class DinaDowntime(models.Model):
    _name = 'dina.downtime'
    _description = 'DINA Downtime Event'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'

    name = fields.Char(default='New', copy=False, readonly=True)
    date_start = fields.Datetime(required=True, default=fields.Datetime.now, tracking=True)
    date_end = fields.Datetime(tracking=True)
    duration = fields.Float(compute='_compute_duration', store=True, string='Duration (h)')
    line_id = fields.Many2one('dina.production.line', string='Production Line')
    equipment_id = fields.Many2one('maintenance.equipment', string='Machine / Equipment', ondelete='set null')
    process_stage = fields.Char()
    reason_id = fields.Many2one('dina.downtime.reason', required=True)
    planned = fields.Boolean(related='reason_id.planned', store=True)
    equipment_related = fields.Boolean(related='reason_id.equipment_related', store=True)
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order')
    maintenance_request_id = fields.Many2one('maintenance.request', copy=False, ondelete='set null')
    repair_start = fields.Datetime()
    repair_end = fields.Datetime()
    status = fields.Selection([
        ('open', 'Open'),
        ('closed', 'Closed'),
    ], compute='_compute_status', store=True)
    remarks = fields.Text()
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)

    @api.depends('date_start', 'date_end')
    def _compute_duration(self):
        for rec in self:
            if rec.date_start and rec.date_end and rec.date_end >= rec.date_start:
                rec.duration = (rec.date_end - rec.date_start).total_seconds() / 3600.0
            else:
                rec.duration = 0.0

    @api.depends('date_end')
    def _compute_status(self):
        for rec in self:
            rec.status = 'closed' if rec.date_end else 'open'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('dina.downtime') or 'New'
        return super().create(vals_list)

    def action_create_maintenance(self):
        for rec in self:
            if not rec.equipment_related:
                raise UserError(_('Create a maintenance request only for an equipment-related reason.'))
            if not rec.equipment_id:
                raise UserError(_('Set the machine or equipment before creating a maintenance request.'))
            if rec.maintenance_request_id:
                continue
            # Check if maintenance module is installed
            if 'maintenance.request' not in self.env:
                raise UserError(_('Maintenance module is not installed. Please install it first.'))
            request = self.env['maintenance.request'].create({
                'name': _('%s – %s') % (rec.name, rec.reason_id.display_name),
                'equipment_id': rec.equipment_id.id,
                'maintenance_type': 'corrective',
                'description': rec.remarks or rec.reason_id.name,
                'company_id': rec.company_id.id,
                'schedule_date': fields.Datetime.now(),
            })
            rec.write({
                'maintenance_request_id': request.id,
                'repair_start': fields.Datetime.now(),
            })
            rec.message_post(body=_('Maintenance request %s created.') % request.name)
        return True


class DinaProcessReading(models.Model):
    _name = 'dina.process.reading'
    _description = 'DINA Process Parameter Reading'
    _order = 'write_date desc, id desc'

    line_id = fields.Many2one('dina.production.line', required=True)
    equipment_id = fields.Many2one('maintenance.equipment', ondelete='set null')
    production_id = fields.Many2one('mrp.production')
    process_stage = fields.Char()
    parameter = fields.Char(required=True)
    unit = fields.Char()
    target_min = fields.Float()
    target_max = fields.Float()
    actual_value = fields.Float()
    status = fields.Selection([
        ('in_range', 'In range'),
        ('out_of_range', 'Out of range'),
    ], compute='_compute_status', store=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)

    @api.depends('actual_value', 'target_min', 'target_max')
    def _compute_status(self):
        for rec in self:
            low = rec.target_min
            high = rec.target_max
            if high and high < low:
                low, high = high, low
            if rec.actual_value < low or (high and rec.actual_value > high):
                rec.status = 'out_of_range'
            else:
                rec.status = 'in_range'


class DinaProcessAdjustment(models.Model):
    _name = 'dina.process.adjustment'
    _description = 'DINA Process Adjustment'
    _order = 'date desc, id desc'

    date = fields.Datetime(default=fields.Datetime.now, required=True)
    line_id = fields.Many2one('dina.production.line')
    production_id = fields.Many2one('mrp.production')
    issue = fields.Char(string='Issue / Deviation', required=True)
    parameter = fields.Char()
    observed_value = fields.Char()
    action_taken = fields.Char()
    user_id = fields.Many2one('res.users', default=lambda self: self.env.user)
    status = fields.Selection([
        ('open', 'Open'),
        ('done', 'Done'),
    ], default='open')
    remarks = fields.Text()
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)


class DinaCleaningRecord(models.Model):
    _name = 'dina.cleaning.record'
    _description = 'DINA Cleaning and Sanitation'
    _order = 'planned_datetime desc, id desc'

    line_id = fields.Many2one('dina.production.line', required=True)
    equipment_id = fields.Many2one('maintenance.equipment', ondelete='set null')
    cleaning_type_id = fields.Many2one(
        'dina.lookup', domain=[('kind', '=', 'cleaning_type')], required=True)
    planned_datetime = fields.Datetime()
    planned_duration = fields.Float(string='Planned Duration (min)')
    actual_datetime = fields.Datetime()
    actual_duration = fields.Float(string='Actual Duration (min)')
    deviation = fields.Float(compute='_compute_deviation', store=True, string='Deviation (min)')
    downtime_id = fields.Many2one('dina.downtime', string='Linked Downtime')
    user_id = fields.Many2one('res.users', string='Responsible')
    status = fields.Selection([
        ('planned', 'Planned'),
        ('done', 'Done'),
    ], default='planned')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)

    @api.depends('planned_duration', 'actual_duration')
    def _compute_deviation(self):
        for rec in self:
            rec.deviation = (rec.actual_duration or 0.0) - (rec.planned_duration or 0.0)


class DinaWorkforceLog(models.Model):
    _name = 'dina.workforce.log'
    _description = 'DINA Workforce Log'
    _order = 'date desc, id desc'

    date = fields.Date(default=fields.Date.context_today, required=True)
    line_id = fields.Many2one('dina.production.line', required=True)
    shift = fields.Selection([
        ('morning', 'Morning'),
        ('afternoon', 'Afternoon'),
        ('night', 'Night'),
    ], required=True)
    planned_workforce = fields.Integer()
    actual_workforce = fields.Integer()
    hours = fields.Float(default=8.0)
    output_mt = fields.Float(string='Output (kg)')
    productivity = fields.Float(compute='_compute_productivity', string='Labor Productivity (kg / person-hour)')
    production_id = fields.Many2one('mrp.production')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)

    @api.depends('output_mt', 'actual_workforce', 'hours')
    def _compute_productivity(self):
        for rec in self:
            denom = (rec.actual_workforce or 0) * (rec.hours or 0)
            rec.productivity = rec.output_mt / denom if denom else 0.0


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    dina_output_class = fields.Selection([
        ('main', 'Main Product'),
        ('byproduct', 'By-product'),
        ('waste', 'Waste'),
        ('loss', 'Production loss'),
    ], string='DINA Output Class')
    dina_target_extraction = fields.Float(string='Target Extraction %')


class MrpWorkcenter(models.Model):
    _inherit = 'mrp.workcenter'

    dina_line_id = fields.Many2one('dina.production.line', string='DINA Production Line')
