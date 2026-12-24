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
is all there is to it: no roles, and no rights to one VM but not to another. A box is for one
developer and isn't meant to be shared: every key in its list is that one's own. So guard the
computers that have one: encrypt their disks, and shut out one that is lost, see "Shut a Client out".

- Those who can are the ones whose key is in `/etc/ssh/horda_authorized_keys`, see "Let in one more
  Client".
- Access means to start a VM and to shut it down, to run any command in it as the user given to
  the setup, and to connect to any of its ports, also where a program listens on the VM's localhost
  alone.

This is about the way through the Gateway. It closes no other: what listens on all of a VM's
interfaces can be reached from the box and from its other VMs, and, if the VM is on a bridge to the
LAN, from every computer there. That is for the VM's own firewall and logins.

**Keep out of the VMs what you couldn't bear to lose.** The Gateway keeps the box from a bad Client,
but not the VMs, and nothing keeps a VM from what runs in it. Above all that is a login that may push
to your repositories or publish a release: whoever has it can change your program for all who use it,
also where its sources are open and there is nothing to leak. Push from elsewhere, or give the VM a
login that can only open a pull request.

## What a box needs

- Linux with libvirt, `virsh`, `ip`, Python 3.11 or newer, and OpenSSH's sshd and ssh.
- VMs with an sshd each, on a network where no VM can pose as another: every port of the VMs' bridge
  has libvirt's `clean-traffic` filter with an `IP`. A VM elsewhere is refused, with the reason,
  unless you allow it, see "Settings".
- Your own ssh login to each VM from the box, with a key and without a password: that is how the
  box's key gets into them. Keys on another computer do, with `ssh -A` to the box. Better let the VMs'
  sshd take no passwords at all (`PasswordAuthentication no`).
- Tailscale's own ssh server off (`tailscale set --ssh=false`): it would let `horda` past the
  Gateway. The setup looks for it.

## Install

The Gateway needs no Client to be installed, so set it up and try it before you install Horda. On the
box, in a checkout of this repository:

```
sudo ./setup $USER
./authorize-vms
```

`$USER` is the user that the Gateway logs in as in the VMs. This takes it that yours has the same name
there as on the box; if not, put the VMs' one in its place, here and below. A single VM with another
user goes into the settings, see "Settings".

The setup makes the user `horda`, the box's own key for its VMs, `/etc/horda-gateway.toml` and a file
of sshd's, and asks sshd whether that file holds. It prints each step, and at the end the fingerprint
of the box's sshd, to compare with the one that Horda shows later.

`authorize-vms` then lets the Gateway into the VMs that run, see "Let the Gateway into the VMs".

Nobody can log in as `horda` yet. The next two sections let a Client in.

## Try it by hand

`tests/bin/client` is a Client that asks a box as Horda does, with a key and a list of boxes' keys of
its own. It is for testing, and runs in a checkout, on the box itself or on any computer that reaches
it. On the box, let it in and ask for a report, then run something in a VM, here in `web`:

```
sudo ./setup $USER "$(tests/bin/client key)"
tests/bin/client localhost report                # until Ctrl+C
tests/bin/client localhost run web 'echo hello'
```

If both answer, the box works, and what is left is Horda's. From another computer, `tests/bin/client
key` prints the key to give to the setup on the box, and the box's name goes in the place of
`localhost`.

With `-q` it stands in for ssh, so that other programs reach a VM through the box:

```
ssh -o ProxyCommand='tests/bin/client -q tower port web 22' web
sftp -D 'tests/bin/client -q tower run web /usr/libexec/openssh/sftp-server'
```

`tests/bin/client` alone shows all that it can do. Its key lets it in for good: once you are done with
it, see "Shut a Client out".

## Let Horda in

Horda shows its public key as you add a box, in a command to run there, with the key in the place of
`KEY`:

```
sudo ./setup $USER 'KEY'
```

On a box that has the Gateway already, this only adds the key and leaves the settings and the other
keys alone. Then compare the fingerprint that Horda shows with the one that the setup prints.

## Administering the Gateway

The list of Clients and the settings are two files on the box, which only root can change. They are
read at each login and each request, so there is nothing to reload.

### Let the Gateway into the VMs

A VM takes one key, its box's, however many Clients there are. Run this after the install and again
for each new VM, as yourself, without sudo:

```
./authorize-vms
```

It looks at each VM as the Gateway does, for which sudo may ask for your password. Where only the key
is missing, it logs in as you, adds it to `~/.ssh/authorized_keys` and looks again. At the end it has
a line for each VM:

```
build  doesn't run, skipped
old    you can't log in as alice without a password
phone  ok; warning: its sshd takes passwords too
web    key added, ok
```

It starts no VM and never asks for a VM's password. `./authorize-vms --check` only looks and changes
nothing; its status is 1 if the Gateway doesn't get into a VM that runs.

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

In a newer checkout, read what changes, then run the setup again. It leaves the settings and the keys
alone.

```
diff /usr/local/bin/horda-gateway horda-gateway
sudo ./setup $USER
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

First take the box's key out of the VMs, which have to run for that:

```
./authorize-vms --remove
```

Then the rest:

```
sudo rm /etc/ssh/sshd_config.d/10-horda-gateway.conf /etc/ssh/horda_authorized_keys
sudo pkill -u horda; sudo userdel horda
sudo systemctl reload sshd    # ssh on Ubuntu
sudo rm -r /var/lib/horda /etc/horda-gateway.toml /usr/local/bin/horda-gateway
```

In this order: without sshd's file, a key still in the list would be nobody's login.

What a Client may ask and what it hears is in [design/protocol.md](design/protocol.md).

## License

MIT, see [LICENSE](LICENSE).
