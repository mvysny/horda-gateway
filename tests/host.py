"""A host for tests, with the real Gateway on it: its VM is a real sshd on this computer, and only
`virsh` and `ip` are stand-ins. `Host.listen` puts an sshd in front, which runs the Gateway whatever
is asked for, as the host's own does. What sshd's file and `setup` do for the user `horda` takes
root, and is tried on a real host: design/testing.md."""

import getpass
import json
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).parent
WEB = "11111111-2222-3333-4444-555555555555"
PHONE = "66666666-7777-8888-9999-000000000000"
NOBODY = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

# To connect to it is to connect to this computer, and unlike 127.0.0.1, which the Gateway rightly
# doesn't take from a lease, it could be another machine's.
HERE_TOO = "0.0.0.0"

SSHD = """
ListenAddress 127.0.0.1
Port {port}
HostKey {key}
AuthorizedKeysFile {authorized}
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM no
PidFile none
StrictModes no
PerSourcePenalties no
LogLevel VERBOSE
"""


def domain(bridge: str | None, port: str) -> str:
    source = "<source network='default'/>" if bridge is None else f"<source bridge='{bridge}'/>"
    interface = f"<interface>{source}<target dev='{port}'/></interface>"
    return f"<domain><devices>{interface}</devices></domain>"


def binding(owner: str, ip: str | None, name: str = "clean-traffic") -> str:
    parameter = "" if ip is None else f"<parameter name='IP' value='{ip}'/>"
    return (
        f"<filterbinding><owner><name>{owner}</name></owner>"
        f"<filterref filter='{name}'>{parameter}</filterref></filterbinding>"
    )


class Host:
    """A host with the VMs `web`, which runs and is this computer's sshd, and `phone`, also on."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.bin = folder / "bin"
        self.state = folder / "state"
        self.config = folder / "config.toml"
        (self.state / "masters").mkdir(parents=True)
        self.bin.mkdir()
        shutil.copy(HERE / "bin" / "virsh", self.bin)
        self.vms = {
            uuid: {
                "name": name,
                "state": "running",
                "port": port,
                "xml": domain("virbr0", port),
                "lease": lease,
            }
            for uuid, name, port, lease in (
                (WEB, "web", "vnet0", HERE_TOO),
                (PHONE, "phone", "vnet1", "127.0.0.9"),
            )
        }
        self.bindings = {
            "vnet0": binding("web", HERE_TOO),
            "vnet1": binding("phone", "127.0.0.9"),
        }
        self.links = [
            {"ifname": "virbr0"},
            {"ifname": "vnet0", "master": "virbr0"},
            {"ifname": "vnet1", "master": "virbr0"},
        ]
        self.broken = self.stuck = ""
        self.config.write_text(f'login = "{getpass.getuser()}"\n')
        self.program = install(
            folder / "horda-gateway",
            config=self.config,
            state=self.state,
            path=f"{self.bin}:/usr/bin:/usr/sbin",
        )
        self._start_sshd()
        self.save()

    def _start_sshd(self) -> None:
        make_key(self.state / "id_ed25519")
        shutil.copy(self.state / "id_ed25519.pub", self.folder / "authorized")
        self.sshds: list[subprocess.Popen[bytes]] = []
        port, self.log = self._sshd("vm", self.folder / "authorized")
        self._to_vm = (
            f'#!/bin/sh\necho "$@" >> {self.bin}/ssh-asked\n%s\nexec /usr/bin/ssh -p {port} "$@"\n'
        )
        self.logins_do("")

    def logins_do(self, what: str) -> None:
        """Each new connection to a VM does this first, in sh."""
        ssh = self.bin / "ssh"
        ssh.write_text(self._to_vm % f'case " $* " in *" -M "*) :; {what} ;; esac')
        ssh.chmod(0o755)

    def logins(self) -> int:
        """How many connections to a VM were tried."""
        file = self.bin / "ssh-asked"
        return file.read_text().count(" -M ") if file.exists() else 0

    def listen(self, authorized: Path) -> int:
        """Starts the host's own sshd, which lets the keys in this file in to the Gateway, and
        returns its port on 127.0.0.1. Its key is `front-key` in `folder`. It can log in only the
        user who runs the tests, whom the ssh that comes has to ask for in the place of horda."""
        port, _ = self._sshd("front", authorized, f"ForceCommand {self.program}\n")
        return port

    def _sshd(self, name: str, authorized: Path, more: str = "") -> tuple[int, Path]:
        make_key(self.folder / f"{name}-key")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        config = self.folder / f"{name}-config"
        key = self.folder / f"{name}-key"
        config.write_text(SSHD.format(port=port, key=key, authorized=authorized) + more)
        sshd = shutil.which("sshd", path="/usr/sbin:/usr/bin")
        assert sshd is not None
        log = self.folder / f"{name}-log"
        self.sshds.append(subprocess.Popen([sshd, "-D", "-E", str(log), "-f", str(config)]))
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    return port, log
            time.sleep(0.05)
        raise AssertionError(log.read_text())

    def save(self) -> None:
        """Lets the stand-ins see what a test changed."""
        host = {name: getattr(self, name) for name in ("vms", "bindings", "broken", "stuck")}
        (self.bin / "host.json").write_text(json.dumps(host))
        ip = self.bin / "ip"
        ip.write_text(f"#!/bin/sh\necho '{json.dumps(self.links)}'\n")
        ip.chmod(0o755)

    def popen(self, request: str, **options: object) -> "subprocess.Popen[bytes]":
        environment = {**os.environ, "SSH_ORIGINAL_COMMAND": request}
        pipes = {name: subprocess.PIPE for name in ("stdin", "stdout", "stderr")}
        options = {"env": environment, **pipes, **options}
        started: subprocess.Popen[bytes] = subprocess.Popen(self.program, **options)  # type: ignore
        return started

    def ask(self, request: str, given: bytes = b"") -> tuple[int, dict[str, object], bytes]:
        """The status, the Gateway's own line and what came after it."""
        asked = self.popen(request)
        output, errors = asked.communicate(given, timeout=30)
        assert errors == b""
        line, _, rest = output.partition(b"\n")
        return asked.returncode, json.loads(line), rest

    def refusal(self, request: str) -> tuple[str, str]:
        status, line, rest = self.ask(request)
        assert (status, rest, set(line)) == (1, b"", {"error", "message"})
        return str(line["error"]), str(line["message"])

    def asked(self) -> list[str]:
        """What virsh was asked for, but for the marks between."""
        file = self.bin / "asked"
        lines = file.read_text().splitlines() if file.exists() else []
        return [line for line in lines if not line.startswith("echo")]

    def close(self) -> None:
        for path in (self.state / "masters").iterdir():
            if path.is_socket():
                end = ["/usr/bin/ssh", "-S", str(path), "-O", "exit", "vm"]
                subprocess.run(end, capture_output=True)
        for sshd in self.sshds:
            sshd.terminate()
            sshd.wait()


def make_key(path: Path) -> None:
    command = ["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", ""]
    subprocess.run([*command, "-C", path.name, "-f", str(path)], check=True)


def install(program: Path, *, config: Path, state: Path, path: str) -> Path:
    """Puts the Gateway into the file, with a test host's places in the place of the real ones."""
    text = (HERE.parent / "horda-gateway").read_text()
    for name, value in (("CONFIG", config), ("STATE", state), ("PATH", path)):
        text, found = re.subn(rf'^{name} = ".*"$', f'{name} = "{value}"', text, flags=re.MULTILINE)
        assert found == 1, f"the Gateway has no {name}"
    program.write_text(text)
    program.chmod(0o755)
    return program
