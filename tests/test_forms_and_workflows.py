# -*- coding: utf-8 -*-
from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class DinaWorkflowTestBase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, mail_create_nolog=True))
        cls.company = cls.env.company
        cls.uom_unit = cls.env.ref('uom.product_uom_unit')
        cls.uom_kg = cls.env.ref('uom.product_uom_kgm')
        cls.partner = cls.env['res.partner'].create({
            'name': 'DINA Test Partner',
            'supplier_rank': 1,
            'customer_rank': 1,
        })
        cls.finished_product = cls.env['product.product'].create({
            'name': 'DINA Test Finished Product',
            'type': 'consu',
            'is_storable': True,
            'uom_id': cls.uom_kg.id,
            'uom_po_id': cls.uom_kg.id,
            'list_price': 10.0,
            'standard_price': 5.0,
        })
        cls.component_product = cls.env['product.product'].create({
            'name': 'DINA Test Raw Material',
            'type': 'consu',
            'is_storable': True,
            'uom_id': cls.uom_kg.id,
            'uom_po_id': cls.uom_kg.id,
            'standard_price': 2.0,
        })

    def _create_purchase_order(self, qty=10.0):
        return self.env['purchase.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'product_id': self.component_product.id,
                'product_qty': qty,
                'product_uom': self.component_product.uom_po_id.id,
                'price_unit': 2.0,
                'date_planned': fields.Datetime.now(),
                'taxes_id': [(6, 0, [])],
            })],
        })

    def _create_sale_order(self, qty=4.0):
        return self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'product_id': self.finished_product.id,
                'product_uom_qty': qty,
                'product_uom': self.finished_product.uom_id.id,
                'price_unit': 10.0,
                'tax_id': [(6, 0, [])],
            })],
        })

    def _create_manufacturing_order(self, qty=5.0):
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.finished_product.product_tmpl_id.id,
            'product_qty': 1.0,
            'product_uom_id': self.finished_product.uom_id.id,
            'bom_line_ids': [(0, 0, {
                'product_id': self.component_product.id,
                'product_qty': 1.0,
                'product_uom_id': self.component_product.uom_id.id,
            })],
        })
        return self.env['mrp.production'].create({
            'product_id': self.finished_product.id,
            'bom_id': bom.id,
            'product_qty': qty,
            'product_uom_id': self.finished_product.uom_id.id,
        })

    def _give_stock(self, product, qty):
        self.env['stock.quant']._update_available_quantity(
            product, self.env.ref('stock.stock_location_stock'), qty
        )


@tagged('post_install', '-at_install')
class TestDinaFormViews(DinaWorkflowTestBase):

    def _load_form(self, view_xmlid):
        view = self.env.ref(view_xmlid)
        result = self.env['ir.ui.view'].get_views([(view.id, 'form')])
        self.assertIn('form', result['views'])
        return result['views']['form']['arch']

    def test_qc_inspection_forms_load(self):
        for xmlid in (
            'dina_food_processing.view_dina_qc_incoming_form',
            'dina_food_processing.view_dina_qc_inprocess_form',
            'dina_food_processing.view_dina_qc_finished_form',
        ):
            with self.subTest(view=xmlid):
                arch = self._load_form(xmlid)
                self.assertIn('<form', arch)
                self.assertIn('state', arch)

    def test_food_safety_transport_form_loads(self):
        arch = self._load_form('dina_food_processing.view_dina_fs_transport_form')
        self.assertIn('sale_order_id', arch)
        self.assertIn('line_ids', arch)

    def test_purchase_form_extension_loads(self):
        arch = self._load_form('purchase.purchase_order_form')
        self.assertIn('action_view_dina_qc', arch)
        self.assertIn('dina_qc_count', arch)

    def test_sale_form_extension_loads(self):
        arch = self._load_form('sale.view_order_form')
        self.assertIn('action_view_dina_fs', arch)
        self.assertIn('dina_fs_count', arch)

    def test_manufacturing_form_extension_loads(self):
        arch = self._load_form('mrp.mrp_production_form_view')
        self.assertIn('action_view_in_process_qc', arch)
        self.assertIn('action_view_in_process_lab_qc', arch)
        self.assertIn('action_view_in_process_sensory_qc', arch)
        self.assertIn('action_view_finished_qc', arch)
        self.assertIn('dina_line_id', arch)
        self.assertIn('dina_hold_state', arch)


@tagged('post_install', '-at_install')
class TestPurchaseWorkflow(DinaWorkflowTestBase):

    def test_confirm_creates_incoming_inspections(self):
        po = self._create_purchase_order()
        po.button_confirm()

        self.assertEqual(po.state, 'purchase')
        self.assertEqual(len(po.dina_qc_ids), 2)
        self.assertEqual(po.dina_qc_count, 2)
        self.assertEqual(po.dina_qc_incoming_count, 2)

        inspections = po.dina_qc_ids
        self.assertEqual(
            set(inspections.mapped('inspection_type')),
            {'incoming_physical', 'incoming_lab'},
        )
        for inspection in inspections:
            self.assertEqual(inspection.purchase_order_id, po)
            self.assertEqual(inspection.purchase_line_id, po.order_line[:1])
            self.assertEqual(inspection.partner_id, self.partner)
            self.assertEqual(inspection.product_id, self.component_product)
            self.assertEqual(inspection.qty_received, 10.0)
            self.assertTrue(inspection.template_id)

    def test_confirm_is_idempotent(self):
        po = self._create_purchase_order()
        po.button_confirm()
        po._dina_create_incoming_qc()
        po._dina_create_incoming_qc()
        self.assertEqual(len(po.dina_qc_ids), 2)

    def test_smart_button_action(self):
        po = self._create_purchase_order()
        po.button_confirm()
        action = po.action_view_dina_qc()
        self.assertEqual(action['res_model'], 'dina.qc.inspection')
        self.assertEqual(action['domain'], [('purchase_order_id', '=', po.id)])


@tagged('post_install', '-at_install')
class TestSaleWorkflow(DinaWorkflowTestBase):

    def test_confirm_creates_transport_inspection(self):
        so = self._create_sale_order()
        so.action_confirm()

        self.assertEqual(so.state, 'sale')
        self.assertEqual(len(so.dina_fs_ids), 1)
        self.assertEqual(so.dina_fs_count, 1)
        self.assertEqual(so.dina_fs_transport_count, 1)

        inspection = so.dina_fs_ids
        self.assertEqual(inspection.inspection_type, 'transport')
        self.assertEqual(inspection.sale_order_id, so)
        self.assertEqual(inspection.partner_id, self.partner)
        self.assertEqual(inspection.product_id, self.finished_product)
        self.assertEqual(inspection.qty_received, 4.0)
        self.assertTrue(inspection.check_type_id)
        self.assertTrue(inspection.line_ids)
        self.assertEqual(
            set(inspection.line_ids.mapped('name')),
            set(inspection.check_type_id.template_line_ids.mapped('name')),
        )

    def test_confirm_is_idempotent(self):
        so = self._create_sale_order()
        so.action_confirm()
        so._dina_create_transport_inspection()
        so._dina_create_transport_inspection()
        self.assertEqual(len(so.dina_fs_ids), 1)

    def test_smart_button_action(self):
        so = self._create_sale_order()
        so.action_confirm()
        action = so.action_view_dina_fs()
        self.assertEqual(action['res_model'], 'dina.fs.inspection')
        self.assertEqual(action['domain'], [('sale_order_id', '=', so.id)])


@tagged('post_install', '-at_install')
class TestManufacturingWorkflow(DinaWorkflowTestBase):

    def test_start_creates_in_process_inspection(self):
        mo = self._create_manufacturing_order()
        mo.action_confirm()
        mo.action_start()

        self.assertEqual(mo.state, 'progress')
        self.assertEqual(mo.dina_in_process_count, 1)
        inspection = mo.dina_qc_ids.filtered(
            lambda i: i.inspection_type == 'in_process'
            and i.production_stage != 'Physical / Sensory Inspection'
        )
        self.assertEqual(len(inspection), 1)
        self.assertEqual(inspection.production_id, mo)
        self.assertEqual(inspection.product_id, self.finished_product)
        self.assertTrue(inspection.template_id)

        mo._dina_create_in_process_qc()
        self.assertEqual(mo.dina_in_process_count, 1)

    def test_produce_all_creates_in_process_lab_sensory_and_finished(self):
        self._give_stock(self.component_product, 100.0)
        mo = self._create_manufacturing_order(qty=5.0)
        mo.action_confirm()
        mo.action_assign()
        mo.action_start()
        mo.qty_producing = mo.product_qty
        for move in mo.move_raw_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        mo.with_context(skip_backorder=True).action_produce_all()

        self.assertEqual(mo.state, 'done')
        self.assertEqual(mo.dina_in_process_count, 1)
        self.assertEqual(mo.dina_in_process_lab_count, 1)
        self.assertEqual(mo.dina_in_process_sensory_count, 1)
        self.assertEqual(mo.qc_finished_count, 2)

        types = set(mo.dina_qc_ids.mapped('inspection_type'))
        self.assertTrue({'in_process', 'in_process_lab', 'finished_physical', 'finished_lab'} <= types)

        lab = mo.dina_qc_ids.filtered(lambda i: i.inspection_type == 'in_process_lab')
        self.assertEqual(lab.parent_id, mo.dina_qc_ids.filtered(
            lambda i: i.inspection_type == 'in_process'
            and i.production_stage != 'Physical / Sensory Inspection'
        ))
        for inspection in mo.dina_qc_ids:
            self.assertEqual(inspection.production_id, mo)
            self.assertEqual(inspection.product_id, self.finished_product)
            self.assertTrue(inspection.template_id)

    def test_produce_all_is_idempotent(self):
        mo = self._create_manufacturing_order()
        mo.action_confirm()
        mo.action_start()
        mo._dina_create_in_process_produce_qc()
        mo._dina_create_in_process_produce_qc()
        mo._dina_create_finished_qc()
        mo._dina_create_finished_qc()

        self.assertEqual(mo.dina_in_process_count, 1)
        self.assertEqual(mo.dina_in_process_lab_count, 1)
        self.assertEqual(mo.dina_in_process_sensory_count, 1)
        self.assertEqual(mo.qc_finished_count, 2)

    def test_smart_button_actions(self):
        mo = self._create_manufacturing_order()
        mo.action_confirm()
        mo.action_start()
        mo._dina_create_in_process_produce_qc()
        mo._dina_create_finished_qc()

        self.assertEqual(mo.action_view_in_process_qc()['res_model'], 'dina.qc.inspection')
        self.assertEqual(mo.action_view_in_process_lab_qc()['res_model'], 'dina.qc.inspection')
        self.assertEqual(mo.action_view_in_process_sensory_qc()['res_model'], 'dina.qc.inspection')
        self.assertEqual(mo.action_view_finished_qc()['res_model'], 'dina.qc.inspection')
