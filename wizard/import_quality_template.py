import base64
import io
import json
import zipfile

from odoo import _, api, fields, models
from odoo.exceptions import UserError

SUPPORTED_PREFIXES = (
    "[Content_Types].xml",
    "xl/sharedStrings.xml",
    "xl/styles.xml",
    "xl/workbook.xml",
    "_rels/",
    "xl/_rels",
    "xl/charts/",
    "xl/drawings/",
    "xl/externalLinks/",
    "xl/pivotTables/",
    "xl/tables/",
    "xl/theme/",
    "xl/worksheets/",
    "xl/media",
)
MAX_ENTRIES = 1000
MAX_UNZIPPED_SIZE = 50 * 1000 * 1000


class DinaQualityTemplateImport(models.TransientModel):
    _name = "dina.quality.template.import"
    _description = "Import Quality Spreadsheet Template from Excel"

    xlsx_file = fields.Binary(string="Excel file (.xlsx)", required=True)
    xlsx_filename = fields.Char(string="File Name")
    name = fields.Char(string="Template Name", required=True)
    check_cell = fields.Char(
        string="Success Cell",
        default="A1",
        required=True,
        help="Cell that must evaluate to TRUE for the check to pass "
             "(e.g. E20 or Sheet2!C4).",
    )
    company_id = fields.Many2one(
        "res.company", string="Company", default=lambda self: self.env.company
    )
    create_point = fields.Boolean(string="Create matching Control Point", default=False)
    point_title = fields.Char(string="Control Point Title")
    picking_type_ids = fields.Many2many(
        "stock.picking.type",
        string="Operation Types",
        help="Required when a control point is created.",
    )
    from_point = fields.Boolean(
        default=lambda self: self.env.context.get("dina_import_close", False)
    )

    @api.onchange("xlsx_filename")
    def _onchange_xlsx_filename(self):
        if not self.xlsx_filename:
            return
        base = self.xlsx_filename.rsplit(".", 1)[0]
        if not self.name:
            self.name = base
        if not self.point_title:
            self.point_title = base

    def action_import(self):
        self.ensure_one()
        if not self.xlsx_file:
            raise UserError(_("Please select an .xlsx file."))
        if self.xlsx_filename and not self.xlsx_filename.lower().endswith(".xlsx"):
            raise UserError(_("Only .xlsx files are supported."))

        Template = self.env["quality.spreadsheet.template"]
        name = (self.name or (self.xlsx_filename or "").rsplit(".", 1)[0]).strip()
        if not name:
            raise UserError(_("Please set a template name."))

        template = Template.search(
            [("name", "=", name), ("company_id", "=", self.company_id.id)], limit=1
        )
        if not template:
            template = Template.create({
                "name": name,
                "check_cell": self.check_cell,
                "company_id": self.company_id.id,
            })
        else:
            template.write({"check_cell": self.check_cell})

        old_images = self.env["ir.attachment"].search([
            ("res_model", "=", "quality.spreadsheet.template"),
            ("res_id", "=", template.id),
            ("name", "like", "image"),
        ])
        template.spreadsheet_data = json.dumps(self._unzip_xlsx(template))
        old_images.unlink()

        if self.create_point:
            if not self.picking_type_ids:
                raise UserError(_(
                    "Select at least one operation type to create a control point."
                ))
            self.env["quality.point"].create({
                "title": self.point_title or name,
                "test_type_id": self.env.ref("quality_control.test_type_spreadsheet").id,
                "spreadsheet_template_id": template.id,
                "picking_type_ids": [(6, 0, self.picking_type_ids.ids)],
                "company_id": self.company_id.id,
            })

        if self.from_point:
            return {"type": "ir.actions.act_window_close"}

        action = self.env["ir.actions.actions"]._for_xml_id(
            "quality_control.quality_spreadsheet_template_action_config"
        )
        return action

    def _unzip_xlsx(self, template):
        """Convert an .xlsx archive into the o-spreadsheet JSON layout."""
        try:
            file_data = base64.b64decode(self.xlsx_file)
        except Exception as error:
            raise UserError(_("The file could not be read: %s", error)) from error

        if not zipfile.is_zipfile(io.BytesIO(file_data)):
            raise UserError(_("The file is not a valid .xlsx file."))

        unzipped = {}
        total_size = 0
        with zipfile.ZipFile(io.BytesIO(file_data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise UserError(_("The .xlsx file is too big (too many entries)."))
            names = {info.filename for info in infos}
            if "[Content_Types].xml" not in names or not any(
                name.startswith("xl/") for name in names
            ):
                raise UserError(_("The .xlsx file is corrupted."))

            for info in infos:
                filename = info.filename
                is_xml = filename.endswith((".xml", ".xml.rels"))
                is_image = "media/image" in filename
                if not (is_xml or is_image):
                    continue
                if not filename.startswith(SUPPORTED_PREFIXES):
                    continue

                total_size += info.file_size
                if total_size > MAX_UNZIPPED_SIZE:
                    raise UserError(_("The .xlsx file is too big."))

                content = archive.read(filename)
                if is_xml:
                    unzipped[filename] = content.decode()
                else:
                    attachment = self.env["ir.attachment"].create({
                        "name": filename.rsplit("/", 1)[-1],
                        "datas": base64.b64encode(content),
                        "res_model": "quality.spreadsheet.template",
                        "res_id": template.id,
                    })
                    unzipped[filename] = {"imageSrc": "/web/image/%s" % attachment.id}
        return unzipped
