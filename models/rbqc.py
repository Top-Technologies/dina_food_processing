# -*- coding: utf-8 -*-
"""Raw material quality, conditional acceptance and blending controls."""
from collections import Counter
from datetime import date, datetime, time, timedelta
import re
import pytz

from odoo import api, fields, models, _, Command
from odoo.exceptions import UserError, ValidationError


MATERIALS = [('wheat', 'Wheat'), ('maize', 'Maize'), ('teff', 'Teff'), ('other', 'Other')]


def _rbqc_site_for_warehouse(warehouse):
    name = (warehouse.name or '').casefold() if warehouse else ''
    if 'adama' in name:
        return 'adama'
    if 'awash' in name or 'melkasa' in name:
        return 'awash_melkasa'
    return 'all_sites'


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    dina_rbqc_material_type = fields.Selection(MATERIALS, string='RBQC Raw Material Type')


class ResPartner(models.Model):
    _inherit = 'res.partner'

    dina_rbqc_origin_zone = fields.Char(string='RBQC Origin / Growing Zone')


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    dina_prime_location_id = fields.Many2one('stock.location', string='Prime Raw Material Location', domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    dina_cond_release_location_id = fields.Many2one('stock.location', string='Conditional Release Location', domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    dina_quarantine_location_id = fields.Many2one('stock.location', string='Quarantine Location', domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    dina_blending_location_id = fields.Many2one('stock.location', string='Blending Virtual Location', domain="[('usage', '=', 'production'), ('company_id', 'in', (company_id, False))]")


class DinaQcLineRbqc(models.Model):
    _inherit = 'dina.qc.line'

    rbqc_spec_id = fields.Many2one('dina.rbqc.spec', string='RBQC Rule', readonly=True, copy=False)
    rbqc_evaluation = fields.Selection([
        ('prime', 'Prime'),
        ('pass', 'Pass'),
        ('conditional', 'Conditional'),
        ('reject', 'Reject'),
    ], string='RBQC Evaluation', readonly=True, copy=False)


class DinaRbqcSpec(models.Model):
    _name = 'dina.rbqc.spec'
    _description = 'RBQC Raw Material Specification'
    _order = 'material_type, site, parameter'
    _sql_constraints = [('material_site_parameter_unique', 'unique(company_id, material_type, site, parameter)', 'Each material and site can have only one specification per parameter.')]

    name = fields.Char(compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    material_type = fields.Selection(MATERIALS, required=True, index=True)
    site = fields.Selection([
        ('all_sites', 'DFP - All Sites'),
        ('adama', 'DFP - Adama'),
        ('awash_melkasa', 'DFP - Awash Melkasa'),
    ], string='Plant / Site', required=True, default='all_sites', index=True)
    product_id = fields.Many2one('product.product', string='Product')
    grade_type = fields.Char(string='Grade / Type')
    control_point_title = fields.Char(string='Control Point Title')
    parameter = fields.Char(required=True)
    unit = fields.Char()
    test_method = fields.Char(string='Test Method / Standard')
    check_type = fields.Selection([
        ('pass_fail', 'Pass - Fail'),
        ('measure', 'Measure'),
        ('picture', 'Take a Picture'),
    ], string='Odoo Check Type', default='measure', required=True)
    has_std_min = fields.Boolean(default=True)
    std_min = fields.Float(string='Prime Minimum')
    has_std_max = fields.Boolean(default=True)
    std_max = fields.Float(string='Prime Maximum')
    standard_spec_text = fields.Char(string='Standard Acceptance Spec')
    has_cond_min = fields.Boolean()
    cond_min = fields.Float(string='Conditional Minimum')
    has_cond_max = fields.Boolean()
    cond_max = fields.Float(string='Conditional Maximum')
    conditional_band_text = fields.Char(string='Conditional Acceptance Band')
    has_hard_min = fields.Boolean(string='Has Hard Minimum')
    hard_min = fields.Float(string='Hard Rejection Minimum')
    has_hard_max = fields.Boolean(string='Has Hard Maximum')
    hard_max = fields.Float(string='Hard Rejection Maximum')
    hard_rejection_text = fields.Char(string='Hard Rejection Limit')
    rbqc_frequency = fields.Selection([
        ('reduced', 'Reduced (Skip-Lot 1:3)'),
        ('normal', 'Normal (Standard)'),
        ('tightened', 'Tightened (100% Lots)'),
    ], string='RBQC Frequency', default='normal', required=True)
    current_rbqc_mode = fields.Selection([
        ('reduced', 'Reduced (Skip-Lot 1:3)'),
        ('normal', 'Normal (Standard)'),
        ('tightened', 'Tightened (100% Lots)'),
    ], string='Current RBQC Mode', default='normal', required=True)
    mandatory_mill_silo_control = fields.Char(string='Mandatory Mill / Silo Control')
    daily_report_status = fields.Selection([
        ('active', 'Active in Daily Report'),
        ('review', 'Review Required'),
        ('archived', 'Archived'),
    ], string='Daily Report Status', default='active', required=True)
    is_food_safety = fields.Boolean(string='Food Safety Critical')
    followup_required = fields.Boolean(default=True)
    active = fields.Boolean(default=True)

    @api.constrains('has_std_min', 'std_min', 'has_std_max', 'std_max', 'has_cond_min', 'cond_min', 'has_cond_max', 'cond_max', 'has_hard_min', 'hard_min', 'has_hard_max', 'hard_max')
    def _check_bounds(self):
        for rec in self:
            if rec.has_std_min and rec.has_std_max and rec.std_min > rec.std_max:
                raise ValidationError(_('Prime minimum cannot exceed prime maximum.'))
            if rec.has_cond_min and rec.has_cond_max and rec.cond_min > rec.cond_max:
                raise ValidationError(_('Conditional minimum cannot exceed conditional maximum.'))
            if rec.has_hard_min and rec.has_hard_max and rec.hard_min > rec.hard_max:
                raise ValidationError(_('Hard rejection minimum cannot exceed hard rejection maximum.'))

    @api.depends('material_type', 'parameter', 'site')
    def _compute_name(self):
        labels = dict(MATERIALS)
        site_labels = dict(self._fields['site'].selection)
        for rec in self:
            site = '' if rec.site == 'all_sites' else ' — %s' % site_labels.get(rec.site, '')
            rec.name = '%s%s — %s' % (labels.get(rec.material_type, ''), site, rec.parameter or '')

    def evaluate_value(self, value):
        self.ensure_one()
        if ((self.has_hard_min and value < self.hard_min)
                or (self.has_hard_max and value > self.hard_max)):
            return 'reject'
        if self.is_food_safety:
            return 'reject' if ((self.has_std_min and value < self.std_min) or (self.has_std_max and value > self.std_max)) else 'pass'
        if (not self.has_std_min or value >= self.std_min) and (not self.has_std_max or value <= self.std_max):
            return 'prime'
        if (self.has_cond_min or self.has_cond_max) and (not self.has_cond_min or value >= self.cond_min) and (not self.has_cond_max or value <= self.cond_max):
            return 'conditional'
        return 'reject'

    def acceptance_summary(self):
        self.ensure_one()
        def band(has_min, minimum, has_max, maximum):
            lower = str(minimum) if has_min else '-∞'
            upper = str(maximum) if has_max else '∞'
            return '%s to %s %s' % (lower, upper, self.unit or '')
        parts = [_('Prime: %s') % (self.standard_spec_text or band(self.has_std_min, self.std_min, self.has_std_max, self.std_max))]
        if self.has_cond_min or self.has_cond_max:
            parts.append(_('Conditional: %s') % (self.conditional_band_text or band(self.has_cond_min, self.cond_min, self.has_cond_max, self.cond_max)))
        if self.has_hard_min or self.has_hard_max:
            parts.append(_('Hard reject: %s') % (self.hard_rejection_text or band(self.has_hard_min, self.hard_min, self.has_hard_max, self.hard_max)))
        return '; '.join(parts)

    @api.model
    def find_for_parameter(self, company, material_type, parameter, site='all_sites', product=False):
        """Return the most specific active rule for a material parameter."""
        if not parameter:
            return self.browse()
        site_values = [site, 'all_sites'] if site and site != 'all_sites' else ['all_sites']
        candidates = self.search([
            ('company_id', '=', company.id if hasattr(company, 'id') else company),
            ('material_type', '=', material_type),
            ('site', 'in', list(dict.fromkeys(site_values))),
            ('active', '=', True),
        ])
        key = parameter.strip().casefold()
        candidates = candidates.filtered(lambda spec: (spec.parameter or '').strip().casefold() == key)
        if product:
            product_id = product.id if hasattr(product, 'id') else product
            product_specific = candidates.filtered(lambda spec: spec.product_id.id == product_id)
            if product_specific:
                candidates = product_specific
            else:
                candidates = candidates.filtered(lambda spec: not spec.product_id)
        else:
            candidates = candidates.filtered(lambda spec: not spec.product_id)
        candidates = candidates.sorted(key=lambda spec: (spec.site != site, not bool(spec.product_id), spec.id))
        return candidates[:1]

    @api.model
    def site_for_warehouse(self, warehouse):
        return _rbqc_site_for_warehouse(warehouse)


class DinaRbqcConcession(models.Model):
    _name = 'dina.rbqc.concession'
    _description = 'RBQC Conditional Acceptance Register'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'receipt_date desc, id desc'

    name = fields.Char(default='New', readonly=True, copy=False, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    receipt_date = fields.Date(required=True, default=fields.Date.context_today)
    warehouse_id = fields.Many2one('stock.warehouse', required=True)
    picking_id = fields.Many2one('stock.picking', ondelete='set null')
    inspection_id = fields.Many2one('dina.qc.inspection', ondelete='set null')
    partner_id = fields.Many2one('res.partner', string='Supplier')
    material_type = fields.Selection(MATERIALS, required=True, default='wheat', tracking=True)
    product_id = fields.Many2one('product.product', required=True)
    lot_id = fields.Many2one('stock.lot', ondelete='set null')
    qty_received = fields.Float()
    uom_id = fields.Many2one('uom.uom')
    cond_location_id = fields.Many2one('stock.location', required=True)
    followup_inspection_id = fields.Many2one('dina.qc.inspection', string='Latest Follow-Up', copy=False)
    line_ids = fields.One2many('dina.rbqc.concession.line', 'concession_id')
    approval_status = fields.Selection([('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'), ('released', 'Released')], default='pending', tracking=True)
    release_date = fields.Date()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('dina.rbqc.concession') or 'New'
        records = super().create(vals_list)
        Spec = self.env['dina.rbqc.spec'].sudo()
        for rec in records:
            if not rec.line_ids and rec.material_type:
                specs = Spec.search([
                    ('company_id', '=', rec.company_id.id),
                    ('material_type', '=', rec.material_type),
                    ('active', '=', True),
                ])
                if specs:
                    rec.write({'line_ids': [(0, 0, {'spec_id': s.id, 'measured_value': 0.0}) for s in specs]})
        return records

    def action_sync_from_lab(self):
        """Fetch and append matching measured results from linked incoming lab inspection(s)."""
        import re
        Spec = self.env['dina.rbqc.spec'].sudo()
        Line = self.env['dina.rbqc.concession.line'].sudo()
        aliases = {
            'moisture': ['moisture'],
            'hlw': ['hlw', 'bulk density', 'hectoliter'],
            'wet gluten': ['gluten'],
            'impurities': ['impurities', 'foreign matter'],
            'broken / shrunken': ['broken', 'shrunken', 'shrivelled'],
            'falling number': ['falling number'],
            'mycotoxin / don status': ['mycotoxin', 'don', 'aflatoxin'],
        }
        for rec in self:
            insp = rec.followup_inspection_id or rec.inspection_id
            if not insp:
                continue
            specs = Spec.search([
                ('company_id', '=', rec.company_id.id),
                ('material_type', '=', rec.material_type),
                ('active', '=', True),
            ])
            check_date = fields.Date.to_date(insp.tested_date or insp.date) or fields.Date.context_today(rec)
            for l in insp.line_ids:
                if not l.result_text:
                    continue
                m = re.search(r'-?\d+(?:\.\d+)?', str(l.result_text).replace(',', '.'))
                if not m:
                    continue
                val = float(m.group(0))
                lname = (l.name or '').lower()
                matched = False
                for spec in specs:
                    sname = (spec.parameter or '').lower()
                    keys = aliases.get(sname, [sname])
                    if sname in lname or lname in sname or any(k in lname for k in keys):
                        matched = spec
                        break
                if matched:
                    Line.create({
                        'concession_id': rec.id,
                        'check_date': check_date,
                        'spec_id': matched.id,
                        'measured_value': val,
                        'inspection_id': insp.id,
                        'checked_by_id': (insp.tested_by_id or self.env.user).id,
                    })
        return True

    def action_followup(self):
        self.ensure_one()
        if self.followup_inspection_id and self.followup_inspection_id.state != 'done':
            inspection = self.followup_inspection_id
        else:
            inspection = self.env['dina.qc.inspection'].create({
                'inspection_type': 'incoming_lab', 'is_rbqc_followup': True,
                'rbqc_material_type': self.material_type, 'rbqc_concession_id': self.id,
                'product_id': self.product_id.id, 'lot_id': self.lot_id.id,
                'batch_no': self.lot_id.name if self.lot_id else '',
                'picking_id': self.picking_id.id, 'purchase_order_id': self.picking_id.purchase_id.id if self.picking_id and self.picking_id.purchase_id else False,
                'partner_id': self.partner_id.id, 'warehouse_id': self.warehouse_id.id,
                'qty_received': self.qty_received, 'uom_id': self.uom_id.id,
                'company_id': self.company_id.id,
            })
            self.followup_inspection_id = inspection
        return {'type': 'ir.actions.act_window', 'res_model': 'dina.qc.inspection', 'res_id': inspection.id, 'view_mode': 'form', 'target': 'current'}

    def action_release_prime(self):
        for rec in self:
            if rec.approval_status == 'released':
                continue
            if not rec.followup_inspection_id or rec.followup_inspection_id.state != 'done':
                raise UserError(_('Submit and pass a Sheet 2 follow-up inspection before releasing this concession.'))
            followup = rec.followup_inspection_id
            failures = followup.line_ids.filtered(lambda l: l.result == 'fail' or l.conformity == 'nonconform')
            site = _rbqc_site_for_warehouse(rec.warehouse_id)
            specs = self.env['dina.rbqc.spec'].search([('company_id', '=', rec.company_id.id), ('material_type', '=', rec.material_type), ('site', 'in', [site, 'all_sites']), ('active', '=', True)])
            specs = specs.filtered(lambda spec: self.env['dina.rbqc.spec'].find_for_parameter(
                rec.company_id, rec.material_type, spec.parameter, site, rec.product_id) == spec)
            evaluated = self.env['dina.rbqc.spec']
            for line in followup.line_ids.filtered(lambda l: l.result_text):
                try:
                    value = float(line.result_text)
                except (TypeError, ValueError):
                    continue
                spec = self.env['dina.rbqc.spec'].find_for_parameter(rec.company_id, rec.material_type, line.name, site, rec.product_id)
                if not spec:
                    failures |= line
                else:
                    evaluated |= spec
                    if spec.evaluate_value(value) != 'prime':
                        failures |= line
            if specs.filtered('followup_required') - evaluated:
                raise UserError(_('Enter numeric results for every configured RBQC follow-up parameter before release.'))
            if failures:
                raise UserError(_('The latest follow-up still has failing parameters.'))
            if not rec.lot_id:
                raise UserError(_('A lot is required to route conditional stock to Prime Raw Material.'))
            src = rec.cond_location_id
            dest = rec.warehouse_id.dina_prime_location_id or rec.warehouse_id.lot_stock_id
            if not dest:
                raise UserError(_('Configure the Prime Raw Material Location on the warehouse.'))
            picking_type = rec.warehouse_id.int_type_id or self.env['stock.picking.type'].with_context(active_test=False).search([('code', '=', 'internal'), ('warehouse_id', '=', rec.warehouse_id.id)], limit=1)
            if not picking_type:
                raise UserError(_('The warehouse has no internal transfer operation type.'))
            picking = self.env['stock.picking'].create({'picking_type_id': picking_type.id, 'location_id': src.id, 'location_dest_id': dest.id, 'company_id': rec.company_id.id, 'origin': rec.name, 'move_ids': [Command.create({'name': rec.product_id.display_name, 'product_id': rec.product_id.id, 'product_uom_qty': rec.qty_received, 'product_uom': (rec.uom_id or rec.product_id.uom_id).id, 'location_id': src.id, 'location_dest_id': dest.id, 'move_line_ids': [Command.create({'product_id': rec.product_id.id, 'product_uom_id': (rec.uom_id or rec.product_id.uom_id).id, 'quantity': rec.qty_received, 'lot_id': rec.lot_id.id, 'location_id': src.id, 'location_dest_id': dest.id})]})]})
            picking.action_confirm()
            picking.action_assign()
            picking.button_validate()
            rec.lot_id.dina_apply_status('released')
            rec.write({'approval_status': 'released', 'release_date': fields.Date.context_today(rec)})
        return True


class DinaRbqcConcessionLine(models.Model):
    _name = 'dina.rbqc.concession.line'
    _description = 'RBQC Concession Test Result'
    _order = 'id'

    concession_id = fields.Many2one('dina.rbqc.concession', required=True, ondelete='cascade')
    check_date = fields.Date(string='Date', default=fields.Date.context_today)
    spec_id = fields.Many2one('dina.rbqc.spec', required=True)
    measured_value = fields.Float(default=0.0)
    result = fields.Selection([('pass', 'Pass'), ('prime', 'Prime'), ('conditional', 'Conditional'), ('reject', 'Reject')], compute='_compute_result', store=True)
    unit = fields.Char(related='spec_id.unit')
    inspection_id = fields.Many2one('dina.qc.inspection', string='Lab Inspection', ondelete='set null')
    checked_by_id = fields.Many2one('res.users', string='Checked By', default=lambda self: self.env.user)

    @api.depends('spec_id', 'measured_value')
    def _compute_result(self):
        for rec in self:
            rec.result = rec.spec_id.evaluate_value(rec.measured_value) if rec.spec_id else False


class DinaRbqcBlend(models.Model):
    _name = 'dina.rbqc.blend'
    _description = 'RBQC Grist Blending'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(default='New', readonly=True, copy=False)
    date = fields.Datetime(default=fields.Datetime.now, required=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    warehouse_id = fields.Many2one('stock.warehouse', required=True)
    material_type = fields.Selection(MATERIALS, required=True)
    product_id = fields.Many2one('product.product', required=True)
    line_ids = fields.One2many('dina.rbqc.blend.line', 'blend_id', copy=True)
    total_qty = fields.Float(compute='_compute_totals', store=True)
    weighted_moisture = fields.Float(compute='_compute_totals', store=True, digits=(6, 3))
    weighted_dockage = fields.Float(compute='_compute_totals', store=True, digits=(6, 3))
    moisture_result = fields.Selection([('unconfigured', 'No Moisture Spec'), ('pass', 'Pass'), ('fail', 'Fail')], compute='_compute_moisture_result')
    dockage_result = fields.Selection([('unconfigured', 'No Dockage Spec'), ('pass', 'Pass'), ('fail', 'Fail')], compute='_compute_dockage_result')
    milling_user_id = fields.Many2one('res.users', string='Milling Sign-Off')
    qa_user_id = fields.Many2one('res.users', string='QA Sign-Off')
    gm_user_id = fields.Many2one('res.users', string='Plant GM Sign-Off')
    state = fields.Selection([('draft', 'Draft'), ('approved', 'Approved'), ('done', 'Executed')], default='draft', tracking=True)
    output_lot_id = fields.Many2one('stock.lot', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('dina.rbqc.blend') or 'New'
        return super().create(vals_list)

    @api.depends('line_ids.quantity', 'line_ids.moisture', 'line_ids.dockage')
    def _compute_totals(self):
        for rec in self:
            qty = sum(rec.line_ids.mapped('quantity'))
            rec.total_qty = qty
            rec.weighted_moisture = sum(l.quantity * l.moisture for l in rec.line_ids) / qty if qty else 0
            rec.weighted_dockage = sum(l.quantity * l.dockage for l in rec.line_ids) / qty if qty else 0

    @api.depends('material_type', 'weighted_moisture', 'company_id')
    def _compute_moisture_result(self):
        for rec in self:
            spec = self.env['dina.rbqc.spec'].find_for_parameter(rec.company_id, rec.material_type, 'Moisture', _rbqc_site_for_warehouse(rec.warehouse_id), rec.product_id)
            if not spec:
                rec.moisture_result = 'unconfigured'
            else:
                rec.moisture_result = 'pass' if spec.evaluate_value(rec.weighted_moisture) in ('prime', 'pass') else 'fail'

    @api.depends('material_type', 'weighted_dockage', 'company_id')
    def _compute_dockage_result(self):
        for rec in self:
            spec = self.env['dina.rbqc.spec'].find_for_parameter(rec.company_id, rec.material_type, 'Dockage', _rbqc_site_for_warehouse(rec.warehouse_id), rec.product_id)
            if not spec:
                rec.dockage_result = 'unconfigured'
            else:
                rec.dockage_result = 'pass' if spec.evaluate_value(rec.weighted_dockage) in ('prime', 'pass') else 'fail'

    @api.constrains('line_ids', 'product_id', 'material_type')
    def _check_blend_lines(self):
        for rec in self:
            for line in rec.line_ids:
                lot = line.lot_id
                if lot and lot.product_id != rec.product_id:
                    raise ValidationError(_('All blend lots must be the same product.'))
                if lot and lot.dina_qc_status in ('hold', 'rejected'):
                    raise ValidationError(_('A held or rejected lot cannot be blended.'))
                if lot and lot.dina_qc_status == 'conditional' and line.material_type != rec.material_type:
                    raise ValidationError(_('All blend inputs must be the same raw material.'))

    def action_sign_milling(self):
        if not (self.env.user.has_group('dina_food_processing.group_production_user') or self.env.user.has_group('dina_food_processing.group_manager')):
            raise UserError(_('Milling sign-off requires a Production user.'))
        self.write({'milling_user_id': self.env.user.id})
        return True

    def action_sign_qa(self):
        if not (self.env.user.has_group('dina_food_processing.group_quality_user') or self.env.user.has_group('dina_food_processing.group_manager')):
            raise UserError(_('QA sign-off requires a Quality user.'))
        self.write({'qa_user_id': self.env.user.id})
        return True

    def action_sign_gm(self):
        if not self.env.user.has_group('dina_food_processing.group_manager'):
            raise UserError(_('Plant GM sign-off requires a DINA Manager.'))
        self.write({'gm_user_id': self.env.user.id})
        return True

    def action_approve(self):
        for rec in self:
            if not rec.milling_user_id or not rec.qa_user_id or not rec.gm_user_id:
                raise UserError(_('Milling, QA, and Plant GM sign-offs are all required.'))
            if len(rec.line_ids) < 2 or not rec.total_qty:
                raise UserError(_('Add at least two input lots and a positive quantity.'))
            if any(l.material_type != rec.material_type for l in rec.line_ids):
                raise ValidationError(_('Wheat, maize, and teff cannot be mixed.'))
            if any(l.lot_id.dina_qc_status in ('hold', 'rejected') for l in rec.line_ids):
                raise ValidationError(_('Held or rejected food-safety lots cannot be blended.'))
            if rec.moisture_result != 'pass':
                raise ValidationError(_('The weighted blend moisture must pass the configured prime-material specification before sign-off.'))
            if rec.dockage_result == 'fail':
                raise ValidationError(_('The weighted blend dockage is outside the configured prime-material specification.'))
            rec.state = 'approved'
        return True

    def action_execute(self):
        for rec in self:
            if rec.state != 'approved':
                rec.action_approve()
            source = rec.warehouse_id.dina_blending_location_id
            dest = rec.warehouse_id.dina_prime_location_id or rec.warehouse_id.lot_stock_id
            if not source or not dest:
                raise UserError(_('Configure Blending Virtual Location and Prime Raw Material Location on the warehouse.'))
            output = self.env['stock.lot'].create({'name': rec.name + '-BLD', 'product_id': rec.product_id.id, 'company_id': rec.company_id.id, 'dina_qc_status': 'released'})
            for line in rec.line_ids:
                if not line.lot_id:
                    raise UserError(_('Every blend input must identify a source lot.'))
                move = self.env['stock.move'].create({'name': rec.name, 'product_id': rec.product_id.id, 'product_uom_qty': line.quantity, 'product_uom': (line.uom_id or rec.product_id.uom_id).id, 'location_id': line.location_id.id, 'location_dest_id': source.id, 'company_id': rec.company_id.id, 'origin': rec.name})
                move._action_confirm()
                move._action_assign()
                if move.move_line_ids:
                    move.move_line_ids.write({'quantity': line.quantity, 'lot_id': line.lot_id.id, 'picked': True})
                else:
                    self.env['stock.move.line'].create({
                        'move_id': move.id,
                        'product_id': rec.product_id.id,
                        'product_uom_id': (line.uom_id or rec.product_id.uom_id).id,
                        'quantity': line.quantity,
                        'lot_id': line.lot_id.id,
                        'location_id': line.location_id.id,
                        'location_dest_id': source.id,
                        'company_id': rec.company_id.id,
                        'picked': True,
                    })
                move._action_done()
                if move.state != 'done':
                    raise UserError(_('Could not complete the stock transfer for blend input lot %s.') % line.lot_id.display_name)
            move = self.env['stock.move'].create({'name': rec.name + ' blended output', 'product_id': rec.product_id.id, 'product_uom_qty': rec.total_qty, 'product_uom': rec.product_id.uom_id.id, 'location_id': source.id, 'location_dest_id': dest.id, 'company_id': rec.company_id.id, 'origin': rec.name})
            move._action_confirm()
            move._action_assign()
            if move.move_line_ids:
                move.move_line_ids.write({'quantity': rec.total_qty, 'lot_id': output.id, 'picked': True})
            else:
                self.env['stock.move.line'].create({
                    'move_id': move.id,
                    'product_id': rec.product_id.id,
                    'product_uom_id': rec.product_id.uom_id.id,
                    'quantity': rec.total_qty,
                    'lot_id': output.id,
                    'location_id': source.id,
                    'location_dest_id': dest.id,
                    'company_id': rec.company_id.id,
                    'picked': True,
                })
            move._action_done()
            if move.state != 'done':
                raise UserError(_('Could not complete the blended output transfer to Prime Raw Material.'))
            rec.write({'state': 'done', 'output_lot_id': output.id})
        return True


class DinaRbqcBlendLine(models.Model):
    _name = 'dina.rbqc.blend.line'
    _description = 'RBQC Blend Input Lot'

    blend_id = fields.Many2one('dina.rbqc.blend', required=True, ondelete='cascade')
    material_type = fields.Selection(MATERIALS, required=True)
    lot_id = fields.Many2one('stock.lot', required=True)
    product_id = fields.Many2one(related='blend_id.product_id', store=True)
    location_id = fields.Many2one('stock.location', required=True)
    quantity = fields.Float(required=True)
    uom_id = fields.Many2one('uom.uom')
    moisture = fields.Float()
    dockage = fields.Float()


class DinaRbqcSupplierRating(models.Model):
    _name = 'dina.rbqc.supplier.rating'
    _description = 'RBQC Supplier Risk Rating'
    _rec_name = 'name'
    _order = 'partner_id'
    _sql_constraints = [('supplier_company_unique', 'unique(partner_id, company_id)', 'Each supplier has one RBQC risk row per company.')]

    # Do not name this method ``_compute_display_name``: that name is used by
    # Odoo's base model to compute the ``display_name`` field itself.
    name = fields.Char(string='Name', compute='_compute_name', store=True)
    partner_id = fields.Many2one('res.partner', required=True, domain=[('supplier_rank', '>', 0)])
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    vendor_id = fields.Char(related='partner_id.ref', string='Vendor ID', readonly=True)
    origin_zone = fields.Char(related='partner_id.dina_rbqc_origin_zone', string='Origin / Growing Zone', readonly=False)
    primary_historical_deviation = fields.Char(compute='_compute_rating', string='Primary Historical Deviation')
    total_wheat_lots_ytd = fields.Integer(compute='_compute_rating', string='Total Wheat Lots (YTD)')
    conditional_lots_ytd = fields.Integer(compute='_compute_rating', string='Conditionally Accepted Lots')
    rejected_lots_ytd = fields.Integer(compute='_compute_rating', string='Rejected Lots')
    conditional_acceptance_rate = fields.Float(compute='_compute_rating', string='Conditional Acceptance Rate (%)', digits=(5, 2))
    tier = fields.Selection([('low', 'Low'), ('medium', 'Medium'), ('high', 'High'), ('blacklisted', 'Blacklisted')], string='Calculated Risk Tier', compute='_compute_rating')
    sampling_rule = fields.Char(string='RBQC Sampling Frequency', compute='_compute_rating')
    assigned_rbqc_rule_ids = fields.Many2many(
        'dina.rbqc.spec',
        'dina_rbqc_supplier_spec_rel', 'supplier_rating_id', 'spec_id',
        string='Assigned Raw Wheat RBQC Rules',
        domain="[('material_type', '=', 'wheat'), ('company_id', '=', company_id)]",
    )

    @api.depends('partner_id.name', 'company_id.name')
    def _compute_name(self):
        for rec in self:
            supplier = rec.partner_id.name or _('Supplier Risk')
            rec.name = '%s — %s' % (supplier, rec.company_id.name) if rec.company_id else supplier

    @api.depends('partner_id', 'company_id', 'partner_id.dina_rbqc_origin_zone')
    def _compute_rating(self):
        Inspection = self.env['dina.qc.inspection']
        for rec in self:
            today = fields.Date.context_today(rec)
            tz = pytz.timezone(rec.env.context.get('tz') or rec.env.user.tz or 'UTC')
            year_start = tz.localize(datetime.combine(date(today.year, 1, 1), time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
            next_year = tz.localize(datetime.combine(date(today.year + 1, 1, 1), time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
            rows = Inspection.search([
                ('partner_id', '=', rec.partner_id.id),
                ('company_id', '=', rec.company_id.id),
                ('inspection_type', 'in', ('incoming', 'incoming_physical')),
                ('state', '=', 'done'),
                ('inspection_datetime', '>=', year_start),
                ('inspection_datetime', '<', next_year),
            ])
            wheat_rows = rows.filtered(lambda inspection: (
                inspection.rbqc_material_type
                or (inspection.product_id.product_tmpl_id.dina_rbqc_material_type if inspection.product_id else False)
            ) == 'wheat')

            def lot_key(inspection):
                return ('lot', inspection.lot_id.id) if inspection.lot_id else ('inspection', inspection.id)

            latest_by_lot = {}
            for inspection in wheat_rows.sorted(key=lambda row: (row.inspection_datetime or datetime.min, row.id)):
                latest_by_lot[lot_key(inspection)] = inspection
            latest_decisions = {
                key: (inspection.decision_incoming or inspection.decision)
                for key, inspection in latest_by_lot.items()
            }
            total = len(latest_by_lot)
            conditional_lots = {key for key, decision in latest_decisions.items() if decision in ('conditional', 'conditional_accept')}
            rejected_lots = {key for key, decision in latest_decisions.items() if decision == 'reject'}
            rejected = len(rejected_lots)
            conditional_rate = len(conditional_lots) / float(total) if total else 0.0
            rejection_rate = rejected * 100.0 / total if total else 0.0

            deviations = Counter()
            for inspection in wheat_rows:
                if (inspection.decision_incoming or inspection.decision) not in ('conditional', 'conditional_accept', 'reject'):
                    continue
                parameters = [
                    line.rbqc_spec_id.parameter
                    for line in inspection.line_ids
                    if line.rbqc_spec_id and line.rbqc_evaluation in ('conditional', 'reject')
                ]
                if parameters:
                    deviations.update(parameters)
                else:
                    description = (inspection.nc_description or inspection.decision_comment or inspection.decision_comments or '').strip()
                    if description:
                        deviations[description] += 1
            rec.primary_historical_deviation = deviations.most_common(1)[0][0] if deviations else False
            rec.total_wheat_lots_ytd = total
            rec.conditional_lots_ytd = len(conditional_lots)
            rec.rejected_lots_ytd = rejected
            rec.conditional_acceptance_rate = conditional_rate

            # Preserve the currently configured risk tier and sampling thresholds;
            # the workbook template defines columns but contains no tier formulas.
            tier = ('blacklisted' if rejected >= 3 else 'high' if rejection_rate > 25 or rejected else 'medium' if rejection_rate >= 10 else 'low') if total else False
            rec.tier = tier
            rec.sampling_rule = {'low': 'Skip-lot 1:3', 'medium': 'Every 2nd lot', 'high': '100%', 'blacklisted': 'Pre-shipment + 100%'}.get(tier, False)


class DinaRbqcDailyLog(models.Model):
    _name = 'dina.rbqc.daily.log'
    _description = 'Daily RBQC Shift Report'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'report_date desc, shift'

    name = fields.Char(default='New', readonly=True, copy=False)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    warehouse_id = fields.Many2one('stock.warehouse', required=True)
    report_date = fields.Date(required=True, default=fields.Date.context_today)
    shift = fields.Selection([
        ('day', 'Shift A (Day)'),
        ('night', 'Shift B (Night)'),
        ('24h', '24-Hr Consolidated'),
        # Keep old values readable on reports created before the sheet alignment.
        ('morning', 'Legacy: Morning'),
        ('afternoon', 'Legacy: Afternoon'),
    ], required=True, default='24h')
    rbqc_frequency_applied = fields.Selection([
        ('normal', 'Normal (Standard)'),
        ('tightened', 'Tightened (100% Lots)'),
        ('reduced', 'Reduced (Skip-Lot 1:3)'),
        ('mixed', 'Mixed (Vendor-Based)'),
    ], string='RBQC Frequency Applied Today', default='normal', required=True)
    standard_count = fields.Integer(readonly=True)
    conditional_count = fields.Integer(readonly=True)
    rejected_count = fields.Integer(readonly=True)
    total_trucks = fields.Integer(readonly=True)
    average_moisture = fields.Float(readonly=True, digits=(6, 3))
    average_dockage = fields.Float(readonly=True, digits=(6, 3))
    average_hlw = fields.Float(string='Avg HLW (kg/hL)', readonly=True, digits=(6, 3))
    average_wet_gluten = fields.Float(string='Avg Wet Gluten (%)', readonly=True, digits=(6, 3))
    average_impurities = fields.Float(string='Avg Impurities (%)', readonly=True, digits=(6, 3))
    concession_ids = fields.Many2many(
        'dina.rbqc.concession', string='Active Concession Refs Blended/Milled',
        compute='_compute_concession_ids',
    )
    qa_user_id = fields.Many2one('res.users', readonly=True)
    sheq_user_id = fields.Many2one('res.users', readonly=True)
    state = fields.Selection([
        ('draft', 'Draft - In Progress'),
        ('qa', 'Submitted - Daily Report'),
        ('done', 'Verified & Closed'),
        ('escalated', 'Escalated - Action Needed'),
    ], default='draft', tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New': vals['name'] = self.env['ir.sequence'].next_by_code('dina.rbqc.daily.log') or 'New'
        return super().create(vals_list)

    def _report_utc_bounds(self):
        self.ensure_one()
        local_day = fields.Date.to_date(self.report_date)
        tz = pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')
        start = tz.localize(datetime.combine(local_day, time.min))
        end = tz.localize(datetime.combine(local_day + timedelta(days=1), time.min))
        return start.astimezone(pytz.UTC).replace(tzinfo=None), end.astimezone(pytz.UTC).replace(tzinfo=None)

    @api.depends('report_date', 'company_id', 'warehouse_id', 'shift')
    def _compute_concession_ids(self):
        for rec in self:
            rec.concession_ids = self.env['dina.rbqc.concession']
            if not rec.report_date or not rec.warehouse_id:
                continue
            start, end = rec._report_utc_bounds()
            blends = self.env['dina.rbqc.blend'].search([
                ('company_id', '=', rec.company_id.id),
                ('warehouse_id', '=', rec.warehouse_id.id),
                ('date', '>=', start), ('date', '<', end),
                ('state', '=', 'done'),
            ])
            # Day and night reports include only blends whose source inspection
            # lot was inspected during that shift; a consolidated report includes all.
            allowed_shifts = ('morning', 'afternoon') if rec.shift == 'day' else ('night',) if rec.shift == 'night' else ()
            lot_ids = blends.mapped('line_ids.lot_id').ids
            concessions = self.env['dina.rbqc.concession'].search([
                ('company_id', '=', rec.company_id.id),
                ('warehouse_id', '=', rec.warehouse_id.id),
                ('lot_id', 'in', lot_ids or [0]),
                ('approval_status', '!=', 'rejected'),
            ])
            if allowed_shifts:
                concessions = concessions.filtered(lambda c: not c.inspection_id or c.inspection_id.shift in allowed_shifts)
            rec.concession_ids = concessions

    def action_compute_data(self):
        for rec in self:
            start, end = rec._report_utc_bounds()
            domain = [
                ('company_id', '=', rec.company_id.id),
                ('warehouse_id', '=', rec.warehouse_id.id),
                ('inspection_type', 'in', ('incoming', 'incoming_physical', 'incoming_lab')),
                ('state', '=', 'done'),
                ('inspection_datetime', '>=', start), ('inspection_datetime', '<', end),
            ]
            if rec.shift == 'day':
                domain.append(('shift', 'in', ('morning', 'afternoon')))
            elif rec.shift == 'night':
                domain.append(('shift', '=', 'night'))
            elif rec.shift in ('morning', 'afternoon'):
                domain.append(('shift', '=', rec.shift))
            rows = self.env['dina.qc.inspection'].search(domain)
            intake_rows = rows.filtered(lambda i: i.inspection_type in ('incoming', 'incoming_physical'))
            rec.total_trucks = len(intake_rows)
            rec.standard_count = len(intake_rows.filtered(lambda i: (i.decision_incoming or i.decision) == 'accept'))
            rec.conditional_count = len(intake_rows.filtered(lambda i: (i.decision_incoming or i.decision) in ('conditional', 'conditional_accept')))
            rec.rejected_count = len(intake_rows.filtered(lambda i: (i.decision_incoming or i.decision) in ('reject', 'hold')))
            values = {'moisture': [], 'hlw': [], 'wet_gluten': [], 'impurities': []}
            parameter_aliases = {
                'moisture': ('moisture',),
                'hlw': ('hlw', 'bulk density', 'hectoliter'),
                'wet_gluten': ('wet gluten', 'gluten'),
                'impurities': ('impurities', 'impurity', 'foreign matter', 'dockage'),
            }
            spec_model = self.env['dina.rbqc.spec']
            site = spec_model.site_for_warehouse(rec.warehouse_id)
            for line in rows.mapped('line_ids'):
                owner = line.inspection_id
                product = owner.product_id
                material_type = owner.rbqc_material_type or (product.product_tmpl_id.dina_rbqc_material_type if product else False)
                spec = spec_model.find_for_parameter(rec.company_id, material_type, line.name, site, owner.product_id)
                if spec and spec.daily_report_status != 'active':
                    continue
                if not line.result_text:
                    continue
                match = re.search(r'-?\d+(?:[.,]\d+)?', str(line.result_text))
                if not match:
                    continue
                value = float(match.group(0).replace(',', '.'))
                label = (line.name or '').casefold()
                for key, aliases in parameter_aliases.items():
                    if any(alias in label for alias in aliases):
                        values[key].append(value)
                        break
            average = lambda key: sum(values[key]) / len(values[key]) if values[key] else 0.0
            rec.average_moisture = average('moisture')
            rec.average_hlw = average('hlw')
            rec.average_wet_gluten = average('wet_gluten')
            rec.average_impurities = average('impurities')
            rec.average_dockage = average('impurities')
        return True

    def action_submit_qa(self):
        if not (self.env.user.has_group('dina_food_processing.group_quality_user') or self.env.user.has_group('dina_food_processing.group_manager')):
            raise UserError(_('QA submission requires a Quality user.'))
        if any(rec.state == 'done' for rec in self):
            raise UserError(_('A verified and closed daily report cannot be submitted again.'))
        self.write({'state': 'qa', 'qa_user_id': self.env.user.id})
        return True

    def action_escalate(self):
        if not (self.env.user.has_group('dina_food_processing.group_quality_user') or self.env.user.has_group('dina_food_processing.group_manager')):
            raise UserError(_('Escalating a daily report requires a Quality user.'))
        if any(rec.state in ('done', 'escalated') for rec in self):
            raise UserError(_('Only a draft or submitted daily report can be escalated.'))
        self.write({'state': 'escalated'})
        return True

    def action_verify_close(self):
        if not self.env.user.has_group('dina_food_processing.group_manager'):
            raise UserError(_('Only a DINA Manager can verify and close the daily report.'))
        if any(rec.state not in ('qa', 'escalated') for rec in self):
            raise UserError(_('Submit or escalate the daily report before verifying and closing it.'))
        self.write({'state': 'done', 'sheq_user_id': self.env.user.id})
        return True
