# Decisions

Why the Gateway is the way it is and not otherwise — FAQ-shaped: each entry is a question and
its current answer. Rewrite the answer when it changes; delete the entry when nobody asks any
more. An entry is earned by what it would cost to reverse, or by research the next person would
otherwise redo (cited as its `R_`). Not an entry: a name, the testing library, the CI host, a
version bump — a comment at the site of the choice, or nothing; nothing about `design/` itself.
Cite by slug, `D_<slug>`, never by position; `grep '^## D_' design/decisions.md` is the index. An
entry is as long as its question needs: every road not taken keeps all of its losing reasons. When
you have written an entry, re-read it against the one above for consistency, and open the doc
comments it touches and delete what they already say.

---

## D_script_of_sshd — Why a script that sshd runs, rather than a daemon, or a login of the user's own?

Horda used to log in to a host as its user, who may do anything there, and it sends commands such as
`rm -rf` to VMs. The threat is above all its own bugs, more than a Horda that a page or a terminal
took over: sent to the host by mistake, the Gateway refuses it. Why not a daemon over HTTPS: it would
do the same five things, but the login, the certificates, the terminals and many streams at once
would be ours to write, on the network and with a right as good as root's, and sshd has them all. It
would be worth it for a Client in a plain browser or on a phone. Why not Cockpit: a login there is a
whole session, with a terminal and files, so it holds nothing back. Why not a Gateway that only
connects, with the Client's own login to each VM inside: it holds the Client to a few commands just
as well, but leaves a key of every computer in every VM. As it is, a VM accepts one key, its host's,
and a new computer is one line on each host. The host may read the traffic to its VMs, as it has their
disks and memory anyway.

## D_forced_user — Why a user of its own that sshd ties down, rather than `command=` before a key?

`Match User horda` with a `ForceCommand` holds the account, so whichever key gets in, the Gateway is
what runs. With `command=` before one key of the user's own `authorized_keys`, one wrong option of
ssh's would offer another key and get a shell, and nobody would notice. The script, its config,
sshd's file and the list of keys are root's, so `horda` can't change them. `horda` has to be in the
group `libvirt`, so the script is the wall; an account of its own keeps smaller mistakes away from
the user's files and from `sudo`. `setup` writes sshd's file before it makes the user, who so never
exists without it, and asks `sshd -T` whether the file holds, as another file of sshd's may come
first. It asks again once there is the user, as sshd passes over a `Match Group` for a user it doesn't
know. If the file doesn't hold the first time, `setup` stops before it reloads sshd, and leaves the file, which on an update
ties a user who is there already. That file also turns off sshd's other sources of keys, a command or a
certificate authority of the host's, so the list is all there is. `setup` leaves alone a user `horda`
who is somebody else's, since tying down that account would lock somebody out.

## D_simple_setup — Why a `setup` that does so little, rather than one that says each step, repairs and undoes?

It runs as root, so whoever installs the Gateway has to read it as well, and will only if it is short (the
owner's call, 2026-12-27). The one before was 193 lines. As it undid a failed update, it took away the file
that ties `horda`, who is there already and as good as root; and as root it read a file in the home of
`horda`. Now root leaves that home alone, and there is no undo.

The price: where sshd refuses `sshd.conf`, the admin has to take the file away by hand, and sshd may not
start again before; and `AllowUsers`, which keeps `horda` out, is only in `docs/setup.md`. Why is there still a
check of so much: each is for something that would otherwise let somebody past the Gateway, lock somebody
out, or only show later, as a Client that is refused.

## D_one_user — Why does a key open all of a host's VMs rather than only some of them?

A host is one user's, with all its VMs, and so is every computer whose key it takes (the owner's call,
2026-12-24). Rights would hold that user back from what is theirs. Why not for the day a laptop or a
phone is lost: a phone is encrypted and can be erased from afar, a laptop's disk is the user's to
encrypt, and its line taken out of the list ends the key; a user who minds none of that isn't saved
by rights either. Why not against a bad Client, which would then lose only the VMs that its key opens:
that is a gain, but the list would have to say which key opens what, and the script, which is as good
as root, would have to read and check it at each request. The host is safe without it, and the user
picks the Clients.

The price is that one bad Client has all the VMs. A host that several people share isn't what the
Gateway is for (the owner's call, same day), so rights would be worth it only for a Client that the
user trusts less than the others.

## D_system_vms — Why the VMs of the system's libvirt rather than ones that `horda` or the user owns?

libvirt also runs VMs for a single user, in a *session* of that user's. If the VMs were `horda`'s own,
it could leave the group `libvirt`, and a hole in the script would cost the VMs but not the host. That
is tempting, and not for today (the owner's call, 2026-12-25):

- **No network that the Gateway takes.** A session has no filters (`R_libvirt_session`), so
  `D_clean_network` would need another answer, such as a port of the host's for each VM's sshd, or
  vsock.
- **The user's VMs would be out of the user's reach.** Only `horda` may connect to its session, so the
  user's virt-manager wouldn't list them, and to make, change or snapshot one is to work as `horda`. A
  screen can be had over SPICE or VNC on the host's localhost, but probably without the GPU, and it is
  wanted most where a desktop app is developed.
- **QEMU would run as `horda`,** so a VM that breaks out of it has the key to all the others. The
  system's libvirt runs it as a user of its own.
- **Each host would have to move its VMs,** and to keep the session of a user up who never logs in.

Why not the user's own session: the Gateway would have to run as the user, or become them by `sudo`,
and the script would then stand before the user's files and their `sudo`, which `D_forced_user` keeps
away from it.

The same gain may be had with the VMs where they are, by having libvirt allow `horda` only what the
Gateway asks for: `design/ideas/limit-horda-with-polkit.md`, tried on Fedora but not adopted yet.

## D_authorize_vms — Why does the admin's own login put the host's key into the VMs, and why apart from `setup`?

By hand it is one edit for each VM, and again for each new one. Something has to get into a VM first,
and the admin's own ssh does already; a host whose admin has no such login has nothing to stand on.
Why not in `setup`: that is root, who has neither the admin's keys nor their agent, and it is needed
again for each new VM, when nothing else is to be set up. Why not in the Gateway: it would be more in
the one file that is as good as root, and a Client could ask for it. Why not `ssh-copy-id`: it goes
where the admin's ssh finds the name, not where the Gateway goes, and can't take the key out again.

The check is the installed Gateway's own login, so it also finds a network that isn't clean or a wrong
login in the settings. It ends the connections that are up first, as those outlive the key, and forgets
a refused login, for which the Gateway still answers a moment after the key is there
(`D_shared_connections`).

A VM whose sshd takes passwords is named and not refused: the Gateway never uses one, so such a VM is
as safe with it as without. How sshd is asked for that costs no refused login (`R_sshd_logins`).

## D_clean_network — Why look at the network's filters at each request, rather than check a VM's key?

On libvirt's default network any VM with root can take another's address and answer there
(`R_libvirt_spoofing`). Checking the VM's key would catch that, but it costs an acceptance per VM and
another after each reinstall, which nobody compares with the VM's own screen. So the Gateway takes
only a VM on a bridge whose every port has `clean-traffic` with an `IP`, where no other port has the
VM's, and it dials that `IP`, never the lease, which another VM may have asked for. There only the VM
can answer, and its key needn't be checked. The ports change only by what the host's admin does, never
by what a VM does, so a check at each request holds. Why also for a connection that is up: beyond
the VM's own limit of sessions, ssh connects once more by itself.

A VM elsewhere, as on a bridge to the LAN, is refused. The admin may allow it in the config, for the
host, as they know the network; a Client isn't asked, since each would have to know it otherwise.

## D_shared_connections — Why share connections to a VM, 8 commands on each, and what keeps one VM from holding everything up?

A login for each terminal is slow, and a VM's sshd drops some beyond ten at once: of 25 terminals
opened at once, 20 came up. Sharing, all 25 did, and faster. ssh's own master is enough, so no
service of ours is needed: it outlives the request that made it, and ends when idle. sshd takes ten
sessions on a connection, so eight `run`s share one, and the next makes another. A place is a lock on
a file that the request holds, so it is free again however the request ends.

- **One request connects under a lock, the others wait.** With `ControlMaster=auto`, 20 first
  requests at once got in each other's way, and some failed.
- **Those who waited share its failure.** Each trying again, the last of ten to a VM that is
  unreachable waited 42 s for an answer that the first had after 5 s.
- **A refused login is answered for 6 s, without another.** The VM's sshd shuts the host out after a few
  in a row (`R_sshd_logins`), the admin's own ssh too, just as they put the key there, and then ssh no
  longer says that the key is missing. A single terminal of Horda's tries again after 0, 1, 2 and 5 s.
  Why here and not in the Clients: sshd counts by address, so the tries of all tabs and all client
  machines add up, and only the Gateway sees them all. A failure that sshd doesn't count, as where
  nothing listens yet, isn't kept: a VM that boots gets in at once.
- **One login to a VM at a time, for all its connections.** With a pause for each connection, nine
  commands that came again every second logged in twice per pause, and were shut out after 22 s. So
  the connections of a burst come up one after another, four for 25 terminals. A connection that is up
  doesn't wait for that: it has a lock of its own.
- **A login has 15 s, and a Client that hangs up ends its wait.** ssh's `ConnectTimeout` ends before
  the login itself, so a VM that stalled there kept each request for ever, also those whose Client
  had gone.
- **A connection serves only the login and the address that it was made for.** Else a changed config
  wouldn't count for as long as anybody used the old one.
- **A socket left behind is taken away first** (`R_ssh_master`). Else each later request logged in
  anew, on a connection that nothing ever ended.
- **When a Client hangs up on a command, its connection takes no more.** What it left running counts
  against the VM's ten sessions until it ends, and once they are used up, every request logs in alone
  and ssh complains among the command's own errors. The next request costs one login instead.

sshd asks each Client every 15 s whether it is still there. Without that, a computer that was
suspended or lost its network kept its commands and their places for hours.

## D_virsh — Why `virsh`, in as few calls as can be, rather than libvirt's binding for Python?

`virsh` is on every host with libvirt, and the binding is one more package, compiled, in a program
that is meant to be read. Each start of `virsh` takes longer than what it asks for, some 50 ms, so
one call has several commands, with an `echo` between them that names what comes next. It is parsed in
the locale C, as `virsh` translates its words. The Client never gets that output, so its wording may
change without the Client.
