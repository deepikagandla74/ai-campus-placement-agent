"""Concurrency race-condition trigger scenario simulator."""
from __future__ import annotations

from typing import Dict


def simulate_check_then_act(initial_balance: int, withdraw_a: int, withdraw_b: int, locked: bool = False) -> Dict[str, object]:
    if locked:
        bal = initial_balance
        ok_a = bal >= withdraw_a
        if ok_a:
            bal -= withdraw_a
        ok_b = bal >= withdraw_b
        if ok_b:
            bal -= withdraw_b
        return {"locked": True, "final_balance": bal, "overdraft": bal < 0}
    both_ok = initial_balance >= withdraw_a and initial_balance >= withdraw_b
    final_bal = initial_balance - (withdraw_a + withdraw_b) if both_ok else initial_balance
    return {"locked": False, "final_balance": final_bal, "overdraft": final_bal < 0}
