# Horda's Gateway — AGENTS.md

## What this is

The Gateway is a script on a *VM host*, or *host* for short: a Linux computer that runs virtual
machines under libvirt. It is all that [Horda](https://github.com/mvysny/horda) reaches there: sshd
runs it for the user `horda`, whatever that login asks for. It reports the host's VMs, starts and
shuts them down, runs commands in them and passes bytes to their ports, and does nothing else.

## Promises

- **Nothing but the five requests.** Whatever a Client sends, nothing else happens on the host.
- **No VM poses as another,** unless the host's admin allows it.
- **Secure by being simple: no UI, no web admin, no port of its own.** Clients come in through sshd alone, and whatever has a UI is a Client. The host's admin runs it from files on the host, which no Client can change.
- **Read before it is installed.** One file of Python on the standard library, small enough that the host's admin reads each change to it.

## Design docs

| File | Owns | Loaded |
|---|---|---|
| `README.md` | the pitch and the commands that install it; the rest is a link into `docs/`. `setup` sends its reader to "Settings" there and to how to remove the Gateway, so those two links stay | — |
| `docs/` | the manual, https://mvysny.github.io/horda-gateway/: what the Gateway protects and what not, who has access, what a host needs, setting it up, trying it by hand, administering it. It says what is in master | lazy |
| `AGENTS.md` (this) | promises, invariants, the map, conventions, commands | every turn |
| `design/architecture.md` | the processes and connections, how a request goes through them, what stays on the host, what may be lost and to whom; normative | lazy |
| `design/protocol.md` | what a Client may ask and what it hears; normative | lazy |
| `design/decisions.md` | why this and not that — `D_` entries, FAQ-shaped | lazy |
| `design/research.md` | what ssh, sshd, virsh and libvirt's filters actually do — `R_` entries, each claim with provenance | lazy |
| `design/testing.md` | what only a real host can show, and how to try it there | lazy |
| `design/ideas/` | what may come next, one file per idea, deleted once it is done or rejected | transient |
| doc comments | what one symbol does and why it is shaped so | at the symbol |

Every fact lives in exactly one of these; the others link to it.

## Invariants

- **The script is as good as root on a host.** `horda` is in the group `libvirt`; the owner reads each change to it, so never change it in passing.
- **Nothing else that a Client can reach runs as `horda`:** it would be a way around the Gateway. See "What may be lost, and to whom" in `design/architecture.md`.
- **A request matches `REQUEST` as a whole or is refused,** with `re.fullmatch`; a check line by line, as `grep -x`'s, lets a second line through.
- **Of a request, only a UUID and a port number, each checked, get into a command on the host.** The command of a `run` is one argument of ssh's, after `--`.
- **No shell on the host:** programs start from lists of arguments, `virsh` with commands of the Gateway's own.
- **The network is checked at each request,** also for a connection that is up. See `D_clean_network`.
- **The first line of a `run` or a `port` is the Gateway's,** so that a VM can't pass its words off as the Gateway's.
- **Whatever waits for a VM ends:** when the Client hangs up, and by itself after a time. See `D_shared_connections`.
- **As root, `setup` touches nothing in the home of `horda`:** what has to be done there runs as `horda`.
- **The journal never gets a command's text,** which may hold a secret.

## Module map

- `horda-gateway` — the Gateway.
- `setup` — puts it on a host, or a newer one in its place, as root: the user, the key, the config, a Client's key; `sshd.conf` — what it gives to sshd. Taking it away is commands in `docs/administer.md`, which the tests of `setup` run.
- `authorize-vms` — puts the host's key into the VMs with the admin's own logins, and checks that the Gateway gets in; loads the installed Gateway as a module, so its names are an interface.
- `tests/bin/client` — a Client for trying it by hand.
- `tests/` — pytest: a real sshd as the VM, stand-ins for `virsh` and `ip`. Horda's own tests import `host.py` from here, so its names are an interface.

## Conventions

- **Python 3.11+ on the standard library alone,** `mypy --strict`, type hints everywhere; `setup` and `tests/bin/client` are POSIX `sh`, as Ubuntu's is dash.
- **`setup` stays simple on purpose,** as its reader runs it as root: from top to bottom, a comment for each step, no options, no undo, nothing for older versions, and no function but `stop`. What would need more goes into `docs/` as a command, or isn't done. See `D_simple_setup`.
- **A change of what a Client sends or hears changes `design/protocol.md` first,** and `VERSION` if an older Client couldn't go on.
- **Anything that a review or a host finds gets a test that was seen to fail,** or, where it takes root, a line in `design/testing.md`.
- **Settings and messages are for the host's admin and the user:** plain words that name the VM.
- **The words:** a *host* runs the VMs, at first mention a *VM host*; a *Client* is the program that asks, and the computer it runs on is a *client machine*, never "the client".
- **A link out of `docs/` is a whole URL,** as the site has nothing else of the repository; between its pages it is `page.md`.
- **Docs and examples use invented names,** the VMs `web` and `phone` on the host `tower`.
- **Commit to master when a piece of work is done; push only when asked.**

## Commands

- `tests/bin/check` — the gate: pytest, mypy, shellcheck, ruff, the doc tripwires; Ubuntu has no ruff. CI runs it on Fedora and Ubuntu (`.github/workflows/ci.yml`).
- `python3 -m pytest -k hung_up` — only the tests whose name matches.
- `sudo ./setup LOGIN ['KEY']` — on a throwaway host only, never on a computer of anybody's (`design/testing.md`).
- `docs/_config.yml` — its head has the command that shows the manual before it is pushed; `.github/workflows/pages.yml` publishes it.
- `ruff format . horda-gateway authorize-vms` — format the code.

## Maintenance of this file

Loaded every turn; cap 34 KB. Over it, in this order:
delete what has no home — status, history, class lists, what the code already says; trim
each line to its fact plus one clause and send the explanation home — why →
`design/decisions.md`, how in one symbol → its doc comment, what upstream does →
`design/research.md`. Never paraphrase a lazy entry into a line here.
`design/verify_design_tripwires.sh` checks the cap and the cites.
