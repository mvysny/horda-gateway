# Architecture

How the pieces compose: which processes and connections there are, how a request goes through them,
what stays on the host between two requests, and what may be lost to whom. **Normative: the code
conforms.** Change this file first, then the code. Not here: what a Client sends and hears
(`protocol.md`), why it is so (`decisions.md`), what ssh and libvirt do by themselves
(`research.md`), and what one function does (its doc comment).

---

## Processes and connections

```
 the client machine             the host                                  the VM web
 ------------------             --------                                  ----------
 ssh -M … report       --+  +-- horda-gateway: report -- virsh
                         |  |
 ssh … run <web> …     --+==+-- horda-gateway: run ---- ssh --+
                         |  |                                 +== ssh -M == sshd --+-- the command
 ssh … port <web> 8080 --+  +-- horda-gateway: port --- ssh --+                    +-- localhost:8080

 == one ssh connection, with one login, that requests share: to a VM, up to eight `run`s each
```

- **There is no daemon.** sshd starts one Gateway for each request, which ends with it. Nothing of
  the Gateway's runs while no Client asks, but for the connections to VMs that wait for the next
  request.
- **There are two ssh connections in a row,** the Client's to the host and the host's to the VM, each
  with a key of its own. Neither private key leaves its computer, and a VM never sees the Client's.
- **A request is one session of the Client's connection,** not a connection. ssh carries many
  sessions at once, each with its own command, stdin, stdout and exit status, so a `report` that
  never ends holds up nothing. `setup` lets a connection have 100. Whether a Client shares one is up
  to the Client; the Gateway doesn't look.
- **Requests know nothing of each other.** Two Clients that watch a host are two Gateways that each
  ask `virsh`. What they share is on the disk, below.

## Flows

**A login:** sshd accepts a key from `/etc/ssh/horda_authorized_keys`, once for a connection. So a
Client whose key is taken out can go on asking until its connection ends.

**Each request:**

1. sshd starts the Gateway as `horda`, whatever the session asks for; that is in
   `SSH_ORIGINAL_COMMAND`.
2. `main` empties the environment but for a few names, and `answer` matches the request with
   `REQUEST` and reads the config.
3. `report`, `power`, `run` or `port` does it. A `Refusal` from anywhere below becomes the error that
   the Client reads, in one place.

**A `report`:** `_report` reads `/proc` and asks `virsh` once, the Gateway prints it and sleeps two
seconds, over and over. Once the Client has hung up, the next report can't be printed, which ends it.

**A `run`:**

1. `locate` finds out where the VM is and whether another could answer there, each time anew: `virsh`
   has the addresses and the filters, and `ip` the ports of the VM's bridge.
2. `_hold` takes the first free place of the VM's. Its number says which connection to use: eight
   places to each.
3. `connect` uses that connection if it is up and goes to the same login and address. Else it makes
   it, while the others that need it wait.
4. The Gateway says OK, if there is no terminal, and `follow` starts an ssh on that connection, with
   the Gateway's own stdin and stdout. From here on the bytes don't pass through Python.
5. The Gateway waits for that ssh to end or for the Client to hang up, and leaves with its status.
   The place is free again, however it left.

**A `port`** is the same without a place, as it is no session for the VM's sshd: always the first
connection, with `ssh -W`.

## A connection to a VM

It is an `ssh -M` in the background, as `horda`: plain ssh, with none of the Gateway's code in it.
**The first request that needs it starts it, and nobody keeps it running.**

- **Start:** `_connect` runs `ssh -M -f -N`. That logs in and then forks: the process that the
  Gateway started exits, which says that the login worked, and the fork outlives the request, with
  PID 1 as its parent.
- **Use:** later requests find it by its socket in `masters`, below.
- **End:** ssh ends itself, five minutes after the last request that used it (`ControlPersist`), or
  some 15 s after the VM stops answering (`ServerAliveInterval`). It takes no more requests, and ends
  with those it has, once a Client hung up on a command there, or once the VM's login or address is
  another (`D_shared_connections`).
- **If it dies,** nothing starts it again. The next request finds that nobody answers at the socket,
  removes that and makes a new connection, which costs one login.

A host whose systemd kills what a login leaves behind would end it with the login that made it, see
`R_ssh_master`.

## What stays on the host

| Where | What | Who writes it |
|---|---|---|
| `/usr/local/bin/horda-gateway` | the Gateway | `setup` |
| `/etc/ssh/sshd_config.d/10-horda-gateway.conf` | ties `horda` to the Gateway | `setup` |
| `/etc/ssh/horda_authorized_keys` | the Clients' keys | `setup` and the admin |
| `/etc/horda-gateway.toml` | the settings | `setup` once, then the admin |
| `/var/lib/horda/id_ed25519` | the host's key for its VMs | `setup` |
| `/var/lib/horda/masters/<uuid>.<n>` | the socket of a VM's connection `n` | ssh |
| `/var/lib/horda/masters/<uuid>.<n>.lock` | held while connection `n` is checked or made; says where it goes | the Gateway |
| `/var/lib/horda/masters/<uuid>.lock` | held during a login to the VM, for whichever connection; says why the last one failed and for how long that is the answer | the Gateway |
| `/var/lib/horda/masters/<uuid>.place<n>` | held by the `run` that has place `n` | the Gateway |

In each VM there is one thing: the host's public key, in `~/.ssh/authorized_keys` of the VM's login.
Who writes it is `authorize-vms`, or the admin by hand.

All in `masters` may be deleted while no connection is up: the next request makes it anew.

## What may be lost, and to whom

A host, its VMs and every key in its list belong to one user (`D_one_user`), who guards the computers
that the keys are on. What the Gateway guards against is software that the user trusted and shouldn't
have: a Client with a bug or a bad update, or whatever runs in a VM.

| | to a bad Client | to a bad VM |
|---|---|---|
| the host | not through the Gateway | not through the Gateway |
| the VMs | all: a Client is trusted with them | itself; through the Gateway no other, unless `allow_unclean_network` lets it pose as one |
| what a VM's own logins open | as much as they allow | as much as they allow |

- **The script is what keeps the host from a Client,** as `horda` is as good as root and owns the key
  that every VM takes. That holds only while a Client reaches nothing else that runs as `horda`: a
  program beside the Gateway that it can talk to, and that runs commands or writes files for it, would
  be a way around the script. Such a program gets a user of its own, outside of the group `libvirt`,
  and is a Client like any other, with a key in the list. `authorize-vms` runs a part of itself as
  `horda`, but only the admin starts it, with sudo, and no Client can talk to it.
- **A VM never asks.** The host logs in to the VM, and the VM has no key of the host's or a Client's to
  log in with. What a command or a port there says passes on to the Client unread. Where a login
  fails, the VM's words may also be in the `message` of the Gateway's error, which has what ssh said
  (`R_ssh_master`). To the Client all of that is a stranger's word, and to treat it so is the Client's
  part.
- **What keeps a VM in its place otherwise isn't the Gateway's:** the hypervisor, and the VMs' own
  firewalls among each other.

## Where to start reading

`answer` in `horda-gateway`, near the end: each kind of request is one call from there. Then `run`,
which passes through nearly everything else.

## What is deliberately absent

- **No daemon, and no port of its own** (`D_script_of_sshd`).
- **No check of a VM's key** (`D_clean_network`).
- **No binding for libvirt** (`D_virsh`).
