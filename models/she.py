# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models, _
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

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('dina.she.incident') or 'SHE-INC-NEW'
        return super().create(vals_list)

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
    she_status = fields.Selection([
        ('operational', 'Operational'),
        ('needs_attention', 'Needs Attention'),
        ('out_of_service', 'Out of Service'),
    ], string='Operational Status', default='operational')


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
    incident_id = fields.Many2one('dina.she.incident', string='Escalated Incident', readonly=True, copy=False)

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
    employee_code = fields.Char(string='Employee ID', required=True)
    employee_name = fields.Char(string='Employee Name', required=True)
    site = fields.Selection(SHE_SITES, string='Plant / Site', required=True)
    department = fields.Char(string='Department')
    training_course = fields.Char(string='SHE / Food Safety Training Course')
    completion_date = fields.Date(string='Completion Date')
    expiry_date = fields.Date(string='Expiry / Refresher Date')
    ppe_item = fields.Char(string='PPE Item Issued')
    ppe_issue_date = fields.Date(string='PPE Issue Date')
    compliance_status = fields.Selection([
        ('valid', 'Valid'),
        ('renewal_due', 'Renewal Due'),
        ('expired', 'Expired'),
    ], string='Compliance Status', compute='_compute_compliance_status', store=True, readonly=False)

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
