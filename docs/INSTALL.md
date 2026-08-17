# Installing the LoxiLB Provider Driver for OpenStack Octavia

This guide is for **OpenStack operators** installing the `octavia-loxilb-driver`
package on an existing OpenStack cloud so that Octavia can create load balancers
backed by [LoxiLB](https://www.loxilb.io/).

> This is the authoritative end-to-end deployment guide. The root
> [README.md](../README.md) is an overview and quick-start summary, not the full
> operator procedure.

> The driver is a standard Octavia *provider driver*. You install it into the same
> Python environment Octavia runs in, register it in `octavia.conf`, run its
> database migrations, and start one extra service (the LoxiLB controller-worker).

---

## 1. Requirements

| Component | Requirement |
|-----------|-------------|
| OpenStack | 2025.1 (Epoxy) or 2025.2 (Flamingo) |
| Octavia | installed and working, with `octavia-lib >= 3.8.0` |
| Python | 3.10 – 3.12 (the same interpreter `octavia-api` runs on) |
| Services | Octavia API + driver-agent, Nova, Neutron, Keystone, Glance, a message queue (RabbitMQ), MySQL/MariaDB |
| LoxiLB | reachable LoxiLB REST endpoint(s) on `:11111` — either an **external** cluster you operate, or **driver-managed** LoxiLB VMs the driver boots via Nova |

Pick a **deployment topology** before you start:

- **`external`** (default) — you run a LoxiLB cluster yourself; the driver is a pure
  REST client to it. No Glance image or Nova VMs are needed.
- **`amphora_style`** — the driver boots and manages one LoxiLB Nova VM per load
  balancer (one for `SINGLE`, two for `ACTIVE_STANDBY`). Requires a LoxiLB VM image
  in Glance and Nova/Neutron credentials. The image is a public release asset of the
  official upstream LoxiLB repository
  ([`github.com/loxilb-io/loxilb/releases`](https://github.com/loxilb-io/loxilb/releases)),
  downloadable without a token — see [docs/LOXILB-VM-IMAGES.md](LOXILB-VM-IMAGES.md).

---

## 2. Install the package

Install into the **same Python environment that `octavia-api` and the
`octavia-driver-agent` run from** — *not* the system Python. If you install it
elsewhere, the `octavia.api.drivers` entry point is never discovered and `loxilb`
will not appear in `openstack loadbalancer provider list`.

Typical environments:

| Deployment | pip to use |
|------------|-----------|
| DevStack | `/opt/stack/data/venv/bin/pip` |
| Kolla-Ansible | the venv inside the `octavia_api` / `octavia_worker` containers (`/var/lib/kolla/venv/bin/pip`) |
| Package/venv install | the virtualenv Octavia was installed into |

Upgrade build tooling first (older `setuptools` cannot build modern wheels):

```bash
sudo <octavia-venv>/bin/pip install -U "setuptools>=64" wheel
```

**From PyPI:**

```bash
sudo <octavia-venv>/bin/pip install octavia-loxilb-driver
```

> **Version note.** This guide describes **1.1.0**, which is what
> `sudo <octavia-venv>/bin/pip install octavia-loxilb-driver` installs today. 1.1.0 is the
> floor: anything older predates the `octavia-loxilb-db-manage` console script and the
> database migrations in §3. Confirm with
> `<octavia-venv>/bin/pip show octavia-loxilb-driver`, and run
> `sudo <octavia-venv>/bin/pip install -U octavia-loxilb-driver` if it reports anything
> older.

**From a release wheel** (offline / pre-release):

```bash
# optionally verify the published sha256 first
sha256sum octavia_loxilb_driver-<version>-py3-none-any.whl
sudo <octavia-venv>/bin/pip install octavia_loxilb_driver-<version>-py3-none-any.whl
```

**Containerized control planes** (Kolla-Ansible, OpenStack-Helm, TripleO) must install
the package into **both** the API and worker containers, e.g. for Kolla:

```bash
sudo docker exec -u root octavia_api    /var/lib/kolla/venv/bin/pip install octavia-loxilb-driver
sudo docker exec -u root octavia_worker /var/lib/kolla/venv/bin/pip install octavia-loxilb-driver
```

Verify the install landed in the right place:

```bash
<octavia-venv>/bin/pip show octavia-loxilb-driver
<octavia-venv>/bin/python -c "from importlib.metadata import entry_points as e; \
  print([x.value for x in e(group='octavia.api.drivers') if x.name=='loxilb'])"
# -> ['octavia_loxilb_driver.driver.provider_driver:LoxiLBProviderDriver']
```

The package provides three console scripts:

| Command | Purpose |
|---------|---------|
| `octavia-loxilb-controller-worker` | the asynchronous controller-worker service (run via systemd) |
| `octavia-loxilb-db-manage` | apply the driver's database migrations |
| `octavia-loxilb-setup` | bootstrap/inspect the OpenStack resources the driver needs |

---

## 3. Apply the database migrations

The driver keeps a small amount of state (Octavia↔LoxiLB id mappings, locks) in the
Octavia database. Run its Alembic migrations to `head`:

```bash
sudo <octavia-venv>/bin/octavia-loxilb-db-manage \
  --config-file /etc/octavia/octavia.conf upgrade head
```

---

## 4. Configure `/etc/octavia/octavia.conf`

### 4a. Register the provider (all topologies)

```ini
[api_settings]
# add loxilb alongside whatever providers you already enable
enabled_provider_drivers = amphora:The Octavia Amphora driver.,loxilb:The LoxiLB provider driver.

# optional: make loxilb the default provider for new load balancers
# default_provider_driver = loxilb
```

### 4b. LoxiLB driver options — `[loxilb]`

All driver settings live in the `[loxilb]` group. The most important keys
(defaults shown; full list via `octavia-loxilb-setup` / source `common/config.py`):

```ini
[loxilb]
# --- LoxiLB REST API ---
# api_endpoints is comma-separated for a cluster
api_endpoints   = http://<loxilb-host>:11111
api_timeout     = 30
api_retries     = 3
api_use_ssl     = false
# api_version: pin only if your LoxiLB build needs it
# api_version   =

# --- LoxiLB API authentication ---
# none | password | token | tls
# ('password' is the basic-auth value; it pairs with loxilb_username/loxilb_password)
loxilb_auth_type = none
# loxilb_username / loxilb_password             for password (basic) auth
# api_token                                     for token auth
# tls_ca_cert_file / tls_client_cert_file / tls_client_key_file / tls_verify_cert  for tls

# --- topology / data path ---
# deployment_topology: external | amphora_style
deployment_topology = external
# default_topology: SINGLE | ACTIVE_STANDBY | ACTIVE_ACTIVE
default_topology    = SINGLE
# nat_mode: SNAT | DNAT | FULLNAT | ONEARM
nat_mode            = SNAT
# vip_mode: l2_aap | bgp
vip_mode            = l2_aap

# --- driver internals ---
rpc_topic               = loxilb_octavia
worker_threads          = 4
# id_mapping_storage_path is DEPRECATED - it is only the source path for the optional
# one-time JSON-to-database migration, never a runtime store. Leave it unset.
```

> **INI note:** oslo.config does **not** strip trailing `#` comments. Writing
> `nat_mode = SNAT  # SNAT | DNAT | ...` makes the value the literal string
> `SNAT  # SNAT | DNAT | ...`. Options with a fixed choice list
> (`deployment_topology`, `vip_mode`, `nat_mode`, `default_topology`,
> `loxilb_auth_type`) and typed options such as `api_use_ssl` then abort startup with
> `ConfigFileValueError`; free-form options such as `key_name` silently take the polluted
> value. Every comment above is on its own line for exactly this reason — keep it that way
> when you copy the block.

> The driver's Octavia/LoxiLB id mappings and locks live in its own tables in the Octavia
> database (§3), not in a file. `id_mapping_storage_path` is a deprecated migration
> *source* only - see `migrate_legacy_mappings` if you are upgrading from a release that
> predates those tables.

### 4c. External topology (`deployment_topology = external`)

Point the driver at your standing LoxiLB cluster and disable VM management:

```ini
[loxilb]
deployment_topology = external
use_mgmt_network    = false
api_endpoints       = http://10.0.0.11:11111,http://10.0.0.12:11111
default_topology    = SINGLE
```

With `use_mgmt_network = false` the driver uses only the static `api_endpoints`
pool and never tries to provision Nova VMs.

### 4d. Driver-managed topology (`deployment_topology = amphora_style`)

The driver boots LoxiLB VMs via Nova, so it needs a Glance image, a flavor, the
networks/security groups to attach, and credentials to call Nova/Neutron.

#### Prerequisites: resources must be visible to the driver identity

`amphora_style` boots the Nova VMs as the identity configured at the bottom of the block
below (`username` / `project_name` — `octavia` in the `service` project). Every resource
id you write into `[loxilb]` (`image_id`, `flavor_id`, `network_id`, `mgmt_network_id`,
`security_group_ids`) must therefore be resolvable **by that identity, in that project**.
Prepare the following before creating your first load balancer; otherwise it fails with a
403 or a "not found" naming a resource you can see perfectly well as admin.

**1. Give the identity a role in its project.** A service user often carries only the
`service` role, which is not enough to call Nova and Glance. As a cloud admin:

```bash
openstack role add --user octavia --project service member
```

Without it the controller-worker logs 403s such as
`Policy doesn't allow os_compute_api:servers:detail to be performed.` and
`You are not authorized to complete get_images action.`

**2. Make the Glance image visible to that project.** An image registered without
`--public` stays resolvable only by the project that registered it, and the driver
reports `No Image found for <image-name>`. Either register it with `--public` (see
[docs/LOXILB-VM-IMAGES.md](LOXILB-VM-IMAGES.md)), or share it explicitly:

```bash
openstack image add project <image-id> <service-project-id>
# then, as the driver identity, accept the shared image:
openstack image set --accept <image-id>
```

**3. Create the security group inside that project.** Neutron security groups cannot be
shared across projects, so a group created elsewhere yields
`Unable to find security_group with name or id '<sg-id>'`. Create it as the driver
identity (or, as admin, with `--project service`) and open the LoxiLB API port plus the
ports your VIPs will serve:

```bash
SG_ID=$(openstack security group create --project service loxilb-lb-sec-grp -f value -c id)
openstack security group rule create --project service --protocol tcp --dst-port 11111 "$SG_ID"
# one rule per listener port you will serve (80 matches the smoke test in §6):
openstack security group rule create --project service --protocol tcp --dst-port 80 "$SG_ID"
echo "$SG_ID"   # -> security_group_ids
```

DevStack's own `lb-mgmt-sec-grp` does **not** work here: it opens only 22 and 9443, not
11111.

**4. Pick a flavor that clears the image's minimums.** `flavor_id` needs at least 4 GB RAM
and 40 GB disk. Flavors are cloud-wide, so no per-project step is required; the stock
DevStack `m1.medium` (2 vCPU / 4096 MB / 40 GB) satisfies both:

```bash
openstack flavor show m1.medium -f value -c id
```

> **Networks.** In the verified DevStack run, `network_id` and `mgmt_network_id` pointing
> at networks owned by another project needed no extra step. Confirm both are visible to
> the driver identity before you start, but expect no action there.

```ini
[loxilb]
deployment_topology = amphora_style
# default_topology: SINGLE, or ACTIVE_STANDBY for an HA pair
default_topology    = SINGLE
use_mgmt_network    = true

# resources the driver boots VMs with
# image_id = the Glance id of the LoxiLB qcow2 you downloaded from the official
# upstream releases page and registered (`openstack image show <name> -f value -c id`).
image_id            = <glance-loxilb-image-id>
# flavor_id: >= 4 GB RAM / 40 GB disk
flavor_id           = <flavor-id>
network_id          = <tenant/data-network-id>
mgmt_network_id     = <mgmt-network-id>
security_group_ids  = <sg-id-allowing-11111-and-VIP-ports>
# key_name (optional, for VM debugging):
# key_name          = <nova-keypair>

# OpenStack identity the driver uses for Nova/Neutron/Glance calls
auth_url            = https://keystone.example.com:5000/v3
auth_type           = password
username            = octavia
password            = <octavia-service-password>
project_name        = service
user_domain_name    = Default
project_domain_name = Default
```

> The runtime currently reads the Nova/Neutron/Glance identity from `[loxilb]`.
> Supplying these keys only in `[service_auth]` is not sufficient for
> `amphora_style` VM provisioning. The LoxiLB VM image comes from the official
> upstream releases page, <https://github.com/loxilb-io/loxilb/releases> — a public,
> unauthenticated `curl` of `loxilb-<TAG>-ubuntu-22.04-amd64.qcow2` plus its
> `.sha256` (assets exist from `v0.9.8.7` onward). Full download + Glance
> registration recipe: [docs/LOXILB-VM-IMAGES.md](LOXILB-VM-IMAGES.md).

For `default_topology = ACTIVE_STANDBY`, the driver boots a 2-VM pair and peers
them with BFD; relevant tunables include `bfd_interval`, `bfd_retry`,
`auto_heal_enabled`, `auto_heal_bfd_timeout`, and `heartbeat_interval`.

### 4e. DevStack / OVN note for `amphora_style`

On co-located DevStack + OVN environments, `amphora_style` usually needs one
extra Nova configuration step before the booted LoxiLB VM exposes its API.
Without it, the VM can go `ACTIVE` in Nova while the load balancer remains
`PENDING_CREATE` and the controller-worker times out connecting to `:11111`.

Set the following in `/etc/nova/nova-cpu.conf` under `[DEFAULT]`:

```ini
[DEFAULT]
force_config_drive = True
disk_allocation_ratio = 4.0
```

Then restart nova-compute:

```bash
sudo systemctl restart devstack@n-cpu
```

`force_config_drive = True` is the critical OVN setting because it forces the
config-drive metadata path for the LoxiLB VM. `disk_allocation_ratio = 4.0` is a
practical single-host DevStack tuning for thin-provisioned local hypervisors when
multiple driver-managed VMs are scheduled; it is not a universal production
recommendation.

---

## 5. Start the controller-worker and reload Octavia

Long-running work (VM provisioning, multi-step LoxiLB configuration) runs in a
separate `octavia-loxilb-controller-worker` process. A systemd unit ships with the
package at `octavia_loxilb_driver/install/octavia-loxilb-controller-worker.service`.

```bash
# the unit ships inside the installed package - resolve its path with the Octavia venv
UNIT=$(<octavia-venv>/bin/python -c "import octavia_loxilb_driver, os; \
  print(os.path.join(os.path.dirname(octavia_loxilb_driver.__file__), \
  'install/octavia-loxilb-controller-worker.service'))")

# install the unit (adjust User=/ExecStart= to your venv - see the drop-in below)
sudo cp "$UNIT" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now octavia-loxilb-controller-worker.service

# reload octavia-api so it discovers the new provider entry point
sudo systemctl restart devstack@o-api          # DevStack
# Kolla: docker restart octavia_api octavia_driver_agent
```

The unit runs as the `octavia` user and reads `/etc/octavia/octavia.conf`. It binds
an `oslo.messaging` RPC server on the `loxilb_octavia` topic (your message queue
must be reachable).

### DevStack override for the controller-worker unit

The shipped unit is production-oriented: it runs as `octavia` and expects the
console script in `/usr/local/bin`. On DevStack, the service user is usually the
login user and the console script lives in `/opt/stack/data/venv/bin`, so create a
drop-in override:

```bash
sudo mkdir -p /etc/systemd/system/octavia-loxilb-controller-worker.service.d
sudo tee /etc/systemd/system/octavia-loxilb-controller-worker.service.d/devstack.conf >/dev/null <<'EOF'
[Service]
User=<devstack-user>
Group=<devstack-user>
ExecStart=
ExecStart=/opt/stack/data/venv/bin/octavia-loxilb-controller-worker --config-file=/etc/octavia/octavia.conf
EOF

sudo systemctl daemon-reload
sudo systemctl restart octavia-loxilb-controller-worker.service
```

If you skip this on DevStack, the unit may be `enabled` but still fail to launch
the actual worker process with the right user and binary path.

---

## 6. Verify readiness and run a smoke test

Start with readiness checks before creating any load balancer resources:

```bash
source <your-openrc>

# loxilb appears as a provider
openstack loadbalancer provider list
# +---------+-----------------------------+
# | name    | description                 |
# | amphora | The Octavia Amphora driver. |
# | loxilb  | The LoxiLB provider driver. |
# +---------+-----------------------------+

# the controller-worker is running
systemctl is-active octavia-loxilb-controller-worker.service   # -> active

# the RPC queue is bound by at least one consumer
sudo rabbitmqctl list_queues name consumers | grep '^loxilb_octavia[[:space:]]'
```

If you deploy `amphora_style`, also confirm the configured image is active and the
controller host can route to the management network used for the LoxiLB VM API.
On DevStack + OVN, if the LoxiLB VM reaches `ACTIVE` but the load balancer stays
`PENDING_CREATE`, verify `force_config_drive = True` in `/etc/nova/nova-cpu.conf`
and confirm the controller-worker can reach the management-network IP on TCP 11111.

Create a minimal provider smoke load balancer on the LoxiLB provider:

```bash
LB_ID="$(openstack loadbalancer create \
  --provider loxilb --vip-subnet-id <subnet> --name lb-loxilb --wait -f value -c id)"

openstack loadbalancer show "$LB_ID"      # provisioning_status should be ACTIVE
```

For a fuller CRUD smoke, add a listener, pool, member, and optional health monitor.
Use a real backend IP if you want datapath validation as well as control-plane CRUD.

Every mutating command uses `--wait`: Octavia locks the whole load-balancer tree while a
provisioning operation is in flight, so a command issued before the previous one settles
fails with HTTP 409 `Load Balancer ... is immutable and cannot be updated`. In
`amphora_style` the first create boots a Nova VM, so it can take minutes.

```bash
openstack loadbalancer listener create \
  --protocol TCP --protocol-port 80 --name l1 --wait "$LB_ID"

POOL_ID="$(openstack loadbalancer pool create \
  --listener l1 --protocol TCP --lb-algorithm ROUND_ROBIN --name p1 --wait -f value -c id)"

openstack loadbalancer member create \
  --address <backend-ip> --protocol-port 80 --subnet-id <member-subnet> --wait "$POOL_ID"

openstack loadbalancer healthmonitor create \
  --type TCP --delay 5 --timeout 3 --max-retries 3 --name hm1 --wait "$POOL_ID"
```

Topology-specific expectations:

- `external`: no driver-managed Nova VMs should be created while the LB exists.
- `amphora_style`: LB creation should result in one LoxiLB VM for `SINGLE` or two
  LoxiLB VMs for `ACTIVE_STANDBY`, and the controller-worker must be able to reach
  their `:11111` API over the management network.

Clean up the smoke resources and confirm the LB is removed:

```bash
openstack loadbalancer delete --cascade --wait "$LB_ID"
openstack loadbalancer show "$LB_ID"   # should fail with Not Found
```

---

## 7. Upgrade / uninstall

**Upgrade:**

```bash
sudo <octavia-venv>/bin/pip install -U octavia-loxilb-driver
sudo <octavia-venv>/bin/octavia-loxilb-db-manage --config-file /etc/octavia/octavia.conf upgrade head
sudo systemctl restart octavia-loxilb-controller-worker.service
sudo systemctl restart devstack@o-api        # or your octavia-api service
```

**Uninstall:** drain/delete LoxiLB load balancers first, then:

```bash
sudo systemctl disable --now octavia-loxilb-controller-worker.service
sudo <octavia-venv>/bin/pip uninstall -y octavia-loxilb-driver
# remove the loxilb entries from enabled_provider_drivers in octavia.conf, then
sudo systemctl restart devstack@o-api
```

---

## 8. Troubleshooting

| Symptom | Likely cause / fix |
|---------|--------------------|
| `loxilb` missing from `openstack loadbalancer provider list` | Package installed in the wrong Python env. Reinstall into the exact venv `octavia-api` runs from, then restart `octavia-api`. |
| Load balancer stuck in `PENDING_CREATE` | The controller-worker isn't running or can't reach the message queue. Check `systemctl status octavia-loxilb-controller-worker` and that `rpc_topic`/transport match Octavia. |
| `Connection refused` to a LoxiLB endpoint | LoxiLB not serving `:11111`, or wrong `api_endpoints`. Confirm `curl http://<host>:11111/netlox/v1/version`. |
| DB errors at startup | Migrations not applied — run `octavia-loxilb-db-manage ... upgrade head`. |
| (amphora_style) VM never reaches ACTIVE | Check `image_id`/`flavor_id`/`network_id`/`security_group_ids`, that the flavor meets the image's `min_ram`/`min_disk`, and that the security group allows `:11111` plus the VIP/data ports. |

See also [docs/TROUBLESHOOTING.md](TROUBLESHOOTING.md),
[docs/LOXILB-VM-IMAGES.md](LOXILB-VM-IMAGES.md), and the sample config that ships inside
the installed package:

```bash
<octavia-venv>/bin/python -c "import octavia_loxilb_driver, os; \
  print(os.path.join(os.path.dirname(octavia_loxilb_driver.__file__), \
  'etc/octavia.conf.sample'))"
```
