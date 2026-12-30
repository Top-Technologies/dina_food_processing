# -*- coding: utf-8 -*-
import json
from collections import defaultdict

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .qc_form_template import INSPECTION_TYPES, KINDS, KIND_KEYS, KIND_LINE_FIELDS, YES_NO_NA

YESNO = [('yes', 'Yes'), ('no', 'No'), ('applicable', 'If applicable')]
RESULT = [('pass', 'Pass'), ('fail', 'Fail'), ('na', 'N/A')]
VEHICLE_REQUIREMENT_CHOICES = [
    ('satisfactory', 'Satisfactory'),
    ('acceptable', 'Acceptable'),
    ('clean_dry', 'Clean & Dry'),
    ('free_odor_pest', 'Free of Odor / Pests'),
    ('intact_seal', 'Intact Seal / Locks'),
    ('temp_controlled', 'Temperature Controlled'),
    ('na', 'N/A'),
]
VISUAL_ACCEPTANCE_CHOICES = [
    ('compliant', 'Standard Compliant'),
    ('acceptable_limits', 'Within Acceptable Limits'),
    ('no_foreign_matter', 'No Foreign Matter / Clean'),
    ('color_odor_normal', 'Color & Odor Normal'),
    ('uniform_appearance', 'Uniform Appearance'),
    ('free_infestation', 'Free from Infestation / Mold'),
    ('na', 'N/A'),
]
CONFORMITY = [('conform', 'Conform'), ('nonconform', 'Non-conform')]
YES_NO = [('yes', 'Yes'), ('no', 'No')]
LAB_STATUS = [('pending', 'Pending'), ('testing', 'Testing'), ('completed', 'Completed')]
TYPE_LABEL = dict(INSPECTION_TYPES)

SECTION_FIELDS = {
    'document': 'doc_line_ids',
    'vehicle': 'vehicle_line_ids',
    'visual': 'visual_line_ids',
    'process': 'process_line_ids',
    'sensory': 'sensory_line_ids',
    'packaging': 'packaging_line_ids',
    'storage': 'storage_line_ids',
    'lab': 'lab_line_ids',
}
INSPECTION_SECTIONS = {
    'incoming': ('document', 'vehicle', 'visual'),
    'in_process': ('process', 'sensory', 'packaging', 'lab'),
    'finished': ('sensory', 'packaging', 'storage'),
    'incoming_physical': ('document', 'vehicle', 'visual'),
    'in_process_lab': ('lab',),
    'finished_physical': ('sensory', 'packaging', 'storage'),
    'incoming_lab': ('lab',),
    'finished_lab': ('lab',),
}
SECTION_TO_KIND = {
    'document': 'docs',
    'vehicle': 'vehicle',
    'visual': 'visual',
    'process': 'process',
    'sensory': 'sensory',
    'packaging': 'packaging',
    'storage': 'storage',
    'lab': 'lab',
}
KIND_TO_SECTION = {v: k for k, v in SECTION_TO_KIND.items()}
SHIFT = [('morning', 'Morning'), ('afternoon', 'Afternoon'), ('night', 'Night')]


class DinaQcTemplateLine(models.Model):
    _name = 'dina.qc.template.line'
    _description = 'DINA QC Checklist Template'
    _order = 'inspection_type, section, sequence, id'

    inspection_type = fields.Selection([
        ('incoming', 'Incoming'),
        ('in_process', 'In-Process'),
        ('finished', 'Finished'),
    ], required=True)
    section = fields.Selection([
        ('document', 'Document'),
        ('vehicle', 'Vehicle'),
        ('visual', 'Visual'),
        ('process', 'Process'),
        ('sensory', 'Sensory'),
        ('packaging', 'Packaging'),
        ('storage', 'Storage'),
        ('lab', 'Laboratory'),
    ], required=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    requirement = fields.Char()
    method = fields.Char()
    specification = fields.Char()
    unit = fields.Char()


class DinaQcLine(models.Model):
    _name = 'dina.qc.line'
    _description = 'DINA QC Line'
    _order = 'sequence, id'

    inspection_id = fields.Many2one('dina.qc.inspection', ondelete='cascade')
    lab_id = fields.Many2one('dina.qc.lab', ondelete='cascade')
    section = fields.Selection(DinaQcTemplateLine.section.selection, required=True, default='process')
    sequence = fields.Integer(default=10)
    name = fields.Char(default='Check Parameter')
    requirement = fields.Char(string='Requirement / Acceptance Criteria')
    method = fields.Char(string='Method / Standard')
    specification = fields.Char(string='Specification / Limit')
    result_text = fields.Char(string='Result')
    result_choice = fields.Selection(RESULT, string='Result Choice')
    unit = fields.Char()
    conformity = fields.Selection(CONFORMITY)
    choice_required = fields.Selection(YESNO, string='Required Choice')
    choice_available = fields.Selection(YESNO, string='Available Choice')
    choice_valid = fields.Selection(YESNO, string='Valid Choice')
    remarks = fields.Char()

    # Template linking & dina_quality compatibility fields
    template_line_id = fields.Many2one('dina.qc.form.template.line', ondelete='set null')
    kind = fields.Selection(KINDS, compute='_compute_kind', inverse='_inverse_kind', store=True)
    criteria = fields.Char(string='Criteria / Target / Observation', compute='_compute_criteria', inverse='_inverse_criteria', store=True)
    spec = fields.Char(string='Specification Limit', compute='_compute_spec', inverse='_inverse_spec', store=True)
    result = fields.Selection(RESULT, string='Result / Conformity')
    doc_required = fields.Selection(YES_NO_NA, string='Required')
    doc_available = fields.Selection(YES_NO_NA, string='Available')
    doc_valid = fields.Selection(YES_NO_NA, string='Valid')
    requirement_choice = fields.Selection(VEHICLE_REQUIREMENT_CHOICES, string='Requirement')
    acceptance_choice = fields.Selection(VISUAL_ACCEPTANCE_CHOICES, string='Acceptance')
    check_observation = fields.Char(string='Check / Observation')
    target_requirement = fields.Char(string='Target / Requirement')

    @api.depends('section', 'template_line_id.kind')
    def _compute_kind(self):
        for line in self:
            if line.template_line_id and line.template_line_id.kind:
                line.kind = line.template_line_id.kind
            elif line.section:
                line.kind = SECTION_TO_KIND.get(line.section, 'process')
            elif not line.kind:
                line.kind = 'process'

    def _inverse_kind(self):
        for line in self:
            if line.kind:
                line.section = KIND_TO_SECTION.get(line.kind, 'process')

    @api.depends('requirement')
    def _compute_criteria(self):
        for line in self:
            if not line.criteria:
                line.criteria = line.requirement

    def _inverse_criteria(self):
        for line in self:
            if line.criteria and not line.requirement:
                line.requirement = line.criteria

    @api.depends('specification')
    def _compute_spec(self):
        for line in self:
            if not line.spec:
                line.spec = line.specification

    def _inverse_spec(self):
        for line in self:
            if line.spec and not line.specification:
                line.specification = line.spec

    @api.onchange('result')
    def _onchange_result(self):
        if self.result:
            self.result_choice = self.result

    @api.onchange('result_choice')
    def _onchange_result_choice(self):
        if self.result_choice:
            self.result = self.result_choice

    @api.model_create_multi
    def create(self, vals_list):
        TmplLine = self.env['dina.qc.form.template.line']
        for vals in vals_list:
            if vals.get('template_line_id'):
                tline = TmplLine.browse(vals['template_line_id'])
                if tline.exists():
                    if not vals.get('kind'):
                        vals['kind'] = tline.kind
                    if not vals.get('section'):
                        vals['section'] = KIND_TO_SECTION.get(tline.kind, 'process')
            if 'kind' in vals and 'section' not in vals:
                vals['section'] = KIND_TO_SECTION.get(vals['kind'], 'process')
            elif 'section' in vals and 'kind' not in vals:
                vals['kind'] = SECTION_TO_KIND.get(vals['section'], 'process')
            if 'criteria' in vals and 'requirement' not in vals:
                vals['requirement'] = vals['criteria']
            elif 'requirement' in vals and 'criteria' not in vals:
                vals['criteria'] = vals['requirement']
            if 'spec' in vals and 'specification' not in vals:
                vals['specification'] = vals['spec']
            elif 'specification' in vals and 'spec' not in vals:
                vals['spec'] = vals['specification']
            # Default dropdown values for vehicle and visual if not set
            if vals.get('kind') == 'vehicle' or vals.get('section') == 'vehicle':
                if not vals.get('requirement_choice'):
                    vals['requirement_choice'] = 'satisfactory'
            elif vals.get('kind') == 'visual' or vals.get('section') == 'visual':
                if not vals.get('acceptance_choice'):
                    vals['acceptance_choice'] = 'compliant'
        return super().create(vals_list)

    def _line_vals_from_template(self, template):
        kind = SECTION_TO_KIND.get(template.section, 'process')
        return {
            'section': template.section,
            'kind': kind,
            'sequence': template.sequence,
            'name': template.name,
            'requirement': template.requirement,
            'criteria': template.requirement,
            'method': template.method,
            'specification': template.specification,
            'spec': template.specification,
            'unit': template.unit,
        }


class DinaQcAttributeLine(models.Model):
    _name = 'dina.qc.attribute.line'
    _description = 'DINA QC Attribute & Quantity Breakdown'
    _order = 'id'

    inspection_id = fields.Many2one('dina.qc.inspection', ondelete='cascade')
    attribute_name = fields.Char(string='Attribute', required=True)
    quantity = fields.Float(string='Quantity (kg)', required=True)


class DinaQcInspectionLine(models.Model):
    _name = 'dina.qc.inspection.line'
    _inherit = 'dina.qc.line'
    _description = 'QC Inspection Row (Compatibility)'


class DinaQcInspection(models.Model):
    _name = 'dina.qc.inspection'
    _description = 'DINA Quality Inspection'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'inspection_datetime desc, id desc'

    name = fields.Char(default='New', copy=False, readonly=True, tracking=True)
    attribute_line_ids = fields.One2many(
        'dina.qc.attribute.line', 'inspection_id',
        string='Attribute & Quantity Breakdown',
    )
    inspection_type = fields.Selection([
        ('incoming', 'Incoming'),
        ('in_process', 'In-Process'),
        ('finished', 'Finished Product'),
        ('incoming_physical', 'Incoming - Physical Inspection'),
        ('incoming_lab', 'Incoming - Laboratory Testing'),
        ('in_process_lab', 'In-Process - Laboratory Testing'),
        ('finished_physical', 'Finished Product - Quality Inspection'),
        ('finished_lab', 'Finished Product - Laboratory Testing'),
    ], required=True, default='incoming', tracking=True)
    state = fields.Selection([
        ('draft', 'In Progress'),
        ('done', 'Done'),
    ], default='draft', tracking=True, copy=False)
    step = fields.Selection([
        ('info', '1 Production Info'),
        ('checks', '2 Process Checks'),
        ('sampling', '3 Sampling'),
        ('testing', '4 Inspection & Testing'),
        ('decision', '5 Review & Decision'),
    ], default='info')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    inspection_datetime = fields.Datetime(default=fields.Datetime.now, required=True)
    date = fields.Datetime('Date & Time', default=fields.Datetime.now)
    inspector_id = fields.Many2one('res.users', default=lambda self: self.env.user)
    supervisor_id = fields.Many2one('res.users')
    authorized_by_id = fields.Many2one('res.users', string='Authorized / Verified By')
    authorized_datetime = fields.Datetime()
    authorized_date = fields.Datetime('Authorized Date')
    warehouse_id = fields.Many2one('stock.warehouse', string='Factory / Facility')
    product_id = fields.Many2one('product.product', string='Product / Material')
    material_grade_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'material_grade')]")
    material_category_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'material_category')]")
    product_grade_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'product_grade')]")
    product_category_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'product_category')]")
    pack_size_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'pack_size')]", string='Pack Size (Lookup)')
    intended_use_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'intended_use')]")
    process_stage_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'process_stage')]", string='Production Stage')
    partner_id = fields.Many2one('res.partner', string='Supplier')
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order', index=True, ondelete='set null')
    purchase_id = fields.Many2one('purchase.order', related='purchase_order_id', readonly=False, string='Purchase Order (Short)')
    purchase_line_id = fields.Many2one('purchase.order.line', string='Purchase Order Line', ondelete='set null')
    picking_id = fields.Many2one('stock.picking', string='Receipt / Delivery', index=True, ondelete='set null')
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', index=True, ondelete='set null')
    workorder_id = fields.Many2one('mrp.workorder', string='Work Order', index=True, ondelete='set null')
    lot_id = fields.Many2one('stock.lot', string='Batch / Lot')
    line_id = fields.Many2one('dina.production.line', string='Production Line')
    shift = fields.Selection(SHIFT)
    qty_received = fields.Float(string='Quantity Received')
    qty_produced = fields.Float(string='Quantity Produced')
    qty_inspection = fields.Float(string='Quantity for Inspection')
    qty_inspected = fields.Float(string='Quantity Inspected')
    uom_id = fields.Many2one('uom.uom')
    vehicle_plate = fields.Char()
    storage_location_id = fields.Many2one('stock.location', string='Storage Location (after approval)')
    receiving_location_id = fields.Many2one('stock.location', string='Receiving Location')
    receipt_datetime = fields.Datetime(string='Date & Time of Receipt')
    receipt_date = fields.Datetime(string='Date of Receipt')
    production_date = fields.Date()
    expiry_date = fields.Date()
    sampling_plan_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'sampling_plan')]")
    sampling_plan = fields.Char(string='Sampling Plan / SOP')
    sample_qty = fields.Float()
    sample_uom_id = fields.Many2one('uom.uom')
    sample_type_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'sample_type')]", string='Sample Type (Lookup)')
    sample_type = fields.Selection([
        ('composite', 'Composite Sample'),
        ('grab', 'Grab Sample'),
        ('spot', 'Spot Sample'),
    ], string='Sample Type', default='composite')
    sampling_location_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'sampling_location')]", string='Sampling Location (Lookup)')
    sampling_location = fields.Char(string='Sampling Location')
    sampling_point = fields.Char(string='Sampling Point')
    sample_ref = fields.Char(string='Sample ID / Ref')
    sample_datetime = fields.Datetime()
    sample_date = fields.Datetime(string='Sample Date')
    sampled_by_id = fields.Many2one('res.users', string='Sampled By')
    sample_purpose = fields.Char(string='Sample Purpose')
    sample_stored = fields.Selection(YES_NO, string='Sample Stored')
    sample_storage_location = fields.Char(string='Storage Location')
    retention_location = fields.Char(string='Storage Location (retained)')
    retention_period_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'retention_period')]", string='Retention Period (Lookup)')
    retention_period = fields.Char(string='Retention Period')

    # QC Form Template integration
    template_id = fields.Many2one('dina.qc.form.template', 'Template', tracking=True)
    form_title = fields.Char(related='template_id.form_title')
    form_subtitle = fields.Char(related='template_id.form_subtitle')
    parent_id = fields.Many2one('dina.qc.inspection', 'Source Inspection', ondelete='set null')
    lab_inspection_ids = fields.One2many('dina.qc.inspection', 'parent_id', 'Lab Tests')
    lab_count = fields.Integer(compute='_compute_lab_count')
    parent_lab_status = fields.Selection(LAB_STATUS, compute='_compute_parent_lab_status')
    lab_spreadsheet_id = fields.Many2one('dina.qc.lab.spreadsheet', 'Lab Spreadsheet', copy=False)
    outcome = fields.Selection([('ok', 'Approved'), ('hold', 'On Hold'), ('ko', 'Rejected / Stopped')],
                               compute='_compute_outcome', store=True, tracking=True)

    # Extra header fields for forms
    product_grade = fields.Char('Grade')
    product_category = fields.Char('Category')
    pack_size = fields.Char('Pack Size')
    batch_no = fields.Char('Batch / Lot No.')
    production_stage = fields.Char('Production Stage')
    production_line_id = fields.Many2one('mrp.workcenter', 'Work Center')
    factory_id = fields.Many2one('res.company', 'Factory', default=lambda s: s.env.company)
    qc_inspector_id = fields.Many2one('res.users', 'QC Inspector', default=lambda s: s.env.user)
    tested_by_id = fields.Many2one('res.users', 'Tested By')
    tested_date = fields.Datetime('Tested Date & Time')
    lab_remarks = fields.Text('Lab Remarks')
    intended_use = fields.Char('Intended Use')
    rbqc_material_type = fields.Selection([('wheat', 'Wheat'), ('maize', 'Maize'), ('teff', 'Teff'), ('other', 'Other')], string='RBQC Material')
    is_rbqc_followup = fields.Boolean(string='RBQC Follow-Up Check', copy=False)
    rbqc_concession_id = fields.Many2one('dina.rbqc.concession', string='RBQC Concession', copy=False, ondelete='set null')

    # Decisions
    decision = fields.Selection([
        ('accept', 'Accept'),
        ('conditional', 'Conditional Accept'),
        ('conditional_accept', 'Conditional Accept'),
        ('hold', 'Hold'),
        ('reject', 'Reject'),
        ('continue', 'Continue Production'),
        ('stop', 'Stop & Correct'),
        ('release', 'Release'),
    ], tracking=True)
    decision_incoming = fields.Selection([
        ('accept', 'Accept'),
        ('conditional', 'Conditional Accept'),
        ('conditional_accept', 'Conditional Accept'),
        ('hold', 'Hold'),
        ('reject', 'Reject'),
    ], string='Material Status')
    approval_request_id = fields.Many2one('approval.request', string='Approval Request', copy=False)
    approval_status = fields.Selection(related='approval_request_id.request_status', string='Approval Status', store=True)
    decision_finished = fields.Selection([('release', 'Release'), ('hold', 'Hold'), ('reject', 'Reject')], string='Release Decision')
    decision_process = fields.Selection([('continue', 'Continue Production'), ('hold', 'Hold Production'), ('stop', 'Stop & Correct')], string='Production Status')
    decision_comment = fields.Text(string='Comments')
    decision_comments = fields.Char('Comments')
    decision_inspector_id = fields.Many2one('res.users', 'Inspected By')
    decision_date = fields.Datetime('Inspected Date & Time')

    # Non-conformance
    deviation_found = fields.Selection(YES_NO, default='no')
    nc_description = fields.Text()
    nc_immediate = fields.Char(string='Immediate Action')
    nc_action = fields.Char('Immediate Correction / Action')
    nc_user_id = fields.Many2one('res.users', string='Responsible Person')
    nc_responsible_id = fields.Many2one('res.users', 'Responsible Person')
    nc_due = fields.Date()
    nc_due_date = fields.Date('Due Date')
    reinspection = fields.Selection(YES_NO)
    reinspection_required = fields.Selection(YES_NO)
    reinspection_result = fields.Char()
    reinspection_parent_id = fields.Many2one('dina.qc.inspection', string='Original Inspection', index=True, ondelete='set null')
    reinspection_child_ids = fields.One2many('dina.qc.inspection', 'reinspection_parent_id', string='Re-Inspections')
    reinspection_count = fields.Integer(compute='_compute_reinspection_count', string='Re-Inspection Count')
    round_number = fields.Integer(string='Round', default=1, readonly=True)
    has_unresolved_fails = fields.Boolean(compute='_compute_has_unresolved_fails', string='Has Unresolved Failures')
    remarks = fields.Text()

    # Relations
    lab_ids = fields.One2many('dina.qc.lab', 'inspection_id')
    lab_status = fields.Selection(LAB_STATUS, string='Lab Status', default='testing', store=True, readonly=False, compute='_compute_lab_status', inverse='_inverse_lab_status')
    incident_ids = fields.One2many('dina.fs.incident', 'qc_inspection_id')
    line_ids = fields.One2many('dina.qc.line', 'inspection_id', copy=True)

    # Section-filtered lines (used by food processing forms)
    doc_line_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('section', '=', 'document')])
    vehicle_line_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('section', '=', 'vehicle')])
    visual_line_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('section', '=', 'visual')])
    process_line_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('section', '=', 'process')])
    sensory_line_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('section', '=', 'sensory')])
    packaging_line_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('section', '=', 'packaging')])
    storage_line_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('section', '=', 'storage')])
    lab_line_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('section', '=', 'lab')])

    # Kind-filtered lines (used by template forms)
    docs_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('kind', '=', 'docs')])
    vehicle_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('kind', '=', 'vehicle')])
    visual_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('kind', '=', 'visual')])
    process_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('kind', '=', 'process')])
    sensory_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('kind', '=', 'sensory')])
    packaging_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('kind', '=', 'packaging')])
    storage_ids = fields.One2many('dina.qc.line', 'inspection_id', domain=[('kind', '=', 'storage')])

    @api.depends('decision', 'decision_incoming', 'decision_finished', 'decision_process', 'line_ids.result', 'inspection_type')
    def _compute_outcome(self):
        mapping = {
            'accept': 'ok', 'release': 'ok', 'continue': 'ok',
            'hold': 'hold',
            'reject': 'ko', 'stop': 'ko',
        }
        for r in self:
            if r.inspection_type in ('incoming_lab', 'in_process_lab', 'finished_lab'):
                res = r.line_ids.mapped('result')
                r.outcome = False if not any(res) else ('ko' if 'fail' in res else 'ok')
            else:
                dec = r.decision or r.decision_incoming or r.decision_finished or r.decision_process
                r.outcome = mapping.get(dec, False)

    @api.depends('reinspection_child_ids')
    def _compute_reinspection_count(self):
        for rec in self:
            rec.reinspection_count = len(rec.reinspection_child_ids)

    @api.depends('outcome', 'line_ids.result', 'reinspection_child_ids.state', 'reinspection_child_ids.outcome', 'reinspection_required')
    def _compute_has_unresolved_fails(self):
        for rec in self:
            has_fail = False
            if rec.outcome in ('hold', 'ko') or rec.reinspection_required == 'yes':
                has_fail = True
            elif any(line.result == 'fail' for line in rec.line_ids):
                has_fail = True

            if not has_fail:
                rec.has_unresolved_fails = False
            else:
                last_child = rec.reinspection_child_ids.sorted(lambda c: c.id, reverse=True)[:1]
                if last_child and last_child.state == 'done' and last_child.outcome == 'ok' and not any(l.result == 'fail' for l in last_child.line_ids):
                    rec.has_unresolved_fails = False
                else:
                    rec.has_unresolved_fails = True

    @api.depends('lab_inspection_ids')
    def _compute_lab_count(self):
        for r in self:
            r.lab_count = len(r.lab_inspection_ids)

    @api.depends('lab_inspection_ids.lab_status')
    def _compute_parent_lab_status(self):
        for r in self:
            r.parent_lab_status = r.lab_inspection_ids[:1].lab_status or 'pending'

    @api.depends('lab_ids.state', 'lab_ids.lab_status')
    def _compute_lab_status(self):
        for rec in self:
            if rec.lab_ids:
                statuses = rec.lab_ids.mapped('lab_status')
                if any(status != 'completed' for status in statuses):
                    rec.lab_status = 'testing'
                else:
                    rec.lab_status = 'completed'
            elif not rec.lab_status:
                rec.lab_status = 'testing'

    def _inverse_lab_status(self):
        pass

    @api.onchange('template_id')
    def _onchange_template_id(self):
        for rec in self:
            has_results = any(
                l.result or l.result_text or l.conformity or l.doc_available or l.doc_valid
                for l in rec.line_ids
            )
            if rec.state == 'done' or has_results:
                raise UserError(_('Cannot change the QC Checklist Template after inspection results have been recorded.'))
            vals = rec.template_id._line_vals() if rec.template_id else []
            for kind in KIND_KEYS:
                k_field = KIND_LINE_FIELDS.get(kind, kind + '_ids')
                if hasattr(rec, k_field) and k_field != 'lab_ids':
                    rec[k_field] = [(5, 0, 0)] + [(0, 0, v) for v in vals if v.get('kind') == kind]
            if rec.template_id and not rec.inspection_type:
                rec.inspection_type = rec.template_id.inspection_type

    @api.onchange('workorder_id')
    def _onchange_workorder_id(self):
        for rec in self.filtered('workorder_id'):
            wo = rec.workorder_id
            if rec.template_id:
                rec.update(wo._dina_inspection_vals(rec.template_id, only_header=True))
            # Always auto-fill key fields from the Work Order
            rec.production_line_id = wo.workcenter_id
            rec.production_stage = wo.name or 'Production Stage Inspection'
            if wo.production_id:
                mo = wo.production_id
                if not rec.production_id:
                    rec.production_id = mo
                rec.product_id = mo.product_id
                rec.line_id = mo.dina_line_id
                rec.shift = mo.dina_shift
                lot = mo.lot_producing_id
                if not lot and hasattr(self.env['dina.fs.inspection'], '_find_mo_lot'):
                    lot = self.env['dina.fs.inspection']._find_mo_lot(mo)
                rec.lot_id = lot
                rec.batch_no = lot.name if lot else (mo.dina_batch_no or False)
                rec.qty_produced = mo.qty_produced or mo.product_qty
                rec.uom_id = mo.product_uom_id
                rec.production_date = fields.Date.to_date(mo.date_start) if mo.date_start else False
                if mo.product_id and mo.product_id.categ_id:
                    rec.product_category = mo.product_id.categ_id.name

    DEFAULT_FINISHED_PHYSICAL_LINES = [
        # Sensory
        ('Colour', 'sensory', 'Characteristic colour of finished flour', 10),
        ('Odour', 'sensory', 'Characteristic fresh aroma, free from off-odours', 20),
        ('Appearance', 'sensory', 'Uniform powder, free from lumps/caking', 30),
        ('Visible foreign matter', 'sensory', 'Strictly absent', 40),
        ('Texture (if applicable)', 'sensory', 'Smooth, consistent texture', 50),
        ('Product condition', 'sensory', 'Sound, merchantable quality', 60),
        ('Any other observation', 'sensory', 'Normal', 70),
        # Packaging
        ('Pack weight (e.g. 5 kg, 10 kg, 25 kg, 50 kg)', 'packaging', 'Within declared nominal weight specification', 10),
        ('Weight accuracy', 'packaging', 'Complies with tolerance limits', 20),
        ('Packaging material condition', 'packaging', 'Clean, intact, undamaged bags/packaging', 30),
        ('Sealing / sewing condition', 'packaging', 'Properly sewn/sealed, no leak or tear', 40),
        ('Labeling / printing', 'packaging', 'Legible, correct branding, nutritional info', 50),
        ('Batch no. / production date on pack', 'packaging', 'Correct batch no. and production/expiry dates printed', 60),
        ('Overall packaging condition', 'packaging', 'Acceptable and ready for dispatch/storage', 70),
        # Storage
        ('Product arrangement (palletized)', 'storage', 'Neatly stacked on pallets, proper spacing', 10),
        ('Storage area condition (clean & dry)', 'storage', 'Clean, dry, pest-free, well-ventilated warehouse', 20),
        ('No evidence of pest infestation', 'storage', 'No rodent/insect signs or droppings', 30),
        ('Temperature (if applicable)', 'storage', 'Ambient warehouse temperature', 40),
        ('Any other observation', 'storage', 'Normal', 50),
    ]
    _TEMPLATE_TYPE_MAP = {
        'incoming_physical': 'incoming',
        'incoming_lab': 'incoming',
        'finished_physical': 'finished',
        'finished_lab': 'finished',
        'in_process_lab': 'in_process',
    }

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        inspection_type = res.get('inspection_type') or self.env.context.get('default_inspection_type')
        template_id = res.get('template_id') or self.env.context.get('default_template_id')

        Tmpl = self.env['dina.qc.form.template']
        tmpl = Tmpl.browse(template_id) if template_id else False
        if not tmpl and inspection_type:
            tmpl = Tmpl.search([('inspection_type', '=', inspection_type)], limit=1)
            if not tmpl and inspection_type in ('incoming', 'incoming_physical'):
                tmpl = self.env.ref('dina_food_processing.tmpl_incoming_physical', raise_if_not_found=False)
                if not tmpl:
                    tmpl = Tmpl.search([('inspection_type', 'in', ('incoming_physical', 'incoming'))], limit=1)

        line_vals = []
        if tmpl:
            res.setdefault('template_id', tmpl.id)
            if 'inspection_type' not in res:
                res['inspection_type'] = tmpl.inspection_type
            line_vals = tmpl._line_vals()
            if 'line_ids' in fields_list or not any(KIND_LINE_FIELDS.get(k, k + '_ids') in fields_list for k in KIND_KEYS):
                res['line_ids'] = [(0, 0, v) for v in line_vals]
            for kind in KIND_KEYS:
                k_field = KIND_LINE_FIELDS.get(kind, kind + '_ids')
                if k_field in fields_list and k_field != 'lab_ids':
                    res[k_field] = [(0, 0, v) for v in line_vals if v.get('kind') == kind]

        # Fallback to legacy dina.qc.template.line if no dina.qc.form.template or template had no lines
        if (not tmpl or not line_vals) and inspection_type:
            sections = INSPECTION_SECTIONS.get(inspection_type, ())
            if not sections and inspection_type in ('incoming', 'incoming_physical'):
                sections = ('document', 'vehicle', 'visual')
            elif not sections and inspection_type in ('incoming_lab', 'lab'):
                sections = ('lab',)
            if sections:
                tmpl_type = self._TEMPLATE_TYPE_MAP.get(inspection_type, inspection_type)
                templates = self.env['dina.qc.template.line'].search([
                    ('inspection_type', '=', tmpl_type),
                    ('section', 'in', list(sections)),
                ], order='section, sequence')
                grouped = defaultdict(list)
                for template in templates:
                    grouped[template.section].append((0, 0, self.env['dina.qc.line']._line_vals_from_template(template)))
                for section, commands in grouped.items():
                    fname = SECTION_FIELDS.get(section)
                    if fname and fname in fields_list:
                        res[fname] = commands
                    kname = SECTION_TO_KIND.get(section)
                    kfield = KIND_LINE_FIELDS.get(kname)
                    if kfield and kfield in fields_list and kfield not in res:
                        res[kfield] = commands
                    # Also populate line_ids
                    if 'line_ids' in fields_list:
                        res.setdefault('line_ids', []).extend(commands)

        # Fallback to hardcoded default lines for finished physical if still empty
        if inspection_type in ('finished', 'finished_physical'):
            has_lines = res.get('line_ids') or any(res.get(k) for k in ('sensory_ids', 'packaging_ids', 'storage_ids'))
            if not has_lines:
                default_commands = []
                for name, kind, crit, seq in self.DEFAULT_FINISHED_PHYSICAL_LINES:
                    vals = {
                        'name': name,
                        'kind': kind,
                        'section': KIND_TO_SECTION.get(kind, 'process'),
                        'criteria': crit,
                        'requirement': crit,
                        'sequence': seq,
                    }
                    cmd = (0, 0, vals)
                    default_commands.append(cmd)
                    kfield = KIND_LINE_FIELDS.get(kind)
                    if kfield and (kfield in fields_list or not fields_list):
                        res.setdefault(kfield, []).append(cmd)
                if 'line_ids' in fields_list or not fields_list:
                    res['line_ids'] = default_commands

        # Prefill from purchase order if context has default_purchase_order_id
        po_id = res.get('purchase_order_id') or self.env.context.get('default_purchase_order_id')
        if po_id:
            po = self.env['purchase.order'].browse(po_id)
            if po.exists():
                res.setdefault('purchase_order_id', po.id)
                res.setdefault('partner_id', po.partner_id.id)
                if po.picking_type_id and po.picking_type_id.warehouse_id:
                    wh = po.picking_type_id.warehouse_id
                    res.setdefault('warehouse_id', wh.id)
                    if wh.lot_stock_id:
                        res.setdefault('storage_location_id', wh.lot_stock_id.id)
                        res.setdefault('receiving_location_id', wh.lot_stock_id.id)
                po_line_id = res.get('purchase_line_id') or self.env.context.get('default_purchase_line_id')
                po_line = self.env['purchase.order.line'].browse(po_line_id) if po_line_id else False
                if not po_line and po.order_line:
                    po_line = po.order_line.filtered(lambda l: l.product_id.type != 'service')[:1]
                if po_line and po_line.exists():
                    res.setdefault('purchase_line_id', po_line.id)
                    res.setdefault('product_id', po_line.product_id.id)
                    res.setdefault('qty_received', po_line.product_qty)
                    res.setdefault('qty_inspection', po_line.product_qty)
                    res.setdefault('uom_id', po_line.product_uom.id)
                    if po_line.product_id.categ_id:
                        res.setdefault('product_category', po_line.product_id.categ_id.name)

        # Sensible defaults for required fields
        res.setdefault('date', fields.Datetime.now())
        res.setdefault('receipt_date', fields.Datetime.now())
        res.setdefault('qc_inspector_id', self.env.user.id)
        res.setdefault('decision_inspector_id', self.env.user.id)
        res.setdefault('decision_date', fields.Datetime.now())
        
        # Check product from res or context to fetch variant grade and pack size
        pid = res.get('product_id') or self.env.context.get('default_product_id')
        if pid:
            prod = self.env['product.product'].browse(pid)
            if prod.exists():
                ex_grade = self._extract_product_grade(prod)
                if ex_grade:
                    res['product_grade'] = ex_grade
                ex_pack = self._extract_pack_size(prod)
                if ex_pack:
                    res['pack_size'] = ex_pack
        if not res.get('product_grade'):
            res.setdefault('product_grade', 'Standard')
        res.setdefault('intended_use', 'Production')
        res.setdefault('sampling_plan', 'ISO 2859-1 / Dina Standard')
        res.setdefault('sample_type', 'composite')
        res.setdefault('sample_qty', 1.0)
        res.setdefault('sample_date', fields.Datetime.now())
        res.setdefault('sampled_by_id', self.env.user.id)
        if inspection_type == 'incoming_lab':
            res.setdefault('tested_by_id', self.env.user.id)
            res.setdefault('tested_date', fields.Datetime.now())
            res.setdefault('lab_status', 'testing')
            res.setdefault('sampling_location', 'Receiving Area')
            res.setdefault('retention_period', '3 months')
        return res

    def _ensure_template_lines(self):
        """Ensure inspection has template lines and valid kind/section on every line."""
        Tmpl = self.env['dina.qc.form.template']
        for rec in self:
            itype = rec.inspection_type or 'incoming_physical'
            # 1. Ensure template_id is set if inspection_type exists
            if not rec.template_id:
                tmpl = Tmpl.search([('inspection_type', '=', itype)], limit=1)
                if not tmpl and itype in ('incoming', 'incoming_physical'):
                    tmpl = self.env.ref('dina_food_processing.tmpl_incoming_physical', raise_if_not_found=False)
                    if not tmpl:
                        tmpl = Tmpl.search([('inspection_type', 'in', ('incoming_physical', 'incoming'))], limit=1)
                elif not tmpl and itype == 'incoming_lab':
                    tmpl = self.env.ref('dina_food_processing.tmpl_incoming_lab', raise_if_not_found=False)
                    if not tmpl:
                        tmpl = Tmpl.search([('inspection_type', '=', 'incoming_lab')], limit=1)
                elif not tmpl and itype in ('finished', 'finished_physical'):
                    tmpl = self.env.ref('dina_food_processing.tmpl_finished_physical', raise_if_not_found=False)
                    if not tmpl:
                        tmpl = Tmpl.search([('inspection_type', 'in', ('finished_physical', 'finished'))], limit=1)
                elif not tmpl and itype == 'finished_lab':
                    tmpl = self.env.ref('dina_food_processing.tmpl_finished_lab', raise_if_not_found=False)
                    if not tmpl:
                        tmpl = Tmpl.search([('inspection_type', '=', 'finished_lab')], limit=1)
                if tmpl:
                    rec.template_id = tmpl.id

            # 2. Fix existing lines that have template_line_id or wrong kind/section
            for line in rec.line_ids:
                if line.template_line_id:
                    t_kind = line.template_line_id.kind
                    t_section = KIND_TO_SECTION.get(t_kind, 'process')
                    vals_to_write = {}
                    if line.kind != t_kind:
                        vals_to_write['kind'] = t_kind
                    if line.section != t_section:
                        vals_to_write['section'] = t_section
                    if not line.criteria and line.template_line_id.criteria:
                        vals_to_write['criteria'] = line.template_line_id.criteria
                        vals_to_write['requirement'] = line.template_line_id.criteria
                    if not line.spec and line.template_line_id.spec:
                        vals_to_write['spec'] = line.template_line_id.spec
                        vals_to_write['specification'] = line.template_line_id.spec
                    if vals_to_write:
                        line.write(vals_to_write)
                elif line.section and (not line.kind or (line.kind == 'process' and line.section != 'process')):
                    target_kind = SECTION_TO_KIND.get(line.section)
                    if target_kind and line.kind != target_kind:
                        line.write({'kind': target_kind})

            # 3. If record has no lines at all, populate from template or fallback to legacy checklist
            if not rec.line_ids:
                line_vals = rec.template_id._line_vals() if rec.template_id else []
                if not line_vals:
                    sections = INSPECTION_SECTIONS.get(itype, ())
                    if not sections and itype in ('incoming', 'incoming_physical'):
                        sections = ('document', 'vehicle', 'visual')
                    elif not sections and itype in ('incoming_lab', 'lab'):
                        sections = ('lab',)
                    tmpl_type = self._TEMPLATE_TYPE_MAP.get(itype, itype)
                    tlines = self.env['dina.qc.template.line'].search([
                        ('inspection_type', '=', tmpl_type),
                        ('section', 'in', list(sections)),
                    ], order='section, sequence')
                    if tlines:
                        QcLine = self.env['dina.qc.line']
                        line_vals = [QcLine._line_vals_from_template(t) for t in tlines]
                if line_vals:
                    rec.write({'line_ids': [(0, 0, v) for v in line_vals]})

            # 4. If incoming physical inspection is missing docs/vehicle/visual lines, add them
            elif itype in ('incoming', 'incoming_physical') and not (rec.docs_ids or rec.vehicle_ids or rec.visual_ids):
                phys_tmpl = rec.template_id if (rec.template_id and rec.template_id.inspection_type in ('incoming_physical', 'incoming')) else False
                if not phys_tmpl:
                    phys_tmpl = Tmpl.search([('inspection_type', 'in', ('incoming_physical', 'incoming'))], limit=1)
                line_vals = phys_tmpl._line_vals() if phys_tmpl else []
                if not line_vals:
                    tlines = self.env['dina.qc.template.line'].search([
                        ('inspection_type', '=', 'incoming'),
                        ('section', 'in', ['document', 'vehicle', 'visual']),
                    ], order='section, sequence')
                    if tlines:
                        QcLine = self.env['dina.qc.line']
                        line_vals = [QcLine._line_vals_from_template(t) for t in tlines]
                if line_vals:
                    vals_to_write = {'line_ids': [(0, 0, v) for v in line_vals]}
                    if phys_tmpl and not rec.template_id:
                        vals_to_write['template_id'] = phys_tmpl.id
                    rec.write(vals_to_write)

            # 4a. Repair each incoming physical section independently. Older inspections may
            # have only some sections, or lines with no template link; backfill only missing rows.
            if itype in ('incoming', 'incoming_physical'):
                phys_tmpl = rec.template_id if (rec.template_id and rec.template_id.inspection_type in ('incoming_physical', 'incoming')) else False
                if not phys_tmpl:
                    phys_tmpl = self.env.ref('dina_food_processing.tmpl_incoming_physical', raise_if_not_found=False)
                template_vals = phys_tmpl._line_vals() if phys_tmpl else []
                if template_vals:
                    additions = []
                    for kind in ('docs', 'vehicle', 'visual'):
                        existing = rec.line_ids.filtered(lambda line: line.kind == kind or line.section == KIND_TO_SECTION[kind])
                        existing_names = set(existing.mapped('name'))
                        existing_template_ids = set(existing.mapped('template_line_id').ids)
                        for vals in template_vals:
                            if vals.get('kind') != kind:
                                continue
                            if vals.get('template_line_id') in existing_template_ids or vals.get('name') in existing_names:
                                continue
                            additions.append((0, 0, vals))
                            existing_names.add(vals.get('name'))
                            if vals.get('template_line_id'):
                                existing_template_ids.add(vals['template_line_id'])
                    if additions:
                        rec.write({'line_ids': additions})

            # 5. If incoming lab inspection is missing lab_line_ids, add them
            elif itype == 'incoming_lab' and not rec.lab_line_ids:
                lab_tmpl = rec.template_id if (rec.template_id and rec.template_id.inspection_type == 'incoming_lab') else False
                if not lab_tmpl:
                    lab_tmpl = self.env.ref('dina_food_processing.tmpl_incoming_lab', raise_if_not_found=False) or Tmpl.search([('inspection_type', '=', 'incoming_lab')], limit=1)
                line_vals = lab_tmpl._line_vals() if lab_tmpl else []
                if not line_vals:
                    tlines = self.env['dina.qc.template.line'].search([
                        ('inspection_type', '=', 'incoming'),
                        ('section', '=', 'lab'),
                    ], order='sequence')
                    if tlines:
                        QcLine = self.env['dina.qc.line']
                        line_vals = [QcLine._line_vals_from_template(t) for t in tlines]
                if line_vals:
                    vals_to_write = {'line_ids': [(0, 0, v) for v in line_vals]}
                    if lab_tmpl and not rec.template_id:
                        vals_to_write['template_id'] = lab_tmpl.id
                    rec.write(vals_to_write)

            # 6. If finished physical inspection is missing sensory, packaging, or storage lines, populate them
            elif itype in ('finished', 'finished_physical') and not (rec.sensory_ids and rec.packaging_ids and rec.storage_ids):
                fin_tmpl = rec.template_id if (rec.template_id and rec.template_id.inspection_type in ('finished_physical', 'finished')) else False
                if not fin_tmpl:
                    fin_tmpl = self.env.ref('dina_food_processing.tmpl_finished_physical', raise_if_not_found=False)
                    if not fin_tmpl:
                        fin_tmpl = Tmpl.search([('inspection_type', 'in', ('finished_physical', 'finished'))], limit=1)
                line_vals = fin_tmpl._line_vals() if fin_tmpl else []
                if not line_vals:
                    tlines = self.env['dina.qc.template.line'].search([
                        ('inspection_type', '=', 'finished'),
                        ('section', 'in', ['sensory', 'packaging', 'storage']),
                    ], order='section, sequence')
                    if tlines:
                        QcLine = self.env['dina.qc.line']
                        line_vals = [QcLine._line_vals_from_template(t) for t in tlines]
                if not line_vals:
                    # Fallback to built-in default lines
                    line_vals = [
                        {
                            'name': name,
                            'kind': kind,
                            'section': KIND_TO_SECTION.get(kind, 'process'),
                            'criteria': crit,
                            'requirement': crit,
                            'sequence': seq,
                        }
                        for name, kind, crit, seq in self.DEFAULT_FINISHED_PHYSICAL_LINES
                    ]
                if line_vals:
                    vals_to_write = {'line_ids': [(5, 0, 0)] + [(0, 0, v) for v in line_vals]}
                    if fin_tmpl and not rec.template_id:
                        vals_to_write['template_id'] = fin_tmpl.id
                    rec.write(vals_to_write)

    def _ensure_sequence_name(self):
        """Auto-assign sequence number to any inspection record still having 'New' or empty name."""
        new_recs = self.filtered(lambda r: not r.name or r.name == 'New')
        if not new_recs:
            return
        for rec in new_recs:
            try:
                seq_code = self._get_sequence_code(rec.inspection_type)
                name = self._next_sequence(seq_code, rec.company_id)
                if not name or name == 'New':
                    year = (rec.inspection_datetime or fields.Datetime.now()).strftime('%Y')
                    prefix = 'IQC' if 'incoming' in (rec.inspection_type or '') else ('FQC' if 'finished' in (rec.inspection_type or '') else 'IPQC')
                    name = f"{prefix}-{year}-{rec.id:04d}"
                self.env.cr.execute("UPDATE dina_qc_inspection SET name = %s WHERE id = %s", (name, rec.id))
            except Exception:
                pass
        new_recs.invalidate_recordset(['name'])

    def init(self):
        super().init()
        try:
            self.env.cr.execute("""
                SELECT id FROM dina_qc_inspection
                WHERE name IS NULL OR name = '' OR name = 'New'
                ORDER BY id ASC
            """)
            ids = [r[0] for r in self.env.cr.fetchall()]
            if ids:
                self.browse(ids)._ensure_sequence_name()
        except Exception:
            pass

    def read(self, *args, **kwargs):
        if not self.env.context.get('_dina_in_ensure_lines'):
            try:
                ctx = dict(self.env.context, _dina_in_ensure_lines=True)
                self.with_context(ctx)._ensure_template_lines()
                self.with_context(ctx)._ensure_sequence_name()
            except Exception:
                pass
        return super().read(*args, **kwargs)

    @api.model
    def web_search_read(self, *args, **kwargs):
        try:
            self._ensure_sequence_name_all()
        except Exception:
            pass
        return super().web_search_read(*args, **kwargs)

    @api.model
    def _ensure_sequence_name_all(self):
        try:
            self.env.cr.execute("""
                SELECT id FROM dina_qc_inspection
                WHERE name IS NULL OR name = '' OR name = 'New'
                ORDER BY id ASC
            """)
            ids = [r[0] for r in self.env.cr.fetchall()]
            if ids:
                self.browse(ids)._ensure_sequence_name()
        except Exception:
            pass

    @api.onchange('decision_process')
    def _onchange_decision_process(self):
        if self.decision_process:
            self.decision = self.decision_process

    @api.onchange('decision_incoming')
    def _onchange_decision_incoming(self):
        if self.decision_incoming:
            self.decision = self.decision_incoming

    @api.onchange('decision_finished')
    def _onchange_decision_finished(self):
        if self.decision_finished:
            self.decision = self.decision_finished

    @api.onchange('decision')
    def _onchange_decision(self):
        if self.decision:
            if self.decision in ('continue', 'hold', 'stop'):
                self.decision_process = self.decision
            if self.decision in ('accept', 'hold', 'reject'):
                self.decision_incoming = self.decision
            if self.decision in ('release', 'hold', 'reject'):
                self.decision_finished = self.decision

    @api.model
    def _next_sequence(self, seq_code, company=None):
        """Fetch next sequence code safely with fallback and auto-creation if not in DB."""
        if not seq_code:
            return False
        company = company or self.env.company
        seq_model = self.env['ir.sequence'].sudo()
        seq = seq_model.search([
            ('code', '=', seq_code),
            '|', ('company_id', '=', company.id), ('company_id', '=', False)
        ], order='company_id desc', limit=1)
        if not seq:
            prefix_map = {
                'dina.qc.incoming': 'IQC-%(year)s-',
                'dina.qc.inspection.incoming_physical': 'IQC-%(year)s-',
                'dina.qc.inspection.incoming_lab': 'SMP-%(year)s-',
                'dina.qc.inprocess': 'IPQC-%(year)s-',
                'dina.qc.inspection.in_process': 'IPQC-%(year)s-',
                'dina.qc.inspection.in_process_lab': 'INP-%(year)s-',
                'dina.qc.finished': 'FQC-%(year)s-',
                'dina.qc.inspection.finished_physical': 'FQC-%(year)s-',
                'dina.qc.inspection.finished_lab': 'FQL-%(year)s-',
                'dina.qc.lab.incoming': 'SMP-%(year)s-',
                'dina.qc.lab.inprocess': 'INP-%(year)s-',
                'dina.qc.lab.finished': 'FQS-%(year)s-',
            }
            prefix = prefix_map.get(seq_code, 'QC-%(year)s-')
            seq = seq_model.create({
                'name': f"QC {seq_code}",
                'code': seq_code,
                'prefix': prefix,
                'padding': 4,
                'company_id': False,
            })
        name = seq.next_by_id()
        if not name or name == 'New':
            year = fields.Date.today().strftime('%Y')
            prefix = 'IQC' if 'incoming' in (seq_code or '') else ('FQC' if 'finished' in (seq_code or '') else 'IPQC')
            name = f"{prefix}-{year}-0001"
        return name

    @api.model
    def _get_sequence_code(self, inspection_type):
        mapping = {
            'incoming': 'dina.qc.incoming',
            'incoming_physical': 'dina.qc.inspection.incoming_physical',
            'incoming_lab': 'dina.qc.inspection.incoming_lab',
            'in_process': 'dina.qc.inspection.in_process',
            'in_process_lab': 'dina.qc.inspection.in_process_lab',
            'finished': 'dina.qc.finished',
            'finished_physical': 'dina.qc.inspection.finished_physical',
            'finished_lab': 'dina.qc.inspection.finished_lab',
        }
        return mapping.get(inspection_type) or 'dina.qc.inprocess'

    @api.model_create_multi
    def create(self, vals_list):
        Tmpl = self.env['dina.qc.form.template']
        for vals in vals_list:
            dec = vals.get('decision') or vals.get('decision_process') or vals.get('decision_incoming') or vals.get('decision_finished')
            if dec:
                if 'decision' not in vals:
                    vals['decision'] = dec
                if 'decision_process' not in vals and dec in ('continue', 'hold', 'stop'):
                    vals['decision_process'] = dec
                if 'decision_incoming' not in vals and dec in ('accept', 'conditional', 'conditional_accept', 'hold', 'reject'):
                    vals['decision_incoming'] = dec
                if 'decision_finished' not in vals and dec in ('release', 'hold', 'reject'):
                    vals['decision_finished'] = dec
            tmpl = Tmpl.browse(vals.get('template_id')) if vals.get('template_id') else False
            if not vals.get('name') or vals.get('name') == 'New':
                itype = (tmpl and tmpl.inspection_type) or vals.get('inspection_type') or self.env.context.get('default_inspection_type') or 'incoming_physical'
                seq_code = self._get_sequence_code(itype)
                company = self.env['res.company'].browse(vals.get('company_id')) if vals.get('company_id') else self.env.company
                vals['name'] = self._next_sequence(seq_code, company) or 'New'
            has_rows = vals.get('line_ids') or any(vals.get(KIND_LINE_FIELDS.get(k, k + '_ids')) for k in KIND_KEYS)
            if not has_rows:
                if not tmpl and itype:
                    tmpl = Tmpl.search([('inspection_type', '=', itype)], limit=1)
                    if not tmpl and itype in ('incoming', 'incoming_physical'):
                        tmpl = self.env.ref('dina_food_processing.tmpl_incoming_physical', raise_if_not_found=False)
                        if not tmpl:
                            tmpl = Tmpl.search([('inspection_type', 'in', ('incoming_physical', 'incoming'))], limit=1)
                    if not tmpl and itype == 'incoming_lab':
                        tmpl = self.env.ref('dina_food_processing.tmpl_incoming_lab', raise_if_not_found=False)
                    if tmpl:
                        vals['template_id'] = tmpl.id
                line_vals = tmpl._line_vals() if tmpl else []
                if line_vals:
                    vals['line_ids'] = [(0, 0, v) for v in line_vals]
                else:
                    # Populate from dina.qc.template.line using the mapped base type
                    sections = INSPECTION_SECTIONS.get(itype, ())
                    if not sections and itype in ('incoming', 'incoming_physical'):
                        sections = ('document', 'vehicle', 'visual')
                    elif not sections and itype in ('incoming_lab', 'lab'):
                        sections = ('lab',)
                    if sections:
                        tmpl_type = self._TEMPLATE_TYPE_MAP.get(itype, itype)
                        tlines = self.env['dina.qc.template.line'].search([
                            ('inspection_type', '=', tmpl_type),
                            ('section', 'in', list(sections)),
                        ], order='section, sequence')
                        if tlines:
                            QcLine = self.env['dina.qc.line']
                            vals['line_ids'] = [(0, 0, QcLine._line_vals_from_template(t)) for t in tlines]
                    if not vals.get('line_ids') and itype in ('finished', 'finished_physical'):
                        vals['line_ids'] = [
                            (0, 0, {
                                'name': name,
                                'kind': kind,
                                'section': KIND_TO_SECTION.get(kind, 'process'),
                                'criteria': crit,
                                'requirement': crit,
                                'sequence': seq,
                            })
                            for name, kind, crit, seq in self.DEFAULT_FINISHED_PHYSICAL_LINES
                        ]
        records = super().create(vals_list)
        records._ensure_template_lines()
        for rec in records.filtered(lambda r: r.partner_id and r.inspection_type in ('incoming', 'incoming_physical') and (
                r.rbqc_material_type or (r.product_id.product_tmpl_id.dina_rbqc_material_type if r.product_id else False)
        ) == 'wheat'):
            self.env['dina.rbqc.supplier.rating'].search([('partner_id', '=', rec.partner_id.id), ('company_id', '=', rec.company_id.id)], limit=1) or self.env['dina.rbqc.supplier.rating'].create({'partner_id': rec.partner_id.id, 'company_id': rec.company_id.id})
        for rec in records:
            if (rec.inspection_type in ('incoming_lab', 'in_process_lab', 'finished_lab')
                    and not rec.lab_spreadsheet_id):
                rec._ensure_lab_spreadsheet()
        return records

    def write(self, vals):
        dec = vals.get('decision') or vals.get('decision_process') or vals.get('decision_incoming') or vals.get('decision_finished')
        if dec:
            if 'decision' not in vals:
                vals['decision'] = dec
            if 'decision_process' not in vals and dec in ('continue', 'hold', 'stop'):
                vals['decision_process'] = dec
            if 'decision_incoming' not in vals and dec in ('accept', 'conditional', 'conditional_accept', 'hold', 'reject'):
                vals['decision_incoming'] = dec
            if 'decision_finished' not in vals and dec in ('release', 'hold', 'reject'):
                vals['decision_finished'] = dec
        res = super().write(vals)
        if dec:
            for rec in self:
                rec._apply_decision()
        if {'partner_id', 'inspection_type', 'product_id', 'rbqc_material_type'} & set(vals):
            for rec in self.filtered(lambda r: r.partner_id and r.inspection_type in ('incoming', 'incoming_physical') and (
                    r.rbqc_material_type or (r.product_id.product_tmpl_id.dina_rbqc_material_type if r.product_id else False)
            ) == 'wheat'):
                self.env['dina.rbqc.supplier.rating'].search([('partner_id', '=', rec.partner_id.id), ('company_id', '=', rec.company_id.id)], limit=1) or self.env['dina.rbqc.supplier.rating'].create({'partner_id': rec.partner_id.id, 'company_id': rec.company_id.id})
        return res

    @api.onchange('production_id')
    def _onchange_production_id(self):
        production = self.production_id
        if not production:
            return
        self.product_id = production.product_id
        self.line_id = production.dina_line_id
        self.shift = production.dina_shift
        self.warehouse_id = production.picking_type_id.warehouse_id
        # Look up batch / lot with fallback
        lot = production.lot_producing_id
        if not lot and hasattr(self.env['dina.fs.inspection'], '_find_mo_lot'):
            lot = self.env['dina.fs.inspection']._find_mo_lot(production)
        self.lot_id = lot
        self.batch_no = lot.name if lot else (production.dina_batch_no or False)
        self.qty_produced = production.qty_produced or production.product_qty
        self.uom_id = production.product_uom_id
        self.production_date = fields.Date.to_date(production.date_start) if production.date_start else False
        # Auto-fill Work Center from MO work orders, operations, or DINA line
        workcenter = False
        if production.workorder_ids:
            workcenter = production.workorder_ids[:1].workcenter_id
        elif production.bom_id and production.bom_id.operation_ids:
            workcenter = production.bom_id.operation_ids[:1].workcenter_id
        elif production.dina_line_id and hasattr(production.dina_line_id, 'workcenter_ids') and production.dina_line_id.workcenter_ids:
            workcenter = production.dina_line_id.workcenter_ids[:1]
        elif hasattr(production, 'company_id'):
            workcenter = self.env['mrp.workcenter'].search([('company_id', '=', production.company_id.id)], limit=1)

        if workcenter:
            self.production_line_id = workcenter

        # Auto-fill Production Stage for in-process inspections
        if self.inspection_type in ('in_process', 'in_process_lab') and not self.production_stage:
            self.production_stage = 'Production Stage Inspection'
        # Auto-fill product category and grade
        if production.product_id:
            if production.product_id.categ_id:
                self.product_category = production.product_id.categ_id.name
            extracted_grade = self._extract_product_grade(production.product_id)
            if extracted_grade:
                self.product_grade = extracted_grade
            elif not self.product_grade:
                self.product_grade = 'Standard'
            extracted_pack = self._extract_pack_size(production.product_id)
            if extracted_pack and not self.pack_size:
                self.pack_size = extracted_pack

    @api.onchange('picking_id')
    def _onchange_picking_id(self):
        picking = self.picking_id
        if not picking:
            return
        move = picking.move_ids[:1]
        self.partner_id = picking.partner_id
        self.warehouse_id = picking.picking_type_id.warehouse_id
        self.receiving_location_id = picking.location_dest_id
        if move:
            self.product_id = move.product_id
            self.qty_received = move.product_uom_qty
            self.uom_id = move.product_uom
        lot = picking.move_line_ids.lot_id[:1]
        if lot:
            self.lot_id = lot

    @api.onchange('purchase_order_id')
    def _onchange_purchase_order_id(self):
        po = self.purchase_order_id
        if not po:
            return
        self.partner_id = po.partner_id
        if po.picking_type_id and po.picking_type_id.warehouse_id:
            wh = po.picking_type_id.warehouse_id
            self.warehouse_id = wh
            if wh.lot_stock_id:
                if not self.receiving_location_id:
                    self.receiving_location_id = wh.lot_stock_id
                if not self.storage_location_id:
                    self.storage_location_id = wh.lot_stock_id
        if not self.purchase_line_id and po.order_line:
            po_line = po.order_line.filtered(lambda l: l.product_id.type != 'service')[:1]
            if po_line:
                self.purchase_line_id = po_line
                self.product_id = po_line.product_id
                self.qty_received = po_line.product_qty
                self.qty_inspection = po_line.product_qty
                self.uom_id = po_line.product_uom
                if po_line.product_id.categ_id and not self.product_category:
                    self.product_category = po_line.product_id.categ_id.name

    @api.onchange('purchase_line_id')
    def _onchange_purchase_line_id(self):
        line = self.purchase_line_id
        if not line:
            return
        self.product_id = line.product_id
        self.qty_received = line.product_qty
        self.qty_inspection = line.product_qty
        self.uom_id = line.product_uom
        if line.product_id.categ_id and not self.product_category:
            self.product_category = line.product_id.categ_id.name

    @api.model
    def _extract_product_grade(self, product):
        """
        Extract Product Grade from product attributes / variant values or display name.
        Looks for:
        1. Variant attribute named 'Grade', 'Product Grade', or 'Quality'
        2. Known grades in lookup (Special Flour, First Flour, Premium Flour, Grade 1, etc.)
        3. Text inside variant name parentheses: e.g. 'Wheat flour (first, 50kg)' -> 'First' or 'First Flour'
        """
        if not product:
            return False
        
        # 1. Check variant attribute values (product_template_attribute_value_ids)
        attr_values = getattr(product, 'product_template_attribute_value_ids', False) or \
                      getattr(product, 'product_template_variant_value_ids', False)
        if attr_values:
            # Look for an attribute related to Grade
            grade_vals = attr_values.filtered(lambda v: any(k in v.attribute_id.name.lower() for k in ('grade', 'quality', 'class', 'standard')))
            if grade_vals:
                return grade_vals[:1].name

            # If no attribute named 'grade', check if any attribute value matches known grades
            known_grade_keywords = ['first', 'special', 'premium', 'standard', 'grade 1', 'grade 2', 'grade 3', 'class a', 'class b', 'class 1', 'class 2']
            for val in attr_values:
                val_name_lower = (val.name or '').strip().lower()
                for kw in known_grade_keywords:
                    if kw in val_name_lower:
                        return val.name

            # If attributes exist but none specifically called grade, and not pack size (kg/g/ml/l)
            non_size_vals = attr_values.filtered(lambda v: not any(u in v.name.lower() for u in ('kg', 'gm', 'g', 'ml', 'ltr', 'bag', 'pack', 'box', 'size', 'weight')))
            if non_size_vals:
                return non_size_vals[:1].name

        # 2. Extract from product name/display_name parentheses e.g. "Wheat flour (first, 50kg)"
        display_name = product.display_name or product.name or ''
        if '(' in display_name and ')' in display_name:
            import re
            parts = re.findall(r'\((.*?)\)', display_name)
            if parts:
                variant_tokens = [t.strip() for t in parts[-1].split(',')]
                # First check for explicit grade keywords
                for token in variant_tokens:
                    tok_lower = token.lower()
                    if any(k in tok_lower for k in ('first', 'special', 'premium', 'standard', 'grade', 'class')):
                        # Match with lookup or capitalize
                        if tok_lower == 'first':
                            return 'First Flour'
                        elif tok_lower == 'special':
                            return 'Special Flour'
                        elif tok_lower == 'premium':
                            return 'Premium Flour'
                        return token.title()
                
                # Check for tokens that are not size/weight (e.g. not 50kg)
                for token in variant_tokens:
                    if not re.search(r'\d+\s*(kg|g|gm|ml|l|ltr|bag|ton|mt)', token, re.IGNORECASE):
                        if token.lower() == 'first':
                            return 'First Flour'
                        return token.strip().title()

        # 3. If product has combination indices or is a variant of product.template
        if hasattr(product, 'product_template_variant_value_ids') and product.product_template_variant_value_ids:
            return ', '.join(product.product_template_variant_value_ids.mapped('name'))
        if hasattr(product, 'product_template_attribute_value_ids') and product.product_template_attribute_value_ids:
            return ', '.join(product.product_template_attribute_value_ids.mapped('name'))

        # 4. If product template has attribute values or variant count > 1
        if product.product_tmpl_id and len(product.product_tmpl_id.product_variant_ids) > 1:
            var_name = product.display_name.replace(product.product_tmpl_id.name, '').strip()
            if var_name:
                var_name = var_name.strip(' ()')
                if var_name:
                    return var_name

        return False

    @api.model
    def _extract_pack_size(self, product):
        """Extract pack size from product attributes or variant name."""
        if not product:
            return False
        attr_values = getattr(product, 'product_template_attribute_value_ids', False) or \
                      getattr(product, 'product_template_variant_value_ids', False)
        if attr_values:
            size_vals = attr_values.filtered(lambda v: any(k in v.attribute_id.name.lower() for k in ('pack', 'size', 'weight', 'packaging')))
            if size_vals:
                return size_vals[:1].name
            for val in attr_values:
                val_lower = (val.name or '').lower()
                if any(u in val_lower for u in ('kg', 'gm', 'g', 'ml', 'ltr', 'bag')):
                    return val.name
        
        display_name = product.display_name or product.name or ''
        if '(' in display_name and ')' in display_name:
            import re
            parts = re.findall(r'\((.*?)\)', display_name)
            if parts:
                variant_tokens = [t.strip() for t in parts[-1].split(',')]
                for token in variant_tokens:
                    if re.search(r'\d+\s*(kg|g|gm|ml|l|ltr|bag)', token, re.IGNORECASE):
                        return token
        return False

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if not self.product_id:
            return
        if not self.uom_id:
            self.uom_id = self.product_id.uom_id
        if not self.rbqc_material_type:
            self.rbqc_material_type = self.product_id.product_tmpl_id.dina_rbqc_material_type
        if self.product_id.categ_id and not self.product_category:
            self.product_category = self.product_id.categ_id.name
        
        # Auto-fetch Product Grade from product variants
        extracted_grade = self._extract_product_grade(self.product_id)
        if extracted_grade:
            self.product_grade = extracted_grade
        elif not self.product_grade:
            self.product_grade = 'Standard'

        # Auto-fetch Pack Size from product variants if applicable
        extracted_pack = self._extract_pack_size(self.product_id)
        if extracted_pack and not self.pack_size:
            self.pack_size = extracted_pack

    def action_draft(self):
        self.filtered(lambda rec: rec.state == 'done').write({'state': 'draft'})
        return True

    def action_save_draft(self):
        self.write({'state': 'draft'})
        return True

    def action_cancel(self):
        return self._dina_action(self[:1].inspection_type or 'in_process')

    def action_accept(self):
        self.write({'decision': 'accept', 'decision_incoming': 'accept'})
        return True

    def action_conditional_accept(self):
        self.write({'decision': 'conditional', 'decision_incoming': 'conditional'})
        return self.action_submit()

    def action_lab_accept(self):
        self.ensure_one()
        if self.inspection_type != 'incoming_lab':
            raise UserError(_('This action is only available on Incoming Material Laboratory Testing.'))
        self.write({'decision': 'accept', 'decision_incoming': 'accept'})
        return self.action_submit()

    def action_lab_conditional_accept(self):
        self.ensure_one()
        if self.inspection_type != 'incoming_lab':
            raise UserError(_('This action is only available on Incoming Material Laboratory Testing.'))
        self.write({'decision': 'conditional', 'decision_incoming': 'conditional'})
        result = self.action_submit()
        if not (self.purchase_order_id and self.purchase_order_id.dina_qc_needed):
            self._apply_decision()
        return result

    def action_hold(self):
        self.write({'decision': 'hold', 'decision_incoming': 'hold'})
        return True

    def action_reject(self):
        self.write({'decision': 'reject', 'decision_incoming': 'reject'})
        return True

    def action_continue_production(self):
        self.write({'decision': 'continue', 'decision_process': 'continue'})
        return True

    def action_hold_production(self):
        self.write({'decision': 'hold', 'decision_process': 'hold'})
        return True

    def action_stop_production(self):
        self.write({'decision': 'stop', 'decision_process': 'stop'})
        return True

    def _missing_labels(self):
        self.ensure_one()
        missing = []
        decision_val = self.decision or self.decision_incoming or self.decision_finished or self.decision_process
        if not self.product_id:
            missing.append(_('Product / Material'))
        if not (self.inspector_id or self.qc_inspector_id or self.decision_inspector_id):
            missing.append(_('Inspected By'))
        if not decision_val and self.inspection_type not in ('incoming_lab', 'in_process_lab', 'finished_lab'):
            missing.append(_('Decision'))
        if decision_val in ('hold', 'reject', 'stop') and not self.decision_comment and not self.decision_comments and not self.nc_description:
            missing.append(_('Comments or non-conformity description'))
        return missing

    def action_submit(self):
        for rec in self:
            if rec.inspection_type in ('incoming_lab', 'in_process_lab', 'finished_lab'):
                if not rec.tested_by_id:
                    raise UserError(_('Please fill "Tested By" before submitting.'))
                if rec.inspection_type == 'incoming_lab' and rec.purchase_order_id and rec.purchase_order_id.dina_qc_needed:
                    if not rec.line_ids or any(not (line.result or line.result_choice) for line in rec.line_ids):
                        raise UserError(_('Record a Pass, Fail, or N/A result for every incoming laboratory parameter before submitting.'))
                    rec.purchase_order_id._dina_validate_distinct_incoming_inspectors(
                        rec.product_id.id, 'lab', rec.id, rec.tested_by_id.id)
                    spec_model = self.env['dina.rbqc.spec']
                    warehouse = rec.warehouse_id or rec.purchase_order_id.picking_type_id.warehouse_id
                    site = spec_model.site_for_warehouse(warehouse)
                    material_type = rec.rbqc_material_type or rec.product_id.product_tmpl_id.dina_rbqc_material_type
                    for line in rec.line_ids.filtered(lambda item: item.result_text):
                        try:
                            measured = float(line.result_text)
                        except (TypeError, ValueError):
                            continue
                        spec = spec_model.find_for_parameter(
                            rec.company_id, material_type, line.name, site, rec.product_id)
                        if not spec or spec.check_type != 'measure':
                            continue
                        evaluation = spec.evaluate_value(measured)
                        line.write({'rbqc_spec_id': spec.id, 'rbqc_evaluation': evaluation})
                        if evaluation == 'reject':
                            line.write({'result': 'fail', 'result_choice': 'fail'})
                rec.lab_status = 'completed'
            else:
                missing = rec._missing_labels()
                if missing:
                    raise UserError(_('Complete these fields before submitting:\n- %s') % '\n- '.join(missing))
                if rec.inspection_type in ('incoming', 'incoming_physical') and rec.purchase_order_id and rec.purchase_order_id.dina_qc_needed:
                    user = rec.decision_inspector_id or rec.qc_inspector_id or rec.inspector_id
                    rec.purchase_order_id._dina_validate_distinct_incoming_inspectors(
                        rec.product_id.id, 'physical', rec.id, user.id)
                rec._apply_decision()
            rec.state = 'done'
            if rec.is_rbqc_followup and rec.inspection_type in ('incoming_lab', 'in_process_lab', 'finished_lab'):
                rec._apply_decision()
            if rec.inspection_type in ('incoming_physical', 'incoming', 'incoming_lab') and not rec.approval_request_id and not (rec.purchase_order_id and rec.purchase_order_id.dina_qc_needed):
                rec._create_qc_approval_request()
        for po in self.mapped('purchase_order_id').filtered('dina_qc_needed'):
            po._dina_refresh_three_check_approval()
        for rec in self.filtered(lambda r: r.inspection_type == 'in_process_lab' and r.parent_id):
            parent_rows = {l.name: l for l in rec.parent_id.line_ids.filtered(lambda l: l.kind == 'lab')}
            for l in rec.line_ids.filtered(lambda l: l.kind == 'lab'):
                row = parent_rows.get(l.name)
                if row:
                    row.write({'method': l.method, 'spec': l.spec, 'result_text': l.result_text,
                               'result': l.result, 'remarks': l.remarks})
            rec.parent_id.message_post(body=_('Lab results %s submitted.') % rec.name)
        return True

    def _apply_decision(self):
        self.ensure_one()
        dec = self.decision or self.decision_incoming or self.decision_finished or self.decision_process
        lot_status = {
            'accept': 'accepted',
            'conditional': 'conditional',
            'conditional_accept': 'conditional',
            'release': 'released',
            'hold': 'hold',
            'reject': 'rejected',
        }.get(dec)
        # --- Resolve lot: use lot_id if set, otherwise look up by batch_no + product ---
        lot = self.lot_id
        if not lot and lot_status and self.batch_no and self.product_id:
            lot = self.env['stock.lot'].search([
                ('name', '=', self.batch_no),
                ('product_id', '=', self.product_id.id),
                ('company_id', '=', self.company_id.id),
            ], limit=1)
            if lot:
                self.lot_id = lot  # back-fill for future reference
        if lot and lot_status:
            lot.dina_apply_status(lot_status)
        if dec in ('conditional', 'conditional_accept') and self.inspection_type in ('incoming', 'incoming_physical', 'incoming_lab'):
            warehouse = self.picking_id.picking_type_id.warehouse_id if self.picking_id and self.picking_id.picking_type_id else self.warehouse_id
            if not warehouse:
                warehouse = self.env['stock.warehouse'].sudo().search([
                    ('company_id', '=', self.company_id.id),
                    ('dina_cond_release_location_id', '!=', False),
                ], limit=1)
            cond_loc = warehouse.dina_cond_release_location_id if warehouse else False
            if not cond_loc:
                raise UserError(_('Configure "Conditional Release Location" on the Warehouse first.'))
            if self.picking_id and self.picking_id.state not in ('done', 'cancel'):
                self.picking_id.location_dest_id = cond_loc.id
                self.picking_id.move_ids.write({'location_dest_id': cond_loc.id})
            # Conditional acceptance may be submitted by a QC inspector, while
            # concession register ownership and access belongs to Food Safety.
            concession_model = self.env['dina.rbqc.concession'].sudo()
            concession = concession_model.search([('inspection_id', '=', self.id)], limit=1)
            if not concession:
                concession = concession_model.create({
                    'receipt_date': fields.Date.context_today(self), 'warehouse_id': warehouse.id,
                    'picking_id': self.picking_id.id, 'inspection_id': self.id,
                    'partner_id': self.partner_id.id or (self.picking_id.partner_id.id if self.picking_id else False),
                    'material_type': self.rbqc_material_type or self.product_id.product_tmpl_id.dina_rbqc_material_type or 'wheat', 'product_id': self.product_id.id,
                    'lot_id': self.lot_id.id, 'qty_received': self.qty_received,
                    'uom_id': (self.uom_id or self.product_id.uom_id).id,
                    'cond_location_id': cond_loc.id,
                })
                material_type = self.rbqc_material_type or self.product_id.product_tmpl_id.dina_rbqc_material_type or 'wheat'
                spec_model = self.env['dina.rbqc.spec'].sudo()
                rbqc_site = spec_model.site_for_warehouse(warehouse)
                for line in self.line_ids.filtered(lambda l: l.result_text):
                    spec = spec_model.find_for_parameter(self.company_id, material_type, line.name, rbqc_site, self.product_id)
                    try:
                        measured = float(line.result_text)
                    except (TypeError, ValueError):
                        continue
                    if spec:
                        self.env['dina.rbqc.concession.line'].sudo().create({'concession_id': concession.id, 'spec_id': spec.id, 'measured_value': measured})
            self.rbqc_concession_id = concession
        if self.is_rbqc_followup and self.rbqc_concession_id:
            failed = self.line_ids.filtered(lambda line: line.result == 'fail' or line.conformity == 'nonconform')
            spec_model = self.env['dina.rbqc.spec']
            material_type = self.rbqc_material_type or self.rbqc_concession_id.material_type
            rbqc_site = spec_model.site_for_warehouse(self.warehouse_id)
            for line in self.line_ids.filtered(lambda l: l.result_text):
                spec = spec_model.find_for_parameter(self.company_id, material_type, line.name, rbqc_site, self.product_id)
                try:
                    value = float(line.result_text)
                except (TypeError, ValueError):
                    continue
                if not spec or spec.evaluate_value(value) != 'prime':
                    failed |= line
            if failed:
                body = _('Sheet 2 follow-up %s still has failing parameters. Re-check or use Sheet 3 Grist Blending.') % self.name
            else:
                body = _('Sheet 2 follow-up %s PASSED all checks. Ready for "Release to Prime Stock".') % self.name
            self.rbqc_concession_id.message_post(body=body)
        if self.inspection_type in ('incoming', 'incoming_physical') and dec == 'accept' and self.storage_location_id and self.picking_id and self.picking_id.state not in ('done', 'cancel'):
            moves = self.picking_id.move_ids.filtered(lambda move: move.product_id == self.product_id)
            moves.write({'location_dest_id': self.storage_location_id.id})
        if self.picking_id and dec in ('hold', 'reject'):
            self.picking_id.message_post(body=_('Incoming QC %s decision: %s.') % (self.name, dec))
        if self.production_id and self.inspection_type in ('in_process', 'in_process_lab'):
            hold = {'continue': 'none', 'hold': 'on_hold', 'stop': 'stopped'}.get(dec)
            if hold:
                self.production_id.write({
                    'dina_hold_state': hold,
                    'dina_hold_reason': self.decision_comment or self.decision_comments or self.nc_description,
                })
                self.production_id.message_post(body=_('In-process QC %s: %s.') % (self.name, dec))

    def action_create_lab(self):
        self.ensure_one()
        # If template-driven QC with a configured lab template:
        if self.template_id and self.template_id.lab_template_id:
            lab_tmpl = self.template_id.lab_template_id
            lab = self.with_context(
                default_template_id=lab_tmpl.id,
                default_inspection_type=lab_tmpl.inspection_type,
            ).create({
                'template_id': lab_tmpl.id,
                'parent_id': self.id,
                'inspection_type': lab_tmpl.inspection_type,
                'workorder_id': self.workorder_id.id,
                'production_id': self.production_id.id,
                'picking_id': self.picking_id.id,
                'product_id': self.product_id.id,
                'product_grade': self.product_grade,
                'product_category': self.product_category,
                'pack_size': self.pack_size,
                'batch_no': self.batch_no,
                'production_date': self.production_date,
                'expiry_date': self.expiry_date,
                'production_line_id': self.production_line_id.id,
                'sample_qty': self.sample_qty,
                'sample_type': self.sample_type,
                'sample_date': self.sample_date or self.sample_datetime or fields.Datetime.now(),
                'sampled_by_id': self.sampled_by_id.id,
                'sampling_location': self.sampling_location,
                'retention_period': self.retention_period,
                'production_stage': self.production_stage,
                'sampling_point': self.sampling_point,
                'sample_uom_id': self.sample_uom_id.id,
                'sample_ref': self.sample_ref,
                'lab_status': 'testing',
            })
            return lab.action_open_lab_spreadsheet()

        # Native DINA Food Processing QC lab sample flow:
        stage_map = {
            'incoming': 'incoming', 'incoming_physical': 'incoming',
            'in_process': 'in_process',
            'finished': 'finished', 'finished_physical': 'finished',
        }
        stage = stage_map.get(self.inspection_type, 'incoming')
        lab = self.env['dina.qc.lab'].create({
            'stage': stage,
            'inspection_id': self.id,
            'product_id': self.product_id.id,
            'lot_id': self.lot_id.id,
            'production_id': self.production_id.id,
            'line_id': self.line_id.id,
            'sample_qty': self.sample_qty,
            'uom_id': self.sample_uom_id.id or self.uom_id.id,
            'sample_type_id': self.sample_type_id.id,
            'sampling_location_id': self.sampling_location_id.id,
            'retention_period_id': self.retention_period_id.id,
            'process_stage_id': self.process_stage_id.id,
            'sampled_by_id': self.sampled_by_id.id or self.inspector_id.id,
            'product_grade_id': (self.product_grade_id or self.material_grade_id).id,
            'product_category_id': (self.product_category_id or self.material_category_id).id,
            'pack_size_id': self.pack_size_id.id,
            'production_date': self.production_date,
            'expiry_date': self.expiry_date,
            'company_id': self.company_id.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'dina.qc.lab',
            'res_id': lab.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_trigger_reinspection(self):
        """Creates a linked child re-inspection round for any unresolved/failed checks."""
        self.ensure_one()
        new_round = (self.round_number or 1) + 1
        new_lines = []
        for line in self.line_ids:
            new_lines.append((0, 0, {
                'sequence': line.sequence,
                'name': line.name,
                'requirement': line.requirement,
                'criteria': line.criteria,
                'method': line.method,
                'specification': line.specification,
                'spec': line.spec,
                'unit': line.unit,
                'section': line.section,
                'kind': line.kind,
                'template_line_id': line.template_line_id.id if line.template_line_id else False,
                'doc_required': line.doc_required,
                'requirement_choice': line.requirement_choice,
                'acceptance_choice': line.acceptance_choice,
                'result': False,
                'result_choice': False,
                'result_text': False,
                'remarks': _('Re-inspection Round %d (Previous: %s)') % (new_round, line.result or 'None'),
            }))

        vals = {
            'inspection_type': self.inspection_type,
            'template_id': self.template_id.id if self.template_id else False,
            'reinspection_parent_id': self.id,
            'round_number': new_round,
            'production_id': self.production_id.id if self.production_id else False,
            'workorder_id': self.workorder_id.id if self.workorder_id else False,
            'production_line_id': self.production_line_id.id if self.production_line_id else False,
            'line_id': self.line_id.id if self.line_id else False,
            'factory_id': self.factory_id.id if self.factory_id else False,
            'warehouse_id': self.warehouse_id.id if self.warehouse_id else False,
            'shift': self.shift,
            'product_id': self.product_id.id if self.product_id else False,
            'product_category': self.product_category,
            'production_stage': self.production_stage,
            'batch_no': self.batch_no,
            'lot_id': self.lot_id.id if self.lot_id else False,
            'picking_id': self.picking_id.id if self.picking_id else False,
            'qc_inspector_id': self.env.user.id,
            'inspector_id': self.env.user.id,
            'date': fields.Datetime.now(),
            'state': 'draft',
            'line_ids': new_lines,
        }
        child = self.create(vals)
        self.message_post(body=_("Re-inspection Round %d initiated: %s") % (new_round, child.name))
        return child._open_form()

    def action_view_reinspections(self):
        """Smart button to view all re-inspection rounds."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Re-Inspection Rounds (%s)') % self.name,
            'res_model': 'dina.qc.inspection',
            'view_mode': 'list,form',
            'domain': ['|', ('id', '=', self.id), ('reinspection_parent_id', '=', self.id)],
            'context': {'default_reinspection_parent_id': self.id},
        }

    def action_view_labs(self):
        self.ensure_one()
        if len(self.lab_inspection_ids) == 1:
            return self.lab_inspection_ids._open_form()
        lab_tmpl_type = (self.template_id and self.template_id.lab_template_id and self.template_id.lab_template_id.inspection_type) or 'incoming_lab'
        return self._dina_action(lab_tmpl_type, domain=[('parent_id', '=', self.id)])

    def action_view_parent(self):
        self.ensure_one()
        if not self.parent_id:
            return False
        return self.parent_id._open_form()

    def _create_qc_approval_request(self):
        self.ensure_one()
        Category = self.env['approval.category'].sudo()
        category = Category.search([('name', '=', 'DINA Quality Approval')], limit=1)
        approver_user = self.authorized_by_id or self.env.user
        if not category:
            category = Category.create({
                'name': 'DINA Quality Approval',
                'description': 'Approval for Incoming Physical & Laboratory Quality Control Inspections',
                'approval_minimum': 1,
                'approver_ids': [(0, 0, {'user_id': approver_user.id, 'required': True})],
                'has_product': 'no',
                'has_quantity': 'no',
                'has_date': 'no',
                'has_period': 'no',
                'has_amount': 'no',
                'has_reference': 'no',
                'has_partner': 'no',
                'has_payment_method': 'no',
                'has_location': 'no',
            })
        req_vals = {
            'name': '%s - %s' % (self.name, self.product_id.display_name or 'QC'),
            'category_id': category.id,
            'request_owner_id': self.env.user.id,
            'reason': _('QC Inspection %s (%s) submitted with status: %s') % (
                self.name,
                dict(self._fields['inspection_type'].selection).get(self.inspection_type, self.inspection_type),
                self.decision_incoming or self.lab_status or 'Submitted',
            ),
        }
        req = self.env['approval.request'].sudo().create(req_vals)
        if not req.approver_ids:
            req.write({'approver_ids': [(0, 0, {'user_id': approver_user.id, 'required': True})]})
        if hasattr(req, 'action_confirm'):
            req.action_confirm()
        self.approval_request_id = req.id
        return req

    def action_view_approval(self):
        self.ensure_one()
        if not self.approval_request_id:
            return False
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'approval.request',
            'res_id': self.approval_request_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_raise_incident(self):
        self.ensure_one()
        incident = self.env['dina.fs.incident'].create({
            'qc_inspection_id': self.id,
            'product_id': self.product_id.id,
            'lot_id': self.lot_id.id,
            'picking_id': self.picking_id.id,
            'production_id': self.production_id.id,
            'warehouse_id': self.warehouse_id.id,
            'description': self.nc_description or self.decision_comment or self.decision_comments,
            'reported_by_id': self.env.user.id,
            'company_id': self.company_id.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'dina.fs.incident',
            'res_id': incident.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # ------------------------------------------------------------------ laboratory spreadsheet
    def _ensure_lab_spreadsheet(self):
        self.ensure_one()
        if self.lab_spreadsheet_id:
            return self.lab_spreadsheet_id
        Sheet = self.env['dina.qc.lab.spreadsheet']
        data, row_map, result_cell = Sheet._build_for_inspection(self)
        sheet = Sheet.create({
            'name': '%s - Lab Sheet' % (self.name or (self.template_id and self.template_id.name) or 'Inspection'),
            'inspection_id': self.id,
            'spreadsheet_data': json.dumps(data),
            'result_cell': result_cell,
            'lab_row_map': json.dumps(row_map),
        })
        self.lab_spreadsheet_id = sheet.id
        return sheet

    def action_open_lab_spreadsheet(self):
        self.ensure_one()
        return self._ensure_lab_spreadsheet().action_open_spreadsheet()

    def action_sync_lab_sheet(self, payload):
        """Write the values typed in the lab spreadsheet back to the lab rows."""
        self.ensure_one()
        lines = {line.id: line for line in self.line_ids}
        for item in payload or []:
            line = lines.get(item.get('line_id'))
            if not line:
                continue
            raw = (item.get('result') or '').strip().lower()
            mapped = {
                'pass': 'pass', 'ok': 'pass', 'yes': 'pass',
                'fail': 'fail', 'no': 'fail',
                'n/a': 'na', 'na': 'na', 'n': 'na',
            }.get(raw, False)
            line.write({
                'result_text': (item.get('result_text') or '').strip() or False,
                'result': mapped,
                'remarks': (item.get('remarks') or '').strip() or False,
            })
        self.write({
            'tested_by_id': self.tested_by_id.id or self.env.user.id,
            'tested_date': fields.Datetime.now(),
        })
        self.action_submit()
        self.message_post(body=_('Laboratory results synchronized from spreadsheet %s.') %
                                 self.lab_spreadsheet_id.name)
        return True

    def unlink(self):
        sheets = self.mapped('lab_spreadsheet_id')
        res = super().unlink()
        sheets.exists().unlink()
        return res

    # ------------------------------------------------------------------ helpers
    def _get_form_view_xmlid(self):
        return 'dina_food_processing.view_dina_qc_form_%s' % self.inspection_type

    def get_formview_id(self, access_uid=None):
        if len(self) == 1 and self.inspection_type:
            view = self.env.ref(self._get_form_view_xmlid(), raise_if_not_found=False)
            if view:
                return view.id
        return super().get_formview_id(access_uid=access_uid)

    def _open_form(self):
        self.ensure_one()
        view = self.env.ref(self._get_form_view_xmlid(), raise_if_not_found=False)
        view_id = view.id if view else False
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(view_id, 'form')] if view_id else False,
        }

    @api.model
    def _dina_action(self, inspection_type, domain=None, context=None):
        """List + type-specific form view for one inspection type."""
        domain = [('inspection_type', '=', inspection_type)] + (domain or [])
        list_view = self.env.ref('dina_food_processing.view_dina_qc_list', raise_if_not_found=False) or self.env.ref('dina_food_processing.view_dina_qc_inspection_tree')
        form_view = self.env.ref('dina_food_processing.view_dina_qc_form_%s' % inspection_type, raise_if_not_found=False)
        views = []
        if list_view:
            views.append((list_view.id, 'list'))
        if form_view:
            views.append((form_view.id, 'form'))
        return {
            'type': 'ir.actions.act_window',
            'name': TYPE_LABEL.get(inspection_type, _('QC Inspection')),
            'res_model': self._name,
            'view_mode': 'list,form',
            'domain': domain,
            'context': context or {},
            'views': views if views else False,
        }

    @api.model
    def _check_blocking(self, inspections):
        bad = inspections.filtered(lambda i: i.template_id and i.template_id.block_workorder and
                                   (i.state != 'done' or i.outcome in ('hold', 'ko')))
        if bad:
            raise UserError(_('Quality inspection required before continuing:\n%s') %
                            '\n'.join('- %s (%s)' % (i.name, dict(self._fields['state'].selection).get(i.state)
                                                     if i.state != 'done' else dict(self._fields['outcome'].selection).get(i.outcome))
                                      for i in bad))


class DinaQcLab(models.Model):
    _name = 'dina.qc.lab'
    _description = 'DINA Laboratory Sample'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'sample_datetime desc, id desc'

    name = fields.Char(default='New', copy=False, readonly=True)
    stage = fields.Selection([
        ('incoming', 'Incoming'),
        ('in_process', 'In-Process'),
        ('finished', 'Finished'),
    ], required=True, default='incoming')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Done'),
    ], default='draft', copy=False, tracking=True)
    lab_status = fields.Selection([
        ('pending', 'Pending'),
        ('testing', 'Testing'),
        ('completed', 'Completed'),
    ], default='testing', tracking=True)
    inspection_id = fields.Many2one('dina.qc.inspection')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    product_id = fields.Many2one('product.product', string='Product / Material')
    product_grade_id = fields.Many2one('dina.lookup', domain="[('kind', 'in', ('material_grade', 'product_grade'))]")
    product_category_id = fields.Many2one('dina.lookup', domain="[('kind', 'in', ('material_category', 'product_category'))]")
    pack_size_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'pack_size')]")
    lot_id = fields.Many2one('stock.lot')
    production_id = fields.Many2one('mrp.production')
    line_id = fields.Many2one('dina.production.line')
    process_stage_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'process_stage')]")
    sample_datetime = fields.Datetime(default=fields.Datetime.now)
    sample_qty = fields.Float()
    uom_id = fields.Many2one('uom.uom')
    sample_type_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'sample_type')]")
    sampling_location_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'sampling_location')]")
    sampling_location = fields.Char()
    retention_period_id = fields.Many2one('dina.lookup', domain="[('kind', '=', 'retention_period')]")
    production_date = fields.Date()
    expiry_date = fields.Date()
    sampled_by_id = fields.Many2one('res.users')
    tested_by_id = fields.Many2one('res.users', default=lambda self: self.env.user)
    tested_datetime = fields.Datetime()
    remarks = fields.Text()
    line_ids = fields.One2many('dina.qc.line', 'lab_id')
    conformity = fields.Selection(CONFORMITY, compute='_compute_conformity', store=True)

    @api.depends('line_ids.conformity')
    def _compute_conformity(self):
        for rec in self:
            if any(line.conformity == 'nonconform' for line in rec.line_ids):
                rec.conformity = 'nonconform'
            elif rec.line_ids and all(line.conformity == 'conform' for line in rec.line_ids):
                rec.conformity = 'conform'
            else:
                rec.conformity = False

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        stage = res.get('stage') or self.env.context.get('default_stage')
        if stage and 'line_ids' in fields_list and not res.get('line_ids'):
            templates = self.env['dina.qc.template.line'].search([
                ('inspection_type', '=', stage),
                ('section', '=', 'lab'),
            ])
            res['line_ids'] = [
                (0, 0, self.env['dina.qc.line']._line_vals_from_template(template))
                for template in templates
            ]
        return res

    def _ensure_sequence_name(self):
        new_recs = self.filtered(lambda r: not r.name or r.name == 'New')
        if not new_recs:
            return
        seq = {
            'incoming': 'dina.qc.lab.incoming',
            'in_process': 'dina.qc.lab.inprocess',
            'finished': 'dina.qc.lab.finished',
        }
        for rec in new_recs:
            try:
                code = seq.get(rec.stage, 'dina.qc.lab.incoming')
                name = self.env['dina.qc.inspection']._next_sequence(code, rec.company_id)
                if not name or name == 'New':
                    year = (rec.sample_datetime or fields.Datetime.now()).strftime('%Y')
                    prefix = 'SMP' if rec.stage == 'incoming' else ('INP' if rec.stage == 'in_process' else 'FQS')
                    name = f"{prefix}-{year}-{rec.id:04d}"
                self.env.cr.execute("UPDATE dina_qc_lab SET name = %s WHERE id = %s", (name, rec.id))
            except Exception:
                pass
        new_recs.invalidate_recordset(['name'])

    def init(self):
        super().init()
        try:
            self.env.cr.execute("""
                SELECT id FROM dina_qc_lab
                WHERE name IS NULL OR name = '' OR name = 'New'
                ORDER BY id ASC
            """)
            ids = [r[0] for r in self.env.cr.fetchall()]
            if ids:
                self.browse(ids)._ensure_sequence_name()
        except Exception:
            pass

    def read(self, *args, **kwargs):
        if not self.env.context.get('_dina_in_ensure_lines'):
            try:
                ctx = dict(self.env.context, _dina_in_ensure_lines=True)
                self.with_context(ctx)._ensure_sequence_name()
            except Exception:
                pass
        return super().read(*args, **kwargs)

    @api.model_create_multi
    def create(self, vals_list):
        seq = {
            'incoming': 'dina.qc.lab.incoming',
            'in_process': 'dina.qc.lab.inprocess',
            'finished': 'dina.qc.lab.finished',
        }
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                stage = vals.get('stage') or self.env.context.get('default_stage') or 'incoming'
                code = seq.get(stage, 'dina.qc.lab.incoming')
                company = self.env['res.company'].browse(vals.get('company_id')) if vals.get('company_id') else self.env.company
                vals['name'] = self.env['dina.qc.inspection']._next_sequence(code, company) or 'New'
        return super().create(vals_list)

    def action_draft(self):
        self.write({'state': 'draft', 'lab_status': 'testing'})
        return True

    def action_submit(self):
        for rec in self:
            if not rec.tested_by_id:
                raise UserError(_('Set Tested By before submitting lab results.'))
            if any(not line.result_text for line in rec.line_ids):
                raise UserError(_('Enter a result for every laboratory parameter.'))
            rec.write({
                'state': 'done',
                'lab_status': 'completed',
                'tested_datetime': rec.tested_datetime or fields.Datetime.now(),
            })
            if rec.conformity == 'nonconform':
                rec.message_post(body=_('One or more parameters are non-conforming.'))
        return True

    def _create_qc_approval_request(self):
        self.ensure_one()
        Category = self.env['approval.category'].sudo()
        category = Category.search([('name', '=', 'DINA Quality Approval')], limit=1)
        approver_user = self.authorized_by_id or self.env.user
        if not category:
            category = Category.create({
                'name': 'DINA Quality Approval',
                'description': 'Approval for Incoming Physical & Laboratory Quality Control Inspections',
                'approval_minimum': 1,
                'approver_ids': [(0, 0, {'user_id': approver_user.id, 'required': True})],
                'has_product': 'no',
                'has_quantity': 'no',
                'has_date': 'no',
                'has_period': 'no',
                'has_amount': 'no',
                'has_reference': 'no',
                'has_partner': 'no',
                'has_payment_method': 'no',
                'has_location': 'no',
            })
        req_vals = {
            'name': '%s - %s' % (self.name, self.product_id.display_name or 'QC'),
            'category_id': category.id,
            'request_owner_id': self.env.user.id,
            'reason': _('QC Inspection %s (%s) submitted with status: %s') % (
                self.name,
                dict(self._fields['inspection_type'].selection).get(self.inspection_type, self.inspection_type),
                self.decision_incoming or self.lab_status or 'Submitted',
            ),
        }
        req = self.env['approval.request'].sudo().create(req_vals)
        if not req.approver_ids:
            req.write({'approver_ids': [(0, 0, {'user_id': approver_user.id, 'required': True})]})
        if hasattr(req, 'action_confirm'):
            req.action_confirm()
        self.approval_request_id = req.id
        return req

    def action_view_approval(self):
        self.ensure_one()
        if not self.approval_request_id:
            return False
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'approval.request',
            'res_id': self.approval_request_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_raise_incident(self):
        self.ensure_one()
        incident = self.env['dina.fs.incident'].create({
            'qc_lab_id': self.id,
            'qc_inspection_id': self.inspection_id.id,
            'product_id': self.product_id.id,
            'lot_id': self.lot_id.id,
            'production_id': self.production_id.id,
            'description': _('Laboratory sample %s is non-conforming.') % self.name,
            'reported_by_id': self.env.user.id,
            'company_id': self.company_id.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'dina.fs.incident',
            'res_id': incident.id,
            'view_mode': 'form',
            'target': 'current',
        }
