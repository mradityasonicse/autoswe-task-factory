# Task: Enforce Strict SKU Format & Category Validation

## Problem Statement
In `app/cart.py`, `CartItem` currently allows any arbitrary string as `item_id` and `category`.
We need to enforce strict enterprise validation:
1. `item_id` must follow the format `SKU-<UPPERCASE_ALPHANUMERIC_3_TO_8>` (e.g., `SKU-ABC123`).
2. `category` must be one of: `['electronics', 'clothing', 'home', 'general']`.
3. If validation fails during `CartItem` creation, raise `ValueError`.

## Acceptance Criteria
- Valid SKU and category succeed.
- Invalid SKU format raises `ValueError`.
- Unknown category raises `ValueError`.
