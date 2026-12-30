# The protocol

What a Client may ask the Gateway and what it hears: version 1, the `version` of a report.
Normative: the script and every Client conform to it. Why it is so is in `decisions.md`.

---

## Every request

A Client logs in to the host's sshd as `horda`, and ssh's command is the request. There are five:
`report`, `start`, `shutdown`, `run` and `port`.

- One space is between the words. A UUID is in lower case, as `virsh` prints it.
- **A request has room for some 128 KB.** A longer one never reaches the Gateway: there is no first
  line, only an error of the shell's on stderr and a status that isn't 0 (`R_long_request`). A long
  script goes to a `run`'s stdin.
- No request has an address in it: the Gateway finds the VM by its UUID.
- What the Gateway says itself is JSON on stdout, one object to a line. The report below is broken
  into more lines only to be easier to read.
- **Instead of the answer to any request there may be an error,** and then the exit status is 1:

  ```
  {"error": "NO_SUCH_VM", "message": "this host has no VM 6f1c…"}
  ```

  `error` is a constant that a Client may act on, and `message` is for the user. The codes are in the
  appendix. If the Client asked for a terminal, an error is its message alone, as plain text.
- A Client ignores keys that it doesn't know, so new ones don't change the version.

## `report`

The host and its VMs. The answer is a stream: one report at once, then another every two seconds or
so, until the Client hangs up. The Client asks only once. Each report is one line:

```
{"version": 1,
 "vms": [{"uuid": "6f1c…", "name": "web", "state": "running", "cpu_time": 81230000000},
         {"uuid": "a27e…", "name": "phone", "state": "off"}],
 "problem": "",
 "cores": 8, "cpu_busy": 5120, "cpu_total": 90210,
 "memory_used": 3025674240, "memory_total": 6615867392,
 "uptime": 28899.89}
```

- `version`: the protocol's. No other answer has it.
- `vms`: each VM's `uuid`, `name`, `state`, which is `running`, `off` or `other`, and, of one that
  runs, `cpu_time` in nanoseconds since it started.
- `problem`: what `virsh` complained about, or empty. The rest of the report is there all the same,
  but `vms` may be empty or lack some.
- `cpu_busy` and `cpu_total`: the host's ticks since it booted, over all its `cores`. Two reports give
  the load between them.
- `memory_used` and `memory_total` in bytes; `uptime` in seconds, as `virsh` answered.

An error may come first or after any report, and ends the stream: `LIBVIRT_ERROR` if `virsh` doesn't
answer at all.

## `start <uuid>`

Starts the VM. The answer, once `virsh` has started it, which is before the VM has booted:

```
{"ok": true}
```

The exit status is 0. A VM that runs already is no error. The answer may take minutes, as for a VM
whose memory was saved. After five there is a `LIBVIRT_ERROR`, but the VM may start all the same,
which the reports show. Errors: `NO_SUCH_VM`, `LIBVIRT_ERROR`.

## `shutdown <uuid>`

Asks the VM to shut down. The answer, once it is asked, not once it is off:

```
{"ok": true}
```

The exit status is 0. A VM that is off is no error. Whether it went off is in the reports. The answer
may take as long as that of a `start`. Errors: `NO_SUCH_VM`, `LIBVIRT_ERROR`.

## `run <uuid> <command>`

Runs a command in the VM. Everything after the UUID and a space is the command, also a second line.
The answer to `run 6f1c… uname -n`, once the connection to the VM is up:

```
{"ok": true}
web
```

- **The first line on stdout is the Gateway's,** and all after it the VM's. After an OK, stdout,
  stderr and the exit status are the command's, or ssh's with 255. So a status of 1 is an error of
  the Gateway's only if the first line says so.
- **With a terminal there is no such line:** stdout is the command's from the start.
- **The VM's login shell runs the command,** and may be fish: what needs more than a plain command
  goes into `sh -c`.
- **Files are a `run` of the VM's `sftp-server`,** and need no request of their own.
- **When the Client hangs up, the Gateway leaves;** the command may go on in the VM, as after any ssh
  without a terminal.

Errors: `NO_SUCH_VM`, `VM_NOT_RUNNING`, `NETWORK_NOT_CLEAN`, `VM_UNREACHABLE`, `VM_REFUSED_LOGIN`,
`TOO_MANY`, `LIBVIRT_ERROR`.

## `port <uuid> <port>`

Connects to a port of the VM's own localhost, a number from 1 to 65535 with no zero before it. The
answer to `port 6f1c… 22`, once the connection to the VM is up:

```
{"ok": true}
SSH-2.0-OpenSSH_10.5
```

- **The first line on stdout is the Gateway's.** After an OK, stdout and stdin are the port's, any
  bytes.
- It goes to `localhost`, by that name: the VM's sshd tries each address that the VM has for it, so
  it also reaches a program that listens at `::1` alone.
- If nothing listens there, an OK comes all the same, as the VM was reached, and the connection ends
  at once with ssh's 255.

Errors: `NO_SUCH_VM`, `VM_NOT_RUNNING`, `NETWORK_NOT_CLEAN`, `VM_UNREACHABLE`, `VM_REFUSED_LOGIN`,
`LIBVIRT_ERROR`.

## What a Client should do

- **Share one connection to the host,** as an ssh master does: sshd limits the logins at once.
- **Not come again by itself after the host refused its key:** sshd shuts out the address that does,
  see `R_sshd_logins`.
- **Come again as it likes after a VM did:** for 6 seconds after a refused login the Gateway gives each
  request to that VM the same error, without another login. So a key that was just put into the VM
  counts a moment later.

## Appendix: the errors

A code that a Client doesn't know is an error like any other, with its message. The first three may
come from any request, so the commands above don't name them.

| Code | When |
|---|---|
| `BAD_REQUEST` | it is none of the five, or its UUID or port isn't written as above |
| `CONFIG_ERROR` | `/etc/horda-gateway.toml` is missing or wrong |
| `INTERNAL_ERROR` | a bug of the Gateway's |
| `LIBVIRT_ERROR` | `virsh` fails or doesn't answer |
| `NO_SUCH_VM` | the host has no VM with this UUID |
| `VM_NOT_RUNNING` | the VM is off, paused or in another such state, which the message names |
| `NETWORK_NOT_CLEAN` | another VM could pose as this one, and the config doesn't allow that |
| `VM_UNREACHABLE` | it has no address yet, doesn't answer ssh, or ends or doesn't finish a login; it may still be booting, so a Client may try again |
| `VM_REFUSED_LOGIN` | it doesn't take the host's key; the message has the key |
| `TOO_MANY` | 400 commands run in the VM already |
