"""Tests for trace I/O and synthetic generators."""

import sys, os, tempfile, struct
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from src.trace import (
    Request, ORACLE_STRUCT, ORACLE_SIZE,
    gen_zipf, gen_uniform, gen_sequential,
    write_oracle_general, read_oracle_general,
    read_simple, trace_stats,
)


# ── oracleGeneral binary I/O ──────────────────────────────────────────────

class TestOracleGeneral:
    def _make_requests(self, n=10):
        return [Request(i, i * 100, 512, i + 1 if i < n - 1 else -1)
                for i in range(n)]

    def test_round_trip(self):
        reqs = self._make_requests(20)
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as fh:
            path = fh.name
        try:
            write_oracle_general(reqs, path)
            loaded = read_oracle_general(path)
            assert len(loaded) == len(reqs)
            for orig, back in zip(reqs, loaded):
                assert orig.obj_id   == back.obj_id
                assert orig.obj_size == back.obj_size
                assert orig.next_access_vtime == back.next_access_vtime
        finally:
            os.unlink(path)

    def test_record_size(self):
        assert ORACLE_SIZE == 24

    def test_struct_format(self):
        packed = ORACLE_STRUCT.pack(123, 456789, 4096, -1)
        assert len(packed) == 24
        ts, oid, size, nav = ORACLE_STRUCT.unpack(packed)
        assert ts == 123
        assert oid == 456789
        assert size == 4096
        assert nav == -1

    def test_max_requests_limit(self):
        reqs = self._make_requests(100)
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as fh:
            path = fh.name
        try:
            write_oracle_general(reqs, path)
            loaded = read_oracle_general(path, max_requests=10)
            assert len(loaded) == 10
        finally:
            os.unlink(path)


# ── Generators ────────────────────────────────────────────────────────────

class TestGenerators:
    def test_zipf_length(self):
        reqs = gen_zipf(n_requests=1000, n_objects=100, alpha=1.0, seed=0)
        assert len(reqs) == 1000

    def test_zipf_object_range(self):
        reqs = gen_zipf(n_requests=5000, n_objects=50, alpha=1.0, seed=1, annotate=False)
        for r in reqs:
            assert 0 <= r.obj_id < 50

    def test_uniform_object_range(self):
        reqs = gen_uniform(n_requests=500, n_objects=20, seed=2, annotate=False)
        for r in reqs:
            assert 0 <= r.obj_id < 20

    def test_sequential_pattern(self):
        reqs = gen_sequential(n_requests=30, n_objects=10)
        for i, r in enumerate(reqs):
            assert r.obj_id == i % 10

    def test_next_access_annotation(self):
        reqs = gen_zipf(n_requests=100, n_objects=10, seed=3, annotate=True)
        # Verify nav: for each request, the next request to same obj should be at nav index
        obj_to_next: dict[int, list[int]] = {}
        for i, r in enumerate(reqs):
            obj_to_next.setdefault(r.obj_id, []).append(i)
        for i, r in enumerate(reqs):
            subsequent = [j for j in obj_to_next.get(r.obj_id, []) if j > i]
            expected_nav = subsequent[0] if subsequent else -1
            assert r.next_access_vtime == expected_nav, f"Request {i}: {r}"

    def test_reproducibility(self):
        a = gen_zipf(1000, 100, seed=42, annotate=False)
        b = gen_zipf(1000, 100, seed=42, annotate=False)
        assert all(x.obj_id == y.obj_id for x, y in zip(a, b))

    def test_different_seeds_differ(self):
        a = gen_zipf(1000, 100, seed=1, annotate=False)
        b = gen_zipf(1000, 100, seed=2, annotate=False)
        assert not all(x.obj_id == y.obj_id for x, y in zip(a, b))


# ── trace_stats ───────────────────────────────────────────────────────────

class TestTraceStats:
    def test_unique_count(self):
        reqs = gen_sequential(n_requests=30, n_objects=5)
        s = trace_stats(reqs)
        assert s["n_unique_obj"] == 5
        assert s["n_requests"]   == 30

    def test_byte_wss(self):
        # Each unique object seen once with size 100
        reqs = [Request(i, i, 100, -1) for i in range(10)]
        s = trace_stats(reqs)
        assert s["total_bytes"]  == 1000
        assert s["mean_obj_size"] == 100.0

    def test_first_seen_size(self):
        # Same obj accessed twice with different reported sizes:
        # trace_stats uses the FIRST seen size
        reqs = [
            Request(0, 99, 200, 1),
            Request(1, 99, 999, -1),   # second access, different size
        ]
        s = trace_stats(reqs)
        assert s["total_bytes"] == 200   # not 200+999


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
