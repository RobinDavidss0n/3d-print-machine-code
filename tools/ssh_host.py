"""Running a command on the home server, where Bambuddy and orca-gui run."""
import subprocess

DEFAULT_HOST = "proxmox-ubuntu"
SSH_CMD = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10")
TIMEOUT_SECONDS = 60

# ssh's own exit code when it couldn't connect or lost the connection.
SSH_FAILED = 255


class SshError(Exception):
    """The command got no answer; the message says why. It may still have
    run, or be running, on the host."""


class SshHost:
    def __init__(self, host, ssh_cmd, timeout):
        self.host = host
        self.ssh_cmd = list(ssh_cmd)
        self.timeout = timeout

    def run(self, remote, purpose, stdin=""):
        """Run a shell command on the host and return its CompletedProcess,
        whatever its exit code. purpose names what it is for in an error."""
        try:
            result = subprocess.run([*self.ssh_cmd, self.host, remote], input=stdin, capture_output=True,
                                    text=True, encoding="utf-8", timeout=self.timeout)
        except subprocess.TimeoutExpired:
            raise SshError(f"no answer from {self.host} within {self.timeout} s for {purpose}") from None
        except OSError as e:
            raise SshError(f"could not run {self.ssh_cmd[0]}: {e.strerror}") from e
        if result.returncode == SSH_FAILED:
            raise SshError(f"could not ssh to {self.host}: {result.stderr.strip()}")
        return result
