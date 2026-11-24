# Task: Fix Inventory Reservation Edge-Cases & Atomic Check

## Problem Statement
In `app/inventory.py`, the `reserve` method allows reserving if `count <= 0` by returning False,
but does not check if `item_id` is unknown or if quantity requested is negative or non-integer.
Furthermore, we need to add an atomic batch reservation method:
`reserve_batch(allocations: Dict[str, int]) -> bool`
which reserves all items atomically if and only if EVERY item has sufficient available stock.
If any single item fails, none of the reservations must be applied.

## Acceptance Criteria
- `reserve_batch` reserves all items if all have sufficient stock.
- `reserve_batch` rolls back completely if any item in the batch is unavailable.
- Empty batch returns False.
