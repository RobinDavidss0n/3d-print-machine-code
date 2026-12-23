#!/usr/bin/env python3
"""Stand-in for docker on the ssh host in the tools' tests.

Answers `docker cp orca-slicer-api:PATH -` with a tar of what is at PATH in
$SCENARIO/orca-slicer-api, that container's files, or the error docker gave
for a path or container that wasn't there. Answers
`docker inspect --format '{{.State.Running}}' orca-gui` (or
-f, or .State.Status) as docker did for the real container: from
$SCENARIO/scenario.json, "docker": {"state": "exited" | "running" |
"paused" | "restarting"}, or {"exit", "stderr"} to fail with, which prints
an empty line first as docker does. "creates" is the path of a file that
appears while docker answers, as when somebody else writes it. Any other
command fails. Every call's arguments are appended to docker-calls.jsonl.
"""
import json
import os
import sys
import tarfile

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

if len(args) == 3 and args[0] == "cp" and args[2] == "-":
    container, _, path = args[1].partition(":")
    files = os.path.join(scenario, container)
    if not os.path.isdir(files):
        sys.exit(f"Error response from daemon: No such container: {container}")
    if not os.path.exists(files + path):
        sys.exit(f"Error response from daemon: Could not find the file {path} in container {container}")
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
        tar.add(files + path, arcname="." if path.endswith("/.") else os.path.basename(path))
    sys.exit()

answers = {
    "{{.State.Running}}": "false" if docker["state"] == "exited" else "true",
    "{{.State.Status}}": docker["state"],
}
if len(args) == 4 and args[0] == "inspect" and args[1] in ("--format", "-f") and args[2] in answers \
        and args[3] == "orca-gui":
    print(answers[args[2]])
else:
    sys.exit(f"fake docker has no answer for: {' '.join(args)}")
