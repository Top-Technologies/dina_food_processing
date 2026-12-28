# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    dina_require_incoming_qc = fields.Boolean(
        string='Require accepted Incoming QC before receipt validation', default=True)
    dina_block_unreleased_delivery = fields.Boolean(
        string='Block delivery of unreleased, conditional, held, or rejected lots', default=True)
    dina_require_finished_release = fields.Boolean(
        string='Require Finished Product release before closing the MO', default=True)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    dina_require_incoming_qc = fields.Boolean(related='company_id.dina_require_incoming_qc', readonly=False)
    dina_block_unreleased_delivery = fields.Boolean(related='company_id.dina_block_unreleased_delivery', readonly=False)
    dina_require_finished_release = fields.Boolean(related='company_id.dina_require_finished_release', readonly=False)
