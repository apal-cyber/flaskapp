import json
import logging
import os
import random
import time
import uuid

from flask import Flask, request

app = Flask(__name__)

# Log to stdout (Cloud Run captures stdout/stderr)
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(message)s"))  # raw JSON per line
logger = logging.getLogger("log_spammer")
logger.setLevel(logging.INFO)
logger.handlers = [handler]
logger.propagate = False


def jlog(severity: str, message: str, **fields):
    """Emit a single JSON log line (works well with Cloud Logging)."""
    payload = {
        "severity": severity,
        "message": message,
        "ts": time.time(),
        "request_id": fields.pop("request_id", str(uuid.uuid4())),
        "service": os.getenv("K_SERVICE", "local"),
        "revision": os.getenv("K_REVISION", "local"),
        "instance": os.getenv("K_REVISION", "local"),
        **fields,
    }
    logger.info(json.dumps(payload, separators=(",", ":")))


@app.before_request
def start_timer():
    request._start = time.time()
    request._rid = request.headers.get("X-Request-Id") or str(uuid.uuid4())


@app.after_request
def after(resp):
    latency_ms = int((time.time() - request._start) * 1000)
    jlog(
        "INFO",
        "request_complete",
        request_id=request._rid,
        method=request.method,
        path=request.path,
        status=resp.status_code,
        latency_ms=latency_ms,
        user_agent=request.headers.get("User-Agent", ""),
    )
    return resp


@app.get("/")
def index():
    # Some baseline logs per request
    for i in range(50):
        level = random.choices(
            ["INFO", "WARNING", "ERROR"],
            weights=[0.92, 0.06, 0.02],
            k=1
        )[0]
        jlog(
            level,
            "background_event",
            request_id=request._rid,
            event_no=i,
            tenant=random.choice(["alpha", "beta", "gamma"]),
            feature=random.choice(["checkout", "search", "profile", "api"]),
            value=random.random(),
        )
        # tiny jitter so it’s not *too* bursty by default
        time.sleep(0.002)
    return "ok\n", 200


@app.get("/burst")
def burst():
    """
    /burst?n=5000 will emit n log lines as fast as possible.
    """
    n = int(request.args.get("n", "1000"))
    n = max(1, min(n, 200000))  # safety cap
    for i in range(n):
        jlog(
            "INFO",
            "burst_log",
            request_id=request._rid,
            i=i,
            rand=random.randint(1, 10**9),
        )
    return f"emitted {n} logs\n", 200


@app.get("/cpu")
def cpu():
    """
    /cpu?ms=500 burns CPU and logs progress.
    """
    ms = int(request.args.get("ms", "250"))
    ms = max(1, min(ms, 30000))
    end = time.time() + (ms / 1000.0)

    spins = 0
    while time.time() < end:
        spins += 1
        _ = (spins * spins) % 999983  # meaningless CPU work
        if spins % 50000 == 0:
            jlog("INFO", "cpu_progress", request_id=request._rid, spins=spins)

    jlog("INFO", "cpu_done", request_id=request._rid, spins=spins, ms=ms)
    return f"cpu burned for ~{ms}ms, spins={spins}\n", 200


@app.get("/healthz")
def healthz():
    return "healthy\n", 200


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)
