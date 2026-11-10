"""Scenario labs: exact numbers from known formulas, checked settings, predictions as practice."""

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.labs.catalog import LABS, lab, resolve, table
from assistant.labs.service import LabService, compute, judge
from assistant.labs.tools import lab_tools
from assistant.learning.service import LearningService

HEADERS = {"X-Assistant-Request": "1"}


def run(lab_id, **params):
    return compute(lab(lab_id), params)[1]


def test_server_pool_matches_erlang_c():
    # 2 servers at 50% utilization: textbook Erlang C gives P(wait) = 1/3.
    result = run("server-pool", arrival_rate=10, service_ms=100, servers=2)
    assert result.value("utilization") == 50.0
    assert result.value("wait_probability") == 33.3
    # Mean wait = C / (c*mu - lambda) = (1/3) / (20 - 10) s = 33.33 ms.
    assert result.value("mean_wait_ms") == 33.33
    assert result.value("mean_response_ms") == 133.33


def test_an_overloaded_pool_says_so_instead_of_inventing_a_wait():
    result = run("server-pool", arrival_rate=500, service_ms=50, servers=20)
    assert result.value("mean_wait_ms") is None
    assert result.value("servers_needed") == 36
    assert result.verdicts[0].startswith("Unstable")


def test_cache_arithmetic():
    result = run("cache", requests_per_s=5000, hit_ratio=90, cache_ms=1, db_ms=20)
    assert result.value("avg_latency_ms") == 3.0
    assert result.value("db_reads_per_s") == 500.0
    assert result.value("db_utilization") == 25.0
    assert "load-bearing" in result.verdicts[0]  # 5000/s cold is above 2000/s capacity


def test_quorum_rules():
    balanced = run("quorum", replicas=3, read_quorum=2, write_quorum=2, down=1)
    assert balanced.value("strong_reads") is True
    assert balanced.value("reads_available") and balanced.value("writes_available")
    eventual = run("quorum", replicas=3, read_quorum=1, write_quorum=1)
    assert eventual.value("strong_reads") is False
    fast_reads = run("quorum", replicas=3, read_quorum=1, write_quorum=3, down=1)
    assert fast_reads.value("writes_available") is False
    assert fast_reads.value("write_failures_tolerated") == 0
    with pytest.raises(DomainError):
        run("quorum", replicas=3, read_quorum=4)


def test_kafka_consumers_beyond_partitions_sit_idle():
    result = run("kafka-partitions", partitions=6, consumers=10, messages_per_s=12000)
    assert result.value("idle_consumers") == 4
    uneven = run(
        "kafka-partitions", partitions=6, consumers=4, messages_per_s=12000, consumer_capacity=3500
    )
    assert uneven.value("busiest_load") == 4000.0  # 2 of 6 partitions
    assert uneven.value("lag_growth") == 500.0
    assert uneven.value("max_throughput") == 10500.0


def test_hashmap_follows_javas_sizing_rule():
    result = run("hashmap", entries=1000, initial_capacity=16, load_factor=0.75)
    assert result.value("capacity") == 2048 and result.value("resizes") == 7
    assert run("hashmap", entries=12, initial_capacity=16).value("resizes") == 0
    assert run("hashmap", entries=13, initial_capacity=16).value("resizes") == 1
    assert run("hashmap", entries=10, initial_capacity=10).value("capacity") == 16


def test_token_bucket_is_simulated_request_by_request():
    # 30 at once against a bucket of 20: 20 pass, 10 fail at t=0.
    result = run("token-bucket", refill_per_s=10, bucket_size=20, requests_per_s=0, spike=30)
    assert (result.value("accepted"), result.value("rejected")) == (20, 10)
    assert result.value("first_reject_s") == 0.0
    calm = run("token-bucket", refill_per_s=10, bucket_size=20, requests_per_s=5, spike=0)
    assert calm.value("rejected") == 0 and calm.value("first_reject_s") is None


def test_settings_are_checked():
    found = lab("hashmap")
    assert resolve(found, {})["entries"] == 1000
    for bad in ({"entries": -1}, {"nope": 1}, {"entries": "lots"}, {"entries": True}):
        with pytest.raises(DomainError):
            resolve(found, bad)
    with pytest.raises(DomainError):
        resolve(lab("token-bucket"), {"requests_per_s": 100_000, "seconds": 600})
    with pytest.raises(DomainError):
        lab("nope")


def test_every_lab_runs_with_defaults_and_its_presets():
    for found in LABS.values():
        assert set(found.predictable) <= {o.key for o in compute(found, {})[1].outputs}
        for preset in found.presets.values():
            values, result = compute(found, preset)
            assert found.title in table(found, values, result)


def test_judging_a_guess():
    assert judge(100, 92) == "right" and judge(100, 80) == "close" and judge(100, 50) == "off"
    assert judge(0, 0.4) == "right" and judge(True, True) == "right" and judge(None, 9) == "off"


def test_a_prediction_in_a_workspace_counts_as_practice(db, clock, owner):
    learning = LearningService(db, clock)
    labs = LabService(db, clock, learning)
    made = labs.run(
        owner,
        "hashmap",
        {"entries": 1000},
        "r1",
        workspace_id="workspace-a",
        prediction={"output": "resizes", "value": 6},
    )
    assert made["prediction"]["verdict"] == "close" and made["prediction"]["actual"] == 7
    attempt = learning.get_attempt(owner, made["prediction"]["attempt_id"])
    assert "predict: Resizes" in attempt["prompt"] and attempt["answer"] == "6"
    feedback = attempt["feedback"][0]
    assert feedback["origin"] == "rule" and "computed 7" in feedback["text"]
    # The same request again replays instead of recording twice.
    again = labs.run(
        owner,
        "hashmap",
        {"entries": 1000},
        "r1",
        workspace_id="workspace-a",
        prediction={"output": "resizes", "value": 6},
    )
    assert again["id"] == made["id"]
    assert len(learning.list_attempts(owner, "workspace-a")) == 1
    assert [r["id"] for r in labs.runs(owner)] == [made["id"]]
    with pytest.raises(DomainError):
        labs.run(owner, "quorum", {}, "r2", prediction={"output": "strong_reads", "value": 3})


def test_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    client = TestClient(app, headers=HEADERS)
    items = client.get("/api/v1/labs").json()["items"]
    assert {i["id"] for i in items} == set(LABS)
    assert client.get("/api/v1/labs/quorum").json()["params"][0]["integer"] is True
    made = client.post(
        "/api/v1/labs/quorum/run",
        json={
            "params": {"read_quorum": 1, "write_quorum": 1},
            "prediction": {"output": "strong_reads", "value": False},
            "request_id": "x1",
        },
    )
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["prediction"]["verdict"] == "right" and body["prediction"]["attempt_id"] is None
    assert "Reads see the latest write: no" in body["table"]
    assert client.get("/api/v1/labs/runs").json()["items"][0]["id"] == body["id"]
    bad = client.post("/api/v1/labs/quorum/run", json={"params": {"x": 1}, "request_id": "x2"})
    assert bad.status_code == 422
    assert client.get("/api/v1/labs/nope").status_code == 404


def test_the_chat_tool_returns_the_static_table():
    tool = lab_tools()[0]
    out = tool.handler(None, {"lab": "hashmap", "params": {"entries": 1000}})
    assert "Final bucket count: 2,048" in out["table"]
    assert tool.input_schema["properties"]["lab"]["enum"] == sorted(LABS)


def test_consistent_hashing_moves_few_keys_and_virtual_nodes_even_the_load():
    result = run("consistent-hashing", nodes=5, virtual_nodes=100, keys=20000, added_nodes=1)
    assert result.value("ideal_moved") == 16.7
    assert result.value("keys_moved") < 25 < 75 < result.value("modulo_moved")
    lumpy = run("consistent-hashing", nodes=5, virtual_nodes=1, keys=20000)
    assert lumpy.value("busiest_share") > result.value("busiest_share")
    assert run("consistent-hashing", added_nodes=0).value("keys_moved") == 0
    with pytest.raises(DomainError):
        resolve(lab("consistent-hashing"), {"nodes": 100, "virtual_nodes": 500})


def test_eviction_policies_replay_the_same_stream():
    first = run("cache-eviction")
    assert run("cache-eviction").outputs == first.outputs  # seeded, so repeatable
    scans = run("cache-eviction", scan_share=30)
    assert scans.value("lfu_hits") > scans.value("lru_hits")
    uniform = run("cache-eviction", skew=0, distinct_keys=1000, capacity=100)
    assert abs(uniform.value("lru_hits") - 10) < 1.5
    everything = run("cache-eviction", capacity=1000, distinct_keys=1000, requests=10000)
    assert everything.value("lru_hits") == everything.value("lfu_hits")


def test_btree_height_from_page_arithmetic():
    result = run("btree-index", rows=100_000_000, key_bytes=8, page_kb=16, fill=70)
    # 16 KB at 70% is 11,468 bytes; 8-byte keys plus 8-byte pointers give 716 children.
    assert result.value("fanout") == 716 and result.value("rows_per_leaf") == 52
    assert result.value("height") == 4 and result.value("disk_reads") == 2
    assert run("btree-index", rows=40).value("height") == 1


def test_retries_multiply_load_on_a_down_dependency():
    outage = run("retries", layers=3, retries=3, failure_rate=100)
    assert outage.value("amplification") == 64.0  # (1 + 3) ** 3
    assert outage.value("top_only_amplification") == 4.0 and outage.value("success") == 0.0
    healthy = run("retries", failure_rate=0)
    assert healthy.value("amplification") == 1.0 and healthy.value("success") == 100.0


def test_catalog_metadata_never_computes(monkeypatch):
    def forbidden(_):
        raise AssertionError("Catalogue reads must not calculate")

    for found in LABS.values():
        expected = {o.key: o for o in compute(found, {})[1].outputs}
        from dataclasses import replace

        metadata = replace(found, compute=forbidden).describe()["outputs"]
        assert set(found.predictable) <= set(metadata)
        for key, item in metadata.items():
            assert item["label"] == expected[key].label
            assert item["unit"] == expected[key].unit
            assert item["type"] == (
                "boolean" if isinstance(expected[key].value, bool) else "number"
            )
