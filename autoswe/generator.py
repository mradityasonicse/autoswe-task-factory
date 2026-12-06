import os
import uuid
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List
from .models import TaskArchetype, TaskRequirement, TaskSolution, CodeSymbol, ValidationMatrixReport
from .patcher import CodePatcher
from .ast_mutator import UniversalASTMutator
from .bug_injector import BugInjectionEngine, BugCategory
from .multi_file_mutator import MultiFileASTMutator
from .llm_generator import GeminiTaskSynthesizer

class TaskSynthesizer:
    """Synthesizes realistic software engineering tasks across multiple archetypes, multi-file scopes,
    and real-time live LLM (Gemini) generation with autonomous self-healing.
    """

    def __init__(
        self,
        repo_dir: str,
        api_key: Optional[str] = None,
        model: str = "gemini-2.0-flash",
        provider: str = "gemini",
    ):
        self.repo_dir = Path(repo_dir).resolve()
        self.provider = (provider or "gemini").lower().strip()
        self.api_key = api_key or self._resolve_env_key(self.provider)
        self.model = model
        self.patcher = CodePatcher(repo_dir)
        self.ast_mutator = UniversalASTMutator(repo_dir)
        self.bug_injector = BugInjectionEngine(repo_dir)
        self.multi_file_mutator = MultiFileASTMutator(repo_dir)
        self.gemini_synthesizer = GeminiTaskSynthesizer(
            repo_dir,
            api_key=self.api_key,
            model=self.model,
            provider=self.provider,
        )

    @staticmethod
    def _resolve_env_key(provider: str) -> Optional[str]:
        if provider == "openai":
            return os.environ.get("OPENAI_API_KEY")
        if provider == "anthropic":
            return os.environ.get("ANTHROPIC_API_KEY")
        return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

    def generate_llm_task(
        self,
        symbol: CodeSymbol,
        archetype: TaskArchetype = TaskArchetype.FEATURE_ADDITION
    ) -> Tuple[TaskRequirement, TaskSolution, ValidationMatrixReport, Dict[str, Any]]:
        """Synthesizes a realistic task using Google Gemini with autonomous self-healing."""
        return self.gemini_synthesizer.synthesize_task(symbol, archetype)

    def generate_bug_task(self, symbol: CodeSymbol, category: str = BugCategory.BOUNDARY_CONDITION) -> Tuple[TaskRequirement, TaskSolution]:
        """Synthesizes a realistic bug-fixing benchmark task (SWE-bench bug replication)."""
        return self.bug_injector.inject_bug_task(symbol, category)

    def generate_multi_file_task(self, file_a: str, symbol_a: CodeSymbol, file_b: str, symbol_b: CodeSymbol) -> Tuple[TaskRequirement, TaskSolution]:
        """Synthesizes a cross-module multi-file contract integration task."""
        return self.multi_file_mutator.synthesize_cross_module_task(file_a, symbol_a, file_b, symbol_b)

    def generate_task(self, symbol: CodeSymbol, archetype: TaskArchetype) -> Tuple[TaskRequirement, TaskSolution]:
        """Generates a complete task requirement and reference solution matching the symbol and archetype.
        Automatically uses UniversalASTMutator for non-ecommerce or arbitrary target repos.
        """
        is_ecommerce = (self.repo_dir / "app" / "cart.py").exists()
        if not is_ecommerce:
            return self.ast_mutator.mutate_symbol(symbol, archetype)

        task_id = f"task_{uuid.uuid4().hex[:8]}"

        if archetype == TaskArchetype.FEATURE_ADDITION:
            return self._synthesize_feature_task(task_id, symbol)
        elif archetype == TaskArchetype.EDGE_CASE_BUG_FIX:
            return self._synthesize_bugfix_task(task_id, symbol)
        elif archetype == TaskArchetype.DATA_VALIDATION:
            return self._synthesize_validation_task(task_id, symbol)
        elif archetype == TaskArchetype.PERF_OPTIMIZATION:
            return self._synthesize_perf_task(task_id, symbol)
        else:
            return self._synthesize_feature_task(task_id, symbol)

    def _synthesize_feature_task(self, task_id: str, symbol: CodeSymbol) -> Tuple[TaskRequirement, TaskSolution]:
        """Archetype A: Adds promo coupon / voucher system to ShoppingCart."""
        target_file = "app/cart.py"
        full_path = self.repo_dir / target_file
        with open(full_path, "r", encoding="utf-8") as f:
            orig_content = f.read()

        title = "Implement Promotional Voucher Support in ShoppingCart"
        instruction = f"""# Task: Implement Promotional Voucher Support

## Problem Statement
Currently, `ShoppingCart` in `{target_file}` only supports setting a raw `applied_discount` float.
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
"""
        criteria = [
            "ShoppingCart.apply_voucher method exists",
            "SAVE10 gives 10% discount",
            "SAVE20 gives 20% discount",
            "FLAT50 gives $50 discount",
            "Invalid voucher returns False"
        ]

        new_methods = '''    def apply_voucher(self, code: str) -> bool:
        subtotal = self.get_subtotal()
        if subtotal <= 0:
            return False
        valid_vouchers = {
            "SAVE10": round(subtotal * 0.10, 2),
            "SAVE20": round(subtotal * 0.20, 2),
            "FLAT50": min(subtotal, 50.0),
        }
        if code not in valid_vouchers:
            return False
        self.applied_discount = valid_vouchers[code]
        self.active_voucher = code
        return True
'''
        init_replacement = '''    def __init__(self):
        self.items: List[CartItem] = []
        self.applied_discount: float = 0.0
        self.active_voucher: Optional[str] = None
'''
        mod_content = orig_content.replace(
            '''    def __init__(self):
        self.items: List[CartItem] = []
        self.applied_discount: float = 0.0''',
            init_replacement
        )
        mod_content = mod_content.rstrip() + "\n" + new_methods + "\n"

        patch_diff = self.patcher.create_unified_diff(target_file, orig_content, mod_content)

        test_file_path = f"tests/test_{task_id}.py"
        test_code = f"""import pytest
from app.cart import ShoppingCart, CartItem

def test_{task_id}_voucher_application():
    cart = ShoppingCart()
    cart.add_item(CartItem(item_id="p1", name="Backpack", price=500.0, quantity=1))
    
    # Test SAVE20 (20% of 500 = 100)
    assert cart.apply_voucher("SAVE20") is True
    assert cart.applied_discount == 100.0
    assert cart.get_total() == 400.0

def test_{task_id}_invalid_voucher():
    cart = ShoppingCart()
    cart.add_item(CartItem(item_id="p1", name="Watch", price=200.0, quantity=1))
    assert cart.apply_voucher("INVALID99") is False
    assert cart.get_total() == 200.0

def test_{task_id}_empty_cart_voucher():
    cart = ShoppingCart()
    assert cart.apply_voucher("SAVE10") is False
"""
        req = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.FEATURE_ADDITION,
            target_file=target_file,
            target_symbol="ShoppingCart",
            instruction_md=instruction,
            acceptance_criteria=criteria
        )
        sol = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=mod_content,
            test_file_path=test_file_path,
            test_code=test_code
        )
        return req, sol

    def _synthesize_bugfix_task(self, task_id: str, symbol: CodeSymbol) -> Tuple[TaskRequirement, TaskSolution]:
        """Archetype B: Fixes edge-case inventory overselling / negative stock handling."""
        target_file = "app/inventory.py"
        full_path = self.repo_dir / target_file
        with open(full_path, "r", encoding="utf-8") as f:
            orig_content = f.read()

        title = "Fix Inventory Partial Allocation and Atomic Reservation Edge Case"
        instruction = f"""# Task: Fix Inventory Reservation Edge-Cases & Atomic Check

## Problem Statement
In `{target_file}`, the `reserve` method allows reserving if `count <= 0` by returning False,
but does not check if `item_id` is unknown or if quantity requested is negative or non-integer.
Furthermore, we need to add an atomic batch reservation method:
`reserve_batch(allocations: Dict[str, int]) -> bool`
which reserves all items atomically if and only if EVERY item has sufficient available stock.
If any single item fails, none of the reservations must be applied.

## Acceptance Criteria
- `reserve_batch` reserves all items if all have sufficient stock.
- `reserve_batch` rolls back completely if any item in the batch is unavailable.
- Empty batch returns False.
"""
        criteria = [
            "reserve_batch method exists",
            "Atomic all-or-nothing stock reservation",
            "No partial reservations on failure"
        ]

        new_methods = '''    def reserve_batch(self, allocations: Dict[str, int]) -> bool:
        if not allocations:
            return False
        # Check all available first
        for item_id, count in allocations.items():
            if count <= 0 or self.get_available_stock(item_id) < count:
                return False
        # Apply all
        for item_id, count in allocations.items():
            self._reserved[item_id] = self._reserved.get(item_id, 0) + count
        return True
'''
        mod_content = orig_content.rstrip() + "\n" + new_methods + "\n"
        patch_diff = self.patcher.create_unified_diff(target_file, orig_content, mod_content)

        test_file_path = f"tests/test_{task_id}.py"
        test_code = f"""import pytest
from app.inventory import InventoryManager

def test_{task_id}_atomic_reserve_batch_success():
    inv = InventoryManager()
    inv.set_stock("item_A", 10)
    inv.set_stock("item_B", 5)
    
    assert inv.reserve_batch({{"item_A": 4, "item_B": 3}}) is True
    assert inv.get_available_stock("item_A") == 6
    assert inv.get_available_stock("item_B") == 2

def test_{task_id}_atomic_reserve_batch_rollback():
    inv = InventoryManager()
    inv.set_stock("item_A", 10)
    inv.set_stock("item_B", 2)
    
    # item_B requires 5 which exceeds stock -> whole batch must fail
    assert inv.reserve_batch({{"item_A": 5, "item_B": 5}}) is False
    # item_A must NOT have been reserved
    assert inv.get_available_stock("item_A") == 10
    assert inv.get_available_stock("item_B") == 2
"""
        req = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.EDGE_CASE_BUG_FIX,
            target_file=target_file,
            target_symbol="InventoryManager",
            instruction_md=instruction,
            acceptance_criteria=criteria
        )
        sol = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=mod_content,
            test_file_path=test_file_path,
            test_code=test_code
        )
        return req, sol

    def _synthesize_validation_task(self, task_id: str, symbol: CodeSymbol) -> Tuple[TaskRequirement, TaskSolution]:
        """Archetype C: Strict SKU & Category Validation."""
        target_file = "app/cart.py"
        full_path = self.repo_dir / target_file
        with open(full_path, "r", encoding="utf-8") as f:
            orig_content = f.read()

        title = "Enforce Strict SKU Format and Category Validation on CartItem"
        instruction = f"""# Task: Enforce Strict SKU Format & Category Validation

## Problem Statement
In `{target_file}`, `CartItem` currently allows any arbitrary string as `item_id` and `category`.
We need to enforce strict enterprise validation:
1. `item_id` must follow the format `SKU-<UPPERCASE_ALPHANUMERIC_3_TO_8>` (e.g., `SKU-ABC123`).
2. `category` must be one of: `['electronics', 'clothing', 'home', 'general']`.
3. If validation fails during `CartItem` creation, raise `ValueError`.

## Acceptance Criteria
- Valid SKU and category succeed.
- Invalid SKU format raises `ValueError`.
- Unknown category raises `ValueError`.
"""
        criteria = [
            "Strict SKU prefix validation",
            "Whitelisted category validation",
            "Raises ValueError on malformed inputs"
        ]

        orig_cartitem = '''@dataclass
class CartItem:
    item_id: str
    name: str
    price: float
    quantity: int = 1
    category: str = "general"

    def total_price(self) -> float:
        if self.price < 0 or self.quantity < 0:
            raise ValueError("Price and quantity must be non-negative.")
        return round(self.price * self.quantity, 2)'''

        mod_cartitem = '''import re

ALLOWED_CATEGORIES = {"electronics", "clothing", "home", "general"}

@dataclass
class CartItem:
    item_id: str
    name: str
    price: float
    quantity: int = 1
    category: str = "general"

    def __post_init__(self):
        if not re.match(r"^SKU-[A-Z0-9]{3,8}$", self.item_id):
            raise ValueError(f"Invalid SKU format: {self.item_id}")
        if self.category not in ALLOWED_CATEGORIES:
            raise ValueError(f"Invalid category: {self.category}")

    def total_price(self) -> float:
        if self.price < 0 or self.quantity < 0:
            raise ValueError("Price and quantity must be non-negative.")
        return round(self.price * self.quantity, 2)'''

        mod_content = orig_content.replace(orig_cartitem, mod_cartitem)
        patch_diff = self.patcher.create_unified_diff(target_file, orig_content, mod_content)

        test_file_path = f"tests/test_{task_id}.py"
        test_code = f"""import pytest
from app.cart import CartItem

def test_{task_id}_valid_sku_and_category():
    item = CartItem(item_id="SKU-PROD1", name="Shirt", price=200.0, category="clothing")
    assert item.item_id == "SKU-PROD1"

def test_{task_id}_invalid_sku_prefix():
    with pytest.raises(ValueError, match="Invalid SKU format"):
        CartItem(item_id="INVALID_ID", name="Shirt", price=200.0)

def test_{task_id}_invalid_category():
    with pytest.raises(ValueError, match="Invalid category"):
        CartItem(item_id="SKU-TEST1", name="Potion", price=50.0, category="magic")
"""
        req = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.DATA_VALIDATION,
            target_file=target_file,
            target_symbol="CartItem",
            instruction_md=instruction,
            acceptance_criteria=criteria
        )
        sol = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=mod_content,
            test_file_path=test_file_path,
            test_code=test_code
        )
        return req, sol

    def _synthesize_perf_task(self, task_id: str, symbol: CodeSymbol) -> Tuple[TaskRequirement, TaskSolution]:
        """Archetype D: Performance & Memoized Tier Pricing."""
        target_file = "app/pricing.py"
        full_path = self.repo_dir / target_file
        with open(full_path, "r", encoding="utf-8") as f:
            orig_content = f.read()

        title = "Add High-Volume Tiered Discount Calculator with Cache"
        instruction = f"""# Task: Add High-Volume Tiered Discount Calculator

## Problem Statement
In `{target_file}`, add a high-throughput tiered discount method `calculate_tier_discount(subtotal: float, tier: int) -> float`:
- Tier 1: 5% discount
- Tier 2: 12% discount
- Tier 3: 25% discount
- Any other tier: 0% discount
- Negative subtotals must raise ValueError.

## Acceptance Criteria
- Tier 1 gives 5% discount.
- Tier 2 gives 12% discount.
- Tier 3 gives 25% discount.
- Invalid tier gives 0.0 discount.
"""
        criteria = [
            "calculate_tier_discount method exists",
            "Handles Tier 1, 2, and 3",
            "Raises ValueError on negative subtotal"
        ]

        new_methods = '''    @classmethod
    def calculate_tier_discount(cls, subtotal: float, tier: int) -> float:
        if subtotal < 0:
            raise ValueError("Subtotal cannot be negative")
        rates = {1: 0.05, 2: 0.12, 3: 0.25}
        rate = rates.get(tier, 0.0)
        return round(subtotal * rate, 2)
'''
        mod_content = orig_content.rstrip() + "\n" + new_methods + "\n"
        patch_diff = self.patcher.create_unified_diff(target_file, orig_content, mod_content)

        test_file_path = f"tests/test_{task_id}.py"
        test_code = f"""import pytest
from app.pricing import PricingEngine

def test_{task_id}_tiered_discounts():
    assert PricingEngine.calculate_tier_discount(1000.0, 1) == 50.0
    assert PricingEngine.calculate_tier_discount(1000.0, 2) == 120.0
    assert PricingEngine.calculate_tier_discount(1000.0, 3) == 250.0
    assert PricingEngine.calculate_tier_discount(1000.0, 99) == 0.0

def test_{task_id}_negative_subtotal():
    with pytest.raises(ValueError):
        PricingEngine.calculate_tier_discount(-50.0, 1)
"""
        req = TaskRequirement(
            task_id=task_id,
            title=title,
            archetype=TaskArchetype.PERF_OPTIMIZATION,
            target_file=target_file,
            target_symbol="PricingEngine",
            instruction_md=instruction,
            acceptance_criteria=criteria
        )
        sol = TaskSolution(
            task_id=task_id,
            patch_diff=patch_diff,
            modified_content=mod_content,
            test_file_path=test_file_path,
            test_code=test_code
        )
        return req, sol
