# Testing

What the tests can't show and how to try it on a real host. How one test or helper works is its doc
comment; what ssh or libvirt do in general is `research.md`'s. No slugs: cite a section by its
heading.

---

## What the gate covers

The tests run the real script against a real sshd on this computer, which stands for the VM.
`virsh` and `ip` are stand-ins. `tests/bin/client` asks through a second sshd, which stands for the
host's own. Of `setup` they have only the file that it writes for sshd, and what `sshd -T` makes of
it. So the gate has nothing of the rest of `setup`, SELinux, libvirt's words and filters, or a
neighbour that turns hostile: those take root and a host.

## A host to break

Never a computer of anybody's: the setup makes a user that is as good as root. `host.sh` of the
`libvirt-vms` skill, which is not in this repository, makes one: a Fedora with SELinux enforcing,
libvirt and two filtered VMs inside, `web` and `phone`. Its header has the rest.

```
host.sh create my-host                             # once, some 5 minutes
vm.sh reset my-host host                            # before each round
host.sh start my-host web; host.sh start my-host phone
tar -cf - horda-gateway setup authorize-vms | vm.sh ssh my-host 'tar -xf -'
vm.sh ssh my-host "sudo ./setup \$USER '$(tests/bin/client key)'"
vm.sh ssh my-host ./authorize-vms                  # the host has a login to its VMs already
tests/bin/client -p "$(host.sh port my-host)" localhost report
```

The client keeps the first key that a host answers with, by its name and port: for a host made anew,
give it an `XDG_STATE_HOME` of its own. An Ubuntu of `vm.sh`'s is enough for the setup there, with a
stand-in for `virsh`; `host.sh` makes none with VMs inside.

## What to try there after a change

- **The account:** a shell, another command, a second line, SFTP, `-W`, `-L` to a port and to
  `/run/libvirt/libvirt-sock`, `-R`, `-D`, `-w`: all refused. A command that starts with `-o` reaches
  the VM's shell.
- **The network:** `virsh nwfilter-binding-delete` on the neighbour's port; each request then names
  the neighbour, until the filter is back, which a restart of that VM does.
- **A VM out of reach:** `ip link set <its port> down`, then ten requests at once: all answered after
  some 5 s.
- **A VM that stalls at the login:** `account required pam_exec.so /usr/bin/sleep 35` in its
  `/etc/pam.d/sshd`, with something that takes it out again. A request ends after 15 s, and at once
  when the Client hangs up; look for processes of `horda` that stay.
- **A Client that is gone without a word:** `SIGSTOP` for the Client's ssh; within 90 s nothing of it
  is left on the host.
- **A connection that was killed:** `SIGKILL` for the ssh of `horda`; three more requests share one
  new connection and print nothing of ssh's.
- **`setup`,** on Ubuntu too, whose `sh` is dash: with only `ssh.socket` up, without a key, a
  second time with one and a third without, with an empty key, with an `AuthorizedKeysCommand` for
  the whole host, with a list whose last line has no end, with a login and a key of two lines, with a
  user `horda` of somebody else's. Also a first and a second time while another file of sshd's is broken,
  and while one that comes first has a `ForceCommand` for `horda`: `setup` stops, the first time without a
  file and a user, the second with the file as it was, and `sshd -T -C user=horda,host=h,addr=::1` has the
  Gateway once the other file is gone.
- **`authorize-vms`,** whose tests have a stand-in for sudo: at a terminal and without one, with a sudo
  that asks for a password, with a VM's login whose shell is fish, with `--remove` at the end. On
  Fedora, `ls -Z ~/.ssh` in the VM shows `ssh_home_t` after each.
- **SELinux:** `ausearch --input-logs -m avc -ts today` finds nothing. Without `--input-logs` it reads
  stdin, and waits for ever over ssh.
