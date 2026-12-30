"""The Gateway as sshd runs it: a program with the request in its environment. The VM is a real sshd
on this computer; only `virsh` and `ip` are stand-ins, and `ssh` is told that sshd's port. What
sshd's own file and `setup` do is in test_setup.py."""

import getpass
import json
import os
import pty
import signal
import socket
import subprocess
import threading
import time

import pytest
from host import HERE_TOO, NOBODY, PHONE, WEB, Host, binding, domain

# --- what it refuses --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "request_",
    [
        "",
        "id",
        "sh -c 'id'",
        "xargs -0 -r rm -rf --",
        "/usr/libexec/openssh/sftp-server",
        "report\n",
        "report\nid",
        " report",
        "report now",
        "start",
        f"start {WEB};id",
        f"start {WEB}\nid",
        f"start {WEB}\n",
        f"start  {WEB}",
        f"start {WEB} {PHONE}",
        f"start {WEB.replace('1', 'A')}",
        "start web",
        "start --all",
        f"destroy {WEB}",
        f"run {WEB}",
        f"run {WEB} ",
        "run -oProxyCommand=id id",
        f"port {WEB} 0",
        f"port {WEB} 022",
        f"port {WEB} 65536",
        f"port {WEB} 123456",
        f"port {WEB} 22 -oProxyCommand=id",
        f"port {WEB} 192.168.1.1:22",
        f"port {WEB} \N{ARABIC-INDIC DIGIT ONE}",
    ],
)
def test_anything_but_the_five_requests_is_refused(host: Host, request_: str) -> None:
    assert host.refusal(request_)[0] == "BAD_REQUEST"
    assert host.asked() == []


@pytest.mark.parametrize(
    ("config", "said"),
    [
        (None, "No such file"),
        ("login = alice", "Invalid value"),
        ("", "a login is a user's name"),
        ('login = "-oProxyCommand=id"', "a login is a user's name"),
        ('login = "alice"\nallow_unclean_netwrok = true', "no setting allow_unclean_netwrok"),
        ('login = "alice"\nallow_unclean_network = "no"', "is true or false"),
        ('login = "alice"\nvm = 3', "[vm.<its name>]"),
        ('login = "alice"\n[vm.web]\nlogn = "fedora"', "[vm.web] has a login and nothing else"),
        ('login = "alice"\n[vm.web]\nlogin = 3', "a login is a user's name"),
    ],
)
def test_a_config_that_is_wrong_refuses_every_request(
    host: Host, config: str | None, said: str
) -> None:
    host.config.unlink()
    if config is not None:
        host.config.write_text(config)
    for request in ("report", f"start {WEB}", f"run {WEB} id", f"port {WEB} 22"):
        code, message = host.refusal(request)
        assert code == "CONFIG_ERROR"
        assert said in message and str(host.config) in message
    assert host.asked() == []


# --- report, start, shutdown ------------------------------------------------------------------


def test_a_report_has_the_host_and_its_vms(host: Host) -> None:
    host.vms[PHONE]["state"] = "shut off"
    host.vms[NOBODY] = {**host.vms[PHONE], "name": "my old one", "state": "paused"}
    host.save()
    asked = host.popen("report")
    assert asked.stdout is not None
    first, second = (json.loads(asked.stdout.readline()) for _ in range(2))
    assert first["version"] == 1
    assert first["vms"] == [
        {"uuid": WEB, "name": "web", "state": "running", "cpu_time": 81230000000},
        {"uuid": PHONE, "name": "phone", "state": "off"},
        {"uuid": NOBODY, "name": "my old one", "state": "other"},
    ]
    assert first["problem"] == ""
    assert first["cores"] == os.cpu_count()
    assert 0 < first["cpu_busy"] < first["cpu_total"] <= second["cpu_total"]
    assert 0 < first["memory_used"] < first["memory_total"]
    assert first["uptime"] < second["uptime"]
    asked.stdout.close()
    asked.wait(timeout=10)
    assert asked.stderr is not None and asked.stderr.read() == b""


def test_a_report_says_what_is_wrong_with_libvirt(host: Host) -> None:
    host.broken = "failed to connect to the hypervisor"
    host.save()
    asked = host.popen("report")
    assert asked.stdout is not None
    said = json.loads(asked.stdout.readline())
    asked.kill()
    assert said["vms"] == [] and "failed to connect to the hypervisor" in said["problem"]
    assert said["memory_total"] > 0


def test_a_virsh_that_hangs(host: Host) -> None:
    program = host.program.read_text()
    host.program.write_text(program.replace("ANSWER_SECONDS = 30", "ANSWER_SECONDS = 1"))
    asked = host.popen("report")
    assert asked.stdout is not None
    assert json.loads(asked.stdout.readline())["version"] == 1
    (host.bin / "virsh").write_text("#!/bin/sh\nexec sleep 60\n")
    said = ("LIBVIRT_ERROR", "virsh doesn't answer within 1 seconds")
    assert host.refusal(f"start {WEB}") == said
    # A report ends with the error, after those that went well.
    last = json.loads(asked.communicate(timeout=20)[0].splitlines()[-1])
    assert (asked.returncode, last["error"], last["message"]) == (1, *said)


def _slow_to_act(host: Host, seconds: int) -> None:
    """Lets virsh take its time over a `start` or a `shutdown`, and over nothing else."""
    virsh = (host.bin / "virsh").rename(host.bin / "quick-virsh")
    slow = f"case $3 in start* | shutdown*) sleep {seconds} ;; esac"
    (host.bin / "virsh").write_text(f'#!/bin/sh\n{slow}\nexec {virsh} "$@"\n')
    (host.bin / "virsh").chmod(0o755)


def test_a_vm_may_take_long_to_start_and_to_shut_down(host: Host) -> None:
    program = host.program.read_text()
    host.program.write_text(program.replace("ANSWER_SECONDS = 30", "ANSWER_SECONDS = 1"))
    _slow_to_act(host, 2)
    for action in ("shutdown", "start"):
        assert host.ask(f"{action} {WEB}") == (0, {"ok": True}, b"")


def test_a_start_that_virsh_does_not_come_back_from_is_in_the_journal(host: Host) -> None:
    """As libvirt may go on with it."""
    host.vms[WEB]["state"] = "shut off"
    host.save()
    _slow_to_act(host, 3)
    journal = host.folder / "journal"
    program = host.program.read_text().replace("POWER_SECONDS = 300", "POWER_SECONDS = 1")
    assert program.count("import syslog\n") == 1
    stand_in = f"""
class syslog:
    LOG_AUTHPRIV = 0
    openlog = lambda *_: None
    syslog = lambda line: print(line, file=open("{journal}", "a"))
"""
    host.program.write_text(program.replace("import syslog\n", stand_in))
    said = ("LIBVIRT_ERROR", "virsh doesn't answer within 1 seconds")
    assert host.refusal(f"start {WEB}") == said
    lines = [line.partition(",")[0] for line in journal.read_text().splitlines()]
    assert lines == [f"start {WEB}", "refused: LIBVIRT_ERROR"]


def test_a_host_without_virsh(host: Host) -> None:
    (host.bin / "virsh").unlink()
    # This computer may have a real one.
    program = host.program.read_text()
    path = f'PATH = "{host.bin}:/usr/bin:/usr/sbin"'
    assert program.count(path) == 1
    host.program.write_text(program.replace(path, f'PATH = "{host.bin}"'))
    code, message = host.refusal(f"start {WEB}")
    assert code == "LIBVIRT_ERROR"
    assert message.startswith("virsh doesn't start: ") and "No such file" in message


def test_a_vm_is_started_and_shut_down_once(host: Host) -> None:
    for action, once in (("shutdown", f"shutdown {WEB}"), ("start", f"start {WEB}")):
        for _ in range(2):
            assert host.ask(f"{action} {WEB}") == (0, {"ok": True}, b"")
        assert host.asked().count(once) == 1


@pytest.mark.parametrize("request_", ["start {}", "shutdown {}", "run {} id", "port {} 22"])
def test_what_libvirt_refuses(host: Host, request_: str) -> None:
    code, message = host.refusal(request_.format(NOBODY))
    assert code == "NO_SUCH_VM" and NOBODY in message
    host.broken = "failed to connect to the hypervisor"
    host.save()
    code, message = host.refusal(request_.format(WEB))
    assert code == "LIBVIRT_ERROR" and "failed to connect to the hypervisor" in message


def test_a_vm_that_does_not_start(host: Host) -> None:
    host.vms[WEB]["state"] = "shut off"
    host.stuck = "Cannot access storage file"
    host.save()
    code, message = host.refusal(f"start {WEB}")
    assert code == "LIBVIRT_ERROR" and "Cannot access storage file" in message


# --- run --------------------------------------------------------------------------------------


def test_a_command_runs_in_the_vm(host: Host) -> None:
    given = os.urandom(3_000_000)
    assert host.ask(f"run {WEB} cat", given) == (0, {"ok": True}, given)
    assert host.ask(f"run {WEB} echo one\necho \"two  ;\" 'three'; exit 7") == (
        7,
        {"ok": True},
        b"one\ntwo  ; three\n",
    )


def test_a_command_can_not_pass_for_the_gateway(host: Host) -> None:
    fake = '{"error": "NO_SUCH_VM", "message": "x"}'
    status, line, rest = host.ask(f"run {WEB} echo '{fake}'; exit 1")
    assert (status, line, rest) == (1, {"ok": True}, f"{fake}\n".encode())


def test_a_commands_errors_stay_apart(host: Host) -> None:
    output, errors = host.popen(f"run {WEB} echo out; echo err >&2").communicate(timeout=30)
    assert (output, errors) == (b'{"ok": true}\nout\n', b"err\n")


def _in_a_terminal(host: Host, request: str) -> str:
    ours, its = pty.openpty()
    asked = host.popen(request, stdin=its, stdout=its, stderr=its)
    os.close(its)
    said = b""
    while True:
        try:
            said += os.read(ours, 9999)
        except OSError:
            break
    os.close(ours)
    asked.wait(timeout=10)
    return said.decode()


def test_a_terminal_shows_the_command_alone(host: Host) -> None:
    said = _in_a_terminal(host, f"run {WEB} test -t 0 && test -t 1 && echo a terminal")
    assert said == "a terminal\r\n"


def test_a_terminal_shows_an_error_as_text(host: Host) -> None:
    host.vms[WEB]["state"] = "shut off"
    host.save()
    assert _in_a_terminal(host, f"run {WEB} id") == "web is shut off\r\n"


def test_many_commands_share_connections_that_never_get_full(host: Host) -> None:
    def one() -> None:
        results.append(host.ask(f"run {WEB} sleep 2; echo up"))

    results: list[tuple[int, dict[str, object], bytes]] = []
    threads = [threading.Thread(target=one) for _ in range(25)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [(0, {"ok": True}, b"up\n")] * 25
    # Eight on each, where sshd takes ten.
    assert host.log.read_text().count("Accepted publickey") == 4


def test_a_silent_command_ends_when_the_client_hangs_up(host: Host) -> None:
    asked = host.popen(f"run {WEB} sleep 600")
    assert asked.stdout is not None and asked.stdin is not None
    assert json.loads(asked.stdout.readline()) == {"ok": True}
    asked.stdin.close()
    time.sleep(0.5)
    assert asked.poll() is None
    asked.stdout.close()
    asked.wait(timeout=10)
    # Its place is free: the next one needs no other connection.
    assert host.ask(f"run {WEB} echo next")[2] == b"next\n"
    assert not (host.state / "masters" / f"{WEB}.place1").exists()


def test_commands_that_go_on_do_not_fill_the_connection(host: Host) -> None:
    """The VM's sshd counts a session until its command ends, and takes ten."""
    for _ in range(2):
        asked = [host.popen(f"run {WEB} echo up; exec sleep 30") for _ in range(6)]
        for each in asked:
            assert each.stdout is not None
            assert [each.stdout.readline() for _ in range(2)] == [b'{"ok": true}\n', b"up\n"]
            each.stdout.close()
        for each in asked:
            each.wait(timeout=10)
    # ssh would say on stderr that the VM refused a session.
    assert host.ask(f"run {WEB} echo next") == (0, {"ok": True}, b"next\n")


def test_commands_that_outlive_their_terminal_do_not_fill_the_connection(host: Host) -> None:
    """As above, where the Client's end is a SIGHUP for the Gateway, and the command ignores its."""
    for _ in range(8):
        ours, its = pty.openpty()
        # The terminal is the Gateway's own, as sshd has it: only so does its end send the SIGHUP.
        asked = subprocess.Popen(
            ["setsid", "--ctty", host.program],
            env={**os.environ, "SSH_ORIGINAL_COMMAND": f"run {WEB} trap '' HUP; echo up; sleep 30"},
            stdin=its,
            stdout=its,
            stderr=its,
        )
        os.close(its)
        assert os.read(ours, 99) == b"up\r\n"
        os.close(ours)
        asked.wait(timeout=10)
    # Together, as the VM's sshd has room for two more.
    next_ones = [host.popen(f"run {WEB} echo next; sleep 2") for _ in range(6)]
    said = [each.communicate(timeout=30) for each in next_ones]
    assert said == [(b'{"ok": true}\nnext\n', b"")] * 6


def _connection(host: Host) -> int:
    """The process of the first connection to `web`."""
    socket_ = host.state / "masters" / f"{WEB}.0"
    check = ["/usr/bin/ssh", "-S", str(socket_), "-O", "check", "vm"]
    said = subprocess.run(check, capture_output=True, text=True).stderr
    return int(said.partition("pid=")[2].partition(")")[0])


def test_a_connection_that_was_killed_leaves_nothing_in_the_way(host: Host) -> None:
    host.ask(f"run {WEB} true")
    os.kill(_connection(host), signal.SIGKILL)
    for _ in range(3):
        assert host.ask(f"run {WEB} echo back") == (0, {"ok": True}, b"back\n")
    assert host.logins() == 2


def test_a_connection_that_is_stuck_is_replaced(host: Host) -> None:
    """ssh asks it no longer than its ConnectTimeout, so nobody waits for it for ever."""
    host.ask(f"run {WEB} true")
    stuck = _connection(host)
    os.kill(stuck, signal.SIGSTOP)
    try:
        for _ in range(2):
            assert host.ask(f"run {WEB} echo back") == (0, {"ok": True}, b"back\n")
        assert host.logins() == 2
    finally:
        os.kill(stuck, signal.SIGKILL)


def test_a_changed_login_counts_at_once(host: Host) -> None:
    assert host.ask(f"run {WEB} true")[0] == 0
    host.config.write_text('login = "nobody-here"\n')
    assert host.refusal(f"run {WEB} id")[0] == "VM_REFUSED_LOGIN"
    assert host.refusal(f"port {WEB} 22")[0] == "VM_REFUSED_LOGIN"


def test_many_requests_to_a_vm_that_does_not_answer_wait_for_one(host: Host) -> None:
    host.logins_do("sleep 4; echo No route to host >&2; exit 255")
    asked = [host.popen(f"run {WEB} id") for _ in range(6)]
    for each in asked:
        output, _ = each.communicate(timeout=30)
        assert json.loads(output)["error"] == "VM_UNREACHABLE"
    assert host.logins() == 1
    # One that comes later tries anew.
    host.logins_do("")
    assert host.ask(f"run {WEB} true")[0] == 0


def test_a_refused_login_is_not_tried_again_at_once(host: Host) -> None:
    """Else the VM's sshd soon takes no connection from the host, whoever asks for one."""
    program = host.program.read_text()
    host.program.write_text(program.replace("REFUSED_SECONDS = 6", "REFUSED_SECONDS = 3"))
    authorized = host.folder / "authorized"
    keys = authorized.read_text()
    authorized.write_text("")
    first = host.refusal(f"run {WEB} id")
    failed = time.monotonic()
    assert first[0] == "VM_REFUSED_LOGIN"
    authorized.write_text(keys)
    assert host.refusal(f"run {WEB} id") == host.refusal(f"port {WEB} 22") == first
    assert host.logins() == 1
    time.sleep(max(0, failed + 3 - time.monotonic()))
    assert host.ask(f"run {WEB} echo in") == (0, {"ok": True}, b"in\n")
    assert host.logins() == 2


def test_a_refused_login_counts_for_each_connection_to_the_vm(host: Host) -> None:
    """The ninth command needs a second connection, but the VM's sshd counts by address."""
    host.logins_do("sleep 3")
    (host.folder / "authorized").write_text("")
    asked = [host.popen(f"run {WEB} id") for _ in range(9)]
    for each in asked:
        output, _ = each.communicate(timeout=30)
        assert json.loads(output)["error"] == "VM_REFUSED_LOGIN"
    assert host.logins() == 1


def test_a_login_that_stalls_holds_up_no_connection_that_is_up(host: Host) -> None:
    held = [host.popen(f"run {WEB} echo up; sleep 60") for _ in range(8)]
    for each in held:
        assert each.stdout is not None
        assert each.stdout.readline() == b'{"ok": true}\n'
        assert each.stdout.readline() == b"up\n"
    host.logins_do("exec sleep 60")
    ninth = host.popen(f"run {WEB} id")
    while host.logins() < 2:
        time.sleep(0.05)
    output, _ = host.popen(f"port {WEB} 1").communicate(timeout=30)
    assert output == b'{"ok": true}\n'
    assert ninth.poll() is None
    for each in [*held, ninth]:
        assert each.stdout is not None
        each.stdout.close()
        each.wait(timeout=10)


def test_a_login_that_ends_without_a_word_counts_as_refused(host: Host) -> None:
    """As one does while the VM boots."""
    host.logins_do("exit 255")
    code, message = host.refusal(f"run {WEB} id")
    assert code == "VM_UNREACHABLE"
    assert message.startswith("web ends the login: it lets nobody in yet, as while it boots")
    assert host.refusal(f"run {WEB} id") == (code, message)
    assert host.logins() == 1


@pytest.mark.parametrize(
    "said", ["read: Connection reset by peer", "Connection closed by remote host"]
)
def test_a_vm_that_shuts_the_host_out_is_asked_again(host: Host, said: str) -> None:
    """That costs nothing, and only so it is known when it is over."""
    host.logins_do(f"echo 'kex_exchange_identification: {said}' >&2; exit 255")
    code, message = host.refusal(f"run {WEB} id")
    assert code == "VM_UNREACHABLE" and "web doesn't answer ssh: it shuts this host out" in message
    host.logins_do("")
    assert host.ask(f"run {WEB} true")[0] == 0


def test_nobody_waits_for_a_vm_whose_client_hung_up(host: Host) -> None:
    host.logins_do("exec sleep 60")
    first = host.popen(f"run {WEB} id")
    while not host.logins():
        time.sleep(0.05)
    second = host.popen(f"port {WEB} 22")
    time.sleep(1)
    for asked in (second, first):
        assert asked.poll() is None and asked.stdout is not None and asked.stderr is not None
        asked.stdout.close()
        asked.wait(timeout=5)
        assert asked.stderr.read() == b""


def test_a_vm_that_never_finishes_a_login(host: Host) -> None:
    program = host.program.read_text()
    host.program.write_text(program.replace("LOGIN_SECONDS = 15", "LOGIN_SECONDS = 1"))
    host.logins_do("exec sleep 60")
    code, message = host.refusal(f"run {WEB} id")
    assert code == "VM_UNREACHABLE" and "didn't let the Gateway in within 1 seconds" in message


def test_a_vm_that_there_is_not_leaves_no_file(host: Host) -> None:
    assert host.refusal(f"run {NOBODY} id")[0] == "NO_SUCH_VM"
    assert list((host.state / "masters").iterdir()) == []


def test_files_reaches_the_vms_sftp_server(host: Host) -> None:
    servers = "/usr/libexec/openssh/sftp-server /usr/lib/openssh/sftp-server"
    # In sh, as the login shell, which runs the command, may be fish.
    script = f"for s in {servers}; do [ -x $s ] && exec $s; done; exit 127"
    asked = host.popen(f"run {WEB} sh -c '{script}'")
    assert asked.stdin is not None and asked.stdout is not None
    assert json.loads(asked.stdout.readline()) == {"ok": True}
    asked.stdin.write(b"\0\0\0\5\1\0\0\0\3")  # SSH_FXP_INIT, version 3
    asked.stdin.flush()
    answer = asked.stdout.read(9)
    assert answer[4:] == b"\2\0\0\0\3"  # SSH_FXP_VERSION, 3
    asked.communicate(timeout=10)
    assert asked.returncode == 0


# --- port -------------------------------------------------------------------------------------


def test_a_port_where_nothing_listens(host: Host) -> None:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        number = free.getsockname()[1]
        asked = host.popen(f"port {WEB} {number}")
        output, errors = asked.communicate(timeout=30)
    # As a program that ends the connection at once: the VM was reached.
    assert (asked.returncode, output) == (255, b'{"ok": true}\n')
    assert errors != b""


@pytest.mark.parametrize("address", ["127.0.0.1", "::1"])
def test_a_port_passes_bytes_both_ways(host: Host, address: str) -> None:
    """Whichever address the VM has for localhost: that is where a program there listens."""
    if address not in {found[4][0] for found in socket.getaddrinfo("localhost", None)}:
        pytest.skip(f"localhost isn't {address} on this computer")
    given = os.urandom(2_000_000)
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    with socket.create_server((address, 0), family=family) as server:

        def echo() -> None:
            connection, _ = server.accept()
            with connection:
                while data := connection.recv(65536):
                    connection.sendall(data)

        thread = threading.Thread(target=echo)
        thread.start()
        number = server.getsockname()[1]
        assert host.ask(f"port {WEB} {number}", given) == (0, {"ok": True}, given)
        thread.join()


# --- where the VM is --------------------------------------------------------------------------


def test_the_filters_address_counts_and_not_the_leases(host: Host) -> None:
    host.vms[WEB]["lease"] = "127.0.0.77"
    host.save()
    assert host.ask(f"run {WEB} echo here")[2] == b"here\n"
    assert "127.0.0.77" not in (host.bin / "ssh-asked").read_text()


def _no_filter(host: Host) -> None:
    del host.bindings["vnet1"]


def _other_filter(host: Host) -> None:
    host.bindings["vnet1"] = binding("phone", "127.0.0.9", "no-mac-spoofing")


def _no_ip(host: Host) -> None:
    host.bindings["vnet1"] = binding("phone", None)


def _same_ip(host: Host) -> None:
    host.bindings["vnet1"] = binding("phone", HERE_TOO)


def _nic(host: Host) -> None:
    host.links.append({"ifname": "enp1s0", "master": "virbr0"})


def _no_bridge(host: Host) -> None:
    host.vms[WEB]["xml"] = domain(None, "vnet0")


def _unlisted(host: Host) -> None:
    host.links.clear()


def _no_network(host: Host) -> None:
    host.vms[WEB]["xml"] = "<domain><devices/></domain>"


def _strange_port(host: Host) -> None:
    host.links.append({"ifname": "a;start", "master": "virbr0"})
    host.bindings["a;start"] = binding("phone", "127.0.0.8")


UNCLEAN = [
    (_no_filter, "phone has no clean-traffic filter"),
    (_other_filter, "phone has no clean-traffic filter"),
    (_no_ip, "phone's clean-traffic filter has no IP"),
    (_same_ip, "phone's filter has web's IP too"),
    (_nic, "the port enp1s0 has no clean-traffic filter"),
    (_no_bridge, "web has a network that is no bridge"),
    (_unlisted, "the host doesn't list the ports of virbr0"),
    (_no_network, "web has no network"),
    (_strange_port, "the port a;start has no clean-traffic filter"),
]


@pytest.mark.parametrize(("change", "why"), UNCLEAN)
def test_a_network_that_is_not_clean(host: Host, change: "object", why: str) -> None:
    assert callable(change)
    # Also with a connection that is up already.
    assert host.ask(f"run {WEB} true")[0] == 0
    change(host)
    host.save()
    for request in (f"run {WEB} id", f"port {WEB} 22"):
        code, message = host.refusal(request)
        assert (code, message) == ("NETWORK_NOT_CLEAN", f"another VM could pose as web: {why}")
    with host.config.open("a") as config:
        config.write("allow_unclean_network = true\n")
    assert host.ask(f"run {WEB} echo allowed") == (0, {"ok": True}, b"allowed\n")


def test_one_clean_network_of_a_vm_is_enough(host: Host) -> None:
    """The other one is on a bridge to the LAN, with the host's own port."""
    clean, lan = domain("virbr0", "vnet0"), domain("br0", "vnet9")
    interface = lan[lan.index("<interface>") : lan.index("</devices>")]
    host.vms[WEB]["xml"] = clean.replace("<devices>", f"<devices>{interface}")
    host.links += [{"ifname": "vnet9", "master": "br0"}, {"ifname": "enp1s0", "master": "br0"}]
    host.save()
    assert host.ask(f"run {WEB} echo here")[2] == b"here\n"
    del host.bindings["vnet1"]
    host.save()
    code, message = host.refusal(f"run {WEB} id")
    assert code == "NETWORK_NOT_CLEAN"
    assert "the port enp1s0 has no" in message and "phone has no" in message


def test_a_vm_that_can_not_be_reached(host: Host) -> None:
    host.vms[WEB]["state"] = "paused"
    host.save()
    assert host.refusal(f"run {WEB} id") == ("VM_NOT_RUNNING", "web is paused")
    # Nothing listens there.
    code, message = host.refusal(f"run {PHONE} id")
    assert code == "VM_UNREACHABLE" and "phone doesn't answer ssh" in message
    (host.folder / "authorized").write_text("")
    host.vms[WEB]["state"] = "running"
    host.save()
    code, message = host.refusal(f"port {WEB} 22")
    key = (host.state / "id_ed25519.pub").read_text().strip()
    assert code == "VM_REFUSED_LOGIN" and message.startswith("web doesn't let this host in")
    assert message.endswith(f"authorized_keys of {getpass.getuser()} there: {key}")


def test_a_host_that_may_not_connect_is_no_refused_login(host: Host) -> None:
    """What ssh says where the host's own routes or SELinux forbid it: no key in the VM helps."""
    said = "ssh: connect to host 192.168.122.5 port 22: Permission denied"
    host.logins_do(f"echo '{said}' >&2; exit 255")
    code, message = host.refusal(f"run {WEB} id")
    assert code == "VM_UNREACHABLE" and said in message


@pytest.mark.parametrize("lease", ["", "127.0.0.1", "169.254.3.4"])
def test_a_vm_with_no_address_yet(host: Host, lease: str) -> None:
    _no_filter(host)
    host.vms[WEB]["lease"] = lease
    host.save()
    with host.config.open("a") as config:
        config.write("allow_unclean_network = true\n")
    assert host.refusal(f"run {WEB} id") == ("VM_UNREACHABLE", "web has no network address yet")


def test_a_vm_may_have_a_login_of_its_own(host: Host) -> None:
    mine = getpass.getuser()
    host.config.write_text(f'login = "nobody-here"\n[vm.web]\nlogin = "{mine}"\n')
    assert host.ask(f"run {WEB} id -un")[2].decode() == f"{mine}\n"
    host.refusal(f"run {PHONE} id")
    assert "User=nobody-here" in (host.bin / "ssh-asked").read_text().splitlines()[-1]
