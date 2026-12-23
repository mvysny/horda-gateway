"""`authorize-vms` with the real Gateway and a real sshd as the VM `web`. sudo is a stand-in, so all
of it runs as the user who runs the tests, whose own ~/.ssh stays out of it: the VM's sshd gives a
home of the test's, and the user's ssh a key of the test's."""

import getpass
import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from box import PHONE, WEB, Box, make_key

SCRIPT = Path(__file__).parent.parent / "authorize-vms"


class Admin:
    """Who runs the script. The VM takes their key, and not yet the box's."""

    def __init__(self, box: Box, sshd: str = "") -> None:
        self.box = box
        home = box.folder / "home"
        (home / ".ssh").mkdir(parents=True)
        make_key(box.folder / "admin")
        self.list = home / ".ssh" / "authorized_keys"
        self.list.write_text("# mine\n" + (box.folder / "admin.pub").read_text().strip())
        self.before = self.list.read_text()
        port, _ = box._sshd("home", self.list, f"SetEnv HOME={home}\n{sshd}")
        theirs = f"-F none -i {box.folder}/admin -o IdentitiesOnly=yes -o IdentityAgent=none"
        self._program(
            "ssh",
            f'case "$*" in "-F none "*) ;; *) set -- {theirs} "$@" ;; esac\n'
            f'exec /usr/bin/ssh -p {port} "$@"',
        )
        self._program("sudo", '[ "$1 $2" = "-u horda" ] || exit 1; shift 2; exec "$@"')
        # What the script edits has to be the test's: never the ~/.ssh of who runs the tests.
        where = [box.bin / "ssh", "-o", "StrictHostKeyChecking=no", "-o", "LogLevel=ERROR"]
        where += ["-o", "UserKnownHostsFile=/dev/null", "127.0.0.1", "cd; pwd"]
        assert subprocess.check_output(where, text=True).strip() == str(home)
        # Only `web` is this sshd.
        box.vms[PHONE]["state"] = "shut off"
        box.save()
        self.script = box.folder / "authorize-vms"
        text = SCRIPT.read_text()
        assert text.count('"/usr/local/bin/horda-gateway"') == 1
        text = text.replace("/usr/local/bin/horda-gateway", str(box.folder / "horda-gateway"))
        self.script.write_text(text)
        self.script.chmod(0o755)

    def _program(self, name: str, does: str) -> None:
        (self.box.bin / name).write_text(f"#!/bin/sh\n{does}\n")
        (self.box.bin / name).chmod(0o755)

    def run(self, *options: str, status: int = 0, **more: str) -> dict[str, str]:
        """What it says at the end, by the VM's name."""
        environment = {**os.environ, "PATH": f"{self.box.bin}:{os.environ['PATH']}", **more}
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
def admin(box: Box) -> Iterator[Admin]:
    yield Admin(box)


OFF = "doesn't run, skipped"


def test_the_key_is_added_once_and_taken_out_again(admin: Admin) -> None:
    refused = f"doesn't take the box's key for {getpass.getuser()}"
    assert admin.run("--check", status=1) == {"web": refused, "phone": OFF}
    assert admin.list.read_text() == admin.before

    assert admin.run() == {"web": "key added, ok", "phone": OFF}
    key = (admin.box.state / "id_ed25519.pub").read_text()
    assert admin.list.read_text() == f"{admin.before}\n{key}"
    assert admin.box.ask(f"run {WEB} echo hello")[2] == b"hello\n"

    assert admin.run() == admin.run("--check") == {"web": "ok", "phone": OFF}
    assert admin.list.read_text() == f"{admin.before}\n{key}"

    assert admin.run("--remove") == {"web": "key removed", "phone": OFF}
    assert admin.list.read_text() == f"{admin.before}\n"
    assert os.listdir(admin.list.parent) == ["authorized_keys"]
    assert admin.box.refusal(f"run {WEB} echo hello")[0] == "VM_REFUSED_LOGIN"
    assert admin.run("--remove") == {"web": "has no such key", "phone": OFF}


def test_a_connection_that_is_up_does_not_hide_that_the_key_is_gone(admin: Admin) -> None:
    admin.run()
    assert admin.box.ask(f"run {WEB} true")[0] == 0
    admin.list.write_text(admin.before)
    assert admin.box.ask(f"run {WEB} true")[0] == 0
    assert admin.run("--check", status=1)["web"].startswith("doesn't take the box's key")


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
    key = (admin.box.state / "id_ed25519.pub").read_text()
    # An option that lets it in from nowhere.
    admin.list.write_text(f'{admin.before}\nfrom="192.0.2.1" {key}')
    before = admin.list.read_text()
    assert "but sshd doesn't take it" in admin.run(status=1)["web"]
    assert admin.list.read_text() == before


def test_a_network_that_is_not_clean_is_named_and_the_key_stays_out(admin: Admin) -> None:
    del admin.box.bindings["vnet1"]
    admin.box.save()
    why = admin.run(status=1)["web"]
    assert why == "another VM could pose as web: the port vnet1 has no clean-traffic filter"
    assert admin.list.read_text() == admin.before


def test_a_vm_that_takes_passwords_is_named(box: Box) -> None:
    admin = Admin(box, "Match all\n  PasswordAuthentication yes\n")
    warning = "ok; warning: its sshd takes passwords too"
    assert admin.run()["web"] == f"key added, {warning}"
    assert admin.run("--check")["web"] == warning


def test_what_it_does_not_start_with(admin: Admin) -> None:
    admin.run(status=1, SUDO_USER="alice")
    assert "without sudo" in admin.error
    installed = admin.box.folder / "horda-gateway"
    other = admin.box.folder / "checkout"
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
    assert "isn't on this box yet" in admin.error
