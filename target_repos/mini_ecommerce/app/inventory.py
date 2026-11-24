from typing import Dict

class InventoryManager:
    def __init__(self):
        self._stock: Dict[str, int] = {}
        self._reserved: Dict[str, int] = {}

    def set_stock(self, item_id: str, count: int) -> None:
        if count < 0:
            raise ValueError("Stock count cannot be negative")
        self._stock[item_id] = count

    def get_available_stock(self, item_id: str) -> int:
        total = self._stock.get(item_id, 0)
        reserved = self._reserved.get(item_id, 0)
        return max(0, total - reserved)

    def reserve(self, item_id: str, count: int) -> bool:
        if count <= 0:
            return False
        if self.get_available_stock(item_id) >= count:
            self._reserved[item_id] = self._reserved.get(item_id, 0) + count
            return True
        return False

    def release(self, item_id: str, count: int) -> bool:
        if count <= 0:
            return False
        current_res = self._reserved.get(item_id, 0)
        if current_res >= count:
            self._reserved[item_id] = current_res - count
            return True
        return False
