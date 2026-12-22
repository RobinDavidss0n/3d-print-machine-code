#!/usr/bin/env python3
"""Compare the Orca presets in the three places that hold them, and make
test copies of them.

    tools/orca_presets.py status
    tools/orca_presets.py new-test "<preset name>"

The three places are the Orca account (read through Bambuddy, as
pull_presets.py does), the OrcaSlicer window orca-gui on the same ssh host
(~/orca-gui/config/user/<account id>/) and presets/current/ in this repo.
"""
from pathlib import Path

from pull_presets import DEFAULT_HOST, SSH_CMD, TIMEOUT_SECONDS

REPO = Path(__file__).resolve().parent.parent


class OrcaGuiError(Exception):
    """orca-gui's presets couldn't be read or written; the message says why."""


class NameTakenError(OrcaGuiError):
    """orca-gui already has a file for a preset of that name."""


class SshOrcaGui:
    """orca-gui's preset files, reached through ssh to its host.

    Whether its container runs is asked with `docker inspect --format`."""

    def __init__(self, host=DEFAULT_HOST, ssh_cmd=SSH_CMD, timeout=TIMEOUT_SECONDS):
        self.host = host
        self.ssh_cmd = list(ssh_cmd)
        self.timeout = timeout

    def create(self, kind, name, setting):
        """Write setting as a new preset file, without an .info file. kind is
        "printer", "filament" or "process". Raises NameTakenError when the
        name has a .json or .info file already; that file stays as it is."""


def main(argv=None, client=None, orca_gui=None, repo=REPO, today=None):
    """client: pull_presets.SshBambuddy; orca_gui: SshOrcaGui; repo: the
    folder holding presets/current/ and the git history; today: a date.

    Returns the exit code. status: 0 all agree, 1 a difference, 2 something
    couldn't be read. new-test: 0 written, 1 refused, 2 something couldn't
    be read or written."""
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
