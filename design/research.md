# Research — what the Gateway stands on: OpenSSH, libvirt and `virsh`, Tailscale

What the things we don't own actually do. About *them*, never us: a sentence starting "we chose"
is a `D_`. `## R_<slug> — <title>`, one claim per bullet, one provenance marker per claim —
**[docs]**, **[src]**, **[verified <date>, <version>]**, **[unverified]** (a hypothesis; a design
built on it says so). Cite by slug, `R_<slug>`, never by position; `grep '^## R_' design/research.md`
is the index. When you have written an entry, re-read it against the one above for consistency; a
marker already says where a claim came from, so the prose doesn't repeat it.

---

## R_ssh_master — What do an ssh master and its clients do when something goes wrong?

- A master started with `-M -S` where a socket was left behind connects all the same, but listens nowhere; with `-f -N` it then runs until it is killed, whatever `ControlPersist` says. **[verified 2026-12-23, OpenSSH 10.5p1]**
- A client that finds such a socket connects by itself, and prints `Control socket connect(…): Connection refused`, also with `LogLevel=ERROR`. **[verified 2026-12-23, same]**
- A client given `ControlMaster=no` and a socket that isn't there connects by itself, and says nothing. **[verified 2026-12-15, OpenSSH 10.2p1]**
- `ConnectTimeout` covers the connection and the server's greeting, not the login: a VM whose PAM slept for 35 s held ssh that long with `ConnectTimeout=5`. **[verified 2026-12-23, OpenSSH 10.5p1]**
- `ssh -O stop` takes the socket away and lets what runs on the connection go on; the master ends with the last of it. **[verified 2026-12-23, same, for the first half; docs, ssh(1)]**
- `ssh -O check` waits for a master that is stuck as long as `ConnectTimeout` says, then logs in by itself and has that login's status, 0 also. With `ProxyCommand=false` it fails instead. **[verified 2026-12-23, OpenSSH 10.2p1]**
- With `ServerAliveInterval`, ssh ends once 3 of its messages in a row got no answer, unless `ServerAliveCountMax` says otherwise. **[docs, ssh_config(5)]**
- A master that `-f` put into the background outlives the login that started it, on Fedora 45. **[verified 2026-12-23, OpenSSH 10.5p1]** With `KillUserProcesses=yes`, systemd ends all processes of a login's session with it; the default is `no`. **[docs, logind.conf(5)]** That this ends the master too is **[unverified]**.
- What comes after `--` and the host is the command, also where it starts with `-o`. **[verified 2026-12-23, same]**
- The reason that a server gives as it disconnects, before any login, is in ssh's own error, also with `LogLevel=ERROR`: `Received disconnect from … port 22:2: <the server's words>`. A control character in it is printed as `\033`. **[verified 2026-12-24, OpenSSH 10.2p1]**

## R_sshd_logins — How many sessions and logins does sshd take, and what does it do after a refused one?

- `MaxSessions 10` and `MaxStartups 10:30:100` are the defaults of Fedora 45 and Ubuntu 26.04. **[verified 2026-12-15, OpenSSH 10.5p1 and 10.2p1]**
- A session without a terminal counts until its command ends, also after the client hung up: after 12 silent commands whose clients were gone, each new session got `Session open refused by peer`. **[verified 2026-12-23, OpenSSH 10.5p1 and 10.2p1]**
- A forwarded port is no session, and doesn't count. **[docs, sshd_config(5)]**
- After refused logins sshd shuts out the address they came from for a while (`PerSourcePenalties`), other users' logins from there too. **[verified 2026-12-15, OpenSSH 10.2p1]**
- Each refused login, for an unknown key or by `/run/nologin`, adds 5 s to what is left of the address's penalty, and from 15 s on it is shut out: at one try a second the fourth refusal did that, for 16 to 17 s; at one every 3 s the seventh; at one every 5, 6, 8, 10 or 12 s none did within 65 s. Tries during a shut-out don't prolong it. **[verified 2026-12-30, Ubuntu 26.04, OpenSSH 10.2p1]**
- With `LogLevel=ERROR`, ssh says nothing where `/run/nologin` refuses the login, as while a VM boots. During a shut-out it says `kex_exchange_identification: read: Connection reset by peer`, or nothing. **[verified 2026-12-30, same]**
- A client that stops without closing its connection stays logged in, with what it runs, as `ClientAliveInterval` is 0 by default. With 15 and a `ClientAliveCountMax` of 4 it was gone within 90 s. **[verified 2026-12-23, OpenSSH 10.5p1]**

## R_sshd_config — How do sshd's files apply, and how do Fedora and Ubuntu start it?

- `sshd -T -C user=…` prints what holds for a user, also one who doesn't exist yet. OpenSSH 10.5 prints the keywords as its manual has them, 10.2 in lower case. **[verified 2026-12-23, OpenSSH 10.5p1 and 10.2p1]**
- For a user who doesn't exist yet, `sshd -T` passes over each `Match Group`, and for any user it tells only what holds for the address that it is asked about. **[verified 2026-12-27, Fedora 45]**
- `userdel` refuses with status 8 while a process of the user runs, also one that `pkill` has just asked to end. In a container without `CAP_SYS_PTRACE` it doesn't see the process, and removes the user. **[verified 2026-12-27, Fedora 45 and Ubuntu 26.04]**
- With `DisableForwarding yes`, `-W`, `-L` to a port or a unix socket, `-D`, `-R` and `-w` all fail, also on a shared connection; `ForceCommand` takes SFTP's place too. **[verified 2026-12-23, OpenSSH 10.5p1]**
- Ubuntu starts sshd at the first connection, by `ssh.socket`. Before that `/run/sshd` isn't there, and `sshd -t` fails with `Missing privilege separation directory`. **[verified 2026-12-23, Ubuntu 26.04]**

- `AuthorizedKeysCommand none` and `TrustedUserCAKeys none` in a `Match` block hold against others set for the whole host. **[verified 2026-12-23, OpenSSH 10.2p1]**

## R_long_request — How long may the command be that a client sends to sshd?

- sshd passes it on in `SSH_ORIGINAL_COMMAND`, and Linux starts no program with a variable over 128 KB: a `run` with a command of 130,900 bytes got through, and one of 131,100 ended with the login shell's `Argument list too long` and a status of 1. **[verified 2026-12-23, OpenSSH 10.2p1, with fish as the shell]**

## R_tailscale_ssh — What does Tailscale's own ssh server do to sshd?

- Where it is on, it takes port 22 of the Tailscale address, and neither sshd's files nor its lists of keys count there. **[docs, tailscale.com/docs/features/tailscale-ssh, 2026-12-23]**

## R_libvirt_spoofing — Can a VM take another VM's address on libvirt's network, and what does `clean-traffic` stop?

Horda's `design/research.md` has the whole of it, under the same slug.

- On the network `default` without a filter, a VM that takes another's address gets the host's ssh: four of five logins landed on it. With `clean-traffic` and an `IP` it got none. **[verified 2026-12-23, libvirt 12.6.0, Fedora 45]**
- Without an `IP`, the filter takes the first address that the VM sends from, another VM's too. **[verified 2026-12-15, libvirt 12.0.0]**
- libvirt takes the same `IP` on two ports, and then either VM may use it. **[verified 2026-12-15, same]**
- `clean-traffic` doesn't look inside a DHCP request, so a VM can get a lease under another's MAC. **[unverified]**
- A neighbour that starts or stops is no moment without a filter: 78 requests to a VM, while the other was destroyed and started three times, all found the network clean. **[verified 2026-12-23, libvirt 12.6.0]**

## R_libvirt_session — What does a user's own libvirt session lack?

- Only the system's libvirt has virtual networks and network filters. **[docs, libvirt.org/daemons.html, 2026-12-25]** `virsh -c qemu:///session nwfilter-list` fails. **[verified 2026-12-25, libvirt 12.6.0, Fedora 45]**
- Nobody but the user whose session it is may connect to it. **[docs, same page]**

## R_libvirt_acl — What does libvirt ask polkit with `access_drivers = [ "polkit" ]`, and in whose name?

- At each call it asks for `org.libvirt.api.<object>.<permission>`. Without a rule, reading is allowed, and all else denied. **[docs, libvirt.org/aclpolkit.html, 2026-12-25]** Reading a VM's passwords (`domain.read-secure`) is denied too. **[verified 2026-12-25, libvirt 12.6.0's `org.libvirt.api.policy`]**
- Each daemon has the setting in its own file, and without it checks nothing once a user is connected. **[src, libvirt 12.6.0, `libvirtd.conf.in`, `daemonSetupAccessManager`]**
- `virDomainCreate` needs `domain.start`, `virDomainShutdown` `domain.init-control`, which allows a reboot too. To define a VM takes `domain.write` and `domain.save`; QEMU's monitor `domain.write`. **[src, same, `remote_protocol.x`, `qemu_protocol.x`]**
- As a VM starts, `virtqemud` makes its network port and its filter's binding in the name of the caller, who needs `network-port.create` and `nwfilter-binding.create`. **[src, same, `virGetConnectGeneric`, `networkPortCreateXML`, `nwfilterBindingCreateXML`]** A caller without the `delete` of both leaves them behind where the start fails. **[verified 2026-12-25, libvirt 12.6.0, Fedora 45]**
- A caller with `connect.write` may take on another identity (`virConnectSetIdentity`). **[src, same, `remoteDispatchConnectSetIdentity`]** Without it, each daemon refuses. **[verified 2026-12-25, same]**

## R_virsh — What does `virsh` print, and what does it take?

- One `virsh` runs several commands, `'one; two'`, goes on after one that fails and has the status of the last. **[verified 2026-12-23, libvirt 12.6.0]**
- `virsh shutdown` of a VM with a guest agent waits up to 60 s for the VM to say that it shuts down. **[src, libvirt 12.0.0, `qemuAgentShutdown`]**
- libvirt goes on with a start whose `virsh` was killed. **[unverified]**
- With `-q`, its own `echo` ends no line. **[verified 2026-12-23, same]**
- A VM that is off has no port on the bridge. **[verified 2026-12-23, same]**
