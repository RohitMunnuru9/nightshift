"""publish-reports: the report behind each published trace lands next to it."""
import json

from nightshift.publish import publish_reports


def test_report_is_copied_beside_its_traces_folder(tmp_path):
    report = tmp_path / "incidents" / "INC-1.md"
    report.parent.mkdir()
    report.write_text("# INC-1\nrolled back to v1.4.1\n", encoding="utf-8")
    traces = tmp_path / "run" / "traces"
    traces.mkdir(parents=True)
    closed = {"type": "incident_closed", "data": {"incident": "INC-1", "report": str(report)}}
    (traces / "INC-1.jsonl").write_text(json.dumps({"type": "trace_start", "data": {}}) + "\n"
                                       + json.dumps(closed) + "\n", encoding="utf-8")
    (traces / "INC-2.jsonl").write_text(json.dumps({"type": "trace_start", "data": {}}) + "\n", encoding="utf-8")
    (tmp_path / "run" / "runs.jsonl").write_text("{}\n", encoding="utf-8")  # not a trace: ignored

    copied, missing = publish_reports(tmp_path / "run")

    assert (copied, missing) == (1, 1)
    assert (tmp_path / "run" / "reports" / "INC-1.md").read_text(encoding="utf-8").startswith("# INC-1")
