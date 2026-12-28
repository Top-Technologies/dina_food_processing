# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    dina_qc_needed = fields.Boolean(
        string='Quality Check Needed',
        default=False,
        tracking=True,
        help='Check this box if Food Safety / Quality Control inspection is required for this sale.',
    )
    dina_fs_ids = fields.One2many('dina.fs.inspection', 'sale_order_id', string='Food Safety Inspections')
    dina_fs_count = fields.Integer(compute='_compute_dina_fs_count', string='FS Inspections Count')
    dina_fs_transport_count = fields.Integer(compute='_compute_dina_fs_count', string='Transport Inspection Count')

    @api.depends('dina_fs_ids')
    def _compute_dina_fs_count(self):
        for so in self:
            so.dina_fs_count = len(so.dina_fs_ids)
            so.dina_fs_transport_count = len(so.dina_fs_ids.filtered(
                lambda i: i.inspection_type == 'transport'
            ))

    def action_confirm(self):
        """Override to check rejected batches and create transport food safety inspection only when Quality Check Needed is checked."""
        qc_orders = self.filtered(lambda o: o.dina_qc_needed and o.company_id._is_dina_qc_enabled())
        # 1. Check if any line has a rejected batch / lot
        for so in qc_orders:
            for line in so.order_line:
                if line.lot_id and line.lot_id.dina_qc_status in ('rejected', 'hold'):
                    raise UserError(_(
                        'Cannot confirm Sales Order %s: Selected Batch / Lot "%s" for product "%s" has quality status "%s". Selling rejected or on-hold batches is strictly prohibited.'
                    ) % (so.name, line.lot_id.name, line.product_id.display_name, line.lot_id.dina_qc_status.upper()))
                
                # If no lot is directly assigned on the line, verify if all available lots of this product are rejected
                elif line.product_id and line.product_id.tracking in ('lot', 'serial'):
                    available_lots = self.env['stock.lot'].search([('product_id', '=', line.product_id.id)])
                    if available_lots and all(l.dina_qc_status == 'rejected' for l in available_lots):
                        raise UserError(_(
                            'Cannot confirm Sales Order %s: All batches for product "%s" are REJECTED by Quality Control.'
                        ) % (so.name, line.product_id.display_name))

        # 2. Create transport inspection before confirmation for orders needing QC
        if qc_orders:
            qc_orders._dina_create_transport_inspection()
        
        # 3. Call super to perform standard confirmation
        return super().action_confirm()

    def _dina_create_transport_inspection(self):
        """
        Create transport, traceability & recall inspection for sales order.
        Idempotent: checks for existing records before creating new ones.
        """
        Inspection = self.env['dina.fs.inspection']
        
        # Get the transport check type
        transport_check_type = self.env['dina.fs.check.type'].search([
            ('code', '=', 'transport'),
            ('category', '=', 'transport'),
        ], limit=1)
        
        for so in self:
            # Check if transport inspection already exists (idempotency)
            existing_inspection = Inspection.search([
                ('sale_order_id', '=', so.id),
                ('inspection_type', '=', 'transport'),
            ], limit=1)
            
            if existing_inspection:
                # Already exists, skip creation
                continue
            
            # Prepare inspection values
            wh = getattr(so, 'warehouse_id', False) or self.env['stock.warehouse'].search([('company_id', '=', so.company_id.id)], limit=1)
            inspection_vals = {
                'inspection_type': 'transport',
                'sale_order_id': so.id,
                'partner_id': so.partner_id.id,
                'warehouse_id': wh.id if wh else False,
                'company_id': so.company_id.id,
                'inspector_id': self.env.user.id,
                'destination': so.partner_shipping_id.display_name if so.partner_shipping_id else so.partner_id.display_name,
            }
            
            # Add check type if found
            if transport_check_type:
                inspection_vals['check_type_id'] = transport_check_type.id
            
            # Get first order line for product reference (if multiple products, inspector will review all)
            if so.order_line:
                non_service = so.order_line.filtered(lambda l: l.product_id.type != 'service')
                lines_with_lot = non_service.filtered(lambda l: l.lot_id)
                chosen_line = lines_with_lot[:1] if lines_with_lot else (non_service[:1] or so.order_line[:1])
                
                # Auto-fetch batch / lot and shift
                assigned_lot = chosen_line.lot_id
                if not assigned_lot and chosen_line.product_id:
                    assigned_lot = self.env['stock.lot'].search([
                        ('product_id', '=', chosen_line.product_id.id),
                        ('dina_qc_status', 'in', ('released', 'accepted', 'none')),
                    ], order='id desc', limit=1)

                shift = Inspection._find_lot_production_shift(assigned_lot) if hasattr(Inspection, '_find_lot_production_shift') else False
                inspection_vals.update({
                    'product_id': chosen_line.product_id.id,
                    'lot_id': assigned_lot.id if assigned_lot else False,
                    'shift': shift or False,
                    'qty_received': sum(non_service.mapped('product_uom_qty')) if non_service else sum(so.order_line.mapped('product_uom_qty')),
                    'uom_id': chosen_line.product_uom.id,
                })
            
            # Create the inspection (lines are automatically populated by create / _ensure_template_lines)
            inspection = Inspection.create(inspection_vals)
            
            # Load template lines ONLY if inspection has no lines yet
            if not inspection.line_ids and transport_check_type and transport_check_type.template_line_ids:
                line_vals = []
                for template_line in transport_check_type.template_line_ids:
                    line_vals.append((0, 0, {
                        'sequence': template_line.sequence,
                        'name': template_line.name,
                        'requirement': template_line.requirement,
                        'frequency': template_line.frequency,
                    }))
                if line_vals:
                    inspection.write({'line_ids': line_vals})
        
        return True

    def action_view_dina_fs(self):
        """Smart button action to view food safety inspections."""
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('dina_food_processing.action_dina_fs_transport')
        action['domain'] = [('sale_order_id', '=', self.id)]
        wh = getattr(self, 'warehouse_id', False) or self.env['stock.warehouse'].search([('company_id', '=', self.company_id.id)], limit=1)
        action['context'] = {
            'default_sale_order_id': self.id,
            'default_partner_id': self.partner_id.id,
            'default_warehouse_id': wh.id if wh else False,
            'default_inspection_type': 'transport',
        }
        return action


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    lot_id = fields.Many2one(
        'stock.lot', 
        string='Batch / Lot', 
        domain="[('product_id', '=', product_id), ('dina_qc_status', 'not in', ('rejected', 'hold'))]",
        help='Batch / Lot allocated for sale. Rejected or On-Hold lots cannot be selected.'
    )
    dina_fs_ids = fields.One2many('dina.fs.inspection', compute='_compute_dina_fs_ids', string='FS Inspections')
    dina_fs_count = fields.Integer(compute='_compute_dina_fs_ids', string='FS Count')

    @api.onchange('lot_id')
    def _onchange_lot_id_dina_qc(self):
        if self.lot_id and self.lot_id.dina_qc_status in ('rejected', 'hold'):
            status = self.lot_id.dina_qc_status
            lot_name = self.lot_id.name
            self.lot_id = False
            return {
                'warning': {
                    'title': _('Rejected / Blocked Batch'),
                    'message': _('Batch "%s" has Quality Status: %s. You cannot sell a rejected or held batch.') % (lot_name, status.upper())
                }
            }

    @api.constrains('lot_id')
    def _check_lot_qc_status(self):
        for line in self:
            if line.lot_id and line.lot_id.dina_qc_status in ('rejected', 'hold'):
                raise UserError(_(
                    'Batch / Lot "%s" is in status "%s" and cannot be sold.'
                ) % (line.lot_id.name, line.lot_id.dina_qc_status.upper()))

    @api.depends('order_id.dina_fs_ids', 'product_id')
    def _compute_dina_fs_ids(self):
        for line in self:
            # Transport inspection typically covers the whole order, not individual lines
            line.dina_fs_ids = line.order_id.dina_fs_ids.filtered(
                lambda i: i.inspection_type == 'transport'
            )
            line.dina_fs_count = len(line.dina_fs_ids)
