# -*- coding: utf-8 -*-
"""
Fix: Odoo 18 core `spreadsheet.mixin._empty_spreadsheet_data()` returns
     version 1 with a minimal sheet `{"id": "sheet1", "name": "Sheet1"}`.
     o_spreadsheet's migration pipeline (v1 → v22) calls `getSharedFormulasMap`
     which accesses `sheet.rows` — crashing the OWL lifecycle with:
       TypeError: can't access property "rows", sheet is undefined

     Solution: override `_empty_spreadsheet_data` in every spreadsheet.mixin
     subclass we own (dina.qc.lab.spreadsheet, dina.qc.lab.worksheet,
     quality.spreadsheet.template) to return a proper v22 structure that the
     migration pipeline never needs to touch.
"""

from odoo import models


def _make_v22_empty_sheet(sheet_name="Sheet1"):
    """Return a valid o_spreadsheet v22 workbook JSON dict."""
    return {
        "version": 22,
        "sheets": [{
            "id": "sheet1",
            "name": sheet_name,
            "colNumber": 26,
            "rowNumber": 100,
            "cells": {},
            "styles": {},
            "merges": [],
            "rows": {},
            "cols": {},
            "dataValidationRules": [],
            "figures": [],
            "filterTables": [],
            "conditionalFormats": [],
            "areGridLinesVisible": True,
            "isVisible": True,
        }],
        "styles": {},
        "borders": {},
        "entities": {},
        "customColors": [],
        "settings": {
            "locale": {
                "name": "English (US)",
                "code": "en_US",
                "thousandsSeparator": ",",
                "decimalSeparator": ".",
                "dateFormat": "mm/dd/yyyy",
                "timeFormat": "hh:mm:ss",
                "formulaArgSeparator": ",",
                "weekStart": 7,
            }
        },
        "revisionId": "START_REVISION",
    }


class DinaQcLabWorksheetFix(models.Model):
    """Ensure new lab worksheets start with a valid v22 spreadsheet skeleton."""
    _inherit = "dina.qc.lab.worksheet"

    def _empty_spreadsheet_data(self):
        return _make_v22_empty_sheet("Lab Test")


class QualitySpreadsheetTemplateFix(models.Model):
    """Ensure new quality spreadsheet templates start with a valid v22 skeleton."""
    _inherit = "quality.spreadsheet.template"

    def _empty_spreadsheet_data(self):
        return _make_v22_empty_sheet("Sheet1")

