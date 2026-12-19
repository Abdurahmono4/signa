"""Exercise real pipe routing without importing the ML environment."""
import json
import sys

from backend.app import neural_engine as engine


def test_sequential_requests_and_cleanup(tmp_path):
    command = [sys.executable, "-u", "-c",
               "import sys; print('ready'); print(sys.stdin.readline().strip()); sys.stdin.read()"]
    worker, lines = engine._acquire_worker(command, tmp_path, {}, tmp_path)
    try:
        assert lines.get(timeout=10).strip() == "ready"
        engine._release_worker(worker, lines, tmp_path)
        payload = {"segments": [{"text": "hello"}]}
        same, replies = engine._acquire_worker(command, tmp_path, payload, tmp_path / "next")
        assert same is worker
        assert json.loads(replies.get(timeout=10)) == {
            "request": payload, "output": str(tmp_path / "next")}
        engine._release_worker(same, replies, tmp_path)
        engine.shutdown()
        assert worker.poll() is not None
        assert engine._idle_worker is None
    finally:
        if worker.poll() is None:
            worker.stdin.close()
            worker.wait(timeout=10)
