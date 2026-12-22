#!/usr/bin/env python3
"""Stand-in for ssh in the tools' tests.

Called as: fake_ssh.py <scenario dir> [ssh options...] <host> <remote command>

Instead of logging in somewhere it runs the remote command locally under
sh, with HOME and PATH pointing into the scenario folder, so the real
remote script runs against a test API key, made-up Orca files and the fake
curl and docker next to this file. scenario.json can make ssh itself fail
("ssh": {"exit", "stderr"}) or hang ("ssh": {"sleep"}), with "only" just
for remote commands that hold that text. "cut_stdin" passes only the first
half of stdin on and then loses the connection; "lose_answer" runs the
command and then loses the connection, from the command after the first
"skip" ones on; "file_limit" is the size in bytes at which a file being
written is cut off, as on a full disk. After a
command for orca-gui, "docker": {"then"} becomes the container's state, as
when somebody starts it in between two commands. Every call's arguments are
appended to ssh-calls.jsonl and what the remote command printed to
ssh-output.jsonl, so tests can check what left each machine.
"""
import json
import os
import resource
import subprocess
import sys
import time

scenario = sys.argv[1]
args = sys.argv[2:]
remote = args[-1]

with open(os.path.join(scenario, "scenario.json")) as f:
    config = json.load(f)
behaviour = config.get("ssh", {})
with open(os.path.join(scenario, "ssh-calls.jsonl"), "a+") as f:
    f.write(json.dumps(args) + "\n")
    f.seek(0)
    alike = [call for call in map(json.loads, f) if behaviour.get("only", "") in call[-1]]
if behaviour.get("only", "") not in remote or len(alike) <= behaviour.get("skip", 0):
    behaviour = {}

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
stdin = {}
if behaviour.get("cut_stdin"):
    whole = sys.stdin.buffer.read()
    stdin = {"input": whole[:len(whole) // 2], "stderr": subprocess.DEVNULL}


def limit_files():
    if behaviour.get("file_limit"):
        resource.setrlimit(resource.RLIMIT_FSIZE, (behaviour["file_limit"], behaviour["file_limit"]))


result = subprocess.run(["sh", "-c", remote], env=env, stdout=subprocess.PIPE, preexec_fn=limit_files, **stdin)
if "orca-gui" in remote and "then" in config.get("docker", {}):
    config["docker"] = {"state": config["docker"]["then"]}
    with open(os.path.join(scenario, "scenario.json"), "w") as f:
        json.dump(config, f)
if behaviour.get("cut_stdin") or behaviour.get("lose_answer"):  # what the command still said is lost too
    sys.stderr.write("Connection to printer-vm closed by remote host.\n")
    sys.exit(255)
with open(os.path.join(scenario, "ssh-output.jsonl"), "a") as f:
    f.write(json.dumps(result.stdout.decode("utf-8", "replace")) + "\n")
sys.stdout.buffer.write(result.stdout)
sys.stdout.flush()
sys.exit(result.returncode)
