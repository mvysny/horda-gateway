# The protocol

What a Client may ask the Gateway and what it hears: version 1, the `version` of a report.
Normative: the script and every Client conform to it. Why it is so is in `decisions.md`.

---

## A request

A Client logs in to the box's sshd as `horda`, and ssh's command is the request:

| Request | On stdout |
|---|---|
| `report` | a stream: one report at once, then another every two seconds or so, until the Client hangs up; the Client asks only once |
| `start <uuid>` | one object; a VM that runs already is no error |
| `shutdown <uuid>` | one object, once the VM is asked, not once it is off; one that is off is no error |
| `run <uuid> <command>` | one object, then what the command prints |
| `port <uuid> <port>` | one object, then the bytes of that port of the VM's own localhost |

- A UUID is in lower case, as `virsh` prints it, and one space is between the words. A port is a
  number from 1 to 65535 with no zero before it. Everything after the UUID of a `run` is the
  command, also a second line.
- No request has an address in it: the Gateway finds the VM by its UUID.

## An answer

What the Gateway says itself is JSON, one object to a line, on stdout:

```
{"ok": true}
{"error": "NETWORK_NOT_CLEAN", "message": "another VM could pose as web: phone has no clean-traffic filter"}
{"version": 1, "vms": [{"uuid": "…", "name": "web", "state": "running", "cpu_time": 81230000000}],
 "problem": "", "cores": 8, "cpu_busy": 5120, "cpu_total": 90210,
 "memory_used": …, "memory_total": …, "uptime": …}
```

(The last is one line too.)

- **The exit status is 0 for OK,** and 1 for an error of the Gateway's.
- **An error** has a code, a constant that a Client may act on, and a message for the user. A code
  that a Client doesn't know is an error like any other, with its message.
- A Client ignores keys that it doesn't know, so new ones don't change the version.

| Code | When |
|---|---|
| `BAD_REQUEST` | none of the five |
| `NO_SUCH_VM`, `VM_NOT_RUNNING` | |
| `NETWORK_NOT_CLEAN` | another VM could pose as this one, and the config doesn't allow that |
| `VM_UNREACHABLE` | it doesn't answer ssh, or doesn't finish a login; it may still be booting, so a Client may try again |
| `VM_REFUSED_LOGIN` | it doesn't take the box's key; the message has the key |
| `TOO_MANY` | 400 commands run in the VM already |
| `LIBVIRT_ERROR` | `virsh` fails or doesn't answer |
| `CONFIG_ERROR` | `/etc/horda-gateway.toml` is missing or wrong |
| `INTERNAL_ERROR` | a bug of the Gateway's |

## A report

- `vms`: each VM's `uuid`, `name`, `state`, which is `running`, `off` or `other`, and, of one that
  runs, `cpu_time` in nanoseconds since it started.
- `problem`: what `virsh` complained about, or empty. The rest of the report is there all the same.
- `cpu_busy` and `cpu_total`: the box's ticks since it booted, over all its `cores`. Two reports give
  the load between them.
- `memory_used` and `memory_total` in bytes; `uptime` in seconds, as `virsh` answered.

## A `run`

- **The first line on stdout is the Gateway's;** it comes once the connection to the VM is up. After
  an OK, stdout, stderr and the exit status are the command's, or ssh's with 255.
- **With a terminal there is no such line,** and an error is its message, as plain text.
- **The VM's login shell runs the command,** and may be fish: what needs more than a plain command
  goes into `sh -c`.
- **Files are a `run` of the VM's `sftp-server`,** and need no request of their own.
- **When the Client hangs up, the Gateway leaves;** the command may go on in the VM, as after any ssh
  without a terminal.

## A `port`

- It goes to `localhost`, by that name: the VM's sshd tries each address that the VM has for it, so
  it also reaches a program that listens at `::1` alone.
- After an OK, stdout and stdin are the port's. If nothing listens there, the connection ends at once
  with ssh's 255: the VM was reached.

## What a Client should do

- **Share one connection to the box,** as an ssh master does: sshd limits the logins at once.
- **Not come again by itself after the box refused its key:** sshd shuts out the address that does,
  see `R_sshd_logins`.
