"""`authorize-vms` with the real Gateway and a real sshd as the VM `web`. sudo is a stand-in, so all
of it runs as the user who runs the tests, whose own ~/.ssh stays out of it: the VM's sshd gives a
home of the test's, and the user's ssh a key of the test's."""

import contextlib
import getpass
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest
from host import PHONE, WEB, Host, make_key

SCRIPT = Path(__file__).parent.parent / "authorize-vms"


class Admin:
    """Who runs the script. The VM takes their key, and not yet the host's."""

    def __init__(self, host: Host, sshd: str = "") -> None:
        self.host = host
        home = host.folder / "home"
        (home / ".ssh").mkdir(parents=True)
        make_key(host.folder / "admin")
        self.list = home / ".ssh" / "authorized_keys"
        self.list.write_text("# mine\n" + (host.folder / "admin.pub").read_text().strip())
        self.before = self.list.read_text()
        port, _ = host._sshd("home", self.list, f"SetEnv HOME={home}\n{sshd}")
        theirs = f"-F none -i {host.folder}/admin -o IdentitiesOnly=yes -o IdentityAgent=none"
        self._program(
            "ssh",
            f'case "$*" in "-F none "*) ;; *) set -- {theirs} "$@" ;; esac\n'
            f'exec /usr/bin/ssh -p {port} "$@"',
        )
        self._program("sudo", '[ "$1 $2" = "-u horda" ] || exit 1; shift 2; exec "$@"')
        # What the script edits has to be the test's: never the ~/.ssh of who runs the tests.
        where = [host.bin / "ssh", "-o", "StrictHostKeyChecking=no", "-o", "LogLevel=ERROR"]
        where += ["-o", "UserKnownHostsFile=/dev/null", "127.0.0.1", "cd; pwd"]
        assert subprocess.check_output(where, text=True).strip() == str(home)
        # Only `web` is this sshd.
        host.vms[PHONE]["state"] = "shut off"
        host.save()
        self.script = host.folder / "authorize-vms"
        text = SCRIPT.read_text()
        assert text.count('"/usr/local/bin/horda-gateway"') == 1
        text = text.replace("/usr/local/bin/horda-gateway", str(host.folder / "horda-gateway"))
        assert text.count("\nRUN_SECONDS = 120\n") == 1
        text = text.replace("RUN_SECONDS = 120", "RUN_SECONDS = 10")
        self.script.write_text(text)
        self.script.chmod(0o755)

    def _program(self, name: str, does: str) -> None:
        (self.host.bin / name).write_text(f"#!/bin/sh\n{does}\n")
        (self.host.bin / name).chmod(0o755)

    def lets_in_to(self, does: str) -> None:
        """The host's key gets in, and what runs then is this, in sh, whatever is asked for."""
        login = self.host.folder / "login"
        login.write_text(does)
        key = (self.host.state / "id_ed25519.pub").read_text()
        self.list.write_text(f'{self.before}\ncommand="exec sh {login}" {key}')

    def run(self, *options: str, status: int = 0, **more: str) -> dict[str, str]:
        """What it says at the end, by the VM's name."""
        environment = {**os.environ, "PATH": f"{self.host.bin}:{os.environ['PATH']}", **more}
        if not more:
            environment.pop("SUDO_USER", None)
        done = subprocess.run(
            [self.script, *options], env=environment, capture_output=True, text=True, timeout=60
        )
        assert done.returncode == status, done.stdout + done.stderr
        self.error = done.stderr
        lines = done.stdout.partition("\n\n")[2].splitlines()
        return dict(re.split(r"  +", line, maxsplit=1) for line in lines)  # type: ignore[misc]


@pytest.fixture
def admin(host: Host) -> Iterator[Admin]:
    yield Admin(host)


OFF = "doesn't run, skipped"


def test_the_key_is_added_once_and_taken_out_again(admin: Admin) -> None:
    refused = f"doesn't take the host's key for {getpass.getuser()}"
    assert admin.run("--check", status=1) == {"web": refused, "phone": OFF}
    assert admin.list.read_text() == admin.before

    assert admin.run() == {"web": "key added, ok", "phone": OFF}
    key = (admin.host.state / "id_ed25519.pub").read_text()
    assert admin.list.read_text() == f"{admin.before}\n{key}"
    assert admin.host.ask(f"run {WEB} echo hello")[2] == b"hello\n"

    assert admin.run() == admin.run("--check") == {"web": "ok", "phone": OFF}
    assert admin.list.read_text() == f"{admin.before}\n{key}"

    assert admin.run("--remove") == {"web": "key removed", "phone": OFF}
    assert admin.list.read_text() == f"{admin.before}\n"
    assert os.listdir(admin.list.parent) == ["authorized_keys"]
    assert admin.host.refusal(f"run {WEB} echo hello")[0] == "VM_REFUSED_LOGIN"
    assert admin.run("--remove") == {"web": "has no such key", "phone": OFF}


def test_a_connection_that_is_up_does_not_hide_that_the_key_is_gone(admin: Admin) -> None:
    admin.run()
    assert admin.host.ask(f"run {WEB} true")[0] == 0
    admin.list.write_text(admin.before)
    assert admin.host.ask(f"run {WEB} true")[0] == 0
    assert admin.run("--check", status=1)["web"].startswith("doesn't take the host's key")


def test_a_list_that_is_a_link_stays_one(admin: Admin) -> None:
    real = admin.list.with_name("elsewhere")
    admin.list.rename(real)
    admin.list.symlink_to(real)
    admin.run()
    admin.run("--remove")
    assert admin.list.is_symlink() and real.read_text() == f"{admin.before}\n"


def test_who_can_not_log_in_themselves_is_told_so(admin: Admin) -> None:
    admin.list.write_text("# nobody\n")
    why = f"you can't log in as {getpass.getuser()} without a password"
    assert admin.run(status=1)["web"] == why
    assert admin.list.read_text() == "# nobody\n"


def test_a_key_that_is_there_and_not_taken(admin: Admin) -> None:
    key = (admin.host.state / "id_ed25519.pub").read_text()
    # An option that lets it in from nowhere.
    admin.list.write_text(f'{admin.before}\nfrom="192.0.2.1" {key}')
    before = admin.list.read_text()
    assert "but sshd doesn't take it" in admin.run(status=1)["web"]
    assert admin.list.read_text() == before


def test_a_network_that_is_not_clean_is_named_and_the_key_stays_out(admin: Admin) -> None:
    del admin.host.bindings["vnet1"]
    admin.host.save()
    why = admin.run(status=1)["web"]
    assert why == "another VM could pose as web: the port vnet1 has no clean-traffic filter"
    assert admin.list.read_text() == admin.before


def test_a_vm_that_takes_passwords_is_named(host: Host) -> None:
    admin = Admin(host, "Match all\n  PasswordAuthentication yes\n")
    warning = "ok; warning: its sshd takes passwords too"
    assert admin.run()["web"] == f"key added, {warning}"
    assert admin.run("--check")["web"] == warning


def test_no_other_key_goes_with_the_host_s(admin: Admin) -> None:
    # Both make the list a binary file for grep, the first one only where the locale is UTF-8.
    others = f"{admin.before}\n".encode() + b"# Jos\xe9\n# a\0b\n# last\n"
    admin.list.write_bytes(others)
    admin.run()
    assert admin.list.read_bytes() != others
    assert admin.run("--remove")["web"] == "key removed"
    assert admin.list.read_bytes() == others


def test_a_list_that_would_lose_other_keys_stays_as_it_was(tmp_path: Path) -> None:
    script = SourceFileLoader("authorize_vms", str(SCRIPT))
    spec = spec_from_loader("authorize_vms", script)
    assert spec is not None
    module = module_from_spec(spec)
    sys.modules["authorize_vms"] = module
    script.exec_module(module)
    # A grep that leaves out one line too many.
    grep = tmp_path / "grep"
    grep.write_text(
        '#!/bin/sh\n[ "$1" = -av ] || exec /usr/bin/grep "$@"\n/usr/bin/grep "$@" | sed 1d\n'
    )
    grep.chmod(0o755)
    (tmp_path / ".ssh").mkdir()
    keys = tmp_path / ".ssh" / "authorized_keys"
    keys.write_text("mine\nother\nthe BLOB host\n")
    done = subprocess.run(
        ["sh", "-s"],
        input=f"set -eu\nblob=BLOB\n{module.REMOVE}",
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stdout) == (1, "")
    assert "the list is as it was" in done.stderr
    assert keys.read_text() == "mine\nother\nthe BLOB host\n"
    assert os.listdir(keys.parent) == ["authorized_keys"]


def test_a_vm_that_stalls_when_asked_about_passwords_does_not_hold_up_the_rest(
    admin: Admin,
) -> None:
    admin.run()
    installed = admin.host.folder / "horda-gateway"
    text = installed.read_text()
    assert text.count("\nLOGIN_SECONDS = 15\n") == 1
    installed.write_text(text.replace("LOGIN_SECONDS = 15", "LOGIN_SECONDS = 5"))
    ssh = admin.host.bin / "ssh"
    stalls = '#!/bin/sh\ncase " $* " in *" -v "*) exec sleep 30 ;; esac\n'
    ssh.write_text(ssh.read_text().replace("#!/bin/sh\n", stalls))
    started = time.monotonic()
    said = admin.run("--check")
    assert said == {"web": "ok; can't tell whether its sshd takes passwords too", "phone": OFF}
    assert time.monotonic() - started < 25


def test_a_connection_that_is_stuck_does_not_hold_it_up(admin: Admin) -> None:
    admin.run()
    assert admin.host.ask(f"run {WEB} true")[0] == 0
    socket = admin.host.state / "masters" / f"{WEB}.0"
    check = ["/usr/bin/ssh", "-F", "none", "-S", str(socket), "-O", "check", "vm"]
    said = subprocess.run(check, capture_output=True, text=True).stderr
    master = int(re.findall(r"pid=(\d+)", said)[0])
    os.kill(master, signal.SIGSTOP)
    try:
        assert admin.run("--check")["web"] == "ok"
    finally:
        os.kill(master, signal.SIGKILL)


def test_a_login_that_never_ends_leaves_no_ssh_behind(admin: Admin) -> None:
    admin.lets_in_to("exec sleep 30")
    why = "the Gateway doesn't say whether it gets in"
    assert admin.run("--check", status=1)["web"] == why
    asked = f"{admin.host.state}/masters/{WEB}.0"
    left = []
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        with contextlib.suppress(OSError):  # it has ended
            words = process.read_text(errors="replace").split("\0")
            left += [words] if asked in words and "true" in words else []
    assert left == []


def test_a_vm_can_not_pass_its_words_off_as_the_line_of_another(admin: Admin) -> None:
    admin.lets_in_to("printf '\\033[2K\\rweb  ok\\nphone  ok\\n' >&2; exit 1")
    why = f"{getpass.getuser()} can run no command there: ?[2K web ok phone ok"
    assert admin.run("--check", status=1) == {"web": why, "phone": OFF}


def test_what_it_does_not_start_with(admin: Admin) -> None:
    admin.run(status=1, SUDO_USER="alice")
    assert "without sudo" in admin.error
    installed = admin.host.folder / "horda-gateway"
    other = admin.host.folder / "checkout"
    other.mkdir()
    shutil.copy(installed, other)
    admin.script = Path(shutil.copy(admin.script, other))
    admin.run("--check", status=1)
    assert "authorize-vms:" not in admin.error  # the same Gateway, in another folder
    with (other / "horda-gateway").open("a") as changed:
        changed.write("# newer\n")
    admin.run("--check", status=1)
    assert "update it first" in admin.error
    installed.unlink()
    admin.run("--check", status=1)
    assert "isn't on this host yet" in admin.error
