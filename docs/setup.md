---
title: Set up
nav_order: 2
---

# Set up a host

The Gateway needs no Client to be installed, so set it up and try it first, and install Horda after
that. These pages are in the repository too, in `docs/`: there they are of the version that you have,
and here of the newest.

## What a host needs

- Linux with libvirt, `virsh`, `ip`, Python 3.11 or newer, and OpenSSH's sshd and ssh.
- VMs with an sshd each, on a network where no VM can pose as another: every port of the VMs' bridge
  has libvirt's `clean-traffic` filter with an `IP`. Horda's
  [Hosts](https://mvysny.github.io/horda/hosts/#what-a-host-needs) says how to get there and what the
  filter costs. A VM elsewhere is refused, with the reason, unless you allow it in the
  [settings](administer.md#settings).
- Your own ssh login to each VM from the host, with a key and without a password: that is how the
  host's key gets into them. Keys on another computer do, with `ssh -A` to the host. Better let the
  VMs' sshd take no passwords at all (`PasswordAuthentication no`).
- Tailscale's own ssh server off (`tailscale set --ssh=false`): it would let `horda` past the
  Gateway. The setup looks for it.
- If its sshd has `AllowUsers` or `AllowGroups`, `horda` among them.
- No `Match Address` or `Match Host` in its sshd's files that covers `horda` too: it may come before
  the Gateway's rules, and the setup, which asks sshd about `localhost` only, wouldn't see it.

## 1. Install the Gateway

On the host:

```
git clone https://github.com/mvysny/horda-gateway
cd horda-gateway
```

**Now read what you are about to run as root.** `setup` is short and simple on purpose, `sshd.conf` is
the file that it gives to sshd, and `horda-gateway` is the Gateway. `authorize-vms`, for step 2, asks
for sudo too. Then:

```
sudo ./setup $USER
```

`$USER` is the user that the Gateway logs in as in the VMs. This takes it that yours has the same name
there as on the host; if not, put the VMs' one in its place, here and below. A single VM with another
user goes into the [settings](administer.md#settings).

The setup makes the user `horda`, the host's own key for its VMs, `/etc/horda-gateway.toml` and a file
of sshd's, and asks sshd whether that file holds. At the end it prints the fingerprint of the host's
sshd, to compare with the one that Horda shows later.

Nobody can log in as `horda` yet. Steps 3 and 4 let a Client in.

## 2. Let the Gateway into the VMs

A VM takes one key, its host's, however many Clients there are. Run this now, and again for each new
VM, as yourself, without sudo:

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

## 3. Try it by hand

`tests/bin/client` is a Client that asks a host as Horda does, with a key and a list of hosts' keys of
its own. It is for testing, and runs in a checkout, on the host itself or on any computer that reaches
it. On the host, let it in and ask for a report, then run something in a VM, here in `web`:

```
sudo ./setup $USER "$(tests/bin/client key)"
tests/bin/client localhost report                # until Ctrl+C
tests/bin/client localhost run web 'echo hello'
```

If both answer, the host works, and what is left is Horda's.

See for yourself that nothing else gets through: a request that is none of the five, such as a shell
command, is refused.

```
tests/bin/client localhost 'cat /etc/passwd'
```

From another computer, `tests/bin/client key` prints the key to give to the setup on the host, and the
host's name goes in the place of `localhost`.

With `-q` it stands in for ssh, so that other programs reach a VM through the host, here the host
`tower`:

```
ssh -o ProxyCommand='tests/bin/client -q tower port web 22' web
sftp -D 'tests/bin/client -q tower run web /usr/libexec/openssh/sftp-server'
```

`tests/bin/client` alone shows all that it can do. Its key lets it in for good: once you are done with
it, [shut it out](administer.md#shut-a-client-out).

## 4. Let Horda in

[Install Horda](https://mvysny.github.io/horda/install/) on the client machine, the one you sit at,
which may be the host itself. Then [add the host](https://mvysny.github.io/horda/hosts/#add-a-host)
there. Horda shows its public key in a command to run on the host, in the checkout, with the key in the
place of `KEY`:

```
sudo ./setup $USER 'KEY'
```

On a host that has the Gateway already, this only adds the key and leaves the settings and the other
keys alone. Then compare the fingerprint that Horda shows with the one that the setup prints.

What else Horda wants in each VM, such as code-server and tmux, is in its page
[VMs](https://mvysny.github.io/horda/vms/).
