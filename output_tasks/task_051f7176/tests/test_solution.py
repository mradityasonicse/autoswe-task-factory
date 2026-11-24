import pytest
from app.cart import ShoppingCart, CartItem

def test_task_051f7176_voucher_application():
    cart = ShoppingCart()
    cart.add_item(CartItem(item_id="p1", name="Backpack", price=500.0, quantity=1))
    
    # Test SAVE20 (20% of 500 = 100)
    assert cart.apply_voucher("SAVE20") is True
    assert cart.applied_discount == 100.0
    assert cart.get_total() == 400.0

def test_task_051f7176_invalid_voucher():
    cart = ShoppingCart()
    cart.add_item(CartItem(item_id="p1", name="Watch", price=200.0, quantity=1))
    assert cart.apply_voucher("INVALID99") is False
    assert cart.get_total() == 200.0

def test_task_051f7176_empty_cart_voucher():
    cart = ShoppingCart()
    assert cart.apply_voucher("SAVE10") is False
