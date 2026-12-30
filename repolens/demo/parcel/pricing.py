"""Synthetic delivery pricing rules."""

BASE_FEE_CENTS = 350
PER_KG_CENTS = 120
EXPRESS_SURCHARGE_CENTS = 500


def estimate_fee(weight_kg: float, express: bool = False) -> int:
    """Calculate delivery fee in cents, rounding weight up to whole kilograms."""
    import math
    if not 0 < weight_kg <= 30:
        raise ValueError("Parcel weight must be between 0 and 30 kilograms")
    fee = BASE_FEE_CENTS + math.ceil(weight_kg) * PER_KG_CENTS
    if express:
        fee += EXPRESS_SURCHARGE_CENTS
    return fee
