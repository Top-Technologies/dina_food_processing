# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .common import to_mt


class StockLot(models.Model):
    _inherit = 'stock.lot'

    dina_qc_status = fields.Selection([
        ('none', 'None'),
        ('accepted', 'Accepted'),
        ('conditional', 'Conditional'),
        ('hold', 'Hold'),
        ('rejected', 'Rejected'),
        ('released', 'Released'),
    ], default='none', tracking=True, string='DINA Quality Status')
    dina_inspection_ids = fields.One2many('dina.qc.inspection', 'lot_id')
    dina_inspection_count = fields.Integer(compute='_compute_dina_counts')
    dina_incident_ids = fields.One2many('dina.fs.incident', 'lot_id')
    dina_incident_count = fields.Integer(compute='_compute_dina_counts')

    def _compute_dina_counts(self):
        for lot in self:
            lot.dina_inspection_count = len(lot.dina_inspection_ids)
            lot.dina_incident_count = len(lot.dina_incident_ids)

    def dina_apply_status(self, new_status):
        """Update the QC status on a lot.

        'released' is an explicit QC clearance and overrides everything,
        including 'hold' and 'rejected'. Other transitions follow the rank:
        rejected > hold > conditional > accepted/released > none.
        """
        rank = {'none': 0, 'accepted': 1, 'released': 1, 'conditional': 2, 'hold': 3, 'rejected': 4}
        for lot in self:
            current = lot.dina_qc_status or 'none'
            if new_status == 'released':
                # Explicit release always clears the lot regardless of previous status
                lot.dina_qc_status = 'released'
            elif rank.get(new_status, 0) >= rank.get(current, 0):
                lot.dina_qc_status = new_status
        return True

    def action_view_dina_inspections(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Inspections'),
            'res_model': 'dina.qc.inspection',
            'view_mode': 'list,form',
            'domain': [('lot_id', 'in', self.ids)],
        }

    def action_view_dina_incidents(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Incidents'),
            'res_model': 'dina.fs.incident',
            'view_mode': 'list,form',
            'domain': [('lot_id', 'in', self.ids)],
        }

    def action_trigger_store_lab_check(self):
        """Creates or opens an In-Process/Storage Lab Inspection for this stored lot."""
        self.ensure_one()
        Inspection = self.env['dina.qc.inspection']
        tmpl = self.env.ref('dina_food_processing.tmpl_in_process_lab', raise_if_not_found=False)
        if not tmpl:
            tmpl = self.env['dina.qc.form.template'].search([('inspection_type', '=', 'in_process_lab')], limit=1)

        # Look for existing in-progress lab check for this lot or create a new one
        inspection = Inspection.search([
            ('lot_id', '=', self.id),
            ('inspection_type', '=', 'in_process_lab'),
            ('state', '=', 'draft')
        ], limit=1)

        if not inspection:
            vals = {
                'inspection_type': 'in_process_lab',
                'lot_id': self.id,
                'batch_no': self.name,
                'product_id': self.product_id.id,
                'product_category': self.product_id.categ_id.name if self.product_id.categ_id else '',
                'production_stage': 'Storage / Finished Stock',
                'sampling_location': 'Warehouse Storage',
                'sample_type': 'composite',
                'sample_qty': 1.0,
                'sample_uom_id': self.product_id.uom_id.id if self.product_id.uom_id else False,
                'sample_date': fields.Datetime.now(),
                'tested_date': fields.Datetime.now(),
                'lab_status': 'testing',
                'date': fields.Datetime.now(),
                'company_id': self.company_id.id or self.env.company.id,
            }
            if tmpl:
                vals['template_id'] = tmpl.id
                line_vals = tmpl._line_vals()
                if line_vals:
                    vals['line_ids'] = [(0, 0, v) for v in line_vals]
            inspection = Inspection.create(vals)
        else:
            inspection._ensure_template_lines()

        form_view = self.env.ref('dina_food_processing.view_dina_qc_form_in_process_lab', raise_if_not_found=False)
        return {
            'type': 'ir.actions.act_window',
            'name': _('In-Process Quality Control - Laboratory Testing'),
            'res_model': 'dina.qc.inspection',
            'res_id': inspection.id,
            'view_mode': 'form',
            'views': [(form_view.id, 'form')] if form_view else False,
            'target': 'current',
        }


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    dina_qc_ids = fields.One2many('dina.qc.inspection', 'picking_id')
    qc_inspection_ids = fields.One2many('dina.qc.inspection', 'picking_id', 'QC Inspections')
    dina_qc_count = fields.Integer(compute='_compute_dina_counts')
    qc_incoming_count = fields.Integer(compute='_compute_qc_incoming_count')
    dina_fs_ids = fields.One2many('dina.fs.inspection', 'picking_id')
    dina_fs_count = fields.Integer(compute='_compute_dina_counts')
    dina_qc_state = fields.Selection([
        ('none', 'No QC'),
        ('draft', 'In Progress'),
        ('accepted', 'Accepted'),
        ('conditional', 'Conditional'),
        ('hold', 'Hold'),
        ('rejected', 'Rejected'),
    ], compute='_compute_dina_qc_state', store=True)

    def _compute_dina_counts(self):
        for picking in self:
            picking.dina_qc_count = len(picking.sudo().dina_qc_ids)
            picking.dina_fs_count = len(picking.sudo().dina_fs_ids)

    def _compute_qc_incoming_count(self):
        for p in self:
            p.qc_incoming_count = len(p.sudo().dina_qc_ids.filtered(lambda i: i.inspection_type in ('incoming', 'incoming_physical')))

    def action_view_incoming_qc(self):
        self.ensure_one()
        return self.action_view_dina_qc()

    @api.depends('dina_qc_ids.state', 'dina_qc_ids.decision', 'dina_qc_ids.decision_incoming')
    def _compute_dina_qc_state(self):
        for picking in self:
            qc_ids = picking.sudo().dina_qc_ids
            decisions = qc_ids.filtered(lambda rec: rec.state == 'done').mapped(lambda rec: rec.decision_incoming or rec.decision)
            if 'reject' in decisions:
                picking.dina_qc_state = 'rejected'
            elif 'hold' in decisions:
                picking.dina_qc_state = 'hold'
            elif 'conditional' in decisions or 'conditional_accept' in decisions:
                picking.dina_qc_state = 'conditional'
            elif 'accept' in decisions:
                picking.dina_qc_state = 'accepted'
            elif qc_ids:
                picking.dina_qc_state = 'draft'
            else:
                picking.dina_qc_state = 'none'

    def action_create_incoming_qc(self):
        self.ensure_one()
        move = self.move_ids[:1]
        lot = self.move_line_ids.lot_id[:1]
        po_id = self.purchase_id.id if hasattr(self, 'purchase_id') and self.purchase_id else False
        inspection = self.env['dina.qc.inspection'].create({
            'inspection_type': 'incoming_physical',
            'picking_id': self.id,
            'purchase_order_id': po_id,
            'partner_id': self.partner_id.id,
            'warehouse_id': self.picking_type_id.warehouse_id.id if self.picking_type_id else False,
            'receiving_location_id': self.location_dest_id.id,
            'product_id': move.product_id.id if move else False,
            'qty_received': move.product_uom_qty if move else 0.0,
            'uom_id': move.product_uom.id if move else False,
            'lot_id': lot.id if lot else False,
            'company_id': self.company_id.id,
        })
        inspection._ensure_template_lines()
        form_view = self.env.ref('dina_food_processing.view_dina_qc_form_incoming_physical', raise_if_not_found=False)
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'dina.qc.inspection',
            'res_id': inspection.id,
            'view_mode': 'form',
            'views': [(form_view.id, 'form')] if form_view else False,
            'target': 'current',
        }

    def action_view_dina_qc(self):
        self.ensure_one()
        # Find all inspections linked to this picking or to its origin purchase order
        domain = ['|', ('picking_id', '=', self.id), ('purchase_order_id', '=', self.purchase_id.id)] if hasattr(self, 'purchase_id') and self.purchase_id else [('picking_id', '=', self.id)]
        inspections = self.env['dina.qc.inspection'].search(domain)
        # Link any unlinked PO inspections to this picking
        unlinked = inspections.filtered(lambda i: not i.picking_id)
        if unlinked:
            unlinked.write({'picking_id': self.id})
        inspections._ensure_template_lines()
        
        # If no inspections found, create incoming physical inspection
        if not inspections:
            return self.action_create_incoming_qc()
        
        # If there's an incoming_physical inspection, open it directly
        physical = inspections.filtered(lambda i: i.inspection_type in ('incoming_physical', 'incoming'))[:1]
        if physical:
            form_view = self.env.ref('dina_food_processing.view_dina_qc_form_incoming_physical', raise_if_not_found=False)
            return {
                'type': 'ir.actions.act_window',
                'name': _('Incoming QC'),
                'res_model': 'dina.qc.inspection',
                'res_id': physical.id,
                'view_mode': 'form',
                'views': [(form_view.id, 'form')] if form_view else False,
                'target': 'current',
            }
        
        return {
            'type': 'ir.actions.act_window',
            'name': _('Incoming QC'),
            'res_model': 'dina.qc.inspection',
            'view_mode': 'list,form',
            'domain': [('id', 'in', inspections.ids)],
            'context': {'default_picking_id': self.id, 'default_inspection_type': 'incoming_physical'},
        }

    def action_view_dina_fs(self):
        self.ensure_one()
        inspection_type = 'transport' if self.picking_type_code == 'outgoing' else 'incoming'
        po = self.purchase_id if hasattr(self, 'purchase_id') and self.purchase_id else False
        domain = [('picking_id', '=', self.id)]
        if po:
            domain = ['|', ('picking_id', '=', self.id), ('purchase_order_id', '=', po.id)]
        fs_records = self.env['dina.fs.inspection'].search(domain)
        unlinked = fs_records.filtered(lambda f: not f.picking_id)
        if unlinked:
            unlinked.write({'picking_id': self.id})
        
        if len(fs_records) == 1:
            return fs_records._open_form()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Food Safety'),
            'res_model': 'dina.fs.inspection',
            'view_mode': 'list,form',
            'domain': [('id', 'in', fs_records.ids)],
            'context': {'default_picking_id': self.id, 'default_inspection_type': inspection_type},
        }

    def action_confirm(self):
        res = super().action_confirm()
        for picking in self:
            if (not picking.company_id._is_dina_qc_enabled()
                    and not (picking.picking_type_code == 'incoming' and picking.purchase_id and picking.purchase_id.dina_qc_needed)):
                continue
            if picking.picking_type_code == 'incoming' and hasattr(picking, 'purchase_id') and picking.purchase_id:
                picking.purchase_id._dina_create_incoming_qc()
                po_qc = picking.purchase_id.sudo().dina_qc_ids.filtered(lambda q: not q.picking_id)
                if po_qc:
                    po_qc.write({'picking_id': picking.id})
                    conditional_qc = po_qc.filtered(lambda qc: qc.state == 'done' and (qc.decision_incoming or qc.decision) in ('conditional', 'conditional_accept'))
                    for qc in conditional_qc:
                        concession = self.env['dina.rbqc.concession'].sudo().search([('inspection_id', '=', qc.id)], limit=1)
                        wh = picking.picking_type_id.warehouse_id
                        if concession:
                            concession.write({'picking_id': picking.id})
                        if wh.dina_cond_release_location_id:
                            picking.location_dest_id = wh.dina_cond_release_location_id.id
                            picking.move_ids.write({'location_dest_id': wh.dina_cond_release_location_id.id})
                po_fs = picking.purchase_id.sudo().dina_fs_ids.filtered(lambda f: not f.picking_id)
                if po_fs:
                    po_fs.write({'picking_id': picking.id})
                if picking.purchase_id.dina_qc_approval_status == 'approved':
                    picking.purchase_id._dina_route_incoming_receipts()
        return res

    def action_assign(self):
        res = super().action_assign()
        for picking in self:
            if picking.picking_type_code == 'outgoing':
                # Automatically unreserve any move lines that picked a lot on hold or rejected
                invalid_mls = picking.move_line_ids.filtered(
                    lambda ml: ml.lot_id and ml.lot_id.dina_qc_status in ('hold', 'rejected', 'conditional'))
                if invalid_mls:
                    invalid_names = ', '.join(set(invalid_mls.mapped('lot_id.name')))
                    # Unreserve the lot from the line so it is not reserved
                    invalid_mls.unlink()
                    picking.message_post(body=_(
                        'Quality Alert: Lot(s) "%s" were NOT reserved for delivery %s because they are REJECTED or on HOLD by Quality Control.'
                    ) % (invalid_names, picking.name))
        return res

    def _check_for_quality_checks(self):
        """Do not run Odoo's generic QC wizard after DINA incoming physical QC passes."""
        pickings_to_check = super()._check_for_quality_checks()
        dina_physical_qc_passed = self.filtered(
            lambda picking: picking.picking_type_code == 'incoming'
            and picking.purchase_id
            and picking.purchase_id.dina_qc_needed
            and picking.purchase_id._dina_incoming_gate_passed()
        )
        return pickings_to_check - dina_physical_qc_passed

    def button_validate(self):
        for picking in self:
            company = picking.company_id
            purchase = picking.purchase_id if hasattr(picking, 'purchase_id') and picking.purchase_id else False
            if picking.picking_type_code == 'incoming' and purchase and purchase.dina_qc_needed:
                if not purchase._dina_incoming_gate_passed():
                    raise UserError(_('Receipt %s is blocked until every product has a completed physical QC with an Accept or Conditional Acceptance decision.') % picking.name)
                wh = picking.picking_type_id.warehouse_id
                for move in picking.move_ids:
                    order_line = move.purchase_line_id or purchase.order_line.filtered(lambda line: line.product_id == move.product_id)[:1]
                    if not order_line:
                        continue
                    physical, lab, food_safety = purchase._dina_incoming_checks_for_line(order_line)
                    conditional = (physical.decision_incoming or physical.decision) in ('conditional', 'conditional_accept')
                    destination = wh.dina_cond_release_location_id if conditional else (wh.dina_prime_location_id or wh.lot_stock_id)
                    if not destination:
                        raise UserError(_('Configure the %s raw-material location on warehouse %s.') % ('Conditional Release' if conditional else 'Prime', wh.display_name))
                    move.location_dest_id = destination.id
                    move.move_line_ids.write({'location_dest_id': destination.id})
                    concession = self.env['dina.rbqc.concession'].sudo().search([('inspection_id', '=', physical.id)], limit=1) if conditional else self.env['dina.rbqc.concession'].sudo()
                    if conditional and not concession:
                        raise UserError(_('Conditional product %s requires a linked RBQC Concession Register record.') % move.product_id.display_name)
                    if concession:
                        concession.write({'picking_id': picking.id})
                    for move_line in move.move_line_ids.filtered('lot_id'):
                        physical.sudo().write({'lot_id': move_line.lot_id.id, 'batch_no': move_line.lot_id.name})
                        lab.sudo().write({'lot_id': move_line.lot_id.id, 'batch_no': move_line.lot_id.name})
                        food_safety.sudo().write({'lot_id': move_line.lot_id.id})
                        if concession:
                            concession.write({'lot_id': move_line.lot_id.id, 'qty_received': move_line.quantity or concession.qty_received})
                destinations = picking.move_ids.mapped('location_dest_id')
                if len(destinations) == 1:
                    picking.location_dest_id = destinations.id
            elif picking.picking_type_code == 'incoming' and company.dina_require_incoming_qc and not purchase:
                if picking.dina_qc_state == 'conditional':
                    wh = picking.picking_type_id.warehouse_id
                    allowed_locs = (wh.dina_cond_release_location_id | wh.dina_quarantine_location_id) if wh else self.env['stock.location']
                    has_concession = self.env['dina.rbqc.concession'].search([('picking_id', '=', picking.id)], limit=1)
                    if has_concession and not has_concession.lot_id:
                        move_line = picking.move_line_ids.filtered(lambda ml: ml.product_id == has_concession.product_id and ml.lot_id)[:1]
                        if move_line:
                            quantity = sum(picking.move_line_ids.filtered(lambda ml: ml.product_id == has_concession.product_id).mapped('quantity'))
                            has_concession.write({'lot_id': move_line.lot_id.id, 'qty_received': quantity or has_concession.qty_received})
                            if has_concession.inspection_id:
                                has_concession.inspection_id.write({'lot_id': move_line.lot_id.id, 'batch_no': move_line.lot_id.name})
                            move_line.lot_id.dina_apply_status('conditional')
                    if picking.location_dest_id not in allowed_locs or not has_concession:
                        raise UserError(_('Conditional receipts must be routed to Cond-Release or Quarantine with a linked Concession record.'))
                # Check for accepted QC linked to this picking or its PO
                po_id = False
                domain = ['|', ('picking_id', '=', picking.id), ('purchase_order_id', '=', po_id)] if po_id else [('picking_id', '=', picking.id)]
                qc_records = self.env['dina.qc.inspection'].search(domain)
                accepted = qc_records.filtered(
                    lambda rec: rec.state == 'done' and ((rec.decision_incoming or rec.decision) in ('accept', 'release') or
                        ((rec.decision_incoming or rec.decision) in ('conditional', 'conditional_accept') and self.env['dina.rbqc.concession'].search_count([('inspection_id', '=', rec.id)]))))
                if not accepted:
                    raise UserError(_(
                        'Receipt %s needs a submitted Incoming QC with decision Accept before it can be validated.'
                    ) % picking.name)
                blocked = picking.move_line_ids.lot_id.filtered(
                    lambda lot: lot.dina_qc_status in ('hold', 'rejected', 'conditional'))
                fs_block = picking.dina_fs_ids.filtered(
                    lambda rec: rec.state == 'done' and rec.decision in ('hold', 'reject'))
                if blocked or fs_block:
                    raise UserError(_(
                        'Receipt %s is blocked because the lot or the food-safety inspection is on hold or rejected.'
                    ) % picking.name)
            if picking.picking_type_code == 'outgoing':
                # --- Check 1: Strict block on lots with hold or rejected status ---
                blocked_lots = picking.move_line_ids.lot_id.filtered(
                    lambda lot: lot.dina_qc_status in ('hold', 'rejected'))
                if blocked_lots:
                    raise UserError(_(
                        'Delivery %s is STRICTLY BLOCKED: Contains Batch / Lot(s) "%s" which have been REJECTED or put on HOLD by Quality Control. '
                        'Dispatching rejected or non-compliant batches is prohibited.'
                    ) % (picking.name, ', '.join(blocked_lots.mapped('name'))))

                # --- Check 2: Block unreleased lots if company requires explicit release ---
                if company.dina_block_unreleased_delivery:
                    unreleased_lots = picking.move_line_ids.lot_id.filtered(
                    lambda lot: lot.dina_qc_status in ('none', 'conditional', 'hold', 'rejected'))
                    if unreleased_lots:
                        unreleased_names = ', '.join([f"{l.name} ({dict(l._fields['dina_qc_status'].selection).get(l.dina_qc_status)})" for l in unreleased_lots])
                        raise UserError(_(
                            'Delivery %s is BLOCKED: Batch / Lot(s) "%s" have not received a Quality Release decision. '
                            'Food products can only be delivered once released by Quality Control.'
                        ) % (picking.name, unreleased_names))

                # --- Check 3: Block products without lot tracking if finished QC is hold/reject ---
                untracked_moves = picking.move_ids.filtered(lambda m: m.product_id.tracking == 'none')
                if untracked_moves:
                    untracked_prod_ids = untracked_moves.mapped('product_id').ids
                    blocked_qc = self.env['dina.qc.inspection'].search([
                        ('product_id', 'in', untracked_prod_ids),
                        ('inspection_type', 'in', ('finished_physical', 'finished_lab')),
                        ('state', '=', 'done'),
                    ])
                    # Get the latest decision per product (most recent QC wins)
                    blocked_products = {}
                    for qc in blocked_qc.sorted('write_date'):
                        dec = qc.decision or qc.decision_finished
                        if dec:
                            blocked_products[qc.product_id.id] = (qc, dec)
                    for prod_id, (qc_rec, dec) in blocked_products.items():
                        if dec in ('hold', 'reject'):
                            raise UserError(_(
                                'Delivery %s is BLOCKED: Product "%s" has been %s by Quality Control inspection %s. '
                                'Dispatching this product is prohibited until a Release decision is issued.'
                            ) % (
                                picking.name,
                                qc_rec.product_id.display_name,
                                dec.upper(),
                                qc_rec.name,
                            ))
                
                if company.dina_block_unreleased_delivery:
                    accepted_fs = picking.dina_fs_ids.filtered(
                        lambda rec: rec.inspection_type == 'transport' and rec.state == 'done' and rec.decision == 'accept')
                    if not accepted_fs:
                        # Only require transport checklist if food safety module configured transport checklists
                        transport_checks = self.env['dina.fs.inspection'].search([
                            ('picking_id', '=', picking.id),
                            ('inspection_type', '=', 'transport')
                        ])
                        if transport_checks and not transport_checks.filtered(lambda r: r.state == 'done' and r.decision == 'accept'):
                            raise UserError(_(
                                'Delivery %s needs an accepted Transport, Traceability and Recall checklist before validation.'
                            ) % picking.name)
        result = super().button_validate()
        for picking in self.filtered(lambda p: p.picking_type_code == 'incoming' and p.state == 'done' and p.purchase_id and p.purchase_id.dina_qc_needed):
            po = picking.purchase_id.sudo()
            for move in picking.move_ids:
                line = move.purchase_line_id or po.order_line.filtered(lambda order_line: order_line.product_id == move.product_id)[:1]
                if not line:
                    continue
                physical, _lab, _fs = po._dina_incoming_checks_for_line(line)
                status = 'conditional' if (physical.decision_incoming or physical.decision) in ('conditional', 'conditional_accept') else 'accepted'
                move.move_line_ids.filtered('lot_id').mapped('lot_id').dina_apply_status(status)
        return result


class StockMove(models.Model):
    _inherit = 'stock.move'

    dina_actual_qty = fields.Float(string='Actual Quantity', digits='Product Unit of Measure')
    dina_qty_variance = fields.Float(
        string='Usage Variance',
        compute='_compute_dina_qty_variance',
        digits='Product Unit of Measure',
    )
    dina_actual_extraction_pct = fields.Float(
        string='Actual Extraction (%)',
        compute='_compute_dina_actual_extraction_pct',
        digits=(5, 2),
    )

    @api.depends('dina_actual_qty', 'product_uom_qty')
    def _compute_dina_qty_variance(self):
        for move in self:
            move.dina_qty_variance = (move.dina_actual_qty - move.product_uom_qty) if move.dina_actual_qty else 0.0

    @api.depends('quantity', 'product_uom_qty', 'production_id.qty_producing', 'production_id.product_qty', 'production_id.move_byproduct_ids.quantity', 'production_id.move_byproduct_ids.product_uom_qty')
    def _compute_dina_actual_extraction_pct(self):
        for move in self:
            mo = move.production_id
            if not mo or move not in mo.move_byproduct_ids:
                move.dina_actual_extraction_pct = 0.0
                continue
            output = mo.qty_producing or mo.product_qty or 0.0
            total_byproduct = sum((m.quantity or m.product_uom_qty) for m in mo.move_byproduct_ids)
            denom = output + total_byproduct
            bp_qty = move.quantity or move.product_uom_qty or 0.0
            move.dina_actual_extraction_pct = (bp_qty / denom * 100.0) if denom > 0 else 0.0


class MrpBom(models.Model):
    _inherit = 'mrp.bom'
    dina_extraction_pct = fields.Float(string='Standard / Target Extraction (%)', digits=(5, 2))
    dina_process_loss_pct = fields.Float(string='Process Loss (%)', digits=(5, 3))
    dina_total_input_qty = fields.Float(
        string='Total Grain Input (kg)',
        compute='_compute_dina_total_input_qty',
        store=True,
        digits='Product Unit of Measure',
    )
    dina_process_loss_qty = fields.Float(
        string='Process Loss (kg)',
        compute='_compute_dina_total_input_qty',
        store=True,
        digits='Product Unit of Measure',
    )
    dina_mass_balance_pct = fields.Float(
        string='Mass Balance Total (%)',
        compute='_compute_dina_mass_balance',
        digits=(5, 2),
    )

    @api.depends('product_qty', 'dina_extraction_pct', 'dina_process_loss_pct')
    def _compute_dina_total_input_qty(self):
        for bom in self:
            if bom.dina_extraction_pct > 0:
                bom.dina_total_input_qty = bom.product_qty / (bom.dina_extraction_pct / 100.0)
                bom.dina_process_loss_qty = bom.dina_total_input_qty * (bom.dina_process_loss_pct / 100.0)
            else:
                bom.dina_total_input_qty = 0.0
                bom.dina_process_loss_qty = 0.0

    @api.depends('dina_extraction_pct', 'dina_process_loss_pct', 'byproduct_ids.dina_extraction_pct')
    def _compute_dina_mass_balance(self):
        for bom in self:
            bp_total = sum(bom.byproduct_ids.mapped('dina_extraction_pct'))
            bom.dina_mass_balance_pct = bom.dina_extraction_pct + bp_total + bom.dina_process_loss_pct

    @api.onchange('product_qty', 'dina_extraction_pct')
    def _onchange_dina_extraction_recompute(self):
        if self.dina_extraction_pct <= 0:
            return
        total_input = self.product_qty / (self.dina_extraction_pct / 100.0)
        for line in self.bom_line_ids:
            if line.dina_ratio_pct > 0:
                line.product_qty = total_input * (line.dina_ratio_pct / 100.0)
        for bp in self.byproduct_ids:
            if bp.dina_extraction_pct > 0:
                bp.product_qty = total_input * (bp.dina_extraction_pct / 100.0)


class MrpBomLine(models.Model):
    _inherit = 'mrp.bom.line'

    dina_ratio_pct = fields.Float(string='Ratio (%)', digits=(5, 2))

    @api.onchange('dina_ratio_pct')
    def _onchange_dina_ratio_pct(self):
        if self.dina_ratio_pct > 0 and self.bom_id and self.bom_id.dina_extraction_pct > 0:
            total_input = self.bom_id.product_qty / (self.bom_id.dina_extraction_pct / 100.0)
            self.product_qty = total_input * (self.dina_ratio_pct / 100.0)


class MrpBomByproduct(models.Model):
    _inherit = 'mrp.bom.byproduct'
    dina_extraction_pct = fields.Float(string='Standard / Target Extraction (%)', digits=(6, 4))

    @api.onchange('dina_extraction_pct')
    def _onchange_dina_extraction_pct(self):
        if self.dina_extraction_pct > 0 and self.bom_id and self.bom_id.dina_extraction_pct > 0:
            total_input = self.bom_id.product_qty / (self.bom_id.dina_extraction_pct / 100.0)
            self.product_qty = total_input * (self.dina_extraction_pct / 100.0)


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    dina_line_id = fields.Many2one('dina.production.line', string='Production Line', tracking=True)
    dina_shift = fields.Selection([
        ('morning', 'Morning'),
        ('afternoon', 'Afternoon'),
        ('night', 'Night'),
    ], string='Shift')
    dina_batch_no = fields.Char(string='Batch No.', compute='_compute_dina_batch_no', store=True, readonly=False)
    dina_standard_extraction_pct = fields.Float(
        string='Standard Extraction (%)',
        related='bom_id.dina_extraction_pct',
        store=True,
        readonly=True,
    )
    dina_actual_extraction_pct = fields.Float(
        string='Actual Extraction (%)',
        compute='_compute_dina_extractions',
        store=True,
        digits=(5, 2),
    )
    dina_extraction_variance_pct = fields.Float(
        string='Extraction Variance (%)',
        compute='_compute_dina_extractions',
        store=True,
        digits=(5, 2),
    )

    @api.depends(
        'product_qty', 'qty_producing',
        'dina_standard_extraction_pct',
        'move_byproduct_ids.product_uom_qty', 'move_byproduct_ids.quantity',
    )
    def _compute_dina_extractions(self):
        for mo in self:
            output = mo.qty_producing or mo.product_qty or 0.0
            total_byproduct = sum((m.quantity or m.product_uom_qty) for m in mo.move_byproduct_ids)
            denom = output + total_byproduct
            mo.dina_actual_extraction_pct = (output / denom * 100.0) if denom > 0 else 0.0
            mo.dina_extraction_variance_pct = mo.dina_actual_extraction_pct - mo.dina_standard_extraction_pct
    dina_hold_state = fields.Selection([
        ('none', 'None'),
        ('on_hold', 'On Hold'),
        ('stopped', 'Stopped'),
    ], default='none', tracking=True)
    dina_hold_reason = fields.Text()
    dina_status = fields.Selection([
        ('draft', 'Draft'),
        ('scheduled', 'Scheduled'),
        ('running', 'Running'),
        ('on_hold', 'On Hold'),
        ('stopped', 'Stopped'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ], compute='_compute_dina_status', store=True)
    dina_material_state = fields.Selection([
        ('ready', 'Ready'),
        ('partial', 'Partial'),
        ('shortage', 'Shortage'),
    ], compute='_compute_dina_material_state', store=True)
    dina_planned_mt = fields.Float(compute='_compute_dina_mt', store=True, string='Planned (kg)')
    dina_produced_mt = fields.Float(compute='_compute_dina_mt', store=True, string='Produced (kg)')
    dina_wip_input_mt = fields.Float(string='WIP Input (kg)')
    dina_rework_mt = fields.Float(string='Rework (kg)')
    dina_rejects_mt = fields.Float(string='Rejects (kg)')
    dina_qc_ids = fields.One2many('dina.qc.inspection', 'production_id')
    qc_inspection_ids = fields.One2many('dina.qc.inspection', 'production_id', 'QC Inspections')
    dina_qc_count = fields.Integer(compute='_compute_dina_links')
    dina_in_process_count = fields.Integer(compute='_compute_dina_qc_counts', string='In-Process Inspections Count')
    dina_in_process_lab_count = fields.Integer(compute='_compute_dina_qc_counts', string='In-Process Lab Count')
    dina_in_process_sensory_count = fields.Integer(compute='_compute_dina_qc_counts', string='In-Process Sensory Count')
    qc_finished_count = fields.Integer(compute='_compute_qc_finished_count')
    dina_fs_ids = fields.One2many('dina.fs.inspection', 'production_id')
    dina_fs_count = fields.Integer(compute='_compute_dina_links')
    dina_downtime_ids = fields.One2many('dina.downtime', 'production_id')
    dina_downtime_count = fields.Integer(compute='_compute_dina_links')

    @api.depends('dina_qc_ids.inspection_type', 'dina_qc_ids.production_stage')
    def _compute_dina_qc_counts(self):
        for mo in self:
            in_process_inspections = mo.dina_qc_ids.filtered(
                lambda i: i.inspection_type == 'in_process' and i.production_stage != 'Physical / Sensory Inspection'
            )
            mo.dina_in_process_count = len(in_process_inspections)
            mo.dina_in_process_lab_count = len(mo.dina_qc_ids.filtered(
                lambda i: i.inspection_type == 'in_process_lab'
            ))
            mo.dina_in_process_sensory_count = len(mo.dina_qc_ids.filtered(
                lambda i: i.inspection_type == 'in_process' and i.production_stage == 'Physical / Sensory Inspection'
            ))

    @api.depends('dina_qc_ids.inspection_type')
    def _compute_qc_finished_count(self):
        for mo in self:
            mo.qc_finished_count = len(mo.dina_qc_ids.filtered(
                lambda i: i.inspection_type in ('finished', 'finished_physical', 'finished_lab')
            ))

    def button_start(self):
        """Standard Odoo button_start enhanced with full DINA QC & Work Order automation."""
        self._dina_check_raw_material_lots()
        res = super().button_start() if hasattr(super(), 'button_start') else True
        for production in self:
            if production.state == 'confirmed':
                production.write({'state': 'progress'})
            if production.workorder_ids:
                ready_wo = production.workorder_ids.filtered(lambda wo: wo.state in ('ready', 'waiting', 'pending'))[:1]
                if ready_wo and hasattr(ready_wo, 'button_start'):
                    try:
                        ready_wo.button_start()
                    except Exception:
                        pass
            production._dina_create_in_process_qc()
        return res

    def action_start(self):
        """Redirects to standard button_start for complete backward compatibility."""
        return self.button_start()

    def action_create_finished_qc(self):
        self.ensure_one()
        self._dina_create_finished_qc()
        return self.action_view_finished_qc()

    def action_view_in_process_qc(self):
        self.ensure_one()
        self.dina_qc_ids._ensure_template_lines()
        action = self.env['ir.actions.act_window']._for_xml_id('dina_food_processing.action_dina_qc_inprocess')
        action['name'] = _('In-Process Inspections')
        action['domain'] = [
            ('production_id', '=', self.id),
            ('inspection_type', '=', 'in_process'),
            ('production_stage', '!=', 'Physical / Sensory Inspection'),
        ]
        action['context'] = {
            'default_production_id': self.id,
            'default_product_id': self.product_id.id,
            'default_inspection_type': 'in_process',
            'default_production_stage': 'Production Stage Inspection',
        }
        inspections = self.dina_qc_ids.filtered(
            lambda i: i.inspection_type == 'in_process' and i.production_stage != 'Physical / Sensory Inspection'
        )
        if len(inspections) == 1:
            form_view = self.env.ref('dina_food_processing.view_dina_qc_form_in_process', raise_if_not_found=False)
            if form_view:
                action['views'] = [(form_view.id, 'form')]
            action['res_id'] = inspections.id
        return action

    def action_view_in_process_sensory_qc(self):
        self.ensure_one()
        self.dina_qc_ids._ensure_template_lines()
        action = self.env['ir.actions.act_window']._for_xml_id('dina_food_processing.action_dina_qc_inproc_sensory')
        action['name'] = _('In-Process - Physical/Sensory Inspection')
        action['domain'] = [
            ('production_id', '=', self.id),
            ('inspection_type', '=', 'in_process'),
            ('production_stage', '=', 'Physical / Sensory Inspection'),
        ]
        action['context'] = {
            'default_production_id': self.id,
            'default_product_id': self.product_id.id,
            'default_inspection_type': 'in_process',
            'default_production_stage': 'Physical / Sensory Inspection',
        }
        inspections = self.dina_qc_ids.filtered(
            lambda i: i.inspection_type == 'in_process' and i.production_stage == 'Physical / Sensory Inspection'
        )
        if len(inspections) == 1:
            form_view = self.env.ref('dina_food_processing.view_dina_qc_form_in_process', raise_if_not_found=False)
            if form_view:
                action['views'] = [(form_view.id, 'form')]
            action['res_id'] = inspections.id
        return action

    def action_view_in_process_lab_qc(self):
        self.ensure_one()
        self.dina_qc_ids._ensure_template_lines()
        action = self.env['ir.actions.act_window']._for_xml_id('dina_food_processing.action_dina_qc_in_process_lab')
        action['name'] = _('In-Process - Laboratory Testing')
        action['domain'] = [
            ('production_id', '=', self.id),
            ('inspection_type', '=', 'in_process_lab'),
        ]
        action['context'] = {
            'default_production_id': self.id,
            'default_product_id': self.product_id.id,
            'default_inspection_type': 'in_process_lab',
        }
        inspections = self.dina_qc_ids.filtered(lambda i: i.inspection_type == 'in_process_lab')
        if len(inspections) == 1:
            form_view = self.env.ref('dina_food_processing.view_dina_qc_form_in_process_lab', raise_if_not_found=False)
            if form_view:
                action['views'] = [(form_view.id, 'form')]
            action['res_id'] = inspections.id
        return action

    def action_view_finished_qc(self):
        self.ensure_one()
        self.dina_qc_ids._ensure_template_lines()
        action = self.env['ir.actions.act_window']._for_xml_id('dina_food_processing.action_dina_qc_finished_physical')
        action['name'] = _('Finished Product Quality Control & Release')
        action['domain'] = [('production_id', '=', self.id), ('inspection_type', 'in', ('finished', 'finished_physical'))]
        action['context'] = {
            'default_production_id': self.id,
            'default_product_id': self.product_id.id,
            'default_inspection_type': 'finished_physical',
        }
        physical = self.dina_qc_ids.filtered(
            lambda i: i.inspection_type in ('finished', 'finished_physical')
        )
        if not physical:
            created = self._dina_create_finished_qc()
            if created:
                physical = created
        if len(physical) == 1:
            form_view = self.env.ref('dina_food_processing.view_dina_qc_form_finished_physical', raise_if_not_found=False)
            if form_view:
                action['views'] = [(form_view.id, 'form')]
            action['res_id'] = physical.id
        elif len(physical) > 1:
            action['domain'] = [('id', 'in', physical.ids)]
        return action

    @api.depends('lot_producing_id.name')
    def _compute_dina_batch_no(self):
        for production in self:
            if production.lot_producing_id:
                production.dina_batch_no = production.lot_producing_id.name
                for qc in production.dina_qc_ids.filtered(lambda q: not q.lot_id or not q.batch_no):
                    qc.write({
                        'lot_id': production.lot_producing_id.id,
                        'batch_no': production.lot_producing_id.name,
                    })

    @api.depends('state', 'dina_hold_state')
    def _compute_dina_status(self):
        for production in self:
            if production.state == 'cancel':
                production.dina_status = 'cancelled'
            elif production.state == 'done':
                production.dina_status = 'completed'
            elif production.dina_hold_state == 'stopped':
                production.dina_status = 'stopped'
            elif production.dina_hold_state == 'on_hold':
                production.dina_status = 'on_hold'
            elif production.state in ('progress', 'to_close'):
                production.dina_status = 'running'
            elif production.state == 'confirmed':
                production.dina_status = 'scheduled'
            else:
                production.dina_status = 'draft'

    @api.depends('move_raw_ids.state', 'state')
    def _compute_dina_material_state(self):
        for production in self:
            # If standard Odoo components_availability_state is present, use it
            if hasattr(production, 'components_availability_state') and production.components_availability_state:
                if production.components_availability_state == 'available':
                    production.dina_material_state = 'ready'
                    continue
                elif production.components_availability_state in ('expected', 'late'):
                    production.dina_material_state = 'shortage'
                    continue

            # If standard reservation_state is present
            if hasattr(production, 'reservation_state') and production.reservation_state:
                if production.reservation_state == 'assigned':
                    production.dina_material_state = 'ready'
                    continue
                elif production.reservation_state in ('confirmed', 'waiting'):
                    production.dina_material_state = 'shortage'
                    continue

            raw_moves = production.move_raw_ids.filtered(lambda m: m.state != 'cancel')
            if not raw_moves:
                # If MO has no components or already done, it is ready / completed
                if production.state in ('done', 'to_close'):
                    production.dina_material_state = 'ready'
                else:
                    production.dina_material_state = 'ready'
                continue

            states = set(raw_moves.mapped('state'))
            if states <= {'assigned', 'done'}:
                production.dina_material_state = 'ready'
            elif states & {'assigned', 'partially_available', 'done'}:
                production.dina_material_state = 'partial'
            else:
                production.dina_material_state = 'shortage'

    @api.depends('product_qty', 'qty_producing', 'state', 'product_uom_id')
    def _compute_dina_mt(self):
        for production in self:
            produced = production.qty_produced or production.qty_producing
            production.dina_planned_mt = to_mt(self.env, production.product_qty, production.product_uom_id)
            production.dina_produced_mt = to_mt(self.env, produced, production.product_uom_id)

    def _compute_dina_links(self):
        for production in self:
            production.dina_qc_count = len(production.dina_qc_ids)
            production.dina_fs_count = len(production.dina_fs_ids)
            production.dina_downtime_count = len(production.dina_downtime_ids)

    def action_dina_hold(self):
        self.write({'dina_hold_state': 'on_hold'})
        for production in self:
            production.message_post(body=_('Production put on hold.'))
        return True

    def action_dina_stop(self):
        self.write({'dina_hold_state': 'stopped'})
        for production in self:
            production.message_post(body=_('Production stopped.'))
        return True

    def action_dina_resume(self):
        self.write({'dina_hold_state': 'none', 'dina_hold_reason': False})
        for production in self:
            production.message_post(body=_('Production resumed.'))
        return True

    def action_view_dina_qc(self):
        """Maintains backward compatibility by redirecting to In-Process Inspections view."""
        return self.action_view_in_process_qc()

    def action_view_dina_fs(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Food Safety Inspections'),
            'res_model': 'dina.fs.inspection',
            'view_mode': 'list,form',
            'domain': [('production_id', 'in', self.ids)],
            'context': {
                'default_production_id': self.id,
                'default_line_id': self.dina_line_id.id,
                'default_shift': self.dina_shift,
                'default_product_id': self.product_id.id,
                'default_lot_id': self.lot_producing_id.id or False,
                'default_warehouse_id': self.picking_type_id.warehouse_id.id if self.picking_type_id and self.picking_type_id.warehouse_id else False,
            },
        }

    def _dina_get_lot(self):
        """Helper to get or find batch / lot for this MO."""
        self.ensure_one()
        if self.lot_producing_id:
            return self.lot_producing_id
        for move in self.move_finished_ids:
            lot = move.move_line_ids.lot_id[:1]
            if lot:
                return lot
        if self.dina_batch_no:
            lot = self.env['stock.lot'].search([
                ('name', '=', self.dina_batch_no),
                ('product_id', '=', self.product_id.id)
            ], limit=1)
            if lot:
                return lot
        return False

    def action_trigger_fs_gmp(self):
        self.ensure_one()
        lot = self._dina_get_lot()
        return {
            'type': 'ir.actions.act_window',
            'name': _('GMP, Hygiene & Sanitation'),
            'res_model': 'dina.fs.inspection',
            'view_mode': 'form',
            'views': [(self.env.ref('dina_food_processing.view_dina_fs_gmp_dashboard_form_redesigned').id, 'form')],
            'target': 'current',
            'context': {
                'default_inspection_type': 'gmp',
                'default_production_id': self.id,
                'default_line_id': self.dina_line_id.id,
                'default_shift': self.dina_shift,
                'default_product_id': self.product_id.id,
                'default_lot_id': lot.id if lot else False,
                'default_warehouse_id': self.picking_type_id.warehouse_id.id if self.picking_type_id and self.picking_type_id.warehouse_id else False,
            },
        }

    def action_trigger_fs_pest(self):
        self.ensure_one()
        lot = self._dina_get_lot()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Pest, Physical & Chemical Control'),
            'res_model': 'dina.fs.inspection',
            'view_mode': 'form',
            'views': [(self.env.ref('dina_food_processing.view_dina_fs_pest_dashboard_form_redesigned').id, 'form')],
            'target': 'current',
            'context': {
                'default_inspection_type': 'pest',
                'default_production_id': self.id,
                'default_line_id': self.dina_line_id.id,
                'default_shift': self.dina_shift,
                'default_product_id': self.product_id.id,
                'default_lot_id': lot.id if lot else False,
                'default_warehouse_id': self.picking_type_id.warehouse_id.id if self.picking_type_id and self.picking_type_id.warehouse_id else False,
            },
        }

    def action_trigger_fs_process(self):
        self.ensure_one()
        lot = self._dina_get_lot()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Process & Environmental Monitoring'),
            'res_model': 'dina.fs.inspection',
            'view_mode': 'form',
            'views': [(self.env.ref('dina_food_processing.view_dina_fs_process_form_redesigned').id, 'form')],
            'target': 'current',
            'context': {
                'default_inspection_type': 'process',
                'default_production_id': self.id,
                'default_line_id': self.dina_line_id.id,
                'default_shift': self.dina_shift,
                'default_product_id': self.product_id.id,
                'default_lot_id': lot.id if lot else False,
                'default_warehouse_id': self.picking_type_id.warehouse_id.id if self.picking_type_id and self.picking_type_id.warehouse_id else False,
            },
        }

    def action_view_dina_downtime(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Downtime'),
            'res_model': 'dina.downtime',
            'view_mode': 'list,form',
            'domain': [('production_id', 'in', self.ids)],
            'context': {'default_production_id': self.id, 'default_line_id': self.dina_line_id.id},
        }

    def action_produce_all(self):
        """Action when 'Produce All' button is pressed on MO.
        Creates and immediately opens Finished Product - Quality Inspection & Release.
        """
        for production in self:
            if not production.qty_producing and production.product_qty:
                production.qty_producing = production.product_qty
            created_insp = production._dina_create_finished_qc()
            if created_insp:
                form_view = self.env.ref('dina_food_processing.view_dina_qc_form_finished_physical', raise_if_not_found=False)
                return {
                    'type': 'ir.actions.act_window',
                    'name': _('Finished Product Quality Control & Release'),
                    'res_model': 'dina.qc.inspection',
                    'res_id': created_insp.id,
                    'view_mode': 'form',
                    'views': [(form_view.id, 'form')] if form_view else False,
                    'target': 'current',
                }
        return self.action_view_finished_qc()

    def _check_gmp_precondition(self):
        """Ensure Monthly and Weekly GMP, Hygiene & Sanitation checks are completed before manufacturing."""
        from datetime import timedelta
        FsInspection = self.env['dina.fs.inspection'].sudo()
        now = fields.Datetime.now()
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        for mo in self:
            if not mo.company_id._is_dina_qc_enabled():
                continue
            monthly_ok = FsInspection.search_count([
                ('company_id', '=', mo.company_id.id),
                ('gmp_frequency', '=', 'monthly'),
                ('state', '=', 'done'),
                ('inspection_datetime', '>=', month_start),
            ])
            if not monthly_ok:
                raise UserError(_(
                    'Cannot start Manufacturing Order %s: Monthly GMP, Hygiene & Sanitation check for this month is not completed.'
                ) % mo.name)
            weekly_ok = FsInspection.search_count([
                ('company_id', '=', mo.company_id.id),
                ('gmp_frequency', '=', 'weekly'),
                ('state', '=', 'done'),
                ('inspection_datetime', '>=', week_start),
            ])
            if not weekly_ok:
                raise UserError(_(
                    'Cannot start Manufacturing Order %s: Weekly GMP, Hygiene & Sanitation check for this week is not completed.'
                ) % mo.name)

    def action_confirm(self):
        self._dina_check_raw_material_lots()
        self._check_gmp_precondition()
        return super().action_confirm()

    def _dina_check_raw_material_lots(self):
        blocked = self.mapped('move_raw_ids.move_line_ids.lot_id').filtered(
            lambda lot: lot.dina_qc_status in ('hold', 'rejected', 'conditional'))
        if blocked:
            raise UserError(_('Cannot mill blocked/conditional raw material lots (%s). Pass a Sheet 2 follow-up check (Release to Prime Stock) or execute a Sheet 3 Grist Blend first.') % ', '.join(blocked.mapped('name')))

    def button_mark_done(self):
        """Override to ensure finished product QC and auto-assign lot numbers before completion."""
        for production in self:
            production._dina_check_raw_material_lots()
            if not production.qty_producing and production.product_qty:
                production.qty_producing = production.product_qty
            
            # Ensure main finished product lot is generated if tracked
            if production.product_id.tracking in ('lot', 'serial') and not production.lot_producing_id:
                production.action_generate_serial()

            # Ensure all tracked raw moves have an assigned lot
            for move in production.move_raw_ids:
                if move.product_id.tracking in ('lot', 'serial'):
                    for ml in move.move_line_ids:
                        if not ml.lot_id:
                            lot = self.env['stock.lot'].search([
                                ('product_id', '=', move.product_id.id),
                                ('company_id', 'in', (production.company_id.id, False))
                            ], limit=1)
                            if not lot:
                                lot = self.env['stock.lot'].create({
                                    'name': f"LOT-{move.product_id.default_code or move.product_id.name[:8]}-AUTO",
                                    'product_id': move.product_id.id,
                                    'company_id': production.company_id.id,
                                    'dina_qc_status': 'accepted',
                                })
                            ml.lot_id = lot.id

            # Ensure all tracked finished byproduct moves have an assigned lot
            for move in production.move_finished_ids:
                if move.product_id != production.product_id and move.product_id.tracking in ('lot', 'serial'):
                    for ml in move.move_line_ids:
                        if not ml.lot_id:
                            lot = self.env['stock.lot'].search([
                                ('product_id', '=', move.product_id.id),
                                ('company_id', 'in', (production.company_id.id, False))
                            ], limit=1)
                            if not lot:
                                lot = self.env['stock.lot'].create({
                                    'name': f"LOT-{move.product_id.name[:10].upper().replace(' ', '')}-{fields.Date.today().strftime('%y%m%d')}",
                                    'product_id': move.product_id.id,
                                    'company_id': production.company_id.id,
                                    'dina_qc_status': 'accepted',
                                })
                            ml.lot_id = lot.id

            production._dina_create_finished_qc()
        
        # Check hold/stopped conditions
        for production in self:
            if production.dina_hold_state in ('on_hold', 'stopped'):
                raise UserError(_(
                    'Manufacturing order %s cannot be completed because it is %s: %s'
                ) % (production.name, production.dina_hold_state, production.dina_hold_reason or ''))
            
            # Check if any completed QC inspection is in rejected or hold state
            rejected_or_hold = production.dina_qc_ids.filtered(
                lambda i: i.state == 'done' and i.outcome in ('hold', 'ko')
            )
            if rejected_or_hold:
                raise UserError(_(
                    'Manufacturing order %s is blocked by QC inspection(s) on hold or rejected:\n%s'
                ) % (production.name, '\n'.join('- %s (%s)' % (i.name, i.outcome) for i in rejected_or_hold)))

            if production.company_id.dina_require_finished_release:
                released = self.env['dina.qc.inspection'].search([
                    ('production_id', '=', production.id),
                    ('inspection_type', 'in', ('finished', 'finished_physical')),
                    ('state', '=', 'done'),
                    ('decision', 'in', ('release', 'accept')),
                ], limit=1)
                if not released:
                    # When 'Produce' is clicked, trigger Finished Product QC inspection and open it directly for Release
                    qc_insp = production._dina_create_finished_qc()
                    form_view = self.env.ref('dina_food_processing.view_dina_qc_form_finished_physical', raise_if_not_found=False)
                    return {
                        'type': 'ir.actions.act_window',
                        'name': _('Finished Product Quality Inspection & Release'),
                        'res_model': 'dina.qc.inspection',
                        'res_id': qc_insp.id,
                        'view_mode': 'form',
                        'views': [(form_view.id, 'form')] if form_view else False,
                        'target': 'current',
                    }
        return super().button_mark_done()

    def _dina_create_in_process_qc(self):
        """
        Create In-Process Quality Control inspection for manufacturing order.
        Idempotent: checks for existing in-process stage inspection before creating.
        Called automatically when MO is started.
        """
        self.ensure_one()
        Inspection = self.env['dina.qc.inspection']
        template = self.env.ref('dina_food_processing.tmpl_in_process', raise_if_not_found=False)
        if not template:
            template = self.env['dina.qc.form.template'].search([('inspection_type', '=', 'in_process')], limit=1)

        existing = Inspection.search([
            ('production_id', '=', self.id),
            ('inspection_type', '=', 'in_process'),
            ('production_stage', '!=', 'Physical / Sensory Inspection'),
        ], limit=1)

        if not existing:
            vals = {
                'inspection_type': 'in_process',
                'production_id': self.id,
                'product_id': self.product_id.id,
                'lot_id': self.lot_producing_id.id if self.lot_producing_id else False,
                'batch_no': self.lot_producing_id.name or self.dina_batch_no or False,
                'line_id': self.dina_line_id.id if self.dina_line_id else False,
                'production_line_id': self.workorder_ids[:1].workcenter_id.id if self.workorder_ids else False,
                'shift': self.dina_shift,
                'qty_produced': self.qty_produced or self.product_qty,
                'qty_inspection': self.qty_producing or self.product_qty,
                'uom_id': self.product_uom_id.id,
                'company_id': self.company_id.id,
                'inspector_id': self.env.user.id,
                'qc_inspector_id': self.env.user.id,
                'production_date': self.date_start or fields.Datetime.now(),
                'production_stage': 'Production Stage Inspection',
                'product_category': self.product_id.categ_id.name if self.product_id.categ_id else False,
            }
            if template:
                vals['template_id'] = template.id
                vals['line_ids'] = [(0, 0, v) for v in template._line_vals()]
            Inspection.create(vals)
        return True

    def _dina_create_in_process_produce_qc(self):
        """
        Create In-Process - Laboratory Testing and In-Process - Physical/Sensory Inspection
        when 'Produce All' is pressed.
        Idempotent: checks for existing records before creating new ones.
        """
        self.ensure_one()
        Inspection = self.env['dina.qc.inspection']
        lab_template = self.env.ref('dina_food_processing.tmpl_in_process_lab', raise_if_not_found=False)
        sensory_template = self.env.ref('dina_food_processing.tmpl_in_process', raise_if_not_found=False)

        # Also ensure basic in-process stage inspection exists
        if self.dina_in_process_count == 0:
            self._dina_create_in_process_qc()

        parent_in_process = Inspection.search([
            ('production_id', '=', self.id),
            ('inspection_type', '=', 'in_process'),
            ('production_stage', '!=', 'Physical / Sensory Inspection'),
        ], limit=1)

        common_vals = {
            'production_id': self.id,
            'product_id': self.product_id.id,
            'lot_id': self.lot_producing_id.id if self.lot_producing_id else False,
            'batch_no': self.lot_producing_id.name or self.dina_batch_no or False,
            'line_id': self.dina_line_id.id if self.dina_line_id else False,
            'production_line_id': self.workorder_ids[:1].workcenter_id.id if self.workorder_ids else False,
            'shift': self.dina_shift,
            'qty_produced': self.qty_produced or self.product_qty,
            'qty_inspection': self.qty_producing or self.product_qty,
            'uom_id': self.product_uom_id.id,
            'company_id': self.company_id.id,
            'inspector_id': self.env.user.id,
            'qc_inspector_id': self.env.user.id,
            'production_date': self.date_start or fields.Datetime.now(),
            'product_category': self.product_id.categ_id.name if self.product_id.categ_id else False,
        }

        # 1. Create In-Process - Laboratory Testing
        existing_lab = Inspection.search([
            ('production_id', '=', self.id),
            ('inspection_type', '=', 'in_process_lab'),
        ], limit=1)
        if not existing_lab:
            lab_vals = common_vals.copy()
            lab_vals.update({
                'inspection_type': 'in_process_lab',
                'production_stage': 'Laboratory Testing',
            })
            if parent_in_process:
                lab_vals['parent_id'] = parent_in_process.id
            if lab_template:
                lab_vals['template_id'] = lab_template.id
                lab_vals['line_ids'] = [(0, 0, v) for v in lab_template._line_vals()]
            Inspection.create(lab_vals)

        # 2. Create In-Process - Physical/Sensory Inspection
        existing_sensory = Inspection.search([
            ('production_id', '=', self.id),
            ('inspection_type', '=', 'in_process'),
            ('production_stage', '=', 'Physical / Sensory Inspection'),
        ], limit=1)
        if not existing_sensory:
            sensory_vals = common_vals.copy()
            sensory_vals.update({
                'inspection_type': 'in_process',
                'production_stage': 'Physical / Sensory Inspection',
            })
            if sensory_template:
                sensory_vals['template_id'] = sensory_template.id
                sensory_vals['line_ids'] = [(0, 0, v) for v in sensory_template._line_vals()]
            Inspection.create(sensory_vals)

        return True

    def _dina_create_finished_qc(self):
        """
        Create finished product physical inspection (Quality Inspection & Release) for manufacturing order.
        Idempotent: checks for existing physical inspection before creating new one.
        Called automatically on 'Produce All' or MO completion.
        """
        self.ensure_one()
        Inspection = self.env['dina.qc.inspection']
        
        # Get product-specific finished release template first, fallback to generic
        physical_template = False
        if self.product_id:
            physical_template = self.env['dina.qc.form.template'].search([
                ('inspection_type', '=', 'finished_physical'),
                ('active', '=', True),
                ('product_ids', 'in', [self.product_id.id]),
            ], limit=1)
        if not physical_template:
            physical_template = self.env.ref('dina_food_processing.tmpl_finished_physical', raise_if_not_found=False)
        if not physical_template:
            physical_template = self.env['dina.qc.form.template'].search([('inspection_type', '=', 'finished_physical')], limit=1)
        
        # Extract product grade and pack size from product / variant
        grade = Inspection._extract_product_grade(self.product_id) if hasattr(Inspection, '_extract_product_grade') else False
        pack = Inspection._extract_pack_size(self.product_id) if hasattr(Inspection, '_extract_pack_size') else False
        
        # Determine Work Center: from work orders, BOM operations, or DINA line
        workcenter = False
        if self.workorder_ids:
            workcenter = self.workorder_ids[:1].workcenter_id
        elif self.bom_id and self.bom_id.operation_ids:
            workcenter = self.bom_id.operation_ids[:1].workcenter_id
        elif self.dina_line_id and hasattr(self.dina_line_id, 'workcenter_ids') and self.dina_line_id.workcenter_ids:
            workcenter = self.dina_line_id.workcenter_ids[:1]
        elif hasattr(self, 'company_id'):
            workcenter = self.env['mrp.workcenter'].search([('company_id', '=', self.company_id.id)], limit=1)

        common_vals = {
            'production_id': self.id,
            'product_id': self.product_id.id,
            'product_category': self.product_id.categ_id.name if self.product_id and self.product_id.categ_id else False,
            'product_grade': grade or 'Standard',
            'pack_size': pack or False,
            'lot_id': self.lot_producing_id.id if self.lot_producing_id else False,
            'batch_no': self.lot_producing_id.name or self.dina_batch_no or False,
            'line_id': self.dina_line_id.id if self.dina_line_id else False,
            'production_line_id': workcenter.id if workcenter else False,
            'shift': self.dina_shift,
            'qty_produced': self.qty_produced or self.product_qty,
            'qty_inspected': self.qty_producing or self.product_qty,
            'qty_inspection': self.qty_producing or self.product_qty,
            'uom_id': self.product_uom_id.id,
            'company_id': self.company_id.id,
            'inspector_id': self.env.user.id,
            'qc_inspector_id': self.env.user.id,
            'production_date': self.date_start or fields.Datetime.now(),
        }
        
        existing_physical = Inspection.search([
            ('production_id', '=', self.id),
            ('inspection_type', '=', 'finished_physical'),
        ], limit=1)
        
        if existing_physical:
            existing_physical._ensure_template_lines()
            # If batch_no, product_grade, or production_line_id was missing, backfill
            upd = {}
            if not existing_physical.batch_no and common_vals.get('batch_no'):
                upd['batch_no'] = common_vals['batch_no']
            if not existing_physical.lot_id and common_vals.get('lot_id'):
                upd['lot_id'] = common_vals['lot_id']
            if (not existing_physical.product_grade or existing_physical.product_grade == 'Standard') and grade:
                upd['product_grade'] = grade
            if not existing_physical.pack_size and pack:
                upd['pack_size'] = pack
            if not existing_physical.production_line_id and common_vals.get('production_line_id'):
                upd['production_line_id'] = common_vals['production_line_id']
            if upd:
                existing_physical.write(upd)
            return existing_physical
        
        physical_vals = common_vals.copy()
        physical_vals.update({
            'inspection_type': 'finished_physical',
        })
        if physical_template:
            physical_vals['template_id'] = physical_template.id
            line_vals = physical_template._line_vals()
            if line_vals:
                physical_vals['line_ids'] = [(0, 0, v) for v in line_vals]
        
        created_physical = Inspection.create(physical_vals)
        created_physical._ensure_template_lines()
        return created_physical


class MrpWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    qc_inspection_ids = fields.One2many('dina.qc.inspection', 'workorder_id', 'QC Inspections', copy=False)
    qc_count = fields.Integer(compute='_compute_qc_count', store=False)

    def _compute_qc_count(self):
        for wo in self:
            wo.qc_count = len(wo.qc_inspection_ids.filtered(lambda i: i.inspection_type in ('in_process', 'in_process_lab')))

    def _dina_inspection_vals(self, template, only_header=False):
        self.ensure_one()
        vals = {
            'workorder_id': self.id,
            'production_id': self.production_id.id,
            'product_id': self.product_id.id,
            'production_line_id': self.workcenter_id.id,
            'line_id': self.production_id.dina_line_id.id if self.production_id.dina_line_id else False,
            'shift': self.production_id.dina_shift,
            'lot_id': self.production_id.lot_producing_id.id if self.production_id.lot_producing_id else False,
            'batch_no': self.production_id.lot_producing_id.name or self.production_id.dina_batch_no or False,
            'product_category': self.product_id.categ_id.name,
            'inspector_id': self.env.user.id,
            'qc_inspector_id': self.env.user.id,
            'company_id': self.company_id.id,
            'factory_id': self.company_id.id,
            'production_stage': self.name,
        }
        if only_header:
            vals.pop('workorder_id', None)
            return vals
        vals['template_id'] = template.id
        vals['inspection_type'] = template.inspection_type
        return vals

    def _dina_create_inspections(self, auto_only=False, force=False):
        Insp, created = self.env['dina.qc.inspection'], self.env['dina.qc.inspection']
        templates = self.env['dina.qc.form.template'].search([('inspection_type', '=', 'in_process')])
        if not templates:
            tmpl = self.env.ref('dina_food_processing.tmpl_in_process', raise_if_not_found=False)
            if tmpl:
                templates = tmpl
        for wo in self:
            for t in templates:
                if auto_only and t.auto_create != 'wo_start':
                    continue
                if not t._matches(wo.workcenter_id, wo.product_id):
                    continue
                if not force:
                    if Insp.search_count([('workorder_id', '=', wo.id), ('template_id', '=', t.id)]):
                        continue
                    if Insp.search_count([('workorder_id', '=', wo.id), ('inspection_type', '=', t.inspection_type)]):
                        continue
                created |= Insp.create(wo._dina_inspection_vals(t))
        return created

    def action_qc_check(self):
        """Unified QC button for work order: opens existing QC inspection if already present, or creates one if none exists."""
        self.ensure_one()
        inspections = self.qc_inspection_ids.filtered(lambda i: i.inspection_type in ('in_process', 'in_process_lab'))
        if not inspections:
            inspections = self._dina_create_inspections(force=True)
        if len(inspections) == 1:
            return inspections._open_form()
        return self.action_view_qc()

    def action_create_qc(self):
        """Allows creating multiple/re-inspections per work order on demand."""
        self.ensure_one()
        # If inspections already exist, create a new round/inspection
        existing = self.qc_inspection_ids.filtered(lambda i: i.inspection_type == 'in_process')
        if existing:
            last_insp = existing.sorted(lambda i: i.id, reverse=True)[:1]
            if last_insp.has_unresolved_fails or last_insp.state == 'done':
                return last_insp.action_trigger_reinspection()
        created = self._dina_create_inspections(force=True)
        if len(created) == 1:
            return created._open_form()
        return self.action_view_qc()

    def action_view_qc(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('QC Inspections'),
            'res_model': 'dina.qc.inspection',
            'view_mode': 'list,form',
            'domain': [('workorder_id', '=', self.id)],
            'context': {'default_workorder_id': self.id, 'default_production_id': self.production_id.id},
        }

    def button_start(self):
        res = super().button_start()
        self._dina_create_inspections(auto_only=True)
        if self.production_id:
            self.production_id._dina_create_in_process_qc()
        return res

    def button_finish(self):
        if hasattr(self.env['dina.qc.inspection'], '_check_blocking'):
            self.env['dina.qc.inspection']._check_blocking(self.qc_inspection_ids)
        return super().button_finish()
