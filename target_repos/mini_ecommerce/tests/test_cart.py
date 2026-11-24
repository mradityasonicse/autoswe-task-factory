import pytest
from app.cart import ShoppingCart, CartItem

def test_add_and_subtotal():
    cart = ShoppingCart()
    item1 = CartItem(item_id="prod_1", name="Shirt", price=250.0, quantity=2)
    cart.add_item(item1)
    assert cart.get_subtotal() == 500.0

def test_remove_item():
    cart = ShoppingCart()
    item1 = CartItem(item_id="prod_1", name="Shirt", price=250.0, quantity=2)
    cart.add_item(item1)
    assert cart.remove_item("prod_1") is True
    assert cart.get_subtotal() == 0.0

def test_discount_total():
    cart = ShoppingCart()
    cart.add_item(CartItem(item_id="prod_1", name="Shoes", price=1000.0, quantity=1))
    cart.applied_discount = 150.0
    assert cart.get_total() == 850.0
