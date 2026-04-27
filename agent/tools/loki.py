import httpx
from datetime import datetime, timedelta

LOKI_URL = "http://loki.monitoring.svc.cluster.local:3100"

def query_loki(logql: str, minutes: int = 5) -> dict:
    """Execute a LogQL query against Loki and return matching log lines."""
    end = datetime.utcnow()
    start = end - timedelta(minutes=minutes)
    resp = httpx.get(
        f"{LOKI_URL}/loki/api/v1/query_range",
        params={
            "query": logql,
            "start": int(start.timestamp() * 1e9),  # nanoseconds
            "end":   int(end.timestamp()   * 1e9),
            "limit": 100,
        },
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    # Flatten log lines for the model
    lines = []
    for stream in data.get("data", {}).get("result", []):
        for ts, line in stream.get("values", []):
            lines.append(line)
    return {"lines": lines, "count": len(lines)}


def get_request_rate(namespace: str = "onlab", minutes: int = 5) -> dict:
    """Return per-minute HTTP request rate from Loki, grouped by status code."""
    logql = (
        f'sum by (status) (rate({{namespace="{namespace}"}} '
        f'| pattern `<_> "<method> <path> <_>" <status> <_>` [{minutes}m]))'
    )
    # Use Loki instant query for metrics
    resp = httpx.get(
        f"{LOKI_URL}/loki/api/v1/query",
        params={"query": logql},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()
