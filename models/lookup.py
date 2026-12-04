# -*- coding: utf-8 -*-
from odoo import fields, models


class DinaLookup(models.Model):
    _name = 'dina.lookup'
    _description = 'DINA Configurable List'
    _order = 'kind, name'

    name = fields.Char(required=True, translate=True)
    kind = fields.Selection([
        ('material_grade', 'Material Grade'),
        ('material_category', 'Material Category'),
        ('intended_use', 'Intended Use'),
        ('sampling_plan', 'Sampling Plan'),
        ('sample_type', 'Sample Type'),
        ('sampling_location', 'Sampling Location'),
        ('retention_period', 'Retention Period'),
        ('pack_size', 'Pack Size'),
        ('product_category', 'Product Category'),
        ('product_grade', 'Product Grade'),
        ('process_stage', 'Process Stage'),
        ('area', 'Area / Department'),
        ('cleaning_type', 'Cleaning Type'),
        ('incident_type', 'Incident Record Type'),
        ('incident_source', 'Incident Source'),
        ('related_process', 'Related Process'),
    ], required=True, index=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
