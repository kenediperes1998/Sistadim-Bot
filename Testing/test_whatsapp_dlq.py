from __future__ import annotations

from unittest.mock import patch

import pytest

from api.routes import whatsapp_live as wl


@pytest.fixture(autouse=True)
def _reset_metrics():
    with wl._METRICS_LOCK:
        wl._METRICS["total_errors"] = 0
    yield


def _fake_record(captured):
    def _impl(kind, **kwargs):
        captured["kind"] = kind
        captured.update(kwargs)
    return _impl


def test_safe_run_webhook_job_persists_dlq():
    captured: dict = {}
    with patch.object(wl, "_run_webhook_job", side_effect=ValueError("bad")):
        with patch.object(wl, "record_interaction_error",
                          side_effect=_fake_record(captured)):
            wl._safe_run_webhook_job({"event": None, "request_id": "req-2"})

    assert captured["kind"] == "webhook_job_failed"
    assert captured["request_id"] == "req-2"
    assert captured["action"] == "inline"
    assert "ValueError" in captured["error"]
    assert "bad" in captured["error"]
    assert wl._METRICS["total_errors"] == 1


def test_worker_loop_pattern_persists_dlq():
    """_worker_loop memakai helper yang sama → verifikasi via helper langsung."""
    captured: dict = {}

    class FakeQueue:
        def __init__(self):
            self._items = [{"event": None, "request_id": "req-1"}]
            self._done = 0
        def get(self):
            if not self._items:
                raise SystemExit
            return self._items.pop(0)
        def task_done(self):
            self._done += 1

    fake_q = FakeQueue()
    with patch.object(wl, "_worker_queue", fake_q):
        with patch.object(wl, "_run_webhook_job",
                          side_effect=RuntimeError("boom")):
            with patch.object(wl, "record_interaction_error",
                              side_effect=_fake_record(captured)):
                with pytest.raises(SystemExit):
                    wl._worker_loop()

    assert captured["kind"] == "webhook_job_failed"
    assert captured["request_id"] == "req-1"
    assert captured["action"] == "worker"
    assert "boom" in captured["error"]
    assert wl._METRICS["total_errors"] == 1
    assert fake_q._done == 1  # task_done tetap dipanggil


def test_dlq_failure_is_swallowed():
    """Kegagalan DLQ TIDAK boleh menggagalkan worker."""
    with patch.object(wl, "_run_webhook_job", side_effect=RuntimeError("x")):
        with patch.object(wl, "record_interaction_error",
                          side_effect=Exception("dlq down")):
            wl._safe_run_webhook_job({"event": None, "request_id": "req-3"})
    # tidak raise
    assert wl._METRICS["total_errors"] == 1


def test_persist_job_failure_handles_non_dict_job():
    """Robust terhadap job malformed (bukan dict)."""
    wl._persist_job_failure(None, RuntimeError("x"), source="worker")  # type: ignore[arg-type]
    # tidak raise