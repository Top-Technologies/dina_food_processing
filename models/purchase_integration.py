# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    dina_qc_ids = fields.One2many('dina.qc.inspection', 'purchase_order_id', string='QC Inspections')
    dina_qc_count = fields.Integer(compute='_compute_dina_qc_count', string='QC Inspections Count')
    dina_qc_physical_count = fields.Integer(compute='_compute_dina_qc_count', string='Physical QC Count')
    dina_qc_lab_count = fields.Integer(compute='_compute_dina_qc_count', string='Lab Tests Count')
    dina_qc_incoming_count = fields.Integer(compute='_compute_dina_qc_count', string='Incoming QC Count')
    dina_fs_ids = fields.One2many('dina.fs.inspection', 'purchase_order_id', string='Food Safety Inspections')
    dina_fs_count = fields.Integer(compute='_compute_dina_qc_count', string='Food Safety Count')

    # Pre-Purchase / Gate Clearance Results
    dina_qc_needed = fields.Boolean(
        string='Quality Check Needed',
        default=False,
        tracking=True,
        help='Check this box if Physical and Laboratory Quality Control checks are required for this purchase.',
    )
    dina_physical_qc_id = fields.Many2one(
        'dina.qc.inspection',
        string='Physical Quality Control',
        domain="[('inspection_type', 'in', ('incoming_physical', 'incoming'))]",
        tracking=True,
    )
    dina_lab_qc_id = fields.Many2one(
        'dina.qc.inspection',
        string='Laboratory Quality Control',
        domain="[('inspection_type', '=', 'incoming_lab')]",
        tracking=True,
    )

    dina_gate_physical_status = fields.Selection([
        ('pending', 'Pending Physical QC'),
        ('passed', 'Physical Approved'),
        ('failed', 'Physical Rejected'),
    ], string='Gate Physical Inspection', compute='_compute_gate_clearance_results', store=True)

    dina_gate_lab_status = fields.Selection([
        ('pending', 'Pending Lab Test'),
        ('passed', 'Lab Certified'),
        ('failed', 'Lab Failed'),
    ], string='Gate Lab Testing', compute='_compute_gate_clearance_results', store=True)

    dina_gate_clearance_status = fields.Selection([
        ('pending', 'Pending QC Clearance'),
        ('cleared', 'Cleared for RFQ / Purchase'),
        ('rejected', 'Rejected at Gate'),
    ], string='Overall Gate Clearance', compute='_compute_gate_clearance_results', store=True)

    dina_gate_physical_summary = fields.Char(
        string='Physical QC Summary', compute='_compute_gate_clearance_results', store=True
    )
    dina_gate_lab_summary = fields.Char(
        string='Lab Results Summary', compute='_compute_gate_clearance_results', store=True
    )

    @api.depends('dina_qc_needed', 'dina_physical_qc_id', 'dina_physical_qc_id.state',
                 'dina_physical_qc_id.decision', 'dina_physical_qc_id.decision_incoming',
                 'dina_lab_qc_id', 'dina_lab_qc_id.state', 'dina_lab_qc_id.lab_status',
                 'dina_lab_qc_id.line_ids.result', 'dina_lab_qc_id.line_ids.result_text',
                 'dina_qc_ids', 'dina_qc_ids.state', 'dina_qc_ids.decision', 
                 'dina_qc_ids.decision_incoming', 'dina_qc_ids.lab_status', 
                 'dina_qc_ids.line_ids.result', 'dina_qc_ids.line_ids.result_text')
    def _compute_gate_clearance_results(self):
        for po in self:
            phys = po.dina_physical_qc_id or po.dina_qc_ids.filtered(lambda i: i.inspection_type in ('incoming_physical', 'incoming'))[:1]
            lab = po.dina_lab_qc_id or po.dina_qc_ids.filtered(lambda i: i.inspection_type == 'incoming_lab')[:1]

            # 1. Physical Inspection Status & Summary
            if not phys:
                po.dina_gate_physical_status = 'pending'
                po.dina_gate_physical_summary = _('No Physical Inspection yet')
            else:
                dec = phys.decision_incoming or phys.decision
                if phys.state == 'done':
                    if dec in ('accept', 'release'):
                        po.dina_gate_physical_status = 'passed'
                        po.dina_gate_physical_summary = _('Passed (%s - Approved by %s)') % (phys.name, phys.qc_inspector_id.name or phys.inspector_id.name or 'QC')
                    else:
                        po.dina_gate_physical_status = 'failed'
                        po.dina_gate_physical_summary = _('Rejected (%s - %s)') % (phys.name, dec or 'Fail')
                else:
                    po.dina_gate_physical_status = 'pending'
                    po.dina_gate_physical_summary = _('%s In Progress') % phys.name

            # 2. Lab Testing Status & Summary
            if not lab:
                po.dina_gate_lab_status = 'pending'
                po.dina_gate_lab_summary = _('No Lab Sample yet')
            else:
                # Read lab parameters for the summary
                lab_params = []
                for line in lab.line_ids.filtered(lambda l: l.kind == 'lab' and l.result_text):
                    lab_params.append(f"{line.name}: {line.result_text}{line.unit or ''}")
                param_str = f" [{', '.join(lab_params[:3])}]" if lab_params else ""

                has_failed_lines = any(l.result == 'fail' for l in lab.line_ids.filtered(lambda l: l.kind == 'lab'))
                if lab.state == 'done':
                    if not has_failed_lines:
                        po.dina_gate_lab_status = 'passed'
                        po.dina_gate_lab_summary = _('Certified (%s)%s') % (lab.name, param_str)
                    else:
                        po.dina_gate_lab_status = 'failed'
                        po.dina_gate_lab_summary = _('Non-conforming (%s)%s') % (lab.name, param_str)
                else:
                    po.dina_gate_lab_status = 'pending'
                    po.dina_gate_lab_summary = _('%s Testing In Progress%s') % (lab.name, param_str)

            # 3. Overall Gate Clearance Status
            if po.dina_gate_physical_status == 'passed' and po.dina_gate_lab_status == 'passed':
                po.dina_gate_clearance_status = 'cleared'
            elif po.dina_gate_physical_status == 'failed' or po.dina_gate_lab_status == 'failed':
                po.dina_gate_clearance_status = 'rejected'
            else:
                po.dina_gate_clearance_status = 'pending'

    @api.depends('dina_qc_needed', 'dina_physical_qc_id', 'dina_lab_qc_id', 'dina_fs_ids')
    def _compute_dina_qc_count(self):
        for po in self:
            if not po.dina_qc_needed:
                po.dina_qc_count = 0
                po.dina_qc_physical_count = 0
                po.dina_qc_lab_count = 0
                po.dina_qc_incoming_count = 0
                po.dina_fs_count = 0
                continue
            selected_qc = (po.dina_physical_qc_id | po.dina_lab_qc_id)
            po.dina_qc_physical_count = 1 if po.dina_physical_qc_id else 0
            po.dina_qc_lab_count = 1 if po.dina_lab_qc_id else 0
            po.dina_qc_count = len(selected_qc)
            po.dina_qc_incoming_count = po.dina_qc_count
            po.dina_fs_count = len(po.dina_fs_ids.filtered(lambda f: f.inspection_type == 'incoming'))

    @api.model_create_multi
    def create(self, vals_list):
        return super().create(vals_list)

    def write(self, vals):
        return super().write(vals)

    def button_confirm(self):
        """Confirm RFQ to Purchase Order without blocking on QC."""
        return super().button_confirm()

    def _dina_create_incoming_qc(self):
        """
        Create incoming physical and laboratory inspections for purchase order.
        Idempotent: checks for existing records before creating new ones.
        """
        Inspection = self.env['dina.qc.inspection']
        Tmpl = self.env['dina.qc.form.template']
        QcLine = self.env['dina.qc.line']
        LegacyTmpl = self.env['dina.qc.template.line']
        
        # Get templates with robust fallbacks
        physical_template = self.env.ref('dina_food_processing.tmpl_incoming_physical', raise_if_not_found=False)
        if not physical_template:
            physical_template = Tmpl.search([('inspection_type', 'in', ('incoming_physical', 'incoming'))], limit=1)
        lab_template = self.env.ref('dina_food_processing.tmpl_incoming_lab', raise_if_not_found=False)
        if not lab_template:
            lab_template = Tmpl.search([('inspection_type', '=', 'incoming_lab')], limit=1)
        
        for po in self:
            # Process each order line (product)
            for line in po.order_line:
                # Skip service products and lines with zero quantity
                if line.product_id.type == 'service' or line.product_qty <= 0:
                    continue
                
                # 1. Create Incoming Material Physical Inspection
                # Check if already exists (idempotency: match purchase_line_id or po + product)
                domain_phys = [
                    ('purchase_order_id', '=', po.id),
                    ('inspection_type', 'in', ('incoming_physical', 'incoming')),
                ]
                if line.id:
                    domain_phys.append(('purchase_line_id', '=', line.id))
                else:
                    domain_phys.append(('product_id', '=', line.product_id.id))
                existing_physical = Inspection.search(domain_phys, limit=1)
                if not existing_physical:
                    existing_physical = Inspection.search([
                        ('purchase_order_id', '=', po.id),
                        ('product_id', '=', line.product_id.id),
                        ('inspection_type', 'in', ('incoming_physical', 'incoming')),
                    ], limit=1)
                
                wh = po.picking_type_id.warehouse_id if po.picking_type_id else False
                loc_id = wh.lot_stock_id.id if wh and wh.lot_stock_id else False
                
                if not existing_physical:
                    physical_vals = {
                        'inspection_type': 'incoming_physical',
                        'purchase_order_id': po.id,
                        'purchase_line_id': line.id,
                        'partner_id': po.partner_id.id,
                        'warehouse_id': wh.id if wh else False,
                        'receiving_location_id': loc_id,
                        'storage_location_id': loc_id,
                        'product_id': line.product_id.id,
                        'product_grade': 'Standard',
                        'product_category': line.product_id.categ_id.name if line.product_id.categ_id else 'Standard',
                        'qty_received': line.product_qty,
                        'qty_inspection': line.product_qty,
                        'uom_id': line.product_uom.id,
                        'company_id': po.company_id.id,
                        'inspector_id': self.env.user.id,
                        'qc_inspector_id': self.env.user.id,
                        'receipt_date': fields.Datetime.now(),
                        'date': fields.Datetime.now(),
                        'intended_use': 'Production',
                        'sampling_plan': 'ISO 2859-1 / Dina Standard',
                        'sample_type': 'composite',
                        'sample_qty': 1.0,
                        'sample_date': fields.Datetime.now(),
                        'sampled_by_id': self.env.user.id,
                    }
                    if physical_template:
                        physical_vals['template_id'] = physical_template.id
                    line_vals = physical_template._line_vals() if physical_template else []
                    if not line_vals:
                        tlines = LegacyTmpl.search([
                            ('inspection_type', '=', 'incoming'),
                            ('section', 'in', ['document', 'vehicle', 'visual']),
                        ], order='section, sequence')
                        if tlines:
                            line_vals = [QcLine._line_vals_from_template(t) for t in tlines]
                    if line_vals:
                        physical_vals['line_ids'] = [(0, 0, v) for v in line_vals]
                    
                    existing_physical = Inspection.create(physical_vals)
                else:
                    existing_physical._ensure_template_lines()
                
                # 2. Create Incoming Material Laboratory Testing
                # Check if already exists (idempotency: match purchase_line_id or po + product)
                domain_lab = [
                    ('purchase_order_id', '=', po.id),
                    ('inspection_type', '=', 'incoming_lab'),
                ]
                if line.id:
                    domain_lab.append(('purchase_line_id', '=', line.id))
                else:
                    domain_lab.append(('product_id', '=', line.product_id.id))
                existing_lab = Inspection.search(domain_lab, limit=1)
                if not existing_lab:
                    existing_lab = Inspection.search([
                        ('purchase_order_id', '=', po.id),
                        ('product_id', '=', line.product_id.id),
                        ('inspection_type', '=', 'incoming_lab'),
                    ], limit=1)
                
                if not existing_lab:
                    lab_vals = {
                        'inspection_type': 'incoming_lab',
                        'parent_id': existing_physical.id if existing_physical else False,
                        'purchase_order_id': po.id,
                        'purchase_line_id': line.id,
                        'partner_id': po.partner_id.id,
                        'warehouse_id': wh.id if wh else False,
                        'product_id': line.product_id.id,
                        'product_grade': 'Standard',
                        'product_category': line.product_id.categ_id.name if line.product_id.categ_id else 'Standard',
                        'qty_received': line.product_qty,
                        'qty_inspection': line.product_qty,
                        'uom_id': line.product_uom.id,
                        'sample_uom_id': line.product_uom.id,
                        'company_id': po.company_id.id,
                        'inspector_id': self.env.user.id,
                        'qc_inspector_id': self.env.user.id,
                        'tested_by_id': self.env.user.id,
                        'tested_date': fields.Datetime.now(),
                        'sample_date': fields.Datetime.now(),
                        'sample_qty': 1.0,
                        'sample_type': 'composite',
                        'sampling_location': 'Receiving Area',
                        'retention_period': '3 months',
                        'lab_status': 'testing',
                        'date': fields.Datetime.now(),
                    }
                    if lab_template:
                        lab_vals['template_id'] = lab_template.id
                    line_vals = lab_template._line_vals() if lab_template else []
                    if not line_vals:
                        tlines = LegacyTmpl.search([
                            ('inspection_type', '=', 'incoming'),
                            ('section', '=', 'lab'),
                        ], order='sequence')
                        if tlines:
                            line_vals = [QcLine._line_vals_from_template(t) for t in tlines]
                    if line_vals:
                        lab_vals['line_ids'] = [(0, 0, v) for v in line_vals]
                    
                    existing_lab = Inspection.create(lab_vals)
                else:
                    existing_lab._ensure_template_lines()

                # 3. Create Incoming Raw Material Food Safety Inspection (Food Safety Department)
                domain_fs = [
                    ('purchase_order_id', '=', po.id),
                    ('inspection_type', '=', 'incoming'),
                    ('product_id', '=', line.product_id.id),
                ]
                existing_fs = self.env['dina.fs.inspection'].search(domain_fs, limit=1)
                if not existing_fs:
                    fs_check_type = self.env['dina.fs.check.type'].search([
                        ('code', '=', 'incoming'),
                        ('is_category', '=', False),
                    ], limit=1)
                    if not fs_check_type:
                        fs_check_type = self.env['dina.fs.check.type'].search([
                            ('category', '=', 'incoming'),
                            ('is_category', '=', False),
                        ], limit=1)
                    fs_vals = {
                        'inspection_type': 'incoming',
                        'purchase_order_id': po.id,
                        'partner_id': po.partner_id.id,
                        'product_id': line.product_id.id,
                        'qty_received': line.product_qty,
                        'uom_id': line.product_uom.id,
                        'warehouse_id': wh.id if wh else False,
                        'receiving_location_id': loc_id,
                        'company_id': po.company_id.id,
                        'inspector_id': self.env.user.id,
                    }
                    if fs_check_type:
                        fs_vals['check_type_id'] = fs_check_type.id
                    self.env['dina.fs.inspection'].create(fs_vals)
        
        return True

    def action_view_dina_fs(self):
        """Smart button action to view Food Safety incoming inspection."""
        self.ensure_one()
        if not self.dina_fs_ids:
            self._dina_create_incoming_qc()
        incoming_fs = self.dina_fs_ids.filtered(lambda f: f.inspection_type == 'incoming')
        if len(incoming_fs) == 1:
            return incoming_fs._open_form()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Incoming Raw Material Food Safety (%s)') % self.name,
            'res_model': 'dina.fs.inspection',
            'view_mode': 'list,form',
            'domain': [('purchase_order_id', '=', self.id), ('inspection_type', '=', 'incoming')],
            'context': {
                'default_purchase_order_id': self.id,
                'default_inspection_type': 'incoming',
                'default_partner_id': self.partner_id.id,
            },
        }

    def action_view_dina_qc(self):
        """Smart button action to view QC inspections."""
        self.ensure_one()
        # If no inspections exist yet, auto-generate them now
        if not self.dina_qc_ids:
            self._dina_create_incoming_qc()
        # Ensure template lines are loaded and repaired for all linked inspections
        self.dina_qc_ids._ensure_template_lines()

        # If there's an incoming physical inspection, open it directly using the redesigned view
        physical = self.dina_qc_ids.filtered(lambda i: i.inspection_type in ('incoming_physical', 'incoming'))[:1]
        if physical:
            form_view = self.env.ref('dina_food_processing.view_dina_qc_form_incoming_physical', raise_if_not_found=False)
            return {
                'type': 'ir.actions.act_window',
                'name': _('Incoming Material - Physical Inspection'),
                'res_model': 'dina.qc.inspection',
                'res_id': physical.id,
                'view_mode': 'form',
                'views': [(form_view.id, 'form')] if form_view else False,
                'target': 'current',
            }

        action = self.env['ir.actions.act_window']._for_xml_id('dina_food_processing.action_dina_qc_all')
        action['name'] = _('Incoming QC Inspections (%s)') % self.name
        action['domain'] = [('purchase_order_id', '=', self.id), ('inspection_type', 'in', ('incoming_physical', 'incoming', 'incoming_lab'))]
        context = {
            'default_purchase_order_id': self.id,
            'default_partner_id': self.partner_id.id,
            'default_warehouse_id': self.picking_type_id.warehouse_id.id if self.picking_type_id else False,
        }
        action['context'] = context

        inspections = self.dina_qc_ids.filtered(
            lambda i: i.inspection_type in ('incoming_physical', 'incoming', 'incoming_lab')
        )
        if len(inspections) == 1:
            form_view_xmlid = inspections._get_form_view_xmlid()
            form_view = self.env.ref(form_view_xmlid, raise_if_not_found=False)
            if form_view:
                action['views'] = [(form_view.id, 'form')]
                action['res_id'] = inspections.id
        else:
            list_view = self.env.ref('dina_food_processing.view_dina_qc_inspection_tree', raise_if_not_found=False)
            if list_view:
                action['views'] = [(list_view.id, 'list'), (False, 'form')]

        return action

    def action_view_dina_qc_lab(self):
        """Smart button to directly open Laboratory Testing."""
        self.ensure_one()
        if not self.dina_qc_ids.filtered(lambda i: i.inspection_type == 'incoming_lab'):
            self._dina_create_incoming_qc()
        lab_inspections = self.dina_qc_ids.filtered(lambda i: i.inspection_type == 'incoming_lab')
        lab_inspections._ensure_template_lines()
        action = self.env['ir.actions.act_window']._for_xml_id('dina_food_processing.action_dina_qc_incoming_lab')
        action['name'] = _('Laboratory Testing (%s)') % self.name
        action['domain'] = [('purchase_order_id', '=', self.id), ('inspection_type', '=', 'incoming_lab')]
        if len(lab_inspections) == 1:
            form_view = self.env.ref('dina_food_processing.view_dina_qc_form_incoming_lab', raise_if_not_found=False)
            if form_view:
                action['views'] = [(form_view.id, 'form')]
                action['res_id'] = lab_inspections.id
        return action


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    dina_qc_ids = fields.One2many('dina.qc.inspection', 'purchase_line_id', string='QC Inspections')
    dina_qc_count = fields.Integer(compute='_compute_dina_qc_ids', string='QC Count')

    @api.depends('dina_qc_ids')
    def _compute_dina_qc_ids(self):
        for line in self:
            line.dina_qc_count = len(line.dina_qc_ids)

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.order_id._dina_create_incoming_qc()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if any(k in vals for k in ('product_id', 'product_qty')):
            self.order_id._dina_create_incoming_qc()
        return res
