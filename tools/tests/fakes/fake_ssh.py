#!/usr/bin/env python3
"""Stand-in for ssh in the pull-presets tests.

Called as: fake_ssh.py <scenario dir> [ssh options...] <host> <remote command>

Instead of logging in somewhere it runs the remote command locally under
sh, with HOME and PATH pointing into the scenario folder, so the real
remote script runs against a test API key and the fake curl next to this
file. scenario.json can make ssh itself fail ("ssh": {"exit", "stderr"})
or hang ("ssh": {"sleep"}). Every call's arguments are appended to
ssh-calls.jsonl so tests can check what left this machine.
"""
import json
import os
import subprocess
import sys
import time

scenario = sys.argv[1]
args = sys.argv[2:]
remote = args[-1]

with open(os.path.join(scenario, "scenario.json")) as f:
    behaviour = json.load(f).get("ssh", {})
with open(os.path.join(scenario, "ssh-calls.jsonl"), "a") as f:
    f.write(json.dumps(args) + "\n")

if behaviour.get("sleep"):
    time.sleep(behaviour["sleep"])
if behaviour.get("exit"):
    sys.stderr.write(behaviour.get("stderr", ""))
    sys.exit(behaviour["exit"])

env = {
    "HOME": os.path.join(scenario, "home"),
    "PATH": os.path.join(scenario, "bin") + ":/usr/bin:/bin",
    "SCENARIO": scenario,
}
sys.exit(subprocess.run(["sh", "-c", remote], env=env).returncode)
