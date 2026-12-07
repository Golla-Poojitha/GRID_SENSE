import pandas as pd

from app.services.tools import TOOLS, ToolContext, call_tool
from tests.conftest import fake_services, services_down


def ctx(ref, resolver, at=None, http=fake_services, complaint_id=None):
    at = at or pd.Timestamp("2024-06-01T00:00:00Z").to_pydatetime()
    return ToolContext(ref, resolver, at, token="t", request_id="r", complaint_id=complaint_id, http=http)


def test_allow_list_has_exactly_six_read_only_tools():
    assert set(TOOLS) == {"get_feeder_status", "get_nearby_complaints", "get_crew_availability",
                          "get_forecast", "get_anomaly_flags", "ask_knowledge"}


def test_unknown_tool_is_refused(ref, resolver):
    r = call_tool("dispatch_all_crews", {}, ctx(ref, resolver))
    assert not r.ok and r.error == "tool_not_allowed"


def test_bad_or_extra_arguments_are_rejected(ref, resolver):
    assert call_tool("get_feeder_status", {"feeder_id": "F01; DROP TABLE"}, ctx(ref, resolver)).error.startswith("invalid_args")
    assert call_tool("get_forecast", {"feeder_id": "F01", "x": 1}, ctx(ref, resolver)).error.startswith("invalid_args")


def test_active_outage_is_detected(ref, resolver):
    ev = ref.outage_events.iloc[1]
    r = call_tool("get_feeder_status", {"feeder_id": ev.feeder_id},
                  ctx(ref, resolver, at=(ev.start_ts + pd.Timedelta(hours=1)).to_pydatetime()))
    assert r.ok and r.data["in_outage"] and r.data["outage"]["hours_so_far"] == 1.0


def test_cluster_counts_this_complaint_once(ref, resolver):
    c = ref.complaints[ref.complaints.complaint_id == "C00026"].iloc[0]
    r = call_tool("get_nearby_complaints", {"feeder_id": "F03"},
                  ctx(ref, resolver, at=c.received_ts.to_pydatetime(), complaint_id="C00026"))
    assert r.data["count_including_this"] == 5 and r.data["cluster"]


def test_dependencies_down_are_degraded_not_errors(ref, resolver):
    for name, args in [("get_forecast", {"feeder_id": "F01"}), ("get_anomaly_flags", {"feeder_id": "F01"}),
                       ("ask_knowledge", {"question": "How far from a fallen wire?"})]:
        r = call_tool(name, args, ctx(ref, resolver, http=services_down))
        assert not r.ok and r.degraded and r.note


def test_critical_tool_failure_is_not_marked_degraded(ref, resolver):
    r = call_tool("get_feeder_status", {"feeder_id": "F99"}, ctx(ref, resolver))
    assert not r.ok and not r.degraded and "escalate" in r.note


def test_operator_token_is_forwarded(ref, resolver):
    seen = {}

    def http(method, url, token, request_id, body=None):
        seen.update(token=token, request_id=request_id)
        return fake_services(method, url, token, request_id, body)
    call_tool("get_forecast", {"feeder_id": "F01"}, ctx(ref, resolver, http=http))
    assert seen == {"token": "t", "request_id": "r"}
