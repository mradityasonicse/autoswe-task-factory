import pytest
from app.pipeline import DataPipeline, Record

def test_pipeline_streaming():
    pipeline = DataPipeline()
    r1 = Record(record_id="r1", timestamp=100.0, value=25.0)
    out = pipeline.process_record(r1)
    assert out is not None
    assert out.value == 25.0
    assert pipeline._processed_count == 1

def test_pipeline_transformer():
    pipeline = DataPipeline()
    # add scaler transformer (multiply by 2)
    pipeline.add_transformer(lambda r: Record(r.record_id, r.timestamp, r.value * 2, r.category, r.is_valid))
    r = Record(record_id="r1", timestamp=100.0, value=15.0)
    out = pipeline.process_record(r)
    assert out.value == 30.0

def test_pipeline_summary_metrics():
    pipeline = DataPipeline()
    records = [
        Record("1", 10.0, 100.0),
        Record("2", 11.0, 200.0),
        Record("3", 12.0, 300.0)
    ]
    summary = pipeline.compute_summary(records)
    assert summary["count"] == 3.0
    assert summary["mean"] == 200.0
    assert summary["max"] == 300.0
