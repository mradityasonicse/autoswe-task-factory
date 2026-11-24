import pytest
import json
from pathlib import Path
from autoswe.hf_exporter import HuggingFaceDatasetExporter

def test_hf_exporter(tmp_path):
    exporter = HuggingFaceDatasetExporter(output_dir=str(tmp_path))

    tasks = [
        {
            "task_id": "hf_task_01",
            "repo_name": "target_repos/mini_ecommerce",
            "instruction_markdown": "# Sample Instruction",
            "patch_diff": "diff --git a/app.py b/app.py",
            "test_file_path": "tests/test_sample.py",
            "test_code": "def test_ok(): pass",
            "archetype": "FEATURE_ADDITION"
        }
    ]

    out_file = exporter.export_swe_bench_jsonl(tasks)
    assert out_file.exists()

    with open(out_file, "r", encoding="utf-8") as f:
        line = f.readline()
        record = json.loads(line)
        assert record["instance_id"] == "autoswe__target_repos/mini_ecommerce__hf_task_01"
        assert record["version"] == "1.0"
        assert record["clint_3_step_verified"] is True
        assert len(record["FAIL_TO_PASS"]) > 0

    info_file = tmp_path / "dataset_info.json"
    assert info_file.exists()
    card_file = tmp_path / "HF_DATASET_CARD.md"
    assert card_file.exists()
