"""realm-elastic-logs battery: L1 both views by name; L2 counts against Elasticsearch _count."""
import base64, json, os, sys, urllib.request

APPLIANCE = os.environ.get("APPLIANCE", "http://127.0.0.1:11043").rstrip("/")
AUTH = os.environ.get("AUTH") or os.environ.get("EMBABEL_AUTH")
ES = os.environ.get("LOGS_ES_URL", "").rstrip("/")
SERVICE = os.environ.get("SERVICE")
if not (AUTH and ES and SERVICE):
    sys.exit("set AUTH, LOGS_ES_URL and SERVICE")
if os.environ.get("LOGS_ES_API_KEY"):
    ES_AUTH = "ApiKey " + os.environ["LOGS_ES_API_KEY"]
else:
    ES_AUTH = "Basic " + base64.b64encode(f"{os.environ['LOGS_ES_USERNAME']}:{os.environ['LOGS_ES_PASSWORD']}".encode()).decode()
HDR = {"Authorization": "Basic " + base64.b64encode(AUTH.encode()).decode(), "Content-Type": "application/json"}
# A view's own word on whether its rows are the whole answer. A PARTIAL outcome is still SUCCEEDED,
# so rows read on status alone (or on `data` being there) count a short answer as the realm's: a
# source that failed under load, or a capped page, reads as drift.
SHORT_PUBLIC = ("PARTIAL", "REDUCTION_FAILED", "COMPUTE_FAILED", "PROPERTY_NOT_STORED",
                "AGENTIC_DEGRADED", "RATE_LIMITED", "SOURCE_UNAVAILABLE", "SOURCE_REJECTED",
                "INVALID_FILTER", "UNPUSHED_FILTER", "TOO_BROAD", "FETCH_CAPPED",
                "INDEX_UNAVAILABLE", "ARGUMENT_REFUSED")


def short(body, figure=None):
    """None when the view says its answer is whole; else the line a check prints in place of the
    figure: `REFUSED: <why>` or `PARTIAL <figure>: <the engine's reason>`."""
    tag = "PARTIAL" if figure is None else f"PARTIAL {figure}"
    if body.get("status") != "SUCCEEDED":
        return f"REFUSED: {body.get('status')} {json.dumps(body.get('error'))[:200]}"
    ws = [w for w in body.get("warnings") or [] if isinstance(w, dict) and w.get("code") in SHORT_PUBLIC]
    if body.get("outcome") not in ("OK", "EMPTY") or ws:
        return f"{tag}: " + (f"{ws[0]['code']}: {ws[0].get('message', '')}" if ws else f"outcome {body.get('outcome')}")[:200]
    return None


FIELDS = ["kubernetes.labels.app_kubernetes_io/name", "kubernetes.labels.app", "kubernetes.deployment.name", "service.name"]
failures = 0
last_short = None  # what the latest view said about its own rows; the checks that follow read them

def check(name, expected, actual):
    global failures
    if last_short:
        failures += 1
        print(f"  FAIL {name}: expected {str(expected)[:300]}, got {last_short}")
    elif expected == actual:
        print(f"  ok   {name} = {str(expected)[:100]}")
    else:
        failures += 1
        print(f"  FAIL {name}: expected {str(expected)[:300]}, got {str(actual)[:300]}")

def es_count(extra):
    q = {"query": {"bool": {"filter": [{"bool": {"should": [{"term": {f: SERVICE}} for f in FIELDS], "minimum_should_match": 1}}] + extra}}}
    req = urllib.request.Request(ES + "/pod-logs*/_count", json.dumps(q).encode(),
                                 {"Authorization": ES_AUTH, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["count"]

def view(name, args):
    global last_short
    req = urllib.request.Request(f"{APPLIANCE}/api/v1/views/{name}/invoke", json.dumps({"args": args}).encode(), HDR)
    with urllib.request.urlopen(req, timeout=600) as r:
        body = json.load(r)
    if "data" not in body:
        raise SystemExit(f"view {name} answered without data: {json.dumps(body)[:500]}")
    last_short = short(body, len(body["data"] or []))
    return body["data"] or []

week = [{"range": {"@timestamp": {"gte": "now-7d"}}}]
trace = [{"term": {"log.flags": "multiline"}}]
print(f"== L1+L2: views by name, reconciled with Elasticsearch (service {SERVICE}) ==")
events, with_trace = es_count(week), es_count(week + trace)
rows = view("LogStoreCoverage", {"service": SERVICE})
check("LogStoreCoverage: events in 7 days", events, rows[0]["events"] if rows else 0)
check("LogStoreCoverage: events with a stack trace", with_trace, rows[0]["withTrace"] if rows else 0)
for window, rng in (("hour", "now-1h"), ("day", "now-24h"), ("week", "now-7d")):
    n = es_count(trace + [{"range": {"@timestamp": {"gte": rng}}}])
    rows = view("LogStoreFailures", {"service": SERVICE, "window": window})
    # A trace whose text names no exception is not a failure: the sum may fall short, never exceed.
    total = sum(r["occurrences"] for r in rows)
    check(f"LogStoreFailures {window}: occurrences never exceed traced events", True, total <= n)
    check(f"LogStoreFailures {window}: answers when traces exist", n > 0, len(rows) > 0)

if failures:
    print(f"DRIFT FOUND: {failures} check(s) failed")
    sys.exit(1)
print("ALL CHECKS PASS")
