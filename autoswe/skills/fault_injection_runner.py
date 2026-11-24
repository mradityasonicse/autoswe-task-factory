"""Chaos Engineering, Resiliency & Fault Injection Skill."""
from typing import Callable, Any
import time

class FaultInjectionRunner:
    """Software Engineering Skill: Chaos Engineering & Fault-Tolerant Circuit Breakers."""

    @classmethod
    def execute_with_circuit_breaker(
        cls,
        func: Callable[[], Any],
        max_retries: int = 3,
        backoff_sec: float = 0.5
    ) -> Any:
        attempts = 0
        last_exception = None

        while attempts < max_retries:
            try:
                return func()
            except Exception as e:
                attempts += 1
                last_exception = e
                time.sleep(backoff_sec * attempts)

        raise RuntimeError(f"Circuit breaker tripped after {max_retries} attempts: {last_exception}")
