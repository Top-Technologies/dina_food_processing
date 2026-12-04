import copy
import json
import re
import uuid

from odoo import api, fields, models

TOKEN_RE = re.compile(r'\{\{\s*(\w+)\s*\}\}')
LAB_TYPES = ('incoming_lab', 'in_process_lab', 'finished_lab')


def xc_to_rc(xc):
    match = re.match(r'([A-Z]+)(\d+)$', xc)
    if not match:
        return None
    col, row = match.group(1), int(match.group(2))
    col_index = 0
    for char in col:
        col_index = col_index * 26 + (ord(char) - 64)
    return row - 1, col_index - 1


def rc_to_xc(row, col):
    letters = ''
    index = col + 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return '%s%d' % (letters, row + 1)


def cell_text(cells, row, col):
    cell = cells.get(rc_to_xc(row, col))
    if not cell:
        return ''
    content = cell.get('content')
    return str(content) if content not in (None, False) else ''


def set_cell(cells, styles, row, col, content, style=None):
    xc = rc_to_xc(row, col)
    cell = cells.get(xc) or {}
    if content is None or content is False or content == '':
        cell.pop('content', None)
    else:
        cell['content'] = str(content)
    if cell:
        cells[xc] = cell
    if style:
        styles[xc] = style


def fill_tokens(data, values):
    for sheet in data.get('sheets', []):
        for cell in sheet.get('cells', {}).values():
            content = cell.get('content')
            if isinstance(content, str) and '{{' in content:
                cell['content'] = TOKEN_RE.sub(
                    lambda m: str(values.get(m.group(1), '') or ''), content)
    return data


class DinaQcLabSpreadsheet(models.Model):
    _name = 'dina.qc.lab.spreadsheet'
    _description = 'Dina QC Laboratory Spreadsheet'
    _inherit = 'spreadsheet.mixin'

    name = fields.Char(required=True)
    inspection_id = fields.Many2one(
        'dina.qc.inspection', string='Inspection', ondelete='cascade', index=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    result_cell = fields.Char(default='E1')
    lab_row_map = fields.Text('Lab Row Map')

    def get_formview_action(self, access_uid=None):
        return self.action_open_spreadsheet()

    def action_open_spreadsheet(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'action_spreadsheet_dina_quality_lab',
            'name': self.name,
            'params': {'spreadsheet_id': self.id},
        }

    def join_spreadsheet_session(self, access_token=None):
        data = super().join_spreadsheet_session(access_token)
        insp = self.inspection_id
        data['inspection_id'] = insp.id
        data['inspection_display_name'] = insp.display_name or self.name
        data['lab_rows'] = self._get_lab_rows_meta()
        return data

    def _get_lab_rows_meta(self):
        self.ensure_one()
        try:
            return json.loads(self.lab_row_map or '[]')
        except (ValueError, TypeError):
            return []

    @api.model
    def _empty_spreadsheet_data(self):
        data = super()._empty_spreadsheet_data()
        data['sheets'][0]['name'] = 'Lab Test'
        return data

    # ------------------------------------------------------------------ values
    @api.model
    def _inspection_values(self, insp):
        def fmt(value):
            if value is False or value is None:
                return ''
            if isinstance(value, models.BaseModel):
                return value.display_name or ''
            return value

        def selection(record, field_name):
            value = record[field_name]
            if not value:
                return ''
            return dict(record._fields[field_name].selection).get(value, value)

        sample_qty = ''
        if insp.sample_qty:
            sample_qty = '%s %s' % (insp.sample_qty, insp.sample_uom_id.name or '')
        return {
            'form_title': insp.form_title or insp.template_id.form_title or '',
            'form_subtitle': insp.form_subtitle or insp.template_id.form_subtitle or '',
            'inspection_no': insp.name,
            'date': fields.Datetime.to_string(insp.date) if insp.date else '',
            'lab_status': selection(insp, 'lab_status'),
            'product': fmt(insp.product_id),
            'product_grade': insp.product_grade or '',
            'product_category': insp.product_category or '',
            'pack_size': insp.pack_size or '',
            'batch_no': insp.batch_no or '',
            'sample_ref': insp.sample_ref or insp.name,
            'sample_qty': sample_qty,
            'sample_type': selection(insp, 'sample_type'),
            'sample_date': fields.Datetime.to_string(insp.sample_date) if insp.sample_date else '',
            'sampled_by': fmt(insp.sampled_by_id),
            'sampling_location': insp.sampling_location or insp.sampling_point or '',
            'production_stage': insp.production_stage or '',
            'production_order': fmt(insp.production_id),
            'production_line': fmt(insp.production_line_id),
            'source_inspection': fmt(insp.parent_id),
            'inspection_date': fields.Datetime.to_string(insp.date) if insp.date else '',
            'tested_by': fmt(insp.tested_by_id),
            'tested_date': fields.Datetime.to_string(insp.tested_date) if insp.tested_date else '',
            'lab_remarks': insp.lab_remarks or '',
            'sample_purpose': insp.sample_purpose or '',
            'retention_period': insp.retention_period or '',
            'sample_stored': selection(insp, 'sample_stored'),
            'sample_storage_location': insp.sample_storage_location or '',
        }

    @api.model
    def _inspection_lines(self, insp):
        lines = insp.line_ids.filtered(lambda l: l.kind == 'lab')
        lines = lines.sorted(lambda l: (l.sequence, l.id))
        result_labels = dict(lines._fields['result'].selection)
        return [{
            'id': line.id,
            'name': line.name,
            'method': line.method or '',
            'spec': line.spec or '',
            'result_text': line.result_text or '',
            'unit': line.unit or '',
            'result': result_labels.get(line.result, ''),
            'remarks': line.remarks or '',
        } for line in lines]

    @api.model
    def _template_values(self, inspection_type):
        tmpl = self.env['dina.qc.form.template'].search(
            [('inspection_type', '=', inspection_type)], limit=1)
        return {
            'form_title': (tmpl.form_title if tmpl else '') or 'Laboratory Testing',
            'form_subtitle': (tmpl.form_subtitle if tmpl else '') or 'Worksheet Design',
            'inspection_no': '{{inspection_no}}',
            'date': '{{date}}',
            'lab_status': '{{lab_status}}',
            'product': '{{product}}',
            'product_grade': '{{product_grade}}',
            'product_category': '{{product_category}}',
            'pack_size': '{{pack_size}}',
            'batch_no': '{{batch_no}}',
            'sample_ref': '{{sample_ref}}',
            'sample_qty': '{{sample_qty}}',
            'sample_type': '{{sample_type}}',
            'sample_date': '{{sample_date}}',
            'sampled_by': '{{sampled_by}}',
            'sampling_location': '{{sampling_location}}',
            'production_stage': '{{production_stage}}',
            'production_order': '{{production_order}}',
            'production_line': '{{production_line}}',
            'source_inspection': '{{source_inspection}}',
            'inspection_date': '{{inspection_date}}',
            'tested_by': '{{tested_by}}',
            'tested_date': '{{tested_date}}',
            'lab_remarks': '{{lab_remarks}}',
            'sample_purpose': '{{sample_purpose}}',
            'retention_period': '{{retention_period}}',
            'sample_stored': '{{sample_stored}}',
            'sample_storage_location': '{{sample_storage_location}}',
        }

    @api.model
    def _template_lines(self, inspection_type):
        tmpl = self.env['dina.qc.form.template'].search(
            [('inspection_type', '=', inspection_type)], limit=1)
        lines = tmpl.line_ids.filtered(lambda l: l.kind == 'lab').sorted(
            lambda l: (l.sequence, l.id))
        return [{
            'id': False,
            'name': line.name,
            'method': line.method or '',
            'spec': line.spec or '',
            'result_text': '',
            'unit': line.unit or '',
            'result': '',
            'remarks': '',
        } for line in lines]

    # ------------------------------------------------------------------ render
    @api.model
    def _render_workbook(self, values, lines):
        cells, merges, rows_sizes = {}, [], {}
        sheet_styles = {}
        count = len(lines)

        def put(xc, content=None, style=None):
            cell = {}
            if content is not None and content is not False and content != '':
                cell['content'] = str(content)
            if cell:
                cells[xc] = cell
            if style:
                sheet_styles[xc] = style

        def label_value(label_xc, label, value_xc, value, label_style=5, value_style=9):
            put(label_xc, label, label_style)
            put(value_xc, value, value_style)

        def info_row(row, pairs):
            cols = (('A', 'B'), ('C', 'D'), ('E', 'F'), ('G', 'H'))
            for (label_xc, value_xc), (label, value) in zip(cols, pairs):
                label_value('%s%d' % (label_xc, row), label, '%s%d' % (value_xc, row), value)

        def section(row, text):
            put('A%d' % row, text, 3)
            for col in 'BCDEFGH':
                put('%s%d' % (col, row), None, 3)
            merges.append('A%d:H%d' % (row, row))
            rows_sizes[str(row - 1)] = {'size': 26}

        def val(key):
            return values.get(key, '')

        # ---- header
        put('A1', val('form_title'), 1)
        put('A2', val('form_subtitle'), 2)
        merges += ['A1:H1', 'A2:H2']
        rows_sizes['0'] = {'size': 30}
        rows_sizes['1'] = {'size': 20}

        label_value('A4', 'Inspection No.', 'B4', val('inspection_no'), 5, 9)
        label_value('D4', 'Date & Time', 'E4', val('date'), 5, 9)
        label_value('G4', 'Lab Status', 'H4', val('lab_status'), 5, 9)

        # ---- A. sample information
        section(6, 'A.  SAMPLE INFORMATION')
        info_row(7, [
            ('Material Type', val('product')),
            ('Material Grade', val('product_grade')),
            ('Category', val('product_category')),
            ('Batch / Lot No.', val('batch_no')),
        ])
        info_row(8, [
            ('Pack Size', val('pack_size')),
            ('Sample ID', val('sample_ref')),
            ('Sample Quantity', val('sample_qty')),
            ('Sample Type', val('sample_type')),
        ])
        info_row(9, [
            ('Sample Date', val('sample_date')),
            ('Sampled By', val('sampled_by')),
            ('Sampling Location', val('sampling_location')),
            ('Production Stage', val('production_stage')),
        ])
        info_row(10, [
            ('Production Order', val('production_order')),
            ('Production Line', val('production_line')),
            ('Source Inspection', val('source_inspection')),
            ('Inspection Date', val('inspection_date')),
        ])

        # ---- B. laboratory test results
        section(12, 'B.  LABORATORY TEST RESULTS')
        headers = ['No.', 'Test Parameter', 'Method / Standard', 'Specification / Limit',
                   'Result', 'Unit', 'Conformity', 'Remarks']
        for index, col in enumerate('ABCDEFGH'):
            put('%s13' % col, headers[index], 4)
        rows_sizes['12'] = {'size': 24}

        row_map = []
        first_row = 14
        for index, line in enumerate(lines):
            row = first_row + index
            put('A%d' % row, index + 1, 6)
            put('B%d' % row, line.get('name'), 9)
            put('C%d' % row, line.get('method'), 9)
            put('D%d' % row, line.get('spec'), 9)
            put('E%d' % row, line.get('result_text'), 9)
            put('F%d' % row, line.get('unit'), 6)
            put('G%d' % row, line.get('result'), 6)
            put('H%d' % row, line.get('remarks'), 9)
            if line.get('id'):
                row_map.append({
                    'row': row - 1, 'line_id': line['id'], 'name': line['name'],
                    'result_col': 4, 'conformity_col': 6, 'remarks_col': 7,
                })

        last_row = first_row + count - 1 if count else first_row - 1
        summary_row = last_row + 2
        put('A%d' % summary_row, 'OVERALL LABORATORY RESULT', 7)
        for col in 'BCD':
            put('%s%d' % (col, summary_row), None, 7)
        merges.append('A%d:D%d' % (summary_row, summary_row))
        result_cell = 'E%d' % summary_row
        if count:
            formula = ('=IF(COUNTIF(G%d:G%d,"Fail")>0,"REJECTED",'
                       'IF(COUNTIF(G%d:G%d,"Pass")>0,"APPROVED","PENDING"))'
                       % (first_row, last_row, first_row, last_row))
            put(result_cell, formula, 8)
            merges.append('E%d:H%d' % (summary_row, summary_row))
        else:
            put(result_cell, 'PENDING', 8)

        # ---- C. laboratory testing information
        section(summary_row + 2, 'C.  LABORATORY TESTING INFORMATION')
        info_row(summary_row + 3, [
            ('Tested By', val('tested_by')),
            ('Tested Date', val('tested_date')),
            ('Lab Status', val('lab_status')),
            ('Remarks', val('lab_remarks')),
        ])
        info_row(summary_row + 4, [
            ('Sample Purpose', val('sample_purpose')),
            ('Retention Period', val('retention_period')),
            ('Sample Stored', val('sample_stored')),
            ('Sample Storage Location', val('sample_storage_location')),
        ])

        data = {
            'version': 22,
            'sheets': [{
                'id': 'lab',
                'name': 'Lab Test',
                'colNumber': 8,
                'rowNumber': summary_row + 6,
                'cells': cells,
                'styles': sheet_styles,
                'merges': merges,
                'rows': rows_sizes,
                'cols': {
                    '0': {'size': 54},
                    '1': {'size': 250},
                    '2': {'size': 210},
                    '3': {'size': 230},
                    '4': {'size': 130},
                    '5': {'size': 80},
                    '6': {'size': 115},
                    '7': {'size': 240},
                },
                **({'dataValidationRules': [{
                    'id': str(uuid.uuid4()),
                    'criterion': {
                        'type': 'isValueInList',
                        'values': ['Pass', 'Fail', 'N/A'],
                        'displayStyle': 'arrow',
                    },
                    'ranges': ['G%d:G%d' % (first_row, last_row)],
                }]} if count else {}),
            }],
            'styles': {
                '1': {'fontSize': 16, 'bold': True, 'textColor': '#01666b'},
                '2': {'italic': True, 'textColor': '#434343'},
                '3': {'bold': True, 'fontSize': 11, 'fillColor': '#01666b',
                      'textColor': '#FFFFFF', 'verticalAlign': 'middle'},
                '4': {'bold': True, 'fillColor': '#d9ecec', 'textColor': '#01666b',
                      'verticalAlign': 'middle'},
                '5': {'bold': True, 'fillColor': '#f2f2f2', 'verticalAlign': 'middle'},
                '6': {'align': 'center', 'verticalAlign': 'middle'},
                '7': {'bold': True, 'fontSize': 12, 'textColor': '#01666b',
                      'fillColor': '#e8f3f3', 'verticalAlign': 'middle'},
                '8': {'bold': True, 'align': 'center', 'verticalAlign': 'middle',
                      'fillColor': '#ffe9c7'},
                '9': {'verticalAlign': 'middle'},
            },
            'settings': {
                'locale': self.env['res.lang']._get_user_spreadsheet_locale(),
            },
            'revisionId': 'START_REVISION',
        }
        return data, row_map, result_cell

    # ------------------------------------------------------------------ worksheet detection
    @api.model
    def _detect_lab_rows(self, data, lines, fill=False):
        """Locate the lab table in an existing workbook and map its rows to lines."""
        sheet = (data.get('sheets') or [{}])[0]
        cells = sheet.get('cells') or {}
        styles = sheet.get('styles') or {}
        header_row = None
        for xc, cell in cells.items():
            content = str(cell.get('content') or '').strip().lower()
            if content == 'test parameter':
                pos = xc_to_rc(xc)
                if pos:
                    header_row = pos[0]
                    break
        if header_row is None:
            return [], None

        columns = {}
        for xc, cell in cells.items():
            pos = xc_to_rc(xc)
            if not pos or pos[0] != header_row:
                continue
            text = str(cell.get('content') or '').strip().lower()
            if text == 'test parameter':
                columns['name'] = pos[1]
            elif text in ('result', 'result / conformity', 'result value'):
                columns['result'] = pos[1]
            elif text == 'conformity':
                columns['conformity'] = pos[1]
            elif text == 'remarks':
                columns['remarks'] = pos[1]

        name_col = columns.get('name', 1)
        result_col = columns.get('result', 4)
        conformity_col = columns.get('conformity', 6)
        remarks_col = columns.get('remarks', 7)
        max_row = header_row
        for xc in cells:
            pos = xc_to_rc(xc)
            if pos:
                max_row = max(max_row, pos[0])

        by_name = {line['name']: line for line in lines}
        row_map = []
        for row in range(header_row + 1, max_row + 1):
            name = cell_text(cells, row, name_col).strip()
            line = by_name.get(name)
            if not line:
                continue
            if fill:
                if line.get('result_text'):
                    set_cell(cells, styles, row, result_col, line['result_text'])
                if line.get('result'):
                    set_cell(cells, styles, row, conformity_col, line['result'])
                if line.get('remarks'):
                    set_cell(cells, styles, row, remarks_col, line['remarks'])
            if line.get('id'):
                row_map.append({
                    'row': row, 'line_id': line['id'], 'name': line['name'],
                    'result_col': result_col, 'conformity_col': conformity_col,
                    'remarks_col': remarks_col,
                })
        return row_map, None

    # ------------------------------------------------------------------ builders
    @api.model
    def _build_for_inspection(self, inspection):
        values = self._inspection_values(inspection)
        lines = self._inspection_lines(inspection)
        worksheet = inspection.template_id.lab_worksheet_id
        if worksheet and worksheet.spreadsheet_data:
            data = fill_tokens(copy.deepcopy(json.loads(worksheet.spreadsheet_data)), values)
            row_map, result_cell = self._detect_lab_rows(data, lines, fill=True)
            return data, row_map, result_cell or ''
        return self._render_workbook(values, lines)

    @api.model
    def _build_template(self, inspection_type):
        return self._render_workbook(
            self._template_values(inspection_type),
            self._template_lines(inspection_type),
        )


class DinaQcLabWorksheet(models.Model):
    _name = 'dina.qc.lab.worksheet'
    _description = 'Dina QC Laboratory Worksheet'
    _inherit = 'spreadsheet.mixin'

    name = fields.Char(required=True)
    inspection_type = fields.Selection([
        ('incoming_lab', 'Incoming - Laboratory Testing'),
        ('in_process_lab', 'In-Process - Laboratory Testing'),
        ('finished_lab', 'Finished Product - Laboratory Testing'),
    ], required=True, default='incoming_lab')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    active = fields.Boolean(default=True)

    def get_formview_action(self, access_uid=None):
        return self.action_open_spreadsheet()

    def action_open_spreadsheet(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'action_spreadsheet_dina_quality_lab_worksheet',
            'name': self.name,
            'params': {'spreadsheet_id': self.id},
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('spreadsheet_data') and not vals.get('spreadsheet_binary_data'):
                inspection_type = vals.get('inspection_type') or 'incoming_lab'
                data, _row_map, _result_cell = self.env[
                    'dina.qc.lab.spreadsheet']._build_template(inspection_type)
                vals['spreadsheet_data'] = json.dumps(data)
        worksheets = super().create(vals_list)
        for worksheet in worksheets:
            templates = self.env['dina.qc.form.template'].search([
                ('inspection_type', '=', worksheet.inspection_type),
                '|', ('lab_worksheet_id', '=', False),
                ('lab_worksheet_id', '=', worksheet.id),
            ])
            if templates:
                templates.write({'lab_worksheet_id': worksheet.id})
        return worksheets
