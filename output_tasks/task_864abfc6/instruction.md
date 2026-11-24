# Task: Add High-Volume Tiered Discount Calculator

## Problem Statement
In `app/pricing.py`, add a high-throughput tiered discount method `calculate_tier_discount(subtotal: float, tier: int) -> float`:
- Tier 1: 5% discount
- Tier 2: 12% discount
- Tier 3: 25% discount
- Any other tier: 0% discount
- Negative subtotals must raise ValueError.

## Acceptance Criteria
- Tier 1 gives 5% discount.
- Tier 2 gives 12% discount.
- Tier 3 gives 25% discount.
- Invalid tier gives 0.0 discount.
