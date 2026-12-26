"""tests/bin/client against the real Gateway, behind an sshd that stands for the host's own."""

import getpass
import json
import os
import pty
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from host import NOBODY, PHONE, WEB, Host

CLIENT = Path(__file__).parent / "bin" / "client"


class Client:
    def __init__(self, host: Host) -> None:
        self.host = host
        self.sockets = host.folder / "run"
        self.sockets.mkdir()
        self.environment = {
            **os.environ,
            "XDG_STATE_HOME": str(host.folder / "client"),
            "XDG_RUNTIME_DIR": str(self.sockets),
        }
        key = subprocess.run([CLIENT, "key"], env=self.environment, capture_output=True, check=True)
        authorized = host.folder / "clients"
        authorized.write_bytes(key.stdout)
        self.options = ["-p", str(host.listen(authorized)), "-l", getpass.getuser()]

    def argv(self, *words: str, up: bool = False) -> list[str]:
        """The client's command, with its options given first, as in `argv("-q", "report")`."""
        more = [word for word in words if word == "-q"]
        rest = [word for word in words if word != "-q"]
        return [str(CLIENT), *["up"] * up, *self.options, *more, "127.0.0.1", *rest]

    def ask(self, *words: str, given: bytes = b"") -> tuple[int, bytes, bytes]:
        done = subprocess.run(
            self.argv(*words), env=self.environment, input=given, capture_output=True, timeout=30
        )
        return done.returncode, done.stdout, done.stderr


@pytest.fixture
def client(host: Host) -> Iterator[Client]:
    yield Client(host)


OK = b'{"ok": true}\n'


# --- a VM's name ------------------------------------------------------------------------------


def test_a_vm_goes_by_its_name_or_its_uuid(client: Client) -> None:
    for vm in ("web", WEB):
        assert client.ask("run", vm, "echo 'a  b'; exit 7") == (7, OK + b"a  b\n", b"")
    assert client.ask("run", "web", "echo", "one", "two") == (0, OK + b"one two\n", b"")
    # Only the name took a report.
    assert client.host.asked().count("list --all --uuid --name") == 2


def test_a_name_with_spaces_and_quotes(client: Client) -> None:
    client.host.vms[PHONE]["name"] = name = """my "old" one's é"""
    client.host.save()
    assert client.ask("shutdown", name) == (0, OK, b"")
    assert client.host.asked()[-1] == f"shutdown {PHONE}"


def test_a_name_that_no_vm_has(client: Client) -> None:
    said = b"client: 127.0.0.1 has no VM wbe; it has: phone, web.\n"
    assert client.ask("start", "wbe") == (1, b"", said)


def test_what_keeps_a_name_from_being_looked_up(client: Client) -> None:
    client.host.broken = "failed to connect to the hypervisor"
    client.host.save()
    status, output, errors = client.ask("start", "web")
    assert (status, output) == (1, b"") and b"failed to connect to the hypervisor" in errors
    client.host.config.unlink()
    status, output, errors = client.ask("start", "web")
    assert (status, output) == (1, b"") and errors.startswith(b"client: ")
    assert str(client.host.config).encode() in errors
    (client.host.folder / "clients").write_text("")
    status, output, errors = client.ask("start", "web")
    assert (status, output) == (255, b"") and b"Permission denied" in errors


def test_one_argument_goes_to_the_host_as_it_is(client: Client) -> None:
    for request in ("start web", "id", f"start {WEB}\nid"):
        status, output, _ = client.ask(request)
        assert (status, json.loads(output)["error"]) == (1, "BAD_REQUEST")
    assert client.host.asked() == []


# --- -q, in the place of a program ------------------------------------------------------------


def test_quiet_has_the_vms_bytes_alone(client: Client) -> None:
    given = os.urandom(3_000_000)
    assert client.ask("-q", "run", "web", "cat; exit 7", given=given) == (7, given, b"")
    # A line of the VM's that looks like the Gateway's stays.
    assert client.ask("-q", "run", "web", f"echo '{OK.decode().strip()}'") == (0, OK, b"")
    assert client.ask("-q", "run", "web", "true") == (0, b"", b"")


def test_quiet_has_the_gateways_error_on_stderr(client: Client) -> None:
    status, output, errors = client.ask("-q", "run", NOBODY, "id")
    assert (status, output, json.loads(errors)["error"]) == (1, b"", "NO_SUCH_VM")


def test_quiet_when_the_host_lets_nobody_in(client: Client) -> None:
    (client.host.folder / "clients").write_text("")
    status, output, errors = client.ask("-q", "run", WEB, "id")
    assert (status, output) == (255, b"") and b"Permission denied" in errors


def test_ssh_goes_through_a_port(client: Client) -> None:
    """To the VM's own sshd, which here is on the port that the stand-in for ssh has."""
    config = (client.host.folder / "vm-config").read_text()
    number = config.partition("Port ")[2].split()[0]
    proxy = " ".join(client.argv("-q", "port", "web", number))
    options = ["UserKnownHostsFile=/dev/null", "StrictHostKeyChecking=no", "LogLevel=ERROR"]
    options += ["BatchMode=yes", "IdentityAgent=none", f"ProxyCommand={proxy}"]
    ssh = ["/usr/bin/ssh", "-F", "none", "-i", str(client.host.state / "id_ed25519")]
    ssh += [word for option in options for word in ("-o", option)]
    done = subprocess.run(
        [*ssh, "web", "echo through; exit 7"],
        env=client.environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30,
    )
    assert (done.returncode, done.stdout, done.stderr) == (7, b"through\n", b"")


def test_sftp_goes_through_a_run(client: Client) -> None:
    servers = ("/usr/libexec/openssh/sftp-server", "/usr/lib/openssh/sftp-server")
    server = next(each for each in servers if Path(each).exists())
    sftp = shutil.which("sftp")
    assert sftp is not None
    here, there = client.host.folder / "here", client.host.folder / "there"
    here.write_bytes(os.urandom(300_000))
    subprocess.run(
        [sftp, "-q", "-b", "-", "-D", " ".join(client.argv("-q", "run", "web", server))],
        env=client.environment,
        input=f"put {here} {there}\n".encode(),
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert there.read_bytes() == here.read_bytes()


# --- a terminal, up ---------------------------------------------------------------------------


def _in_a_terminal(client: Client, *words: str) -> bytes:
    ours, its = pty.openpty()
    asked = subprocess.Popen(
        client.argv(*words), env=client.environment, stdin=its, stdout=its, stderr=its
    )
    os.close(its)
    said = b""
    while True:
        try:
            said += os.read(ours, 9999)
        except OSError:
            break
    os.close(ours)
    asked.wait(timeout=10)
    return said


def test_a_run_has_a_terminal_unless_quiet(client: Client) -> None:
    script = "test -t 0 && echo a terminal || echo none"
    assert _in_a_terminal(client, "run", "web", script) == b"a terminal\r\n"
    assert _in_a_terminal(client, "-q", "run", "web", script) == b"none\r\n"


def test_up_lends_its_connection(client: Client) -> None:
    up = subprocess.Popen(client.argv(up=True), env=client.environment, stdout=subprocess.PIPE)
    try:
        assert up.stdout is not None
        assert json.loads(up.stdout.readline())["version"] == 1
        # Nobody could log in now, so what works goes through the connection that is up.
        (client.host.folder / "clients").write_text("")
        assert client.ask("run", "web", "echo", "shared") == (0, OK + b"shared\n", b"")
        assert client.ask("-q", "run", "web", "echo", "shared") == (0, b"shared\n", b"")
        # A name costs no wait for the next report, which comes every two seconds.
        started = time.monotonic()
        for _ in range(3):
            client.ask("run", "web", "true")
        assert time.monotonic() - started < 4
    finally:
        up.terminate()
        up.wait(timeout=10)
    for _ in range(50):
        if not list(client.sockets.iterdir()):
            break
        time.sleep(0.1)
    assert client.ask("run", "web", "id")[0] == 255


@pytest.mark.parametrize("words", [[], ["-x", "tower", "report"], ["up", "-q", "tower"], ["tower"]])
def test_a_wrong_call_shows_the_help(client: Client, words: list[str]) -> None:
    done = subprocess.run([CLIENT, *words], env=client.environment, capture_output=True, text=True)
    assert done.returncode == 2 and "tests/bin/client up [OPTION...] HOST" in done.stdout
