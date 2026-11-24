from dataclasses import dataclass
from typing import List, Optional

@dataclass
class CartItem:
    item_id: str
    name: str
    price: float
    quantity: int = 1
    category: str = "general"

    def total_price(self) -> float:
        if self.price < 0 or self.quantity < 0:
            raise ValueError("Price and quantity must be non-negative.")
        return round(self.price * self.quantity, 2)


class ShoppingCart:
    def __init__(self):
        self.items: List[CartItem] = []
        self.applied_discount: float = 0.0

    def add_item(self, item: CartItem) -> None:
        for existing in self.items:
            if existing.item_id == item.item_id:
                existing.quantity += item.quantity
                return
        self.items.append(item)

    def remove_item(self, item_id: str) -> bool:
        initial_len = len(self.items)
        self.items = [i for i in self.items if i.item_id != item_id]
        return len(self.items) < initial_len

    def get_subtotal(self) -> float:
        return round(sum(i.total_price() for i in self.items), 2)

    def get_total(self) -> float:
        subtotal = self.get_subtotal()
        total = subtotal - self.applied_discount
        return max(0.0, round(total, 2))
