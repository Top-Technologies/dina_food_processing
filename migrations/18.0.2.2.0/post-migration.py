def migrate(cr, version):
    """Copy legacy product output settings onto matching BoM outputs."""
    cr.execute("""
        SELECT COUNT(*)
          FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'product_template'
           AND column_name IN ('dina_output_class', 'dina_target_extraction')
    """)
    if cr.fetchone()[0] != 2:
        return

    cr.execute("""
        UPDATE mrp_bom AS bom
           SET dina_output_class = COALESCE(NULLIF(template.dina_output_class, ''), 'main'),
               dina_extraction_pct = CASE
                   WHEN COALESCE(bom.dina_extraction_pct, 0) = 0
                   THEN COALESCE(template.dina_target_extraction, 0)
                   ELSE bom.dina_extraction_pct
               END
          FROM product_template AS template
         WHERE template.id = bom.product_tmpl_id
    """)

    cr.execute("""
        UPDATE mrp_bom_byproduct AS output
           SET dina_output_class = COALESCE(NULLIF(template.dina_output_class, ''), 'byproduct'),
               dina_extraction_pct = CASE
                   WHEN COALESCE(output.dina_extraction_pct, 0) = 0
                   THEN COALESCE(template.dina_target_extraction, 0)
                   ELSE output.dina_extraction_pct
               END
          FROM product_product AS product
          JOIN product_template AS template ON template.id = product.product_tmpl_id
         WHERE product.id = output.product_id
    """)
