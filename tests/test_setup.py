"""`setup` itself, with a real sshd to ask and the real users of the computer that this runs on. So
only as root, and only where HORDA_GATEWAY_THROWAWAY says that the computer is one to break, as in
CI: design/testing.md. `sshd.conf` alone is tested everywhere."""

import grp
import os
import pwd
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from host import make_key

HERE = Path(__file__).parent.parent
HOME = Path("/var/lib/horda")
PROGRAM = Path("/usr/local/bin/horda-gateway")
SSHD = Path("/etc/ssh/sshd_config.d/10-horda-gateway.conf")
CONFIG = Path("/etc/horda-gateway.toml")
CLIENTS = Path("/etc/ssh/horda_authorized_keys")
OTHERS = Path("/etc/ssh/sshd_config.d/05-others.conf")

ONE = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIP9qoEnFKESKKCENGjY58bgjM8T21cFo+n6zx9Xp1O2N horda@laptop"
)
TWO = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMMJxQI+Uj2kQQ0ACAlplYt0lMZcxtEYg6shX5VuNxUn horda@desktop"
)

throwaway = pytest.mark.skipif(
    os.environ.get("HORDA_GATEWAY_THROWAWAY") != "yes" or os.getuid() != 0,
    reason="takes a throwaway computer, and root",
)


def test_what_the_host_has_for_its_other_users_does_not_hold_for_horda(tmp_path: Path) -> None:
    make_key(tmp_path / "key")
    config = tmp_path / "config"
    config.write_text(
        f"HostKey {tmp_path}/key\n"
        "AuthorizedKeysCommand /usr/bin/true %u\n"
        "AuthorizedKeysCommandUser nobody\n"
        "TrustedUserCAKeys /etc/ssh/ca.pub\n"
        "AuthorizedKeysFile .ssh/authorized_keys\n"
        f"{(HERE / 'sshd.conf').read_text()}"
    )

    def holds_for(user: str) -> set[str]:
        asked = ["/usr/sbin/sshd", "-T", "-f", str(config), "-C", f"user={user},host=h,addr=::1"]
        done = subprocess.run(asked, capture_output=True, text=True, check=True)
        # OpenSSH 10.2 prints the keywords in lower case, 10.5 as in its manual.
        return set(done.stdout.lower().splitlines())

    want = {
        "forcecommand /usr/local/bin/horda-gateway",
        "authorizedkeysfile /etc/ssh/horda_authorized_keys",
        "authenticationmethods publickey",
        "authorizedkeyscommand none",
        "trustedusercakeys none",
        "disableforwarding yes",
    }
    assert want <= holds_for("horda")
    assert not want & holds_for("alice")


def test_removing_it_leaves_a_horda_who_stays_tied(tmp_path: Path) -> None:
    """userdel refuses while a process of horda still ends. A stand-in for it, as in a container the
    real one may not see the process."""
    asked = tmp_path / "asked"
    sudo = tmp_path / "sudo"
    sudo.write_text(f'#!/bin/sh\necho "$*" >> {asked}\n[ "$1" != userdel ] || exit 8\n')
    sudo.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin"}
    subprocess.run(["sh", "-c", removal()], env=env, check=True)
    assert "userdel --remove horda" in asked.read_text()
    assert str(SSHD) not in asked.read_text() and str(PROGRAM) not in asked.read_text()


class Setup:
    def __init__(self, folder: Path) -> None:
        self.bin = folder / "bin"
        self.bin.mkdir()
        self.path = f"{self.bin}:/usr/bin:/usr/sbin"
        # A container has no systemd, and nothing here needs a VM.
        for name in ("systemctl", "virsh", "ip"):
            self.program_is(name, "exit 0")

    def program_is(self, name: str, script: str) -> None:
        (self.bin / name).write_text(f"#!/bin/sh\n{script}\n")
        (self.bin / name).chmod(0o755)

    def has_no(self, name: str) -> None:
        for each in [*Path("/usr/bin").iterdir(), *Path("/usr/sbin").iterdir()]:
            link = self.bin / each.name
            if each.name != name and not link.exists() and not link.is_symlink():
                link.symlink_to(each)
        self.path = str(self.bin)

    def run(self, *args: str, umask: int = 0o022) -> subprocess.CompletedProcess[str]:
        env = {"PATH": self.path}
        command = [str(HERE / "setup"), *args]
        return subprocess.run(command, env=env, capture_output=True, text=True, umask=umask)

    def works(self, *args: str, umask: int = 0o022) -> str:
        ran = self.run(*args, umask=umask)
        assert ran.returncode == 0, ran.stderr
        return ran.stdout

    def stops(self, why: str, *args: str) -> None:
        ran = self.run(*(args or ("alice", ONE)))
        assert ran.returncode != 0 and why in ran.stderr, ran.stderr


def user_exists() -> bool:
    try:
        pwd.getpwnam("horda")
    except KeyError:
        return False
    return True


def removal() -> str:
    """The commands of docs/administer.md that take the Gateway away, but for the VMs."""
    text = (HERE / "docs/administer.md").read_text().partition("## Remove it")[2]
    return text.split("```\n")[3]


def nothing_is_there() -> bool:
    files = (HOME, PROGRAM, SSHD, CONFIG, CLIENTS)
    return not (user_exists() or any(each.exists() for each in files))


def as_horda(script: str) -> bool:
    return subprocess.run(["runuser", "-u", "horda", "--", "sh", "-c", script]).returncode == 0


def holds() -> set[str]:
    asked = ["sshd", "-T", "-C", "user=horda,host=localhost,addr=::1"]
    done = subprocess.run(asked, check=True, capture_output=True, text=True)
    return set(done.stdout.lower().splitlines())


def remove() -> None:
    """What the manual says, but for the VMs and for sshd. Each, also after one that fails."""
    lines = re.findall(r"^ *sudo (rm|pkill|userdel) (.*?)(?: +#.*| &&)?$", removal(), re.MULTILINE)
    assert len(lines) == 4
    for program, args in lines:
        subprocess.run([program, *args.split()], capture_output=True)


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    assert nothing_is_there(), "this computer has a Gateway"
    subprocess.run(["ssh-keygen", "-A"], check=True, capture_output=True)
    Path("/run/sshd").mkdir(exist_ok=True)
    try:
        grp.getgrnam("libvirt")
    except KeyError:
        subprocess.run(["groupadd", "--system", "libvirt"], check=True)
    yield Setup(tmp_path)
    OTHERS.unlink(missing_ok=True)
    remove()
    assert nothing_is_there()


@throwaway
@pytest.mark.parametrize("umask", [0o022, 0o077])
def test_install(setup: Setup, umask: int) -> None:
    said = setup.works("alice", ONE, umask=umask)
    assert "forcecommand /usr/local/bin/horda-gateway" in holds()
    assert "horda" in grp.getgrnam("libvirt").gr_mem
    assert (HOME / "id_ed25519.pub").read_text() in said
    # Horda compares the one fingerprint of what the user pastes with the key that it was shown.
    host_key = ["ssh-keygen", "-l", "-f", "/etc/ssh/ssh_host_ed25519_key.pub"]
    shown = subprocess.run(host_key, check=True, capture_output=True, text=True).stdout.split()[1]
    assert re.findall(r"SHA256:\S+", said) == [shown]
    assert CLIENTS.read_text() == f"{ONE}\n"
    for each in (PROGRAM, SSHD, CONFIG, CLIENTS):
        assert each.stat().st_uid == 0 and each.stat().st_mode & 0o022 == 0
    assert as_horda(f"cat {PROGRAM} {CONFIG} {CLIENTS} >/dev/null")
    assert as_horda(f"touch {HOME}/masters/x && rm {HOME}/masters/x")
    assert (HOME / "id_ed25519").stat().st_mode & 0o077 == 0
    # The Gateway reads the settings, and looks for the VM.
    asked = "run 6f1c0000-0000-4000-8000-000000000000 true"
    gateway = f"SSH_ORIGINAL_COMMAND='{asked}' {PROGRAM} | grep -q LIBVIRT_ERROR"
    assert as_horda(gateway) and 'login = "alice"' in CONFIG.read_text()


@throwaway
def test_the_same_again_is_the_update_and_adds_clients(setup: Setup) -> None:
    said = setup.works("alice")
    assert CLIENTS.read_text() == "", "a host can be set up before there is a Client"
    PROGRAM.write_text("an older one")
    CONFIG.write_text('login = "bob"\nallow_unclean_network = true\n')
    CLIENTS.write_text(ONE)  # by an editor that leaves the last line without an end
    again = setup.works("alice", TWO)
    assert PROGRAM.read_bytes() == (HERE / "horda-gateway").read_bytes()
    assert 'has: login = "bob"' in again and "unclean" in CONFIG.read_text()
    assert CLIENTS.read_text() == f"{ONE}\n{TWO}\n"
    key = (HOME / "id_ed25519.pub").read_text()
    assert key in said and key in again, "the VMs have it"
    setup.works("alice", TWO)
    setup.works("alice")
    assert CLIENTS.read_text() == f"{ONE}\n{TWO}\n"


@throwaway
def test_as_root_it_touches_nothing_in_the_home(setup: Setup) -> None:
    setup.works("alice")
    victims = [Path(f"/etc/victim-{number}") for number in range(3)]
    for each in victims:
        each.write_text("root's\n")
        each.chmod(0o600)
    assert as_horda(
        f"cd {HOME} && rm -r masters id_ed25519.pub && ln -s /etc/victim-0 id_ed25519.pub"
        " && mkdir .ssh && ln -s /etc/victim-1 .ssh/authorized_keys && ln -s /etc/victim-2 x"
    )
    ran = setup.run("alice", ONE)
    try:
        # As horda it can't read what the .pub points to, and says so.
        assert "root's" not in ran.stdout and "Permission denied" in ran.stderr
        for each in victims:
            state = each.stat()
            assert (each.read_text(), state.st_uid, state.st_mode & 0o777) == ("root's\n", 0, 0o600)
    finally:
        for each in victims:
            each.unlink()


@throwaway
@pytest.mark.parametrize(
    "args",
    [
        ("alice", ""),
        ("alice", "id_ed25519.pub"),
        ("alice", ONE[:40]),
        ("alice", f'command="/bin/sh" {ONE}'),
        ("alice", f"{ONE}\n{TWO}"),
        ("alice", ONE, TWO),
        ("",),
        ("-alice",),
        ('alice"',),
        ("alice\nbob",),
        (),
    ],
)
def test_wrong_words_stop_it(setup: Setup, args: tuple[str, ...]) -> None:
    ran = setup.run(*args)
    assert ran.returncode != 0 and "setup: " in ran.stderr
    assert nothing_is_there()


@throwaway
def test_tailscales_ssh_server_stops_it(setup: Setup) -> None:
    setup.program_is("tailscale", """echo '{"RunSSH": true}'""")
    setup.stops("Tailscale")
    assert nothing_is_there()


@throwaway
def test_without_ssh_or_libvirts_group_it_stops(setup: Setup) -> None:
    subprocess.run(["groupdel", "libvirt"], check=True)
    setup.stops("no group libvirt")
    setup.has_no("ssh")
    setup.stops("no ssh")
    assert nothing_is_there()


@throwaway
def test_an_sshd_that_is_off_stays_off(setup: Setup, tmp_path: Path) -> None:
    asked = tmp_path / "asked"
    setup.program_is("systemctl", f'echo "$*" >> {asked}\nexit 3')
    setup.stops("sshd doesn't run")
    assert "start" not in asked.read_text() and nothing_is_there()


@throwaway
def test_an_sshd_that_waits_for_a_connection_is_started(setup: Setup, tmp_path: Path) -> None:
    """As Ubuntu's, whose service is called ssh."""
    up = tmp_path / "up"
    setup.program_is(
        "systemctl",
        f"""case "$*" in
            "-q is-active ssh.socket") ;;
            "start ssh") touch {up} ;;
            "-q is-active ssh" | "reload ssh") [ -e {up} ] ;;
            *) exit 3 ;;
        esac""",
    )
    setup.works("alice", ONE)
    assert up.exists()


@throwaway
def test_an_sshd_that_is_broken_already_stops_it(setup: Setup) -> None:
    OTHERS.write_text("NoSuchWord yes\n")
    setup.stops("as they are now")
    assert nothing_is_there()


@throwaway
@pytest.mark.parametrize("line", ["ForceCommand /bin/other", "TrustedUserCAKeys /etc/ssh/ca.pub"])
def test_another_file_that_overrides_it_stops_it_before_there_is_a_user(
    setup: Setup, line: str
) -> None:
    OTHERS.write_text(f"Match User horda\n  {line}\n")
    setup.stops("keeps this from holding")
    assert not user_exists() and not CLIENTS.exists()


@throwaway
def test_rules_for_a_group_of_horda_stop_it_before_a_client_gets_in(setup: Setup) -> None:
    OTHERS.write_text("Match Group libvirt\n  ForceCommand /bin/other\n")
    setup.stops("keeps this from holding")
    assert user_exists() and not CLIENTS.exists()


@throwaway
@pytest.mark.parametrize("other", ["NoSuchWord yes", "Match User horda\n  ForceCommand /bin/other"])
def test_an_update_that_stops_leaves_horda_tied(setup: Setup, other: str) -> None:
    """Else it would be as good as root, with a shell."""
    setup.works("alice", ONE)
    OTHERS.write_text(f"{other}\n")
    setup.stops("sshd" if "NoSuch" in other else "keeps this from holding")
    OTHERS.unlink()
    assert "forcecommand /usr/local/bin/horda-gateway" in holds()


@throwaway
def test_a_horda_who_is_somebody_else_is_left_alone(setup: Setup) -> None:
    subprocess.run(["useradd", "-M", "-d", "/home/horda", "horda"], check=True)
    setup.stops("isn't the Gateway's")
    assert not SSHD.exists() and not CLIENTS.exists()
