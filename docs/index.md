---
title: Home
nav_order: 1
permalink: /
---

# Horda's Gateway

You keep your code, your build tools and your AI agents inside virtual machines, so that a rogue build
script or a misled agent can't reach anything else. [Horda](https://mvysny.github.io/horda/) opens the
projects in those VMs as tabs of one window. For that it has to reach the *VM host*, or *host* for
short: the Linux computer that runs the VMs under libvirt.

With a login of your own there, a program could do all that you can: read your files, change any VM's
disk, wait for your `sudo`. One bug in it, or one bad update, and the VMs would have kept nothing safe.

**The Gateway is all that Horda reaches there instead.** It is a script, which the host's sshd runs for
the user `horda`, whatever that login asks for:

```
the Client ──ssh as horda, the Client's key──> sshd on the host
                                                └─ the Gateway: checks the request, does it, ends
                                                     ├─ virsh: report, start, shutdown
                                                     └─ ssh to the VM, the host's key: run, port
```

A *Client* is the program that asks: Horda, or a small one for
[trying things by hand](setup.md#3-try-it-by-hand). The computer that it runs on is a *client machine*.

**Start here:** [set up a host](setup.md). Once it runs, [Administer](administer.md) has the rest.

## What it promises

**Nothing but five requests.** Whatever a Client sends, nothing else happens on the host:

| Request | What it does |
|---|---|
| `report` | lists the host's VMs, and how busy they and the host are |
| `start` | starts a VM |
| `shutdown` | asks a VM to shut down |
| `run` | runs a command in a VM |
| `port` | connects to a port of a VM |

**No VM poses as another,** unless you allow it. On libvirt's default network, a VM with root can take
another VM's address and get what was meant for that one. The Gateway looks at the network at each
request, and refuses a VM that another could pose as.

**Secure by being simple.** It has no UI, no web admin and no port of its own: Clients come in through
sshd alone. Its settings and the list of who may log in are files on the host, which no Client can
change.

**You can read it before you install it.** It is one file of Python on the standard library alone, and
an update is a diff.

## What it protects, and what not

It guards against software that you trusted and shouldn't have: a Client with a bug or a bad update, or
whatever runs in a VM.

| What could be lost | To a bad Client | To a bad VM |
|---|---|---|
| the host, and your files on it | not through the Gateway | not through the Gateway |
| the VMs | **all of them** | itself, and through the Gateway no other, unless you allowed a network where it can pose as one |
| what the logins kept in a VM open, such as a push to GitHub | as much as they allow | as much as they allow |

So keep three things in mind:

- **The Gateway keeps the host from a bad Client, but not the VMs.** To run commands in them is what a
  Client is for.
- **Keep out of the VMs what you couldn't bear to lose.** Nothing keeps a VM from what runs in it. Above
  all that is a login that may push to your repositories or publish a release: whoever has it can change
  your program for all who use it, also where its sources are open and there is nothing to leak. Push
  from elsewhere, or give the VM a login that can only open a pull request.
- **The script is the wall.** `horda` is in the group `libvirt`, which is as good as root, so read the
  script, and the diff of each update, before you install it.

## Who has access

**Whoever can log in as `horda` on a host has access to all of its VMs; whoever can't, has none.**
That is all there is to it: no roles, and no rights to one VM but not to another. A host is for one
developer and isn't meant to be shared: every key in its list is that one's own. So guard the
computers that have one: encrypt their disks, and [shut out](administer.md#shut-a-client-out) one that
is lost.

- Those who can are the ones whose key is in `/etc/ssh/horda_authorized_keys`, see
  [Let in one more Client](administer.md#let-in-one-more-client).
- Access means to start a VM and to shut it down, to run any command in it as the user given to
  the setup, and to connect to any of its ports, also where a program listens on the VM's localhost
  alone.

This is about the way through the Gateway. It closes no other: what listens on all of a VM's
interfaces can be reached from the host and from its other VMs, and, if the VM is on a bridge to the
LAN, from every computer there. That is for the VM's own firewall and logins.

## Read more

The repository says [how it works](https://github.com/mvysny/horda-gateway/blob/master/design/architecture.md),
[what a Client may ask and what it hears](https://github.com/mvysny/horda-gateway/blob/master/design/protocol.md),
and [why it is so and not otherwise](https://github.com/mvysny/horda-gateway/blob/master/design/decisions.md),
such as why it is no daemon, and why a key opens all the VMs.
