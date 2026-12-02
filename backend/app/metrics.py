"""Request and run metrics for operators. In memory (per process); `/api/metrics` adds figures read from the store."""
import time
from collections import Counter

STARTED = time.time()
_requests: Counter = Counter()  # (method, status class) -> count
_seconds = {"sum": 0.0, "count": 0, "max": 0.0}


def record_request(method: str, status: int, seconds: float) -> None:
    _requests[(method, f"{status // 100}xx")] += 1
    _seconds["sum"] += seconds
    _seconds["count"] += 1
    _seconds["max"] = max(_seconds["max"], seconds)


def snapshot() -> dict:
    count = _seconds["count"]
    return {"uptime_s": round(time.time() - STARTED), "requests_total": count,
            "requests": {f"{m} {c}": n for (m, c), n in sorted(_requests.items())},
            "latency_ms": {"avg": round(1000 * _seconds["sum"] / count, 1) if count else None,
                           "max": round(1000 * _seconds["max"], 1)}}


def prometheus(data: dict) -> str:
    """The same figures as `snapshot` plus the store's, in the Prometheus text format."""
    lines = ["# TYPE personapilot_uptime_seconds gauge", f"personapilot_uptime_seconds {data['uptime_s']}",
             "# TYPE personapilot_requests_total counter"]
    for key, n in data["requests"].items():
        method, klass = key.split()
        lines.append(f'personapilot_requests_total{{method="{method}",status="{klass}"}} {n}')
    lines += ["# TYPE personapilot_request_latency_ms_max gauge",
              f"personapilot_request_latency_ms_max {data['latency_ms']['max']}",
              "# TYPE personapilot_runs gauge"]
    for status, n in data.get("runs", {}).items():
        lines.append(f'personapilot_runs{{status="{status}"}} {n}')
    if data.get("worker_last_poll_s") is not None:
        lines += ["# TYPE personapilot_worker_last_poll_seconds gauge",
                  f"personapilot_worker_last_poll_seconds {data['worker_last_poll_s']}"]
    return "\n".join(lines) + "\n"
