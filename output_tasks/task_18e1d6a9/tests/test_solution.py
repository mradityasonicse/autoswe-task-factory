import pytest
from app.cart import CartItem

def test_task_18e1d6a9_valid_sku_and_category():
    item = CartItem(item_id="SKU-PROD1", name="Shirt", price=200.0, category="clothing")
    assert item.item_id == "SKU-PROD1"

def test_task_18e1d6a9_invalid_sku_prefix():
    with pytest.raises(ValueError, match="Invalid SKU format"):
        CartItem(item_id="INVALID_ID", name="Shirt", price=200.0)

def test_task_18e1d6a9_invalid_category():
    with pytest.raises(ValueError, match="Invalid category"):
        CartItem(item_id="SKU-TEST1", name="Potion", price=50.0, category="magic")
