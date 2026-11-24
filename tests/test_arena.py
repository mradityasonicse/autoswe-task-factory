import pytest
from pathlib import Path
from autoswe.arena import LiveLLMArena

def test_arena_simulation():
    repo_dir = Path("target_repos/mini_ecommerce").resolve()
    arena = LiveLLMArena(str(repo_dir))

    task = {
        "task_id": "test_arena_01",
        "target_file": "app/cart.py",
        "test_file_path": "tests/test_cart.py",
        "patch_diff": ""
    }

    # Test single evaluation
    res = arena.evaluate_model_on_task(
        task_id=task["task_id"],
        target_file=task["target_file"],
        test_file=task["test_file_path"],
        gold_patch="",
        model_name="Claude-3.5-Sonnet",
        simulate=True,
        simulate_success=True
    )
    assert res.instance_id == "test_arena_01"
    assert res.model_name == "Claude-3.5-Sonnet"
    assert res.solved is True

    # Test tournament across 2 models
    res_tour = arena.run_benchmark_tournament([task], models=["Claude-3.5-Sonnet", "DeepSeek-V3"])
    assert len(res_tour["leaderboard"]) == 2
    assert "model_name" in res_tour["leaderboard"][0]
    assert "pass_rate" in res_tour["leaderboard"][0]
