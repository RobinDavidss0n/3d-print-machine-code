#!/usr/bin/env python3
"""Stand-in for docker on the ssh host in the tools' tests.

Answers only `docker inspect --format '{{.State.Running}}' orca-gui` (or
-f, or .State.Status), as docker did for the real container: from
$SCENARIO/scenario.json, "docker": {"state": "exited" | "running" |
"paused" | "restarting"}, or {"exit", "stderr"} to fail with, which prints
an empty line first as docker does. "creates" is the path of a file that
appears while docker answers, as when somebody else writes it. Any other
command fails. Every call's arguments are appended to docker-calls.jsonl.
"""
import json
import os
import sys

scenario = os.environ["SCENARIO"]
with open(os.path.join(scenario, "scenario.json")) as f:
    docker = json.load(f)["docker"]
args = sys.argv[1:]
with open(os.path.join(scenario, "docker-calls.jsonl"), "a") as f:
    f.write(json.dumps(args) + "\n")

if "creates" in docker:
    with open(docker["creates"], "w") as f:
        f.write('{"name": "Written by somebody else"}\n')

if docker.get("exit"):
    print()
    sys.stderr.write(docker["stderr"])
    sys.exit(docker["exit"])

answers = {
    "{{.State.Running}}": "false" if docker["state"] == "exited" else "true",
    "{{.State.Status}}": docker["state"],
}
if len(args) == 4 and args[0] == "inspect" and args[1] in ("--format", "-f") and args[2] in answers \
        and args[3] == "orca-gui":
    print(answers[args[2]])
else:
    sys.exit(f"fake docker has no answer for: {' '.join(args)}")
