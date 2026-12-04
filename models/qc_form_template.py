from odoo import api, fields, models

INSPECTION_TYPES = [
    ('incoming_physical', 'Incoming - Physical Inspection'),
    ('incoming_lab', 'Incoming - Laboratory Testing'),
    ('in_process', 'In-Process QC'),
    ('in_process_lab', 'In-Process - Laboratory Testing'),
    ('finished_physical', 'Finished Product - Quality Inspection'),
    ('finished_lab', 'Finished Product - Laboratory Testing'),
]
# every table that appears in the mockups is one "kind" of checklist
KINDS = [
    ('docs', 'Supplier & Document Verification'),
    ('vehicle', 'Transport Vehicle Inspection'),
    ('visual', 'Visual & Physical Inspection'),
    ('process', 'Process Control Checks'),
    ('sensory', 'Physical / Sensory Inspection'),
    ('lab', 'Laboratory Test Results'),
    ('packaging', 'Weight & Packaging'),
    ('storage', 'Storage Condition'),
]
KIND_KEYS = [k for k, _ in KINDS]
YES_NO_NA = [('yes', 'Yes'), ('no', 'No'), ('na', 'If applicable')]

KIND_LINE_FIELDS = {
    'docs': 'docs_ids',
    'vehicle': 'vehicle_ids',
    'visual': 'visual_ids',
    'process': 'process_ids',
    'sensory': 'sensory_ids',
    'lab': 'lab_line_ids',
    'packaging': 'packaging_ids',
    'storage': 'storage_ids',
}

KIND_TO_SECTION = {
    'docs': 'document',
    'vehicle': 'vehicle',
    'visual': 'visual',
    'process': 'process',
    'sensory': 'sensory',
    'lab': 'lab',
    'packaging': 'packaging',
    'storage': 'storage',
}
SECTION_TO_KIND = {v: k for k, v in KIND_TO_SECTION.items()}


class DinaQcFormTemplate(models.Model):
    """One record per screen in the mockups. Defines the checklist rows and where it applies."""
    _name = 'dina.qc.form.template'
    _description = 'QC Form Template'
    _order = 'inspection_type, name'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    inspection_type = fields.Selection(INSPECTION_TYPES, required=True)
    form_title = fields.Char('Form Title', required=True)
    form_subtitle = fields.Char('Form Subtitle')
    menu_name = fields.Char('Menu Name', compute='_compute_menu_name', store=True, readonly=False)
    module_type = fields.Selection([('fs', 'Food Safety'), ('qc', 'Quality Control')], string='Module', default='qc')
    line_ids = fields.One2many('dina.qc.form.template.line', 'template_id', 'Checklist Rows', copy=True)
    line_count = fields.Integer(compute='_compute_line_count')

    @api.depends('name')
    def _compute_menu_name(self):
        for r in self:
            if not r.menu_name:
                r.menu_name = r.name or ''

    # ---- where / when it is used on the shop floor
    workcenter_ids = fields.Many2many('mrp.workcenter', string='Work Centers',
                                      help='Empty = applies to every work center.')
    product_ids = fields.Many2many('product.product', string='Products',
                                   help='Empty = applies to every product.')
    auto_create = fields.Selection([('manual', 'Manual'), ('wo_start', 'When the Work Order starts')],
                                   default='manual', string='Create Inspection')
    block_workorder = fields.Boolean('Block Work Order / MO until approved',
                                     help='The work order (in-process) or manufacturing order (finished) '
                                          'cannot be completed until this inspection is submitted and not Hold/Rejected.')
    lab_template_id = fields.Many2one('dina.qc.form.template', 'Lab Template',
                                      domain="[('inspection_type', 'in', ('incoming_lab', 'in_process_lab', 'finished_lab'))]")
    lab_worksheet_id = fields.Many2one('dina.qc.lab.worksheet', 'Lab Worksheet',
                                       help='Spreadsheet design used for the laboratory form. '
                                            'Leave empty to use the standard generated layout.')
    company_id = fields.Many2one('res.company', default=lambda s: s.env.company)

    @api.depends('line_ids')
    def _compute_line_count(self):
        for r in self:
            r.line_count = len(r.line_ids)

    def _sync_from_legacy_template(self):
        """Populate dina.qc.form.template.line rows from legacy dina.qc.template.line if empty."""
        TmplLine = self.env['dina.qc.form.template.line']
        for tmpl in self:
            if tmpl.line_ids:
                continue
            itype = tmpl.inspection_type
            sections = []
            if itype in ('incoming_physical', 'incoming'):
                sections = ['document', 'vehicle', 'visual']
            elif itype in ('incoming_lab', 'in_process_lab', 'finished_lab'):
                sections = ['lab']
            elif itype in ('in_process',):
                sections = ['process', 'sensory', 'packaging']
            elif itype in ('finished_physical', 'finished'):
                sections = ['sensory', 'packaging', 'storage']
            t_type = 'incoming' if 'incoming' in (itype or '') else ('finished' if 'finished' in (itype or '') else 'in_process')
            legacy_lines = self.env['dina.qc.template.line'].search([
                ('inspection_type', '=', t_type),
                ('section', 'in', sections),
            ], order='section, sequence, id')
            for leg in legacy_lines:
                target_kind = SECTION_TO_KIND.get(leg.section, 'process')
                TmplLine.create({
                    'template_id': tmpl.id,
                    'name': leg.name,
                    'kind': target_kind,
                    'sequence': leg.sequence,
                    'criteria': leg.requirement or '',
                    'method': leg.method or '',
                    'spec': leg.specification or '',
                    'unit': leg.unit or '',
                    'active': True,
                })

    def _line_vals(self):
        self.ensure_one()
        lines = self.line_ids.filtered(lambda l: l.active).sorted(lambda l: (l.sequence, l.id))
        if not lines:
            self._sync_from_legacy_template()
            lines = self.line_ids.filtered(lambda l: l.active).sorted(lambda l: (l.sequence, l.id))
        if not lines:
            # Direct fallback to dina.qc.template.line
            itype = self.inspection_type
            sections = []
            if itype in ('incoming_physical', 'incoming'):
                sections = ['document', 'vehicle', 'visual']
            elif itype in ('incoming_lab', 'in_process_lab', 'finished_lab'):
                sections = ['lab']
            elif itype in ('in_process',):
                sections = ['process', 'sensory', 'packaging']
            elif itype in ('finished_physical', 'finished'):
                sections = ['sensory', 'packaging', 'storage']
            t_type = 'incoming' if 'incoming' in (itype or '') else ('finished' if 'finished' in (itype or '') else 'in_process')
            legacy = self.env['dina.qc.template.line'].search([
                ('inspection_type', '=', t_type),
                ('section', 'in', sections),
            ], order='section, sequence, id')
            if legacy:
                return [dict(
                    name=l.name,
                    kind=SECTION_TO_KIND.get(l.section, 'process'),
                    section=l.section,
                    sequence=l.sequence,
                    criteria=l.requirement or '',
                    requirement=l.requirement or '',
                    method=l.method or '',
                    spec=l.specification or '',
                    specification=l.specification or '',
                    unit=l.unit or '',
                    doc_required='yes',
                ) for l in legacy]
        return [dict(
            name=l.name,
            kind=l.kind,
            section=KIND_TO_SECTION.get(l.kind, 'process'),
            sequence=l.sequence,
            criteria=l.criteria or '',
            requirement=l.criteria or '',
            method=l.method or '',
            spec=l.spec or '',
            specification=l.spec or '',
            unit=l.unit or '',
            doc_required='na' if l.optional else 'yes',
            template_line_id=l.id,
        ) for l in lines]

    def _matches(self, workcenter=None, product=None):
        self.ensure_one()
        if workcenter and self.workcenter_ids and workcenter not in self.workcenter_ids:
            return False
        if product and self.product_ids and product not in self.product_ids:
            return False
        return True


class DinaQcFormTemplateLine(models.Model):
    _name = 'dina.qc.form.template.line'
    _description = 'QC Form Template Row'
    _order = 'template_id, kind, sequence, id'

    template_id = fields.Many2one('dina.qc.form.template', required=True, ondelete='cascade', string='Template')
    menu_name = fields.Char(related='template_id.name', string='Menu', store=True)
    kind = fields.Selection(KINDS, required=True, default='visual', string='Kind')
    section_name = fields.Char(string='Section', compute='_compute_section_name', store=True, readonly=False)
    sequence = fields.Integer(default=10, string='#')
    name = fields.Char('Checklist Item / Parameter', required=True)
    criteria = fields.Char('Acceptance Criteria / Target')
    method = fields.Char('Method / Standard')
    spec = fields.Char('Specification / Limit')
    unit = fields.Char('Unit')
    optional = fields.Boolean('If applicable')
    active = fields.Boolean(default=True, string='Active')

    @api.onchange('section_name')
    def _onchange_section_name(self):
        mapping = {
            'B. Supplier & Document Verification': 'docs',
            'C. Transport Vehicle Inspection': 'vehicle',
            'D. Visual & Physical Inspection': 'visual',
            'B. Process Quality Parameter Inspection': 'process',
            'D. Physical / Sensory Inspection': 'sensory',
            'B. Physical & Sensory Parameters': 'sensory',
            'C. Packaging & Labeling Inspection': 'packaging',
            'D. Packaging & Weight Inspection': 'packaging',
            'E. Storage Condition (Before Release)': 'storage',
            'B. Laboratory Test Results': 'lab',
        }
        if self.section_name in mapping:
            self.kind = mapping[self.section_name]

    @api.onchange('kind')
    def _onchange_kind(self):
        self._compute_section_name()

    @api.depends('kind', 'template_id.inspection_type')
    def _compute_section_name(self):
        SECTION_NAMES = {
            'docs': 'B. Supplier & Document Verification',
            'vehicle': 'C. Transport Vehicle Inspection',
            'visual': 'D. Visual & Physical Inspection',
            'process': 'B. Process Quality Parameter Inspection',
            'sensory': 'Physical & Sensory Inspection',
            'packaging': 'D. Packaging & Weight Inspection',
            'storage': 'E. Storage Condition (Before Release)',
            'lab': 'B. Laboratory Test Results',
        }
        for rec in self:
            itype = rec.template_id.inspection_type or ''
            if rec.kind == 'sensory':
                if 'in_process' in itype:
                    rec.section_name = 'D. Physical / Sensory Inspection'
                else:
                    rec.section_name = 'B. Physical & Sensory Parameters'
            elif rec.kind in SECTION_NAMES:
                rec.section_name = SECTION_NAMES[rec.kind]
            else:
                rec.section_name = 'Checklist Section'

    def init(self):
        super().init()
        try:
            records = self.search([])
            records._compute_section_name()
        except Exception:
            pass
