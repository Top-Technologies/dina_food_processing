# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta

from markupsafe import Markup, escape
from odoo import api, fields, models, _, Command
from odoo.exceptions import UserError


SHE_SITES = [
    ('awash_melkasa', 'DFP - Awash Melkasa'),
    ('adama', 'DFP - Adama'),
    ('head_office', 'DFP - Head Office'),
]

SHE_SITES_WITH_ALL = SHE_SITES + [
    ('all_sites', 'DFP - All Sites'),
]


class DinaSheIncident(models.Model):
    """Sheet 1: 1_Incidents_CAPA."""
    _name = 'dina.she.incident'
    _description = 'SHE Incident & CAPA Register'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'incident_datetime desc, id desc'

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    site = fields.Selection(SHE_SITES, string='Plant / Site', required=True, tracking=True)
    title = fields.Char(string='Title / Description', required=True, tracking=True)
    incident_datetime = fields.Datetime(string='Incident Date & Time', default=fields.Datetime.now, required=True)
    category = fields.Selection([
        ('near_miss', 'Near Miss'),
        ('first_aid', 'First Aid'),
        ('medical_treatment', 'Medical Treatment'),
        ('lti', 'LTI'),
        ('env_hygiene', 'Environmental / Hygiene'),
        ('food_safety_hygiene', 'Food Safety / Hygiene'),
        ('fire_property', 'Fire / Property'),
    ], string='Category / Tag', required=True, tracking=True)
    department = fields.Char(string='Department / Work Center')
    location_area = fields.Char(string='Location / Area')
    reported_by = fields.Char(string='Reported By', default=lambda self: self.env.user.name)
    severity = fields.Selection([
        ('0', '0 - Low'),
        ('1', '1 - Normal'),
        ('2', '2 - High'),
        ('3', '3 - Critical'),
    ], string='Severity / Priority', default='1', required=True, tracking=True)
    root_cause = fields.Text(string='Root Cause (5-Why / RCFA)')
    containment_action = fields.Text(string='Immediate Containment Action')
    capa_action = fields.Text(string='Corrective & Preventive Action (CAPA)')
    assigned_to_id = fields.Many2one('res.users', string='Assigned To (Owner)', tracking=True)
    stage = fields.Selection([
        ('new', 'New'),
        ('investigation', 'Investigation'),
        ('capa_in_progress', 'CAPA In Progress'),
        ('verified_closed', 'Verified & Closed'),
    ], string='Stage / Status', default='new', required=True, tracking=True)
    env_log_id = fields.Many2one('dina.she.env.log', string='Source Env Log', copy=False, ondelete='set null')
    helpdesk_team_id = fields.Many2one('helpdesk.team', string='Helpdesk Team', domain="[('company_id', 'in', (company_id, False))]")
    helpdesk_ticket_id = fields.Many2one('helpdesk.ticket', string='Helpdesk Ticket', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('dina.she.incident') or 'SHE-INC-NEW'
        records = super().create(vals_list)
        for rec in records.filtered(lambda row: row.assigned_to_id and row.severity in ('2', '3')):
            rec.activity_schedule(
                'mail.mail_activity_data_todo',
                user_id=rec.assigned_to_id.id,
                summary=_('Urgent SHE incident: %s') % rec.name,
                note=rec.title,
            )
        return records

    def write(self, vals):
        result = super().write(vals)
        if 'assigned_to_id' in vals:
            for rec in self.filtered(lambda row: row.assigned_to_id and row.severity in ('2', '3')):
                summary = _('Urgent SHE incident: %s') % rec.name
                existing = self.env['mail.activity'].search([
                    ('res_model', '=', rec._name),
                    ('res_id', '=', rec.id),
                    ('user_id', '=', rec.assigned_to_id.id),
                    ('summary', '=', summary),
                ], limit=1)
                if not existing:
                    rec.activity_schedule(
                        'mail.mail_activity_data_todo',
                        user_id=rec.assigned_to_id.id,
                        summary=summary,
                        note=rec.title,
                    )
        return result

    def action_start_investigation(self):
        for rec in self:
            if rec.stage != 'new':
                raise UserError(_('Only a new SHE incident can start investigation.'))
            rec.write({'stage': 'investigation'})

    def action_start_capa(self):
        for rec in self:
            if rec.stage != 'investigation':
                raise UserError(_('Move the incident to Investigation before starting CAPA.'))
            if not rec.root_cause:
                raise UserError(_('Record the root cause before starting CAPA.'))
            rec.write({'stage': 'capa_in_progress'})

    def action_verify_close(self):
        if not self.env.user.has_group('dina_food_processing.group_manager'):
            raise UserError(_('Only a DINA Manager can verify and close a SHE incident.'))
        for rec in self:
            if rec.stage != 'capa_in_progress':
                raise UserError(_('Complete the investigation and CAPA before verification.'))
            if not rec.capa_action:
                raise UserError(_('Record the corrective and preventive action before verification.'))
            rec.write({'stage': 'verified_closed'})

    def action_create_helpdesk_ticket(self):
        self.ensure_one()
        if not self.env.user.has_group('helpdesk.group_helpdesk_user'):
            raise UserError(_('Only Helpdesk users can create a Helpdesk ticket from a SHE incident.'))
        if self.helpdesk_ticket_id:
            ticket = self.helpdesk_ticket_id
        else:
            team_domain = ['|', ('company_id', '=', False), ('company_id', '=', self.company_id.id)]
            team = self.helpdesk_team_id or self.env['helpdesk.team'].search(
                team_domain + [('member_ids', 'in', self.env.uid)], limit=1
            )
            team = team or self.env['helpdesk.team'].search(team_domain, limit=1)
            details = [
                _('Reference: %s') % self.name,
                _('Plant / Site: %s') % dict(SHE_SITES).get(self.site, ''),
                _('Incident date: %s') % fields.Datetime.to_string(self.incident_datetime),
                _('Category: %s') % dict(self._fields['category'].selection).get(self.category, ''),
                _('Department / Work Center: %s') % (self.department or ''),
                _('Location / Area: %s') % (self.location_area or ''),
                _('Root Cause: %s') % (self.root_cause or ''),
                _('Containment: %s') % (self.containment_action or ''),
                _('CAPA: %s') % (self.capa_action or ''),
            ]
            ticket_owner = self.assigned_to_id if not team or self.assigned_to_id in team.member_ids else False
            vals = {
                'name': '[SHE %s] %s' % (self.name, self.title),
                'description': Markup('<p>%s</p>') % escape('\n'.join(details)).replace('\n', Markup('<br/>')),
                'priority': self.severity,
                'team_id': team.id if team else False,
                'user_id': ticket_owner.id if ticket_owner else False,
            }
            ticket = self.env['helpdesk.ticket'].create(vals)
            self.helpdesk_ticket_id = ticket
        return {
            'type': 'ir.actions.act_window', 'name': _('Helpdesk Ticket'),
            'res_model': 'helpdesk.ticket', 'res_id': ticket.id,
            'view_mode': 'form', 'target': 'current',
        }


class DinaSheCheckPoint(models.Model):
    """Sheet 2: 2_Safety_Health_Checks."""
    _name = 'dina.she.check.point'
    _description = 'SHE Safety & Health Control Point'
    _order = 'site, work_center, name'

    name = fields.Char(string='Control Point Title', required=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    site = fields.Selection(SHE_SITES_WITH_ALL, string='Plant / Site', default='all_sites', required=True)
    work_center = fields.Char(string='Work Center / Area', required=True)
    frequency = fields.Selection([
        ('operation', 'Operation'),
        ('product', 'Product'),
        ('daily', 'Daily'),
        ('weekly', 'Weekly'),
        ('monthly', 'Monthly'),
    ], string='Frequency / Control Per', default='daily', required=True)
    check_type = fields.Selection([
        ('pass_fail', 'Pass - Fail'),
        ('measure', 'Measure'),
        ('picture', 'Take a Picture'),
    ], string='Type of Check', default='pass_fail', required=True)
    instructions = fields.Text(string='Inspection Criteria / Instructions')
    responsible_team = fields.Char(string='Responsible Team')
    status = fields.Selection([
        ('active', 'Active'),
        ('draft', 'Draft'),
        ('archived', 'Archived'),
    ], string='Status', default='active', required=True)
    inspection_ids = fields.One2many('dina.she.check', 'check_point_id', string='Inspection Records')


class DinaSheCheck(models.Model):
    """A completed or pending floor inspection against a SHE control point."""
    _name = 'dina.she.check'
    _description = 'SHE Safety & Health Inspection'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'inspection_datetime desc, id desc'

    name = fields.Char(compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    check_point_id = fields.Many2one('dina.she.check.point', required=True, ondelete='restrict')
    check_type = fields.Selection(related='check_point_id.check_type')
    site = fields.Selection(SHE_SITES, required=True, tracking=True)
    work_center = fields.Char(string='Work Center / Area', required=True)
    inspection_datetime = fields.Datetime(string='Inspection Date & Time', required=True, default=fields.Datetime.now)
    inspector_id = fields.Many2one('res.users', string='Inspected By', required=True, default=lambda self: self.env.user)
    result = fields.Selection([
        ('pass', 'Pass'),
        ('fail', 'Needs Action'),
        ('not_applicable', 'Not Applicable'),
    ], required=True, default='pass', tracking=True)
    measured_value = fields.Float(string='Measured Value', digits=(12, 3))
    notes = fields.Text(string='Findings / Notes')
    corrective_action = fields.Text(string='Corrective Action')
    incident_id = fields.Many2one('dina.she.incident', string='SHE Incident', readonly=True, copy=False)

    @api.depends('check_point_id', 'inspection_datetime')
    def _compute_name(self):
        for rec in self:
            stamp = fields.Datetime.to_string(rec.inspection_datetime) if rec.inspection_datetime else ''
            rec.name = '%s - %s' % (rec.check_point_id.name or _('SHE Check'), stamp)

    @api.onchange('check_point_id')
    def _onchange_check_point_id(self):
        for rec in self:
            if rec.check_point_id:
                point = rec.check_point_id
                rec.company_id = point.company_id
                rec.work_center = point.work_center
                if point.site != 'all_sites':
                    rec.site = point.site

    def action_create_incident(self):
        self.ensure_one()
        if self.incident_id:
            return {
                'type': 'ir.actions.act_window', 'name': _('SHE Incident'),
                'res_model': 'dina.she.incident', 'res_id': self.incident_id.id,
                'view_mode': 'form', 'target': 'current',
            }
        incident = self.env['dina.she.incident'].create({
            'company_id': self.company_id.id,
            'site': self.site,
            'title': _('Failed SHE Check: %s') % self.check_point_id.name,
            'category': 'near_miss',
            'department': self.work_center,
            'location_area': self.work_center,
            'reported_by': self.inspector_id.name,
            'severity': '2',
            'root_cause': self.notes,
            'containment_action': self.corrective_action,
        })
        self.incident_id = incident
        return {
            'type': 'ir.actions.act_window', 'name': _('SHE Incident'),
            'res_model': 'dina.she.incident', 'res_id': incident.id,
            'view_mode': 'form', 'target': 'current',
        }


class MaintenanceEquipmentShe(models.Model):
    """Sheet 3: 3_Safety_Equipment (extends Odoo Maintenance Equipment)."""
    _inherit = 'maintenance.equipment'

    is_she_equipment = fields.Boolean(string='SHE Safety Equipment', default=False, index=True)
    she_site = fields.Selection([
        ('awash_melkasa', 'DFP - Awash Melkasa'),
        ('adama', 'DFP - Adama'),
    ], string='SHE Plant / Site')
    she_category = fields.Selection([
        ('fire_safety', 'Fire Safety Equipment'),
        ('emergency_response', 'Emergency Response'),
        ('first_aid_medical', 'First Aid & Medical'),
        ('ppe_station', 'PPE Station'),
        ('gas_dust_detector', 'Gas / Dust Detector'),
    ], string='SHE Equipment Category')
    she_pm_frequency_days = fields.Integer(string='PM Frequency (Days)', default=30)
    she_next_pm_date = fields.Date(string='Next Preventive Maintenance Due')
    she_status = fields.Selection([
        ('operational', 'Operational'),
        ('needs_attention', 'Needs Attention'),
        ('out_of_service', 'Out of Service'),
    ], string='Operational Status', default='operational')

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for equipment in records.filtered(lambda item: item.is_she_equipment and not item.she_next_pm_date):
            base_date = equipment.effective_date or fields.Date.context_today(equipment)
            equipment.she_next_pm_date = base_date + timedelta(days=max(equipment.she_pm_frequency_days, 1))
        return records

    def write(self, vals):
        result = super().write(vals)
        if {'is_she_equipment', 'she_pm_frequency_days', 'effective_date'} & set(vals):
            for equipment in self.filtered(lambda item: item.is_she_equipment):
                base_date = fields.Date.context_today(equipment)
                equipment.she_next_pm_date = base_date + timedelta(days=max(equipment.she_pm_frequency_days, 1))
        return result

    @api.model
    def _cron_schedule_she_preventive_maintenance(self):
        today = fields.Date.context_today(self)
        equipment_records = self.search([
            ('is_she_equipment', '=', True),
            ('active', '=', True),
            ('she_status', '!=', 'out_of_service'),
        ])
        Request = self.env['maintenance.request']
        for equipment in equipment_records:
            if not equipment.she_next_pm_date:
                base_date = equipment.effective_date or today
                equipment.she_next_pm_date = base_date + timedelta(days=max(equipment.she_pm_frequency_days, 1))
            if equipment.she_next_pm_date > today:
                continue
            open_request = Request.search([
                ('equipment_id', '=', equipment.id),
                ('maintenance_type', '=', 'preventive'),
                ('stage_id.done', '=', False),
                ('archive', '=', False),
            ], limit=1)
            if open_request or not equipment.maintenance_team_id:
                continue
            Request.create({
                'name': _('Scheduled SHE preventive maintenance: %s') % equipment.name,
                'company_id': equipment.company_id.id,
                'equipment_id': equipment.id,
                'maintenance_type': 'preventive',
                'priority': '2',
                'request_date': today,
                'schedule_date': datetime.combine(equipment.she_next_pm_date, time(hour=9)),
                'user_id': equipment.technician_user_id.id or False,
                'description': _('Automatic preventive maintenance generated from the SHE equipment register (%s-day interval).') % equipment.she_pm_frequency_days,
            })
            equipment.she_next_pm_date = today + timedelta(days=max(equipment.she_pm_frequency_days, 1))


class DinaSheEnvLog(models.Model):
    """Sheet 4: 4_Env_Waste_Monitoring."""
    _name = 'dina.she.env.log'
    _description = 'SHE Environmental & Waste Monitoring Log'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'record_date desc, id desc'

    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    record_date = fields.Date(string='Record Date', default=fields.Date.context_today, required=True)
    site = fields.Selection([
        ('awash_melkasa', 'DFP - Awash Melkasa'),
        ('adama', 'DFP - Adama'),
    ], string='Plant / Site', required=True)
    parameter_stream = fields.Char(string='Parameter / Waste Stream', required=True)
    sample_point = fields.Char(string='Sample Point / Source')
    measured_value = fields.Float(string='Measured Value / Qty', digits=(12, 3))
    uom_name = fields.Char(string='Unit of Measure (UoM)', help='e.g., pH, mg/L, dBA, kg, MT')
    compliance_norm = fields.Char(string='Compliance Norm / Limit')
    result_status = fields.Selection([
        ('pass', 'Pass'),
        ('pending_lab', 'Pending Lab'),
        ('fail', 'Fail'),
    ], string='Result Status', default='pending_lab', required=True, tracking=True)
    disposal_manifest = fields.Char(string='Disposal Contractor / Manifest #')
    waste_product_id = fields.Many2one('product.product', string='Inventory Waste Product', domain="[('is_storable', '=', True)]")
    waste_qty = fields.Float(string='Waste Qty for Inventory', digits='Product Unit of Measure')
    waste_location_id = fields.Many2one('stock.location', string='Waste Source Location', domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    scrap_id = fields.Many2one('stock.scrap', string='Inventory Scrap', readonly=True, copy=False)
    incident_id = fields.Many2one('dina.she.incident', string='Escalated Incident', readonly=True, copy=False)

    def action_create_inventory_scrap(self):
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_user'):
            raise UserError(_('Only Inventory users can create a waste scrap record.'))
        if self.scrap_id:
            scrap = self.scrap_id
        else:
            if not self.waste_product_id or not self.waste_location_id or self.waste_qty <= 0:
                raise UserError(_('Select a storable waste product, source location, and positive waste quantity first.'))
            scrap = self.env['stock.scrap'].create({
                'company_id': self.company_id.id,
                'origin': _('SHE Environmental Log %s') % self.id,
                'product_id': self.waste_product_id.id,
                'product_uom_id': self.waste_product_id.uom_id.id,
                'scrap_qty': self.waste_qty,
                'location_id': self.waste_location_id.id,
            })
            self.scrap_id = scrap
        return {
            'type': 'ir.actions.act_window', 'name': _('Waste Inventory Scrap'),
            'res_model': 'stock.scrap', 'res_id': scrap.id,
            'view_mode': 'form', 'target': 'current',
        }

    def action_create_incident(self):
        self.ensure_one()
        if self.incident_id:
            return {
                'type': 'ir.actions.act_window', 'name': _('SHE Incident'),
                'res_model': 'dina.she.incident', 'res_id': self.incident_id.id,
                'view_mode': 'form', 'target': 'current',
            }
        inc = self.env['dina.she.incident'].create({
            'site': self.site,
            'title': _('Environmental Non-Compliance: %s (%s %s)') % (
                self.parameter_stream, self.measured_value, self.uom_name or ''
            ),
            'category': 'env_hygiene',
            'location_area': self.sample_point or '',
            'severity': '2',
            'env_log_id': self.id,
        })
        self.incident_id = inc.id
        return {
            'type': 'ir.actions.act_window',
            'name': _('SHE Incident'),
            'res_model': 'dina.she.incident',
            'res_id': inc.id,
            'view_mode': 'form',
            'target': 'current',
        }


class DinaSheTrainingPpe(models.Model):
    """Sheet 5: 5_Awareness_PPE_Matrix."""
    _name = 'dina.she.training.ppe'
    _description = 'SHE Training Awareness & PPE Issuance Matrix'
    _order = 'expiry_date asc, employee_name'

    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    employee_public_id = fields.Many2one('hr.employee.public', string='HR Employee', check_company=True)
    employee_code = fields.Char(string='Employee ID', required=True)
    employee_name = fields.Char(string='Employee Name', required=True)
    site = fields.Selection(SHE_SITES, string='Plant / Site', required=True)
    department = fields.Char(string='Department')
    training_course = fields.Char(string='SHE / Food Safety Training Course')
    completion_date = fields.Date(string='Completion Date')
    expiry_date = fields.Date(string='Expiry / Refresher Date')
    ppe_item = fields.Char(string='PPE Item Issued')
    ppe_issue_date = fields.Date(string='PPE Issue Date')
    ppe_product_id = fields.Many2one('product.product', string='PPE Inventory Product', domain="[('is_storable', '=', True)]")
    ppe_issue_qty = fields.Float(string='PPE Issue Quantity', default=1.0, digits='Product Unit of Measure')
    ppe_picking_type_id = fields.Many2one('stock.picking.type', string='PPE Issue Operation Type', domain="[('code', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    ppe_source_location_id = fields.Many2one('stock.location', string='PPE Source Location', domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    ppe_employee_location_id = fields.Many2one('stock.location', string='Employee / PPE Location', domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    ppe_picking_id = fields.Many2one('stock.picking', string='PPE Inventory Transfer', readonly=True, copy=False)
    compliance_status = fields.Selection([
        ('valid', 'Valid'),
        ('renewal_due', 'Renewal Due'),
        ('expired', 'Expired'),
    ], string='Compliance Status', compute='_compute_compliance_status', store=True, readonly=False)

    @api.onchange('employee_public_id')
    def _onchange_employee_public_id(self):
        for rec in self:
            if rec.employee_public_id:
                rec.employee_name = rec.employee_public_id.name
                rec.department = rec.employee_public_id.department_id.name or ''
                rec.company_id = rec.employee_public_id.company_id or rec.company_id

    @api.onchange('ppe_product_id')
    def _onchange_ppe_product_id(self):
        for rec in self:
            if rec.ppe_product_id:
                rec.ppe_item = rec.ppe_product_id.display_name

    def action_create_ppe_issue_transfer(self):
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_user'):
            raise UserError(_('Only Inventory users can create a PPE issue transfer.'))
        if self.ppe_picking_id:
            picking = self.ppe_picking_id
        else:
            if not all((self.employee_public_id, self.ppe_product_id, self.ppe_picking_type_id,
                        self.ppe_source_location_id, self.ppe_employee_location_id)) or self.ppe_issue_qty <= 0:
                raise UserError(_('Select an HR employee, PPE product, positive quantity, internal operation type, source location, and employee location first.'))
            if self.ppe_picking_type_id.code != 'internal':
                raise UserError(_('PPE issuance must use an internal transfer operation type.'))
            picking = self.env['stock.picking'].create({
                'company_id': self.company_id.id,
                'picking_type_id': self.ppe_picking_type_id.id,
                'location_id': self.ppe_source_location_id.id,
                'location_dest_id': self.ppe_employee_location_id.id,
                'partner_id': self.employee_public_id.work_contact_id.id or False,
                'origin': _('SHE PPE Issue: %s') % (self.employee_code or self.employee_name),
                'dina_she_training_ppe_id': self.id,
                'move_ids': [Command.create({
                    'name': self.ppe_product_id.display_name,
                    'product_id': self.ppe_product_id.id,
                    'product_uom_qty': self.ppe_issue_qty,
                    'product_uom': self.ppe_product_id.uom_id.id,
                    'location_id': self.ppe_source_location_id.id,
                    'location_dest_id': self.ppe_employee_location_id.id,
                    'company_id': self.company_id.id,
                })],
            })
            self.ppe_picking_id = picking
        return {
            'type': 'ir.actions.act_window', 'name': _('PPE Issue Transfer'),
            'res_model': 'stock.picking', 'res_id': picking.id,
            'view_mode': 'form', 'target': 'current',
        }

    @api.depends('expiry_date')
    def _compute_compliance_status(self):
        today = fields.Date.context_today(self)
        soon = today + timedelta(days=30)
        for rec in self:
            if not rec.expiry_date:
                rec.compliance_status = 'valid'
            elif rec.expiry_date < today:
                rec.compliance_status = 'expired'
            elif rec.expiry_date <= soon:
                rec.compliance_status = 'renewal_due'
            else:
                rec.compliance_status = 'valid'

    @api.model
    def _cron_refresh_compliance_status(self):
        records = self.search([('expiry_date', '!=', False)])
        records._compute_compliance_status()


class StockPickingShePpe(models.Model):
    _inherit = 'stock.picking'

    dina_she_training_ppe_id = fields.Many2one('dina.she.training.ppe', string='SHE PPE Issue Record', copy=False, index=True)

    def write(self, vals):
        result = super().write(vals)
        if vals.get('state') == 'done' or 'date_done' in vals:
            for picking in self.filtered(lambda item: item.state == 'done' and item.dina_she_training_ppe_id):
                issue_date = fields.Date.to_date(picking.date_done) if picking.date_done else fields.Date.context_today(picking)
                picking.dina_she_training_ppe_id.ppe_issue_date = issue_date
        return result
