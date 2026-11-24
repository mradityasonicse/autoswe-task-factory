import pytest
from app.inventory import InventoryManager

def test_task_4d946922_atomic_reserve_batch_success():
    inv = InventoryManager()
    inv.set_stock("item_A", 10)
    inv.set_stock("item_B", 5)
    
    assert inv.reserve_batch({"item_A": 4, "item_B": 3}) is True
    assert inv.get_available_stock("item_A") == 6
    assert inv.get_available_stock("item_B") == 2

def test_task_4d946922_atomic_reserve_batch_rollback():
    inv = InventoryManager()
    inv.set_stock("item_A", 10)
    inv.set_stock("item_B", 2)
    
    # item_B requires 5 which exceeds stock -> whole batch must fail
    assert inv.reserve_batch({"item_A": 5, "item_B": 5}) is False
    # item_A must NOT have been reserved
    assert inv.get_available_stock("item_A") == 10
    assert inv.get_available_stock("item_B") == 2
