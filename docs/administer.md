---
title: Administer
nav_order: 3
---

# Administer the Gateway

The list of Clients and the settings are two files on the host, which only root can change. They are
read at each login and each request, so there is nothing to reload.

## Let in a new VM

Run `./authorize-vms` again, see [Let the Gateway into the VMs](setup.md#2-let-the-gateway-into-the-vms).

## Let in one more Client

Put its public key into `/etc/ssh/horda_authorized_keys`, on a line of its own, and look at the list:

```
sudoedit /etc/ssh/horda_authorized_keys
ssh-keygen -l -f /etc/ssh/horda_authorized_keys
```

The second command shows each Client's fingerprint and the comment after its key. A key that isn't in
its list has a typo, and lets nobody in.

## Shut a Client out

Delete its line from the same file. A Client that is connected stays so, until you end the
connections:

```
sudoedit /etc/ssh/horda_authorized_keys
sudo pkill -u horda
```

The second command ends the other Clients' connections too, but they can connect again at once. What
a Client has started in a VM may go on there.

## See what it did

Starts, shutdowns and refusals are in the journal: `journalctl -t horda-gateway`.

## Update it

In a newer checkout, read what changes, then run the setup again. It leaves the settings and the keys
alone.

```
diff /usr/local/bin/horda-gateway horda-gateway
sudo ./setup $USER
```

## Settings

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

## Remove it

First take the host's key out of the VMs, which have to run for that:

```
./authorize-vms --remove
```

Then the rest:

```
sudo rm /etc/ssh/horda_authorized_keys    # no Client can log in again
sudo pkill -u horda                       # ends all connections, also those to the VMs
sudo userdel --remove horda &&
    sudo rm /etc/ssh/sshd_config.d/10-horda-gateway.conf /etc/horda-gateway.toml /usr/local/bin/horda-gateway
sudo systemctl reload sshd                # ssh on Ubuntu
```

In this order, so that nobody can log in as a `horda` who isn't tied to the Gateway any more. If
`userdel` says that a process still uses `horda`, it left the user and the files there: go on from
`pkill` again.
