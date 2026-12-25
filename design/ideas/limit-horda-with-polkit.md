# Limit `horda` within libvirt, so that it is no longer as good as root

A draft: nothing here was tried yet, and `setup` and `horda-gateway` don't know of it. What libvirt
does is read from its source, 12.6.0, and is in `design/research.md`, `R_libvirt_acl`.

## The problem

`horda` is in the group `libvirt`. Whoever gets past the script may define a VM that has the box's
disk, or make a storage pool of `/etc` and write there. So a hole in the script costs the box.

## The proposal

libvirt can ask polkit at each call whether this user may do this. `horda` gets what the five
requests need and nothing else. The VMs, virt-manager and `clean-traffic` stay as they are, and
`horda-gateway` needs no change.

What a hole would cost then: still all the VMs, as `horda` has the key to them, may start and shut
them down, and may take a filter off a VM's port. No longer the box.

What each request needs:

| Request | Permission | By default |
|---|---|---|
| `report`, and the look at the network before a `run` or a `port` | `getattr`, `read` and `search-*` of VMs, networks and filter bindings | allowed |
| `start` | `domain.start` | denied |
| `start`, as libvirt makes the VM's port and filter in the caller's name | `network-port.create`, `nwfilter-binding.create` | denied |
| a `start` that fails, to take both away again | `network-port.delete`, `nwfilter-binding.delete` | denied |
| `shutdown` | `domain.init-control`, which also allows a reboot | denied |

Without the two `delete`s, a failed start would leave a filter behind that has the VM's IP, and the
Gateway would then find the VM's network not clean, as "another port" has its address.

**Never give `horda` `connect.write`:** with it a caller may say that it is somebody else, root too.
Nor `domain.write`: it covers QEMU's monitor, and with `domain.start` or `domain.save` a VM of the
caller's own making.

### The rule: `/etc/polkit-1/rules.d/40-horda-gateway.rules`

```js
// Written for Horda's Gateway. Counts only where libvirt's daemons have access_drivers = [ "polkit" ].
// Then libvirt asks at each call, and denies all but reading to whoever no rule allows more.
polkit.addRule(function(action, subject) {
    var api = "org.libvirt.api.";
    if (action.id.indexOf(api) !== 0) {
        return polkit.Result.NOT_HANDLED;
    }
    var what = action.id.substring(api.length);
    if (subject.user === "horda") {
        switch (what) {
        case "domain.start":
        case "domain.init-control":
        // libvirt makes a VM's port as it starts, in the name of the one who starts it.
        case "network-port.create":
        case "network-port.delete":
            return polkit.Result.YES;
        // The same for the port's filter; only a VM's port, never the box's own NIC.
        case "nwfilter-binding.create":
        case "nwfilter-binding.delete":
            return /^vnet[0-9]+$/.test(action.lookup("nwfilter_binding_portdev"))
                ? polkit.Result.YES : polkit.Result.NO;
        }
        // Reading is as libvirt has it, which keeps passwords back; the rest is denied, whatever a
        // later rule says.
        return /\.(getattr|read|search-[a-z-]+)$/.test(what)
            ? polkit.Result.NOT_HANDLED : polkit.Result.NO;
    }
    // Everybody else in the group may do what they could before.
    return subject.isInGroup("libvirt") ? polkit.Result.YES : polkit.Result.NOT_HANDLED;
});
```

`horda` stays in the group `libvirt`, which lets it connect. A VM whose port has a name of the
admin's own (`<target dev='…'/>`) and a filter can't be started by `horda`; the name would have to go
into the rule.

### The setting: `access_drivers = [ "polkit" ]`

**In every daemon of libvirt's that `horda` can connect to, not only in `virtqemud`:** the group opens
the sockets of all of them, and `virtstoraged` alone is enough to write a file as root. On Fedora that
is a file for each daemon, on a box with the one `libvirtd` its `libvirtd.conf`. As root, with the
rule in place first, or the admin is shut out as well:

```sh
for each in libvirt virtqemu virtnetwork virtnwfilter virtstorage virtnodedev virtsecret \
        virtinterface virtproxy; do
    conf=/etc/libvirt/${each}d.conf
    [ -e "$conf" ] || continue
    if grep -q '^ *access_drivers' "$conf"; then echo "look at $conf by hand" >&2; continue; fi
    printf '\n# For Horda'\''s Gateway\naccess_drivers = [ "polkit" ]\n' >> "$conf"
    systemctl try-restart "${each}d.service"
done
```

To undo it: take the lines out again, restart the daemons, then remove the rule.

## How to try it

On a throwaway box only, see "A box to break" in `design/testing.md`; on Fedora, and once more on
Ubuntu. It needs two VMs with `clean-traffic` and an `IP`, `web` and `phone`, and the Gateway set up.
`as_horda` below is:

```sh
as_horda() { sudo -u horda env LC_ALL=C virsh "$@"; }
```

1. **Before the change, see that `horda` is as good as root.** Each line of step 3 has to succeed or
   to fail for another reason than access: one that is denied already shows nothing later. They do
   harm, so reset the box after this step.
2. **Put in the rule, then the setting,** and look at the journal of polkit and the daemons for errors:
   `journalctl -b -u polkit -u 'virt*' -u libvirtd`.
3. **What `horda` may no longer do.** Each says `access denied`:

   ```sh
   virsh -c qemu:///system dumpxml web | sudo tee /tmp/web.xml >/dev/null
   as_horda -c qemu:///system define /tmp/web.xml
   as_horda -c qemu:///system 'qemu-monitor-command web --hmp info status'
   as_horda -c qemu:///system 'dumpxml web --security-info'
   as_horda -c qemu:///system 'managedsave web'
   as_horda -c qemu:///system 'destroy web'
   as_horda -c storage:///system 'pool-create-as try dir --target /etc'
   as_horda -c network:///system 'net-destroy default'
   as_horda -c nwfilter:///system 'nwfilter-undefine clean-traffic'
   as_horda -c secret:///system 'secret-list'      # allowed: it only reads
   # The same by the old socket, which virtproxyd passes on:
   as_horda -c 'qemu:///system?socket=/run/libvirt/libvirt-sock' define /tmp/web.xml
   ```

   For the daemons without a line here, `virtnodedevd` and `virtinterfaced`, look that the setting
   is in their file.
4. **What the Gateway still does,** with `tests/bin/client`: a `report` that has both VMs, their
   states and `cpu_time` and an empty `problem`; `shutdown` and `start` of each; a `run` with and
   without a terminal; a `port`. `./authorize-vms --check` finds nothing wrong.
5. **The network is still looked at:** `virsh nwfilter-binding-delete` on `phone`'s port, as root; a
   `run` in `web` names `phone`. This shows that `horda` still sees the bindings.
6. **A start that fails leaves nothing behind.** Move a disk of `web` away, `start` it, and compare
   `virsh nwfilter-binding-list` and `virsh net-port-list default` with before. Put the disk back;
   `start` and `run` work. Once more with a start that fails late, after the port is made, as with a
   disk image that isn't one.
7. **Other kinds of start and shutdown:** a VM that was saved (`managedsave`, as root); one with a
   guest agent, whose shutdown mustn't need `domain.write`; one with a disk in a storage pool.
8. **Everybody else is as before:** the admin, in the group `libvirt`, makes, edits, snapshots and
   deletes a VM in virt-manager and opens its screen, without a password.
9. **What it costs:** `report` asks for each VM several times, every two seconds, and each time polkit
   runs the rules. Compare the time of one report and the CPU of `polkitd` with and without, with ten
   VMs and three Clients.
10. **It lasts:** steps 3 and 4 again after a reboot, and after an update of libvirt.

## Open questions

- `Q_fails_open`: a daemon without the setting, as after an update that brings a new file or a new
  daemon, makes `horda` as good as root again, and nothing says so. Should `setup` try a denied call
  as `horda` at the end, as it asks sshd about its file? Should the admin have a command for later?
- `Q_whose_config`: may `setup` change libvirt's own files, or does it print what to do? So far it
  writes only files of its own.
- `Q_optional`: for every box, or only where the admin wants it? If optional, all docs still have to
  say "as good as root".
- `Q_speed`: what step 9 finds may rule it out, or ask for a slower `report`.

## If it is adopted

`setup` writes the rule and the setting; "as good as root" changes in the README, in `AGENTS.md`'s
invariants, in "What may be lost, and to whom" and in the head of `horda-gateway`; steps 3 to 7 go to
`design/testing.md`; and there is a decision on why polkit.
