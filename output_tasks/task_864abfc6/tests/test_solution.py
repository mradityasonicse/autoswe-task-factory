import pytest
from app.pricing import PricingEngine

def test_task_864abfc6_tiered_discounts():
    assert PricingEngine.calculate_tier_discount(1000.0, 1) == 50.0
    assert PricingEngine.calculate_tier_discount(1000.0, 2) == 120.0
    assert PricingEngine.calculate_tier_discount(1000.0, 3) == 250.0
    assert PricingEngine.calculate_tier_discount(1000.0, 99) == 0.0

def test_task_864abfc6_negative_subtotal():
    with pytest.raises(ValueError):
        PricingEngine.calculate_tier_discount(-50.0, 1)
