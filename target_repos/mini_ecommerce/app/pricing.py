class PricingEngine:
    TAX_RATE = 0.08  # 8% standard tax
    FREE_SHIPPING_THRESHOLD = 500.0
    STANDARD_SHIPPING_FEE = 40.0

    @classmethod
    def calculate_tax(cls, amount: float) -> float:
        if amount < 0:
            raise ValueError("Amount cannot be negative")
        return round(amount * cls.TAX_RATE, 2)

    @classmethod
    def calculate_shipping(cls, subtotal: float) -> float:
        if subtotal >= cls.FREE_SHIPPING_THRESHOLD:
            return 0.0
        return cls.STANDARD_SHIPPING_FEE
