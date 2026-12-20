#!/usr/bin/env python3
"""Stand-in for curl on the Bambuddy host in the pull-presets tests.

Answers like Bambuddy's API behind `curl -sS --fail-with-body`: the body
on stdout, and for an HTTP error also curl's message on stderr and exit
22. Routes come from $SCENARIO/scenario.json ("routes": {path: {"file" |
"body", "status"}}); an unknown path is a 404. A wrong or missing bearer
key gets Bambuddy's 401. "curl": {"exit", "stderr"} makes curl itself
fail (e.g. exit 7, connection refused). Every URL asked for is appended
to curl-calls.jsonl.
"""
import json
import os
import sys

BASE = "http://localhost:8088"
scenario = os.environ["SCENARIO"]
fixtures = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "fixtures", "bambuddy")

with open(os.path.join(scenario, "scenario.json")) as f:
    config = json.load(f)

args = sys.argv[1:]
url = next(a for a in args if a.startswith("http"))
header = sys.stdin.read() if "@-" in args else ""
with open(os.path.join(scenario, "curl-calls.jsonl"), "a") as f:
    f.write(json.dumps(url) + "\n")

failure = config.get("curl", {})
if failure.get("exit"):
    sys.stderr.write(failure.get("stderr", ""))
    sys.exit(failure["exit"])

with open(os.path.join(os.environ["HOME"], ".config", "bambuddy", "api-key")) as f:
    key = f.read().strip()
if header.strip() != f"Authorization: Bearer {key}":
    route = {"file": "error-401-auth.json", "status": 401}
else:
    path = url[len(BASE):] if url.startswith(BASE) else url
    route = config.get("routes", {}).get(path, {"body": '{"detail":"Not Found"}', "status": 404})

if "file" in route:
    with open(os.path.join(fixtures, route["file"])) as f:
        body = f.read()
else:
    body = route["body"]
sys.stdout.write(body)
status = route.get("status", 200)
if status >= 400:
    sys.stderr.write(f"curl: (22) The requested URL returned error: {status}\n")
    sys.exit(22)
