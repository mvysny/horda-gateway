"""sshd's file for `horda`, as `setup` writes it, asked with `sshd -T`. All else of `setup` takes
root, and is tried on a real host: design/testing.md."""

import re
import subprocess
from pathlib import Path

from host import make_key

SETUP = Path(__file__).parent.parent / "setup"


def test_what_the_host_has_for_its_other_users_does_not_hold_for_horda(tmp_path: Path) -> None:
    written = re.search(r'^cat > "\$SSHD" <<END\n(.*?)^END$', SETUP.read_text(), re.M | re.S)
    assert written is not None
    ours = written[1].replace("$PROGRAM", "/gateway").replace("$KEYS", "/keys")
    assert "$" not in ours
    make_key(tmp_path / "key")
    config = tmp_path / "config"
    config.write_text(
        f"HostKey {tmp_path}/key\n"
        "AuthorizedKeysCommand /usr/bin/true %u\n"
        "AuthorizedKeysCommandUser nobody\n"
        "TrustedUserCAKeys /etc/ssh/ca.pub\n"
        "AuthorizedKeysFile .ssh/authorized_keys\n"
        f"{ours}"
    )

    def holds_for(user: str) -> set[str]:
        asked = ["/usr/sbin/sshd", "-T", "-f", str(config), "-C", f"user={user},host=h,addr=::1"]
        done = subprocess.run(asked, capture_output=True, text=True, check=True)
        # OpenSSH 10.2 prints the keywords in lower case, 10.5 as in its manual.
        return set(done.stdout.lower().splitlines())

    want = {
        "forcecommand /gateway",
        "authorizedkeysfile /keys",
        "authenticationmethods publickey",
        "authorizedkeyscommand none",
        "trustedusercakeys none",
        "disableforwarding yes",
    }
    assert want <= holds_for("horda")
    assert not want & holds_for("alice")
