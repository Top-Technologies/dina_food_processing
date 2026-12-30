{
    'name': 'DINA Food Processing & Quality',
    'version': '18.0.2.2.0',
    'summary': 'Production, quality control with lab spreadsheets, and food safety integrated with Inventory & MRP',
    'category': 'Manufacturing/Quality',
    'author': 'DINA Food Processing',
    'depends': ['base', 'mail', 'product', 'uom', 'stock', 'purchase', 'sale', 'sale_stock', 'mrp', 'quality_control', 'spreadsheet_edition', 'maintenance', 'hr', 'helpdesk', 'approvals'],
    'data': [
        # Security
        'security/security.xml',
        'security/ir.model.access.csv',
        'security/ir_rule.xml',
        
        # Data
        'data/sequence.xml',
        'data/bom_data.xml',
        'data/workcenter_routing_data.xml',
        'data/she_cron.xml',
        'data/dina.lookup.csv',
        'data/dina.production.line.csv',
        'data/dina.downtime.reason.csv',
        'data/dina.qc.template.line.csv',
        'data/dina.fs.check.type.csv',
        'data/dina.fs.template.line.csv',
        'data/qc_templates.xml',
        'data/finished_qc_templates.xml',
        'data/rbqc_specs_data.xml',
        
        # Wizards
        'wizard/import_quality_template_views.xml',

        # Views - Configuration
        'views/res_config_views.xml',
        'views/lookup_views.xml',
        
        # Views - Production
        'views/production_views.xml',
        
        # Views - Quality Control
        'views/qc_template_forms.xml',
        'views/qc_template_menus.xml',
        'views/qc_inspection_views.xml',
        'views/qc_incoming_redesigned.xml',
        'views/qc_inprocess_redesigned.xml',
        'views/qc_lab_views.xml',
        
        # Views - Food Safety
        'views/fs_config_views.xml',
        'views/fs_gmp_dashboard_redesigned.xml',
        'views/fs_pest_dashboard_redesigned.xml',
        'views/fs_incoming_redesigned.xml',
        'views/fs_process_redesigned.xml',
        'views/fs_transport_redesigned.xml',
        'views/fs_inspection_views.xml',
        'views/fs_incident_views.xml',
        'views/fs_incident_redesigned.xml',
        
        # Views - Stock & MRP Extensions
        'views/stock_mrp_views.xml',
        'views/she_views.xml',
        'views/rbqc_views.xml',
        'views/qc_mrp_workorder_views.xml',
        'views/purchase_sale_views.xml',
        'views/approval_qc_review.xml',
        
        # Dashboards
        'views/dashboard_actions.xml',
        
        # Menus
        'views/menus.xml',
        # This file creates a menu under menu_dina_production_root.
        # Load it after the root menus above.
        'views/weekly_schedule_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'dina_food_processing/static/src/scss/dina_theme.scss',
            'dina_food_processing/static/src/scss/dina_dashboard.scss',
            'dina_food_processing/static/src/scss/dina_qc.scss',
            'dina_food_processing/static/src/scss/dina_forms.scss',
            'dina_food_processing/static/src/scss/dina_fs_dashboard.scss',
            'dina_food_processing/static/src/js/dina_dashboard.js',
            'dina_food_processing/static/src/js/dina_result_radio.js',
            'dina_food_processing/static/src/xml/dina_dashboard.xml',
            'dina_food_processing/static/src/spreadsheet_actions_loader.js',
        ],
        'spreadsheet.o_spreadsheet': [
            'dina_food_processing/static/src/spreadsheet_bundle/**/*.js',
            'dina_food_processing/static/src/spreadsheet_bundle/**/*.xml',
        ],
    },
    'application': True,
    'license': 'LGPL-3',
}
