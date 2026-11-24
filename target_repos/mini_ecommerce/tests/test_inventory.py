import pytest
from app.inventory import InventoryManager

def test_inventory_stock_and_reserve():
    inv = InventoryManager()
    inv.set_stock("item_123", 10)
    assert inv.get_available_stock("item_123") == 10
    assert inv.reserve("item_123", 4) is True
    assert inv.get_available_stock("item_123") == 6

def test_inventory_reserve_exceeding():
    inv = InventoryManager()
    inv.set_stock("item_123", 5)
    assert inv.reserve("item_123", 6) is False
    assert inv.get_available_stock("item_123") == 5

def test_inventory_release():
    inv = InventoryManager()
    inv.set_stock("item_123", 10)
    inv.reserve("item_123", 5)
    assert inv.release("item_123", 2) is True
    assert inv.get_available_stock("item_123") == 7
