# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

SHIFT = [('morning', 'Morning'), ('afternoon', 'Afternoon'), ('night', 'Night')]
RESULT = [('pass', 'Pass'), ('fail', 'Fail'), ('na', 'N/A')]
DEFAULT_INCOMING_FS_LINES = [
    ('Packaging & Bagging Integrity', 'Bags/containers clean, intact, sound, properly stitched, no tear or spillage', 'Every Delivery / Batch'),
    ('Infestation & Insect Activity', 'Free from live or dead weevils, beetles, larvae, moths, webbing or insect frass', 'Every Delivery / Batch'),
    ('Rodent & Bird Evidence', 'No rodent droppings, urine stains, hairs, or bird droppings/feathers', 'Every Delivery / Batch'),
    ('Foreign Matter / Extraneous Material', 'Free from glass, metal fragments, plastic, wood, stones, soil, or animal matter', 'Every Delivery / Batch'),
    ('Moisture, Mold & Caking', 'No dampness, wet spots, mold growth, discoloration, or lumping/caking', 'Every Delivery / Batch'),
    ('Organoleptic & Odor Evaluation', 'Characteristic fresh grain odor; strictly free from sour, musty, chemical or fuel odors', 'Every Delivery / Batch'),
    ('Transport Vehicle Hygiene', 'Cargo hold clean, dry, odor-free, weatherproof tarpaulin, no chemical or toxic residues', 'Every Delivery / Batch'),
    ('Documentation & CoA Verification', 'Delivery note, Certificate of Analysis (CoA), non-GMO declaration, batch lot match', 'Every Delivery / Batch'),
]

DEFAULT_TRANSPORT_FS_LINES = [
    ('Vehicle Cleanliness', 'Vehicle interior clean, dry and free from contamination.', 'Each dispatch'),
    ('Vehicle Suitability', 'Vehicle suitable for food-grade transport (covered, clean, no hazardous materials).', 'Each dispatch'),
    ('Previous Load Check', 'No risk of cross-contamination from previous cargo.', 'Each dispatch'),
    ('Loading Area Hygiene', 'Loading area clean and free from contamination.', 'Each dispatch'),
    ('Product Packaging Condition', 'Packaging intact, clean, properly sealed and labeled.', 'Each dispatch'),
    ('Correct Product & Quantity', 'Product and quantity match the dispatch document.', 'Each dispatch'),
    ('Label & Coding Verification', 'Correct product name, batch/lot number, production date and expiry date.', 'Each dispatch'),
    ('Segregation of Loads', 'Food products separated from non-food and chemical/hazardous materials.', 'Each dispatch'),
    ('Temperature Control (if applicable)', 'Required temperature maintained (e.g. refrigerated products).', 'Each dispatch'),
    ('Loading Procedure', 'Loading done in a hygienic manner to prevent damage and contamination.', 'Each dispatch'),
    ('Securing of Load', 'Load properly arranged and secured to prevent movement and damage.', 'Each dispatch'),
    ('Dispatch Documentation', 'Delivery note, product specification, and traceability documents available.', 'Each dispatch'),
    ('Traceability Record', 'Batch/lot recorded in the system for full traceability.', 'Each dispatch'),
    ('Recall Readiness', 'Product can be traced and recalled if required (system indicates complete information).', 'Each dispatch'),
    ('Overall Transport & Loading Compliance', 'No observed condition that may compromise food safety during transport.', 'Each dispatch'),
]


class DinaFsCheckType(models.Model):
    _name = 'dina.fs.check.type'
    _description = 'DINA Food Safety Check Type'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    code = fields.Char(index=True)
    category = fields.Selection([
        ('gmp', 'GMP'),
        ('pest', 'Pest Control'),
        ('physical', 'Physical Hazard Control'),
        ('chemical', 'Chemical Control'),
        ('incoming', 'Incoming Raw Material'),
        ('process', 'Process & Environmental'),
        ('transport', 'Transport, Loading, Traceability & Recall'),
    ], required=True)
    is_category = fields.Boolean(string='Category Tile')
    parent_id = fields.Many2one('dina.fs.check.type')
    icon = fields.Char(default='fa-check-square-o')
    sequence = fields.Integer(default=10)
    template_line_ids = fields.One2many('dina.fs.template.line', 'check_type_id')
    company_id = fields.Many2one('res.company')
    active = fields.Boolean(default=True)
    menu_name = fields.Char(string='Menu Name', compute='_compute_menu_and_section', store=True, readonly=False)
    section_name = fields.Char(string='Section Header', compute='_compute_menu_and_section', store=True, readonly=False)
    module_type = fields.Selection([('fs', 'Food Safety'), ('qc', 'Quality Control')], string='Module', default='fs')
    item_count = fields.Integer(string='Items Count', compute='_compute_item_count')

    @api.depends('template_line_ids')
    def _compute_item_count(self):
        for rec in self:
            rec.item_count = len(rec.template_line_ids)

    @api.depends('name', 'category', 'code')
    def _compute_menu_and_section(self):
        SECTION_DEFAULTS = {
            'transport': ('Transport, Traceability & Recall', 'B. Transport & Loading Checklist'),
            'incoming': ('Incoming Raw Material Food Safety', 'B. Checklist – Incoming Raw Material Food Safety'),
            'process': ('Process & Environmental Monitoring', 'B. Process & Environmental Checklist'),
        }
        for rec in self:
            if rec.category in SECTION_DEFAULTS:
                menu, sec = SECTION_DEFAULTS[rec.category]
            elif rec.category == 'gmp':
                menu = 'GMP, Hygiene & Sanitation'
                sec = f"B. Checklist – {rec.name}" if rec.name else 'B. Checklist Inspection Items'
            elif rec.category in ('pest', 'physical', 'chemical'):
                menu = 'Pest, Physical & Chemical Control'
                sec = f"B. Checklist – {rec.name}" if rec.name else 'B. Checklist Inspection Items'
            else:
                menu = rec.name or 'Checklist'
                sec = 'Checklist Section'
            if not rec.menu_name:
                rec.menu_name = menu
            if not rec.section_name:
                rec.section_name = sec

    def init(self):
        super().init()
        try:
            records = self.search([])
            records._compute_menu_and_section()
        except Exception:
            pass


class DinaFsTemplateLine(models.Model):
    _name = 'dina.fs.template.line'
    _description = 'DINA Food Safety Checklist Template'
    _order = 'sequence, id'

    check_type_id = fields.Many2one('dina.fs.check.type', required=True, ondelete='cascade', string='Template / Check Type')
    menu_name = fields.Char(related='check_type_id.menu_name', string='Menu', store=True, readonly=False)
    section_name = fields.Char(related='check_type_id.section_name', string='Section', store=True, readonly=False)
    category = fields.Selection(related='check_type_id.category', string='Category', store=True)
    sequence = fields.Integer(default=10, string='#')
    name = fields.Char(required=True, string='Checklist Item')
    requirement = fields.Char(string='Requirement / Standard')
    frequency = fields.Char(string='Frequency')
    active = fields.Boolean(default=True, string='Active')


class DinaFsInspectionLine(models.Model):
    _name = 'dina.fs.inspection.line'
    _description = 'DINA Food Safety Checklist Line'
    _order = 'sequence, id'

    inspection_id = fields.Many2one('dina.fs.inspection', required=True, ondelete='cascade')
    inspection_datetime = fields.Datetime(related='inspection_id.inspection_datetime', string='Date', readonly=False, store=True)
    check_type_id = fields.Many2one('dina.fs.check.type', string='Check Type', index=True)
    check_category_id = fields.Many2one('dina.fs.check.type', related='check_type_id.parent_id', string='Check Category', store=True, readonly=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    requirement = fields.Char()
    frequency = fields.Char()
    result = fields.Selection(RESULT, string='Result')
    remarks = fields.Char()
    area = fields.Char(string='Area / Location')
    equipment_id = fields.Many2one('maintenance.equipment', string='Equipment / Machine')
    checked_by_id = fields.Many2one('res.users', string='Checked By')
    verified_by_id = fields.Many2one('res.users', string='Verified By')
    immediate_action = fields.Char()
    corrective_action = fields.Char()
    responsible_id = fields.Many2one('res.users', string='Responsible Person')
    due_date = fields.Date()
    nc_status = fields.Selection([
        ('not_started', 'Not Started'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
    ], string='Status', default='not_started')

    def _vals_from_template(self, template):
        return {
            'sequence': template.sequence,
            'name': template.name,
            'requirement': template.requirement,
            'frequency': template.frequency,
            'check_type_id': template.check_type_id.id if template.check_type_id else False,
        }


class DinaFsInspection(models.Model):
    _name = 'dina.fs.inspection'
    _description = 'DINA Food Safety Inspection'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'inspection_datetime desc, id desc'

    gmp_frequency = fields.Selection([
        ('daily', 'Daily'),
        ('weekly', 'Weekly'),
        ('monthly', 'Monthly'),
    ], string='Schedule Frequency', default='daily', tracking=True)

    name = fields.Char(default='New', copy=False, readonly=True)
    inspection_type = fields.Selection([
        ('gmp', 'GMP, Hygiene & Sanitation'),
        ('pest', 'Pest, Physical & Chemical'),
        ('incoming', 'Incoming Raw Material'),
        ('process', 'Process & Environmental'),
        ('transport', 'Transport, Traceability & Recall'),
    ], required=True, default='gmp')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Submitted'),
    ], default='draft', tracking=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    inspection_datetime = fields.Datetime(default=fields.Datetime.now, required=True)
    date = fields.Datetime(related='inspection_datetime', store=True, string='Date')
    warehouse_id = fields.Many2one('stock.warehouse', string='Factory / Facility')
    area_id = fields.Many2one('dina.lookup', string='Area / Department', domain=[('kind', '=', 'area')])
    line_id = fields.Many2one('dina.production.line', string='Production Line')
    shift = fields.Selection(SHIFT)
    inspector_id = fields.Many2one('res.users', string='Inspector / Checked By', default=lambda self: self.env.user)
    check_category_id = fields.Many2one(
        'dina.fs.check.type', string='Check Category',
        domain=[('is_category', '=', True)])
    check_type_id = fields.Many2one('dina.fs.check.type', string='Check Type')
    product_id = fields.Many2one('product.product', string='Product / Material')
    partner_id = fields.Many2one('res.partner', string='Supplier')
    picking_id = fields.Many2one('stock.picking', string='Receipt / Transfer')
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order')
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order', index=True, ondelete='set null')
    sale_order_id = fields.Many2one('sale.order', string='Sales Order', index=True, ondelete='set null')
    sale_id = fields.Many2one('sale.order', related='sale_order_id', readonly=False, string='Sales Order (Short)')
    lot_id = fields.Many2one('stock.lot', string='Batch / Lot')
    delivery_no = fields.Char(string='Delivery / Lot No.')
    vehicle_no = fields.Char(string='Vehicle / Truck No.')
    driver = fields.Char(string='Transporter / Driver')
    destination = fields.Char()
    qty_received = fields.Float(string='Quantity Received')
    uom_id = fields.Many2one('uom.uom', string='Unit')
    receiving_location_id = fields.Many2one('stock.location', string='Receiving Area')
    dispatch_date = fields.Date(string='Dispatch / Loading Date')
    decision = fields.Selection([
        ('accept', 'Accept'),
        ('hold', 'Hold'),
        ('reject', 'Reject'),
    ], string='Disposition / Overall Result', tracking=True)
    decision_reason = fields.Char(string='Reason for Hold / Reject', size=300)
    verifier_id = fields.Many2one('res.users', string='Verified By')
    verification_datetime = fields.Datetime()
    remarks = fields.Text(string='Additional Remarks')
    hold_production = fields.Boolean(string='Hold production')

    # Multi-Round Re-Inspection Logic
    parent_id = fields.Many2one('dina.fs.inspection', string='Original Inspection', index=True, ondelete='set null')
    child_ids = fields.One2many('dina.fs.inspection', 'parent_id', string='Re-Inspections')
    reinspection_count = fields.Integer(compute='_compute_reinspection_count', string='Re-Inspection Count')
    round_number = fields.Integer(string='Inspection Round', default=1, readonly=True)
    has_unresolved_fails = fields.Boolean(compute='_compute_has_unresolved_fails', string='Has Unresolved Failures')

    line_ids = fields.One2many('dina.fs.inspection.line', 'inspection_id')
    fail_line_ids = fields.One2many(
        'dina.fs.inspection.line', 'inspection_id',
        domain=[('result', '=', 'fail')], string='Non-Conformities')

    @api.depends('child_ids')
    def _compute_reinspection_count(self):
        for rec in self:
            rec.reinspection_count = len(rec.child_ids)

    @api.depends('fail_line_ids', 'child_ids.state', 'child_ids.fail_line_ids')
    def _compute_has_unresolved_fails(self):
        for rec in self:
            if not rec.fail_line_ids:
                rec.has_unresolved_fails = False
            else:
                # If there are child re-inspections that passed with no fails, it's resolved
                last_child = rec.child_ids.sorted(lambda c: c.id, reverse=True)[:1]
                if last_child and last_child.state == 'done' and not last_child.fail_line_ids:
                    rec.has_unresolved_fails = False
                else:
                    rec.has_unresolved_fails = True

    def action_trigger_reinspection(self):
        """Creates a linked child re-inspection round for any failed checks."""
        self.ensure_one()
        new_round = (self.round_number or 1) + 1
        
        # Build copy lines: copy failed lines or all lines based on context
        new_lines = []
        for line in self.line_ids:
            new_lines.append((0, 0, {
                'sequence': line.sequence,
                'name': line.name,
                'requirement': line.requirement,
                'frequency': line.frequency,
                'check_type_id': line.check_type_id.id if line.check_type_id else False,
                'area': line.area,
                'equipment_id': line.equipment_id.id if line.equipment_id else False,
                'result': False, # Reset result so auditor must re-test
                'remarks': _('Re-inspection Round %d (Previous: %s)') % (new_round, line.result or 'None'),
            }))

        vals = {
            'inspection_type': self.inspection_type,
            'parent_id': self.id,
            'round_number': new_round,
            'production_id': self.production_id.id if self.production_id else False,
            'line_id': self.line_id.id if self.line_id else False,
            'warehouse_id': self.warehouse_id.id if self.warehouse_id else False,
            'area_id': self.area_id.id if self.area_id else False,
            'shift': self.shift,
            'product_id': self.product_id.id if self.product_id else False,
            'lot_id': self.lot_id.id if self.lot_id else False,
            'picking_id': self.picking_id.id if self.picking_id else False,
            'inspector_id': self.env.user.id,
            'inspection_datetime': fields.Datetime.now(),
            'state': 'draft',
            'line_ids': new_lines,
        }
        child = self.create(vals)
        self.message_post(body=_("Re-inspection Round %d initiated: %s") % (new_round, child.name))

        # Open the child re-inspection in its specific redesigned view
        view_mapping = {
            'gmp': 'dina_food_processing.view_dina_fs_gmp_dashboard_form_redesigned',
            'pest': 'dina_food_processing.view_dina_fs_pest_dashboard_form_redesigned',
            'process': 'dina_food_processing.view_dina_fs_process_form_redesigned',
            'incoming': 'dina_food_processing.view_dina_fs_incoming_form_redesigned',
            'transport': 'dina_food_processing.view_dina_fs_transport_form_redesigned',
        }
        xml_id = view_mapping.get(self.inspection_type)
        view = self.env.ref(xml_id, raise_if_not_found=False) if xml_id else False

        return {
            'type': 'ir.actions.act_window',
            'name': _('Re-Inspection Round %d (%s)') % (new_round, self.name),
            'res_model': 'dina.fs.inspection',
            'res_id': child.id,
            'view_mode': 'form',
            'views': [(view.id, 'form')] if view else False,
            'target': 'current',
        }

    def _open_form(self):
        """Open the specific redesigned form view for this food safety inspection type."""
        self.ensure_one()
        view_mapping = {
            'gmp': 'dina_food_processing.view_dina_fs_gmp_dashboard_form_redesigned',
            'pest': 'dina_food_processing.view_dina_fs_pest_dashboard_form_redesigned',
            'process': 'dina_food_processing.view_dina_fs_process_form_redesigned',
            'incoming': 'dina_food_processing.view_dina_fs_incoming_form_redesigned',
            'transport': 'dina_food_processing.view_dina_fs_transport_form_redesigned',
        }
        xml_id = view_mapping.get(self.inspection_type)
        view = self.env.ref(xml_id, raise_if_not_found=False) if xml_id else False
        return {
            'type': 'ir.actions.act_window',
            'name': _('Food Safety: %s') % (self.name or ''),
            'res_model': 'dina.fs.inspection',
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(view.id, 'form')] if view else False,
            'target': 'current',
        }

    def action_view_reinspections(self):
        """Smart button action to view all re-inspection rounds."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Re-Inspection Rounds (%s)') % self.name,
            'res_model': 'dina.fs.inspection',
            'view_mode': 'list,form',
            'domain': ['|', ('id', '=', self.id), ('parent_id', '=', self.id)],
            'context': {'default_parent_id': self.id},
        }

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        inspection_type = res.get('inspection_type') or self.env.context.get('default_inspection_type')
        if inspection_type:
            res['inspection_type'] = inspection_type

        check_type = False
        if inspection_type in ('incoming', 'process', 'transport'):
            check_type = self.env['dina.fs.check.type'].search([
                ('code', '=', inspection_type),
                ('is_category', '=', False),
            ], limit=1)
            if not check_type:
                check_type = self.env['dina.fs.check.type'].search([
                    ('category', '=', inspection_type),
                    ('is_category', '=', False),
                ], limit=1)
        elif inspection_type == 'gmp':
            # Full GMP Audit: Load all template lines from all active GMP check types
            gmp_types = self.env['dina.fs.check.type'].search([
                ('category', '=', 'gmp'),
                ('is_category', '=', False),
            ], order='sequence, id')
            lines = []
            seq = 10
            for ct in gmp_types:
                for tmpl in ct.template_line_ids.filtered(lambda l: l.active):
                    vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                    vals['check_type_id'] = ct.id
                    vals['sequence'] = seq
                    seq += 10
                    lines.append((0, 0, vals))
            if lines and not res.get('line_ids'):
                res['line_ids'] = lines
        elif inspection_type == 'pest':
            # Full Pest, Physical & Chemical Audit: Load all template lines from all active check types
            pest_types = self.env['dina.fs.check.type'].search([
                ('category', 'in', ('pest', 'physical', 'chemical')),
                ('is_category', '=', False),
            ], order='sequence, id')
            lines = []
            seq = 10
            for ct in pest_types:
                for tmpl in ct.template_line_ids.filtered(lambda l: l.active):
                    vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                    vals['check_type_id'] = ct.id
                    vals['sequence'] = seq
                    seq += 10
                    lines.append((0, 0, vals))
            if lines and not res.get('line_ids'):
                res['line_ids'] = lines

        if check_type:
            res.setdefault('check_type_id', check_type.id)
            if check_type.parent_id:
                res.setdefault('check_category_id', check_type.parent_id.id)
            if check_type.template_line_ids and not res.get('line_ids'):
                res['line_ids'] = [
                    (0, 0, self.env['dina.fs.inspection.line']._vals_from_template(line))
                    for line in check_type.template_line_ids.filtered(lambda l: l.active)
                ]
        elif inspection_type == 'incoming' and not res.get('line_ids'):
            lines = []
            seq = 10
            for name, req, freq in DEFAULT_INCOMING_FS_LINES:
                lines.append((0, 0, {
                    'sequence': seq,
                    'name': name,
                    'requirement': req,
                    'frequency': freq,
                }))
                seq += 10
            res['line_ids'] = lines
        elif inspection_type == 'transport' and not res.get('line_ids'):
            lines = []
            seq = 10
            for name, req, freq in DEFAULT_TRANSPORT_FS_LINES:
                lines.append((0, 0, {
                    'sequence': seq,
                    'name': name,
                    'requirement': req,
                    'frequency': freq,
                }))
                seq += 10
            res['line_ids'] = lines

        # Auto-fetch batch / lot and other production details if production_id is present
        production_id = res.get('production_id') or self.env.context.get('default_production_id')
        if production_id:
            mo = self.env['mrp.production'].browse(production_id)
            if mo.exists():
                if not res.get('product_id') and mo.product_id:
                    res['product_id'] = mo.product_id.id
                if not res.get('line_id') and mo.dina_line_id:
                    res['line_id'] = mo.dina_line_id.id
                if not res.get('shift') and mo.dina_shift:
                    res['shift'] = mo.dina_shift
                if not res.get('warehouse_id') and mo.picking_type_id and mo.picking_type_id.warehouse_id:
                    res['warehouse_id'] = mo.picking_type_id.warehouse_id.id
                if not res.get('lot_id'):
                    lot = self._find_mo_lot(mo)
                    if lot:
                        res['lot_id'] = lot.id

        # Auto-fetch batch / lot and shift for Transport, Traceability & Recall or Sales Order
        sale_order_id = res.get('sale_order_id') or self.env.context.get('default_sale_order_id')
        if sale_order_id:
            so = self.env['sale.order'].browse(sale_order_id)
            if so.exists():
                lines_with_lot = so.order_line.filtered(lambda l: l.lot_id)
                if lines_with_lot:
                    first_line = lines_with_lot[:1]
                    res.setdefault('product_id', first_line.product_id.id)
                    res.setdefault('lot_id', first_line.lot_id.id)
                    shift = self._find_lot_production_shift(first_line.lot_id)
                    if shift:
                        res.setdefault('shift', shift)
                elif so.order_line:
                    non_service = so.order_line.filtered(lambda l: l.product_id.type != 'service')
                    first_line = non_service[:1] or so.order_line[:1]
                    res.setdefault('product_id', first_line.product_id.id)
                    # Find latest lot for this product
                    lot = self.env['stock.lot'].search([
                        ('product_id', '=', first_line.product_id.id),
                        ('dina_qc_status', 'in', ('released', 'accepted', 'none')),
                    ], order='id desc', limit=1)
                    if lot:
                        res.setdefault('lot_id', lot.id)
                        shift = self._find_lot_production_shift(lot)
                        if shift:
                            res.setdefault('shift', shift)

        # Standalone transport inspection auto-fetch lot and shift
        if inspection_type == 'transport' and not res.get('lot_id'):
            prod_id = res.get('product_id') or self.env.context.get('default_product_id')
            lot = False
            if prod_id:
                lot = self.env['stock.lot'].search([
                    ('product_id', '=', prod_id),
                    ('dina_qc_status', 'in', ('released', 'accepted', 'none')),
                ], order='id desc', limit=1)
            if not lot:
                lot = self.env['stock.lot'].search([
                    ('dina_qc_status', 'in', ('released', 'accepted', 'none')),
                ], order='id desc', limit=1)
            if lot:
                res['lot_id'] = lot.id
                if not res.get('product_id') and lot.product_id:
                    res['product_id'] = lot.product_id.id
                shift = self._find_lot_production_shift(lot)
                if shift and not res.get('shift'):
                    res['shift'] = shift

        # Standalone process inspection auto-fetch lot and shift
        if inspection_type == 'process' and not res.get('lot_id'):
            if not res.get('production_id'):
                mo = self.env['mrp.production'].search([
                    ('state', 'in', ('progress', 'to_close', 'confirmed')),
                ], order='id desc', limit=1)
                if mo:
                    res.setdefault('production_id', mo.id)
                    if not res.get('product_id') and mo.product_id:
                        res['product_id'] = mo.product_id.id
                    lot = self._find_mo_lot(mo)
                    if lot and not res.get('lot_id'):
                        res['lot_id'] = lot.id
                    if mo.dina_shift and not res.get('shift'):
                        res['shift'] = mo.dina_shift

        # If lot_id is present or selected but shift is still empty, look up shift from production of that lot
        lot_id = res.get('lot_id') or self.env.context.get('default_lot_id')
        if lot_id and not res.get('shift'):
            lot_rec = self.env['stock.lot'].browse(lot_id)
            if lot_rec.exists():
                shift = self._find_lot_production_shift(lot_rec)
                if shift:
                    res['shift'] = shift
        return res

    @api.model
    def _find_lot_production_shift(self, lot):
        """Find the production shift during which this lot was produced."""
        if not lot:
            return False
        # 1. Look up manufacturing order where this lot was produced
        mo = self.env['mrp.production'].search([
            '|', ('lot_producing_id', '=', lot.id),
                 ('move_finished_ids.move_line_ids.lot_id', '=', lot.id)
        ], order='id desc', limit=1)
        if mo and mo.dina_shift:
            return mo.dina_shift
        
        # 2. Look up QC inspection recorded for this lot with a shift
        qc = self.env['dina.qc.inspection'].search([
            ('lot_id', '=', lot.id),
            ('shift', '!=', False)
        ], order='id desc', limit=1)
        if qc and qc.shift:
            return qc.shift

        # 3. Look up another food safety inspection for this lot with a shift
        fs = self.search([
            ('lot_id', '=', lot.id),
            ('shift', '!=', False)
        ], order='id desc', limit=1)
        if fs and fs.shift:
            return fs.shift

        return False

    @api.model
    def _find_mo_lot(self, mo):
        """Helper to find the active finished batch / lot for a manufacturing order."""
        if not mo:
            return False
        # 1. Direct lot_producing_id
        if mo.lot_producing_id:
            return mo.lot_producing_id
        # 2. Finished moves with lot
        for move in mo.move_finished_ids:
            lot = move.move_line_ids.lot_id[:1]
            if lot:
                return lot
        # 3. Search stock.lot by dina_batch_no
        if hasattr(mo, 'dina_batch_no') and mo.dina_batch_no:
            domain = [('name', '=', mo.dina_batch_no)]
            if mo.product_id:
                domain.append(('product_id', '=', mo.product_id.id))
            lot = self.env['stock.lot'].search(domain, limit=1)
            if lot:
                return lot
        # 4. Search stock.lot by MO name
        if mo.product_id and mo.name:
            lot = self.env['stock.lot'].search([
                ('product_id', '=', mo.product_id.id),
                ('name', '=', mo.name),
            ], limit=1)
            if lot:
                return lot
        return False

    def _ensure_template_lines(self):
        for rec in self:
            # Deduplicate any duplicate lines already present
            if rec.line_ids:
                seen_names = set()
                dups = self.env['dina.fs.inspection.line']
                for line in rec.line_ids:
                    key = (line.name or '').strip().lower()
                    if key and key in seen_names:
                        dups |= line
                    elif key:
                        seen_names.add(key)
                if dups:
                    dups.unlink()

            if not rec.line_ids:
                if rec.inspection_type == 'gmp':
                    gmp_types = self.env['dina.fs.check.type'].search([
                        ('category', '=', 'gmp'),
                        ('is_category', '=', False),
                    ], order='sequence, id')
                    lines = []
                    seq = 10
                    for ct in gmp_types:
                        for tmpl in ct.template_line_ids.filtered(lambda l: l.active):
                            vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                            vals['check_type_id'] = ct.id
                            vals['sequence'] = seq
                            seq += 10
                            lines.append((0, 0, vals))
                    if lines:
                        rec.write({'line_ids': lines})
                elif rec.inspection_type == 'pest':
                    pest_types = self.env['dina.fs.check.type'].search([
                        ('category', 'in', ('pest', 'physical', 'chemical')),
                        ('is_category', '=', False),
                    ], order='sequence, id')
                    lines = []
                    seq = 10
                    for ct in pest_types:
                        for tmpl in ct.template_line_ids.filtered(lambda l: l.active):
                            vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                            vals['check_type_id'] = ct.id
                            vals['sequence'] = seq
                            seq += 10
                            lines.append((0, 0, vals))
                    if lines:
                        rec.write({'line_ids': lines})
                elif rec.inspection_type in ('incoming', 'process', 'transport') or rec.check_type_id:
                    check_type = rec.check_type_id
                    if not check_type and rec.inspection_type in ('incoming', 'process', 'transport'):
                        check_type = self.env['dina.fs.check.type'].search([
                            ('code', '=', rec.inspection_type),
                            ('is_category', '=', False),
                        ], limit=1)
                        if not check_type:
                            check_type = self.env['dina.fs.check.type'].search([
                                ('category', '=', rec.inspection_type),
                                ('is_category', '=', False),
                            ], limit=1)
                        if check_type:
                            rec.check_type_id = check_type.id
                    if check_type and check_type.template_line_ids and not rec.line_ids:
                        lines = [
                            (0, 0, self.env['dina.fs.inspection.line']._vals_from_template(line))
                            for line in check_type.template_line_ids.filtered(lambda l: l.active)
                        ]
                        rec.write({'line_ids': lines})
                    elif rec.inspection_type == 'incoming' and not rec.line_ids:
                        # Auto-seed standard Incoming Raw Material Food Safety checklist items
                        lines = []
                        seq = 10
                        for name, req, freq in DEFAULT_INCOMING_FS_LINES:
                            lines.append((0, 0, {
                                'sequence': seq,
                                'name': name,
                                'requirement': req,
                                'frequency': freq,
                                'check_type_id': check_type.id if check_type else False,
                            }))
                            seq += 10
                        rec.write({'line_ids': lines})
                    elif rec.inspection_type == 'transport' and not rec.line_ids:
                        # Auto-seed standard Transport & Recall Food Safety checklist items
                        lines = []
                        seq = 10
                        for name, req, freq in DEFAULT_TRANSPORT_FS_LINES:
                            lines.append((0, 0, {
                                'sequence': seq,
                                'name': name,
                                'requirement': req,
                                'frequency': freq,
                                'check_type_id': check_type.id if check_type else False,
                            }))
                            seq += 10
                        rec.write({'line_ids': lines})

    def read(self, *args, **kwargs):
        if not self.env.context.get('_dina_fs_in_read'):
            try:
                ctx = dict(self.env.context, _dina_fs_in_read=True)
                for rec in self.with_context(ctx):
                    if not rec.line_ids and rec.state == 'draft':
                        rec._ensure_template_lines()
                self.with_context(ctx)._ensure_sequence_name()
            except Exception:
                pass
        return super().read(*args, **kwargs)

    @api.onchange('check_type_id')
    def _onchange_check_type_id(self):
        if self.inspection_type == 'gmp':
            if not self.check_type_id:
                # Reload all active GMP check types (Full GMP Audit)
                gmp_types = self.env['dina.fs.check.type'].search([
                    ('category', '=', 'gmp'),
                    ('is_category', '=', False),
                ], order='sequence, id')
                lines = []
                seq = 10
                for ct in gmp_types:
                    for tmpl in ct.template_line_ids.filtered(lambda l: l.active):
                        vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                        vals['check_type_id'] = ct.id
                        vals['sequence'] = seq
                        seq += 10
                        lines.append((0, 0, vals))
                self.line_ids = [(5, 0, 0)] + lines
            elif self.check_type_id.template_line_ids:
                lines = []
                for tmpl in self.check_type_id.template_line_ids.filtered(lambda l: l.active):
                    vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                    vals['check_type_id'] = self.check_type_id.id
                    lines.append((0, 0, vals))
                self.line_ids = [(5, 0, 0)] + lines
            return

        if self.inspection_type == 'pest':
            if not self.check_type_id:
                if self.check_category_id:
                    self._onchange_check_category_id()
                    return
                # Reload all active Pest, Physical & Chemical check types (Full Audit)
                pest_types = self.env['dina.fs.check.type'].search([
                    ('category', 'in', ('pest', 'physical', 'chemical')),
                    ('is_category', '=', False),
                ], order='sequence, id')
                lines = []
                seq = 10
                for ct in pest_types:
                    for tmpl in ct.template_line_ids.filtered(lambda l: l.active):
                        vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                        vals['check_type_id'] = ct.id
                        vals['sequence'] = seq
                        seq += 10
                        lines.append((0, 0, vals))
                self.line_ids = [(5, 0, 0)] + lines
            elif self.check_type_id.template_line_ids:
                if self.check_type_id.parent_id:
                    self.check_category_id = self.check_type_id.parent_id
                lines = []
                for tmpl in self.check_type_id.template_line_ids.filtered(lambda l: l.active):
                    vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                    vals['check_type_id'] = self.check_type_id.id
                    lines.append((0, 0, vals))
                self.line_ids = [(5, 0, 0)] + lines
            return

        if not self.check_type_id:
            return
        if self.check_type_id.parent_id:
            self.check_category_id = self.check_type_id.parent_id
        if self.check_type_id.template_line_ids:
            self.line_ids = [(5, 0, 0)] + [
                (0, 0, self.env['dina.fs.inspection.line']._vals_from_template(line))
                for line in self.check_type_id.template_line_ids.filtered(lambda l: l.active)
            ]

    @api.onchange('check_category_id')
    def _onchange_check_category_id(self):
        if self.inspection_type == 'pest':
            if not self.check_category_id:
                self.check_type_id = False
                self._onchange_check_type_id()
            else:
                child_types = self.env['dina.fs.check.type'].search([
                    ('parent_id', '=', self.check_category_id.id),
                    ('is_category', '=', False),
                ], order='sequence, id')
                lines = []
                seq = 10
                for ct in child_types:
                    for tmpl in ct.template_line_ids.filtered(lambda l: l.active):
                        vals = self.env['dina.fs.inspection.line']._vals_from_template(tmpl)
                        vals['check_type_id'] = ct.id
                        vals['sequence'] = seq
                        seq += 10
                        lines.append((0, 0, vals))
                self.line_ids = [(5, 0, 0)] + lines
            return

        if self.check_category_id:
            if not self.check_type_id or self.check_type_id.parent_id != self.check_category_id:
                first_child = self.env['dina.fs.check.type'].search([
                    ('parent_id', '=', self.check_category_id.id),
                    ('is_category', '=', False)
                ], order='sequence, id', limit=1)
                if first_child:
                    self.check_type_id = first_child
                    self._onchange_check_type_id()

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

    @api.onchange('production_id')
    def _onchange_production_id(self):
        mo = self.production_id
        if not mo:
            return
        if mo.product_id:
            self.product_id = mo.product_id
        if mo.dina_line_id:
            self.line_id = mo.dina_line_id
        if mo.dina_shift:
            self.shift = mo.dina_shift
        lot = self._find_mo_lot(mo)
        if lot:
            self.lot_id = lot
        if mo.picking_type_id and mo.picking_type_id.warehouse_id:
            self.warehouse_id = mo.picking_type_id.warehouse_id

    @api.onchange('product_id')
    def _onchange_product_id(self):
        """When product is changed, auto-fetch matching produced lot and its shift."""
        if not self.product_id:
            return
        # If in transport or process inspection, search for latest released or produced lot
        if not self.lot_id or self.lot_id.product_id != self.product_id:
            lot = self.env['stock.lot'].search([
                ('product_id', '=', self.product_id.id),
                ('dina_qc_status', 'in', ('released', 'accepted', 'none')),
            ], order='id desc', limit=1)
            if lot:
                self.lot_id = lot
                shift = self._find_lot_production_shift(lot)
                if shift:
                    self.shift = shift

    @api.onchange('lot_id')
    def _onchange_lot_id(self):
        """When Batch / Lot is chosen or changed, auto-fetch the Shift it was produced in and its product."""
        if not self.lot_id:
            return
        if not self.product_id and self.lot_id.product_id:
            self.product_id = self.lot_id.product_id
        shift = self._find_lot_production_shift(self.lot_id)
        if shift:
            self.shift = shift

    def _ensure_sequence_name(self):
        new_recs = self.filtered(lambda r: not r.name or r.name == 'New')
        if not new_recs:
            return
        for rec in new_recs:
            try:
                name = self.env['ir.sequence'].next_by_code('dina.fs.inspection')
                if not name or name == 'New':
                    year = (rec.inspection_datetime or fields.Datetime.now()).strftime('%Y')
                    name = f"FSI-{year}-{rec.id:04d}"
                self.env.cr.execute("UPDATE dina_fs_inspection SET name = %s WHERE id = %s", (name, rec.id))
            except Exception:
                pass
        new_recs.invalidate_recordset(['name'])

    @api.model
    def _ensure_sequence_name_all(self):
        try:
            self.env.cr.execute("""
                SELECT id FROM dina_fs_inspection
                WHERE name IS NULL OR name = '' OR name = 'New'
                ORDER BY id ASC
            """)
            ids = [r[0] for r in self.env.cr.fetchall()]
            if ids:
                self.browse(ids)._ensure_sequence_name()
        except Exception:
            pass

    @api.model
    def web_search_read(self, *args, **kwargs):
        try:
            self._ensure_sequence_name_all()
        except Exception:
            pass
        return super().web_search_read(*args, **kwargs)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('dina.fs.inspection') or 'New'
        records = super().create(vals_list)
        for rec in records:
            if not rec.line_ids:
                rec._ensure_template_lines()
        return records

    def action_draft(self):
        self.write({'state': 'draft'})
        return True

    def action_cancel(self):
        self.write({'state': 'draft'})
        return True

    def action_save_draft(self):
        return True

    def action_submit(self):
        for rec in self:
            if not rec.line_ids:
                raise UserError(_('Checklist is empty. Cannot submit inspection.'))
            unfilled = rec.line_ids.filtered(lambda l: not l.result)
            if unfilled:
                raise UserError(_('Every checklist item across all check types must be completed with Pass, Fail or N/A before submitting. (%d item(s) remaining)') % len(unfilled))
            # Validate that every failed item in Non-Conformance has at least an immediate action or corrective action specified
            unaddressed_fails = rec.fail_line_ids.filtered(lambda f: not f.immediate_action and not f.corrective_action)
            if unaddressed_fails:
                fail_names = ', '.join(unaddressed_fails.mapped('name')[:3])
                raise UserError(_('Please specify an Immediate Action or Corrective Action in Section C for each failed item before submitting: %s') % fail_names)
            if rec.inspection_type in ('incoming', 'process', 'transport') and not rec.decision:
                raise UserError(_('Select Accept, Hold or Reject before submitting.'))
            if rec.decision in ('hold', 'reject') and not rec.decision_reason:
                raise UserError(_('A reason is required when the result is Hold or Reject.'))
            if rec.inspection_type == 'incoming' and rec.purchase_order_id and rec.purchase_order_id.dina_qc_needed:
                rec.purchase_order_id._dina_validate_distinct_incoming_inspectors(
                    rec.product_id.id, 'food_safety', rec.id, rec.inspector_id.id)
            if rec.lot_id and rec.decision:
                rec.lot_id.dina_apply_status({
                    'accept': 'accepted',
                    'hold': 'hold',
                    'reject': 'rejected',
                }[rec.decision])
            if rec.production_id and rec.hold_production and rec.decision in ('hold', 'reject'):
                rec.production_id.write({
                    'dina_hold_state': 'on_hold',
                    'dina_hold_reason': rec.decision_reason,
                })
                rec.production_id.message_post(body=_('Food safety inspection %s put the order on hold.') % rec.name)
            if rec.picking_id and rec.decision in ('hold', 'reject'):
                rec.picking_id.message_post(body=_('Food safety %s: %s. %s') % (rec.name, rec.decision, rec.decision_reason or ''))
            rec.state = 'done'
        for po in self.mapped('purchase_order_id').filtered('dina_qc_needed'):
            po._dina_refresh_three_check_approval()
        return True

    def action_open_traceability(self):
        self.ensure_one()
        if not self.lot_id:
            raise UserError(_('Set a batch or lot before opening traceability.'))
        action = self.env['ir.actions.actions']._for_xml_id('stock.action_stock_report')
        action['context'] = {
            'active_id': self.lot_id.id,
            'active_model': 'stock.lot',
        }
        return action

    def action_maintenance_from_fail(self):
        self.ensure_one()
        created = self.env['maintenance.request']
        for line in self.fail_line_ids.filtered('equipment_id'):
            created |= self.env['maintenance.request'].create({
                'name': _('%s – %s') % (self.name, line.name),
                'equipment_id': line.equipment_id.id,
                'maintenance_type': 'corrective',
                'description': line.corrective_action or line.remarks or line.name,
                'company_id': self.company_id.id,
            })
        if not created:
            raise UserError(_('A failed row needs an equipment before a maintenance request can be created.'))
        return True


class DinaFsIncidentAction(models.Model):
    _name = 'dina.fs.incident.action'
    _description = 'DINA Corrective and Preventive Action'
    _order = 'sequence, id'

    incident_id = fields.Many2one('dina.fs.incident', required=True, ondelete='cascade')
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Action Description', required=True)
    action_type = fields.Selection([
        ('corrective', 'Corrective'),
        ('preventive', 'Preventive'),
    ], required=True, default='corrective')
    user_id = fields.Many2one('res.users', string='Responsible Person')
    date_deadline = fields.Date(string='Target Completion Date')
    status = fields.Selection([
        ('not_started', 'Not Started'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
    ], default='not_started')
    remarks = fields.Char()


class DinaFsIncident(models.Model):
    _name = 'dina.fs.incident'
    _description = 'DINA Incident and Corrective Action'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_identified desc, id desc'

    name = fields.Char(default='New', copy=False, readonly=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    record_type_id = fields.Many2one('dina.lookup', domain=[('kind', '=', 'incident_type')], string='Record Type')
    source_id = fields.Many2one('dina.lookup', domain=[('kind', '=', 'incident_source')], string='Source')
    warehouse_id = fields.Many2one('stock.warehouse', string='Factory / Facility')
    area_id = fields.Many2one('dina.lookup', domain=[('kind', '=', 'area')], string='Area / Department')
    process_id = fields.Many2one('dina.lookup', domain=[('kind', '=', 'related_process')], string='Related Process')
    product_id = fields.Many2one('product.product', string='Product / Material')
    lot_id = fields.Many2one('stock.lot', string='Batch / Lot')
    picking_id = fields.Many2one('stock.picking')
    production_id = fields.Many2one('mrp.production')
    qc_inspection_id = fields.Many2one('dina.qc.inspection')
    qc_lab_id = fields.Many2one('dina.qc.lab')
    fs_inspection_id = fields.Many2one('dina.fs.inspection')
    date_identified = fields.Datetime(default=fields.Datetime.now, required=True)
    reported_by_id = fields.Many2one('res.users', default=lambda self: self.env.user, required=True)
    severity = fields.Selection([
        ('high', 'High'),
        ('medium', 'Medium'),
        ('low', 'Low'),
    ], default='medium')
    description = fields.Text(string='Description of Issue / Non-Conformity')
    root_cause = fields.Text()
    attachment_ids = fields.Many2many('ir.attachment', string='Attachments')
    action_ids = fields.One2many('dina.fs.incident.action', 'incident_id')
    verification_result = fields.Selection([
        ('effective', 'Effective'),
        ('partial', 'Partially Effective'),
        ('not_effective', 'Not Effective'),
    ])
    verified_by_id = fields.Many2one('res.users')
    verification_date = fields.Date()
    verification_remarks = fields.Text()
    state = fields.Selection([
        ('open', 'Open'),
        ('progress', 'In Progress'),
        ('closed', 'Closed'),
    ], default='open', tracking=True)
    closed_by_id = fields.Many2one('res.users')
    closed_date = fields.Date()
    final_remarks = fields.Text()

    @api.constrains('description', 'root_cause', 'verification_remarks', 'final_remarks')
    def _check_text_length(self):
        limits = {
            'description': 1000,
            'root_cause': 500,
            'verification_remarks': 500,
            'final_remarks': 500,
        }
        for rec in self:
            for fname, limit in limits.items():
                value = rec[fname] or ''
                if len(value) > limit:
                    raise UserError(_('%s is limited to %s characters.') % (rec._fields[fname].string, limit))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('dina.fs.incident') or 'New'
        return super().create(vals_list)

    def action_draft(self):
        for rec in self:
            rec.write({'state': 'open'})
        return True

    def action_cancel(self):
        for rec in self:
            rec.write({'state': 'open'})
        return True

    def action_save_draft(self):
        return True

    def action_progress(self):
        for rec in self:
            rec.write({'state': 'progress'})
        return True

    def action_close(self):
        for rec in self:
            if rec.state == 'closed' and not rec.verification_result:
                raise UserError(_('Record the verification result before closing.'))
            if rec.state != 'closed':
                vals = {'state': 'closed' if rec.verification_result else 'progress'}
                if vals['state'] == 'closed':
                    vals['closed_by_id'] = rec.closed_by_id.id or self.env.user.id
                    vals['closed_date'] = rec.closed_date or fields.Date.context_today(self)
                rec.write(vals)
        return True

    def action_create_scrap(self):
        self.ensure_one()
        if not self.product_id:
            raise UserError(_('Set the product before creating a scrap.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Scrap'),
            'res_model': 'stock.scrap',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_product_id': self.product_id.id,
                'default_lot_id': self.lot_id.id,
                'default_picking_id': self.picking_id.id,
                'default_origin': self.name,
                'default_company_id': self.company_id.id,
            },
        }

    def action_return_to_supplier(self):
        self.ensure_one()
        picking = self.picking_id
        if not picking or picking.picking_type_code != 'incoming':
            raise UserError(_('Link the receipt before returning the material to the supplier.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Return'),
            'res_model': 'stock.return.picking',
            'view_mode': 'form',
            'target': 'new',
            'context': {'active_id': picking.id, 'active_model': 'stock.picking'},
        }
