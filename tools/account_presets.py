"""The presets in the Orca account, read through Bambuddy on the home server.

Bambuddy keeps its list of them for up to 5 minutes, so a preset that was
just uploaded, renamed or deleted can still be missing from it or in it.
"""
import json
import re
import shlex
from dataclasses import dataclass
from urllib.parse import quote

from presets import PRESET_TYPES, Preset
from ssh_host import DEFAULT_HOST, SSH_CMD, TIMEOUT_SECONDS, SshError, SshHost

# On the Bambuddy host. The API key is read there and handed to curl on
# stdin, so it never leaves that host or shows on a command line.
BAMBUDDY_URL = "http://localhost:8088"
API_KEY_FILE = "~/.config/bambuddy/api-key"
PROFILES_PATH = "/api/v1/orca-cloud/profiles"

# Exit codes of the remote command (see SshBambuddy).
NO_API_KEY = 100
CURL_CONNECT_FAILED = 7
CURL_TIMEOUT = 28
CURL_HTTP_ERROR = 22


class BambuddyError(Exception):
    """Bambuddy gave no usable answer; the message says why."""


class FetchError(BambuddyError):
    """ssh, curl or Bambuddy failed to answer a request."""


class NotFoundError(FetchError):
    """Bambuddy answered 404: it has nothing at that path."""


class MalformedAnswerError(BambuddyError):
    def __init__(self, path, what):
        super().__init__(f"unexpected answer from Bambuddy for GET {path}: {what}")


class SshBambuddy:
    """Bambuddy's API, reached with read-only GETs through ssh to its host."""

    def __init__(self, host=DEFAULT_HOST, ssh_cmd=SSH_CMD, timeout=TIMEOUT_SECONDS):
        self.ssh = SshHost(host, ssh_cmd, timeout)

    def get(self, path):
        """GET path (e.g. /api/v1/orca-cloud/profiles) and return the parsed JSON."""
        remote = (
            f'key=$(cat {API_KEY_FILE} 2>/dev/null) && [ -n "$key" ] || exit {NO_API_KEY}; '
            f'printf "Authorization: Bearer %s" "$key" | '
            f"curl -sS --fail-with-body --max-time {self.ssh.timeout} -H @- {shlex.quote(BAMBUDDY_URL + path)}"
        )
        try:
            result = self.ssh.run(remote, f"GET {path}")
        except SshError as e:
            raise FetchError(str(e)) from e
        if result.returncode != 0:
            raise self._failure(path, result)
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            raise MalformedAnswerError(path, "not JSON") from None

    def _failure(self, path, result):
        stderr = result.stderr.strip()
        code = result.returncode
        host = self.ssh.host
        if code == NO_API_KEY:
            return FetchError(f"no Bambuddy API key in {API_KEY_FILE} on {host}")
        if code == CURL_CONNECT_FAILED:
            return FetchError(f"could not reach Bambuddy at {BAMBUDDY_URL} on {host}: {stderr}")
        if code == CURL_TIMEOUT:
            return FetchError(f"Bambuddy did not answer GET {path} within {self.ssh.timeout} s")
        if code == CURL_HTTP_ERROR:
            match = re.search(r"error: (\d{3})", stderr)
            status = match.group(1) if match else "?"
            error = NotFoundError if status == "404" else FetchError
            return error(f"Bambuddy refused GET {path} (HTTP {status}): {_error_detail(result.stdout) or stderr}")
        return FetchError(f"GET {path} through {host} failed (exit {code}): {stderr}")


def _error_detail(body):
    """Bambuddy's reason from an error answer: its "detail", else the body."""
    try:
        detail = json.loads(body).get("detail")
    except (json.JSONDecodeError, AttributeError):
        return body.strip()
    return detail if isinstance(detail, str) else body.strip()


@dataclass
class ListedPreset:
    kind: str
    name: str
    setting_id: str


def list_presets(client):
    """Every preset in the account, by type in the order of PRESET_TYPES."""
    listing = client.get(PROFILES_PATH)
    listed = []
    for kind in PRESET_TYPES:
        entries = listing.get(kind) if isinstance(listing, dict) else None
        if not isinstance(entries, list):
            raise MalformedAnswerError(PROFILES_PATH, f"no list of {kind} profiles")
        for entry in entries:
            if not (isinstance(entry, dict) and isinstance(entry.get("setting_id"), str)
                    and isinstance(entry.get("name"), str)):
                raise MalformedAnswerError(PROFILES_PATH, f"a {kind} profile without a setting_id or name")
            listed.append(ListedPreset(kind, entry["name"], entry["setting_id"]))
    return listed


def read_preset(client, listed):
    """The preset with its settings. Raises NotFoundError when it is in the
    list but no longer in the account: it was deleted a moment ago."""
    path = f"{PROFILES_PATH}/{quote(listed.setting_id, safe='')}"
    detail = client.get(path)
    content = detail.get("setting") if isinstance(detail, dict) else None
    if not isinstance(content, dict) or not content:
        raise MalformedAnswerError(path, "no settings in the answer")
    return Preset.from_content(listed.kind, listed.name, content)
