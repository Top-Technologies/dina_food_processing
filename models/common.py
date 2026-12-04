# -*- coding: utf-8 -*-

def to_mt(env, qty, uom):
    """Convert quantity to Kilograms (kg) base weight."""
    if not qty or not uom:
        return 0.0
    kg = env.ref('uom.product_uom_kgm', raise_if_not_found=False)
    if not kg or uom.category_id != kg.category_id:
        return qty
    return uom._compute_quantity(qty, kg)
