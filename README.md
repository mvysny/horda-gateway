# Horda's Gateway

The Gateway is a script on a *VM host*, or *host* for short: a Linux computer that runs virtual
machines under libvirt. It is all that [Horda](https://github.com/mvysny/horda) reaches there: sshd
runs it for the user `horda`, whatever that login asks for. It reports the host's VMs, starts and
shuts them down, runs commands in them and passes bytes to their ports, and does nothing else.

```
the Client ──ssh as horda, the Client's key──> sshd on the host
                                                └─ the Gateway: checks the request, does it, ends
                                                     ├─ virsh: report, start, shutdown
                                                     └─ ssh to the VM, the host's key: run, port
```

A *Client* is the program that asks: Horda, or `tests/bin/client` for trying things by hand. The
computer that it runs on is a *client machine*.

**`horda` is in the group `libvirt`, which is as good as root.** So `horda-gateway` is the wall
between a Client and your host. It is one file of Python on the standard library alone: read it, and
the diff of each update, before you install it.

## What it protects

The host, from a Client with a bug or a bad update, and from whatever runs in a VM. **Not the VMs from
a bad Client:** whoever can log in as `horda` has access to all of them. So keep out of them what you
couldn't bear to lose, above all a login that may push to your repositories.
[The manual](https://mvysny.github.io/horda-gateway/) has the promises, the limits and who has access.

## Install

On the host, once it has [what it needs](docs/setup.md#what-a-host-needs), in a checkout of this
repository:

```
sudo ./setup $USER
./authorize-vms
```

`$USER` is the user that the Gateway logs in as in the VMs. [Set up a host](docs/setup.md) goes on from
there: trying it by hand, which takes no Horda, and letting Horda in.

## The manual

It is at **https://mvysny.github.io/horda-gateway/**, for the newest version, and in [docs/](docs/index.md),
for the one that you have:

- [What it is and what it protects](docs/index.md)
- [Set up a host](docs/setup.md)
- [Administer it](docs/administer.md): let Clients in and shut them out, see what it did, update it
- [Settings](docs/administer.md#settings)
- [Remove it](docs/administer.md#remove-it)

What a Client may ask and what it hears is in [design/protocol.md](design/protocol.md).

## License

MIT, see [LICENSE](LICENSE).
