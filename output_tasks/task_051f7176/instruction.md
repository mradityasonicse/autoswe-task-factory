# Task: Implement Promotional Voucher Support

## Problem Statement
Currently, `ShoppingCart` in `app/cart.py` only supports setting a raw `applied_discount` float.
We need to implement a formal voucher system via an `apply_voucher(code: str) -> bool` method.

## Requirements
1. In `ShoppingCart`, add an attribute `self.active_voucher: Optional[str] = None`.
2. Add a method `apply_voucher(self, code: str) -> bool`:
   - Valid voucher codes:
     - `"SAVE10"`: 10% discount off the subtotal.
     - `"SAVE20"`: 20% discount off the subtotal.
     - `"FLAT50"`: Flat $50 discount (applied directly, capped at subtotal).
   - If an invalid code is passed or the cart subtotal is 0.0, return `False` and do not apply any discount.
   - If a valid code is passed, set `self.applied_discount` accordingly, record `self.active_voucher = code`, and return `True`.
3. Calling `get_total()` must reflect the discount calculated from the active voucher.

## Acceptance Criteria
- Valid codes return `True` and deduct discount from total.
- Invalid codes return `False`.
- Empty cart (subtotal 0) returns `False`.
- Voucher discount never causes total to go below 0.0.
