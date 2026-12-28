def migrate(cr, version):
    """Replace the old company/material/parameter uniqueness with site-aware uniqueness."""
    cr.execute('ALTER TABLE dina_rbqc_spec DROP CONSTRAINT IF EXISTS dina_rbqc_spec_material_parameter_unique')
