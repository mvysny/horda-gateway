# Horda's Gateway

The Gateway is a script on a Linux computer that runs virtual machines under libvirt, a *box*. It is
all that [Horda](https://github.com/mvysny/horda) reaches there: sshd runs it for the user `horda`,
whatever that login asks for. It reports the box's VMs, starts and shuts them down, runs commands in
them and passes bytes to their ports, and does nothing else.

```
the Client ──ssh as horda, the Client's key──> sshd on the box
                                                └─ the Gateway: checks the request, does it, ends
                                                     ├─ virsh: report, start, shutdown
                                                     └─ ssh to the VM, the box's key: run, port
```

A *Client* is whatever asks: Horda, or `tests/bin/client` for trying things by hand.

**`horda` is in the group `libvirt`, which is as good as root.** So `horda-gateway` is the wall
between a Client and your box. It is one file of Python on the standard library alone: read it, and
the diff of each update, before you install it.

## Who has access

**Whoever can log in as `horda` on a box has access to all of its VMs; whoever can't, has none.** That
is all there is to it: no roles, and no rights to one VM but not to another.

- Those who can are the ones whose key is in `/etc/ssh/horda_authorized_keys`, see "Let in one more
  Client".
- Access means to start a VM and to shut it down, to run any command in it as the `LOGIN` of the
  setup, and to connect to any of its ports, also where a program listens on the VM's localhost alone.

This is about the way through the Gateway. It closes no other: what listens on all of a VM's
interfaces can be reached from the box and from its other VMs, and, if the VM is on a bridge to the
LAN, from every computer there. That is for the VM's own firewall and logins.

## What a box needs

- Linux with libvirt, `virsh`, `ip`, Python 3.11 or newer, and OpenSSH's sshd and ssh.
- VMs with an sshd each, on a network where no VM can pose as another: every port of the VMs' bridge
  has libvirt's `clean-traffic` filter with an `IP`. A VM elsewhere is refused, with the reason,
  unless you allow it, see "Settings".
- Tailscale's own ssh server off (`tailscale set --ssh=false`): it would let `horda` past the
  Gateway. The setup looks for it.

## Install

On the box, in a checkout of this repository:

```
sudo ./setup LOGIN 'KEY'
```

`LOGIN` is your user in the VMs, and `KEY` the Client's public key, which Horda shows as you add a
box. The setup makes the user `horda`, the box's own key for its VMs, `/etc/horda-gateway.toml` and
a file of sshd's, and asks sshd whether that file holds. It prints each step, and at the end two
things:

- the box's public key, for `~/.ssh/authorized_keys` of `LOGIN` in each VM;
- the fingerprint of the box's sshd, to compare with the one that Horda shows.

## Administering the Gateway

It is done in two files on the box, which only root can change: the list of Clients and the settings.
They are read at each login and each request, so there is nothing to reload.

### Let in one more Client

Put its public key into `/etc/ssh/horda_authorized_keys`, on a line of its own, and look at the list:

```
sudoedit /etc/ssh/horda_authorized_keys
ssh-keygen -l -f /etc/ssh/horda_authorized_keys
```

The second command shows each Client's fingerprint and the comment after its key. A key that isn't in
its list has a typo, and lets nobody in.

### Shut a Client out

Delete its line from the same file. A Client that is connected stays so, until you end the
connections:

```
sudoedit /etc/ssh/horda_authorized_keys
sudo pkill -u horda
```

The second command ends the other Clients' connections too, but they can connect again at once. What
a Client has started in a VM may go on there.

### See what it did

Starts, shutdowns and refusals are in the journal: `journalctl -t horda-gateway`.

### Update it

In a newer checkout, read what changes, then run the setup again with a `LOGIN` and a `KEY` that it
has already. It leaves the settings and the other keys alone.

```
diff /usr/local/bin/horda-gateway horda-gateway
sudo ./setup LOGIN 'KEY'
```

### Settings

`/etc/horda-gateway.toml`, read at each request. A key that the Gateway doesn't know, or a file that
is missing or broken, refuses every request.

```
# The user to log in as in the VMs.
login = "alice"

# Whether to connect to a VM that another VM could pose as. False when left out.
allow_unclean_network = false

# A VM with another user, by its name.
[vm.web]
login = "fedora"
```

### Remove it

```
sudo rm /etc/ssh/sshd_config.d/10-horda-gateway.conf /etc/ssh/horda_authorized_keys
sudo pkill -u horda; sudo userdel horda
sudo systemctl reload sshd    # ssh on Ubuntu
sudo rm -r /var/lib/horda /etc/horda-gateway.toml /usr/local/bin/horda-gateway
```

In this order: without sshd's file, a key still in the list would be nobody's login.

## Try it by hand

`tests/bin/client` asks a box as Horda does, with a key and a list of boxes' keys of its own. It
is for testing, runs in a checkout on any computer that reaches the box, and isn't installed anywhere:

```
tests/bin/client key                             # for the setup
tests/bin/client tower report
tests/bin/client tower run web 'echo hello'
```

With `-q` it stands in for ssh, so that other programs reach a VM through the box:

```
ssh -o ProxyCommand='tests/bin/client -q tower port web 22' web
sftp -D 'tests/bin/client -q tower run web /usr/libexec/openssh/sftp-server'
```

`tests/bin/client` alone shows all that it can do.

What a Client may ask and what it hears is in [design/protocol.md](design/protocol.md).

## License

MIT, see [LICENSE](LICENSE).
