# LoxiLB VM Images - Distribution Guide

This document explains how LoxiLB VM images are distributed and how users can obtain them for OpenStack integration.

## Image Distribution

### Official Release Location

LoxiLB VM images are distributed through **GitHub Releases** at:
**https://github.com/loxilb-io/loxilb/releases**

### Download Process

The qcow2 is a **public** release asset of the upstream `loxilb-io/loxilb` repository:

- the download is **unauthenticated** — no GitHub token, no PAT, no `Authorization` header;
- the asset is an **uncompressed** qcow2 — there is **no `gunzip`/`unzip` step**;
- each release publishes a matching `.sha256` next to the image, so the download is
  self-verifying.

Asset names follow a version-agnostic shape. Substitute the release tag for `<TAG>` (and
the bare version — the tag without its leading `v` — for `<VERSION>`):

```
https://github.com/loxilb-io/loxilb/releases/download/<TAG>/loxilb-<TAG>-ubuntu-22.04-amd64.qcow2
https://github.com/loxilb-io/loxilb/releases/download/<TAG>/loxilb-<TAG>-ubuntu-22.04-amd64.qcow2.sha256
https://github.com/loxilb-io/loxilb/releases/download/<TAG>/loxilb_<VERSION>-amd64.deb
```

Discover the newest tag (and the exact asset URLs it carries) from the releases API:

```bash
curl -sL https://api.github.com/repos/loxilb-io/loxilb/releases/latest \
  | jq -r '.tag_name, (.assets[].browser_download_url)'
```

Then download the image and verify it:

```bash
TAG=v0.9.8.8   # substitute the tag you want; v0.9.8.8 is the verified example below
BASE="https://github.com/loxilb-io/loxilb/releases/download/${TAG}"

curl -LO "${BASE}/loxilb-${TAG}-ubuntu-22.04-amd64.qcow2"
curl -LO "${BASE}/loxilb-${TAG}-ubuntu-22.04-amd64.qcow2.sha256"

sha256sum -c "loxilb-${TAG}-ubuntu-22.04-amd64.qcow2.sha256"
# -> loxilb-v0.9.8.8-ubuntu-22.04-amd64.qcow2: OK
```

> **Availability caveat.** VM/package assets are attached to upstream releases only from
> **v0.9.8.7 onward**. `v0.9.8.6` and earlier tags exist but carry **no** qcow2 or `.deb`
> asset, so the URLs above 404 for them. Pick `v0.9.8.7` or newer.

**Verified example — `v0.9.8.8` (published 2026-08-07).** This exact flow was run
end-to-end on a DevStack testbed on 2026-08-10:

| Property | Value |
|----------|-------|
| Asset | `loxilb-v0.9.8.8-ubuntu-22.04-amd64.qcow2` |
| Size | `830341120` bytes (uncompressed) |
| sha256 (**this tag only**) | `eb267481f3d610a321fb346518c8625d14c984cc35a1abefce4373bf32bcafb0` |

The booted VM's LoxiLB API reported `{"version":"0.9.8.8","buildInfo":"2026_08_07_07h:18m"}`,
the load balancer reached `ACTIVE` in about 40 s, full listener/pool/member/health-monitor
CRUD passed, traffic round-robined 40/40, and a cascade delete left zero leaked VMs or
ports.

Registration into Glance is covered in [Manual Registration](#manual-registration) below.

### Which image do I use?

The supported appliance image is the official upstream release qcow2:

| Path | Source | Use it when |
|------|--------|-------------|
| **Official upstream release qcow2** — the **DEFAULT** | [`github.com/loxilb-io/loxilb/releases`](https://github.com/loxilb-io/loxilb/releases) (public, unauthenticated, per the recipe above) | Always, unless you have a specific reason not to. This is the primary, supported distribution path. |

It produces a VM the driver boots the same way: register the qcow2 in Glance and point
`[loxilb] image_id` at the resulting image id.

## VM Image Specifications

The pre-installed-components and default-size figures below describe the **legacy
binary-baked image**, which the official upstream release qcow2 documented above
supersedes. Use the release asset and its published `.sha256` as the authoritative
record of what you actually booted.

### Default Configuration

- **Format**: QCOW2
- **OS**: Ubuntu 22.04 LTS (minimal)
- **Architecture**: x86_64
- **Default Size**: 8GB (compressed), expands to 40GB
- **Boot**: UEFI and Legacy BIOS compatible

### Pre-installed Components

- **LoxiLB Service**: Latest stable version
- **Dependencies**: All required libraries and tools
- **Network Tools**: Standard networking utilities
- **SSH Server**: Enabled with key-based authentication
- **Cloud-init**: Configured for OpenStack metadata

### Default Credentials

- **Username**: `ubuntu`
- **Authentication**: SSH key-based (no password)
- **sudo**: Passwordless sudo enabled
- **LoxiLB API**: admin/admin (default credentials)

## Automated Registration

### Using Setup Script

The setup script automatically handles image registration:

```bash
# Automatic download and registration
octavia-loxilb-setup --deployment-type kolla

```

### Configuration Override

For custom image locations:

```json
{
  "image": {
    "name": "custom-loxilb-vm-image",
    "url": "https://github.com/loxilb-io/loxilb/releases/download/<TAG>/loxilb-<TAG>-ubuntu-22.04-amd64.qcow2",
    "min_disk": 40,
    "min_ram": 4096
  }
}
```

Use with: `octavia-loxilb-setup --custom-config config.json`

## Manual Registration

### Step-by-Step Process

**1. Download Image:**
```bash
# Create directory for images
mkdir -p ~/loxilb-images
cd ~/loxilb-images

TAG=v0.9.8.8   # substitute the release tag you want (v0.9.8.7 or newer)
BASE="https://github.com/loxilb-io/loxilb/releases/download/${TAG}"

# Public, unauthenticated download — no token. The qcow2 is NOT compressed.
curl -LO "${BASE}/loxilb-${TAG}-ubuntu-22.04-amd64.qcow2"
curl -LO "${BASE}/loxilb-${TAG}-ubuntu-22.04-amd64.qcow2.sha256"

# Self-verifying integrity check against the published checksum:
sha256sum -c "loxilb-${TAG}-ubuntu-22.04-amd64.qcow2.sha256"
```

**2. Register in OpenStack:**

This is the live-verified invocation (run against a DevStack testbed with `TAG=v0.9.8.8`):

```bash
openstack image create \
  --disk-format qcow2 --container-format bare \
  --min-disk 40 --min-ram 4096 \
  --property hw_disk_bus=scsi --property hw_scsi_model=virtio-scsi \
  --property hw_vif_model=virtio --property hw_vif_multiqueue_enabled=True \
  --property os_distro=ubuntu --property os_type=linux \
  --file "loxilb-${TAG}-ubuntu-22.04-amd64.qcow2" \
  "loxilb-${TAG}-ubuntu-22.04-amd64"

# Capture the id and put it in octavia.conf as [loxilb] image_id:
openstack image show "loxilb-${TAG}-ubuntu-22.04-amd64" -f value -c id

# Verify registration
openstack image list | grep loxilb
```

> The Glance image **name** is arbitrary — the driver resolves the VM image by
> `[loxilb] image_id`, so set that option to the id printed above. `--min-disk 40` /
> `--min-ram 4096` gate which Nova flavors are eligible; the stock `m1.medium`
> (2 vCPU / 4096 MB / 40 GB) satisfies both.

> **Visibility matters for `amphora_style`.** Registered without `--public`, the image is
> resolvable only by the project that registered it. The driver boots LoxiLB VMs as the
> identity in `[loxilb]` (typically `octavia` in the `service` project), so it fails with
> `No Image found for loxilb-<TAG>-ubuntu-22.04-amd64`. Either add `--public` to the
> command above (cloud-admin only), or share the image with that project:
>
> ```bash
> openstack image add project <image-id> <driver-project-id>
> # then, as the driver identity:
> openstack image set --accept <image-id>
> ```
>
> This is one of three identity prerequisites — see
> [docs/INSTALL.md](INSTALL.md#prerequisites-resources-must-be-visible-to-the-driver-identity).

**3. Set Image Properties:**
```bash
# Add metadata for better identification
openstack image set \
  --property os_type=linux \
  --property os_distro=ubuntu \
  --property os_version=22.04 \
  --property hw_scsi_model=virtio-scsi \
  --property hw_disk_bus=scsi \
  loxilb-vm-image
```

### Advanced Registration Options

**For Production Environments:**

Production performance properties split into **two tiers** — the distinction matters
because half of them require compute-host preparation or every loxilb VM fails to
schedule (`NoValidHost`).

**Tier 1 — SAFE (always apply).** virtio NIC + multiqueue and virtio-scsi disk. No
host prep; improves NIC/disk throughput. Live-validated to boot `ACTIVE/ONLINE` on a
co-located DevStack host (2026-06-18):

```bash
openstack image set \
  --property hw_vif_model=virtio \
  --property hw_vif_multiqueue_enabled=true \
  --property hw_scsi_model=virtio-scsi \
  --property hw_disk_bus=scsi \
  loxilb-vm-image
```

**Tier 2 — HOST-DEPENDENT (apply only on a prepared compute host).** CPU pinning +
hugepages for deterministic latency:

```bash
openstack image set \
  --property hw_cpu_policy=dedicated \
  --property hw_mem_page_size=large \
  loxilb-vm-image
```

> **Warning: `hw_cpu_policy=dedicated` and `hw_mem_page_size=large` require host preparation.**
> `dedicated` needs **PCPU inventory** (nova `cpu_dedicated_set` / `cpu_shared_set`
> configured, so placement advertises `PCPU`); `large` needs **hugepages allocated**
> on the compute host (`HugePages_Total > 0`). On a host without both, the scheduler
> returns **`NoValidHost`** for every loxilb VM and the LB stalls in `PENDING_CREATE`
> → `ERROR`. Verify the host first:
> ```bash
> openstack resource provider inventory list <compute-rp-uuid> | grep -E 'PCPU|VCPU'  # PCPU row must exist
> grep -E 'HugePages_Total|Hugepagesize' /proc/meminfo                                # Total must be > 0
> ```
> The co-located DevStack/AWS testbed has **neither** (VCPU-only placement, 0
> hugepages — live-confirmed), so Tier 2 is **not** applied there.

**For Development/Testing:**
```bash
# Minimal requirements for testing
openstack image create \
  --disk-format qcow2 \
  --container-format bare \
  --min-disk 20 \
  --min-ram 2048 \
  --file loxilb-vm.qcow2 \
  loxilb-vm-dev-image
```

## Image Verification

### Test Boot

```bash
# Create test instance to verify image works
openstack server create \
  --flavor m1.small \
  --image loxilb-vm-image \
  --network private \
  --key-name my-key \
  loxilb-test

# Check if it boots successfully
openstack server show loxilb-test
openstack console log show loxilb-test
```

### Service Verification

```bash
# SSH to test instance
ssh -i ~/.ssh/my-key.pem ubuntu@<VM_IP>

# Check LoxiLB service
sudo systemctl status loxilb

# Test API endpoint
curl -k https://localhost:8091/netlox/v1/config/status
```

## Supported Versions

### Version Compatibility

| OpenStack Version | LoxiLB Image Version | Compatibility |
|-------------------|----------------------|---------------|
| Zed               | v0.9.0+              | Full          |
| 2023.1 (Antelope) | v0.9.2+              | Full          |
| 2023.2 (Bobcat)   | v0.9.3+              | Full          |
| 2024.1 (Caracal)  | v0.9.3+              | Full          |
| Master            | latest               | Testing       |

### Version Selection

```bash
# Use specific version
octavia-loxilb-setup --image-version v0.9.3

# Use latest stable (default)
octavia-loxilb-setup

# Use development version (not recommended for production)
octavia-loxilb-setup --image-version latest
```

## Custom Image Building

### When to Build Custom Images

- Custom LoxiLB configuration requirements
- Integration with existing configuration management
- Specific OS requirements or hardening
- Custom networking or security configurations

### Building Process

```bash
# Clone LoxiLB repository
git clone https://github.com/loxilb-io/loxilb.git
cd loxilb

# Use provided Packer/cloud-init templates
cd openstack-images/

# Customize configuration
vim cloud-init-config.yml
vim loxilb-custom.conf

# Build image (requires Packer)
packer build loxilb-openstack.pkr.hcl

# Upload custom image
openstack image create \
  --disk-format qcow2 \
  --container-format bare \
  --file custom-loxilb.qcow2 \
  custom-loxilb-vm-image
```

### Custom Configuration Template

Example cloud-init configuration for custom requirements:

```yaml
# cloud-init-config.yml
#cloud-config
package_update: true
package_upgrade: false

packages:
  - curl
  - wget
  - jq
  - htop

write_files:
  - path: /etc/loxilb/custom.conf
    content: |
      # Custom LoxiLB configuration
      log_level: debug
      api_port: 8091
      bgp_port: 9443
    owner: root:root
    permissions: '0644'

runcmd:
  - systemctl enable loxilb
  - systemctl start loxilb
  - systemctl status loxilb
```

## Security Considerations

### Image Security

- **Source Verification**: Always download from official GitHub releases
- **Checksum Verification**: Verify image checksums before use
- **Network Security**: Images contain minimal attack surface
- **Access Control**: Use proper SSH key management

### Deployment Security

```bash
# Create dedicated project for LoxiLB resources
openstack project create loxilb-infra

# Use service accounts
openstack user create --project loxilb-infra loxilb-service
openstack role add --user loxilb-service --project loxilb-infra member

# Restrict image visibility
openstack image set --private --project loxilb-infra loxilb-vm-image
```

### Network Security

```bash
# Create isolated management network
openstack network create --project loxilb-infra loxilb-mgmt-private

# Restrict security group rules
openstack security group rule create lb-mgmt-sec-grp \
  --protocol tcp --dst-port 8091 --remote-ip 192.168.1.0/24
```

## Monitoring & Updates

### Update Strategy

```bash
# Check for new releases
TAG="$(curl -s https://api.github.com/repos/loxilb-io/loxilb/releases/latest | jq -r .tag_name)"

# Download, verify and register the new version
BASE="https://github.com/loxilb-io/loxilb/releases/download/${TAG}"
curl -LO "${BASE}/loxilb-${TAG}-ubuntu-22.04-amd64.qcow2"
curl -LO "${BASE}/loxilb-${TAG}-ubuntu-22.04-amd64.qcow2.sha256"
sha256sum -c "loxilb-${TAG}-ubuntu-22.04-amd64.qcow2.sha256"

openstack image create \
  --disk-format qcow2 --container-format bare \
  --min-disk 40 --min-ram 4096 \
  --file "loxilb-${TAG}-ubuntu-22.04-amd64.qcow2" \
  "loxilb-vm-image-${TAG}"

# Update configuration to use new image
octavia-loxilb-setup --image-name "loxilb-vm-image-${TAG}"
```

### Monitoring

```bash
# Check image usage
openstack server list --image loxilb-vm-image

# Monitor image health
openstack image show loxilb-vm-image | grep status

# Automated health checking
octavia-loxilb-health-check --image-verification
```

## Troubleshooting Image Issues

### Common Problems

**Image Download Fails:**
```bash
# Check GitHub API rate limits
curl -I https://api.github.com/repos/loxilb-io/loxilb/releases/latest

# Re-download the public upstream asset (no token required):
TAG=v0.9.8.8
curl -LO "https://github.com/loxilb-io/loxilb/releases/download/${TAG}/loxilb-${TAG}-ubuntu-22.04-amd64.qcow2"
```

> A `404` here almost always means the tag predates **v0.9.8.7** — releases before that
> carry no qcow2 asset at all. Confirm the tag actually has assets with
> `curl -sL https://api.github.com/repos/loxilb-io/loxilb/releases/latest | jq -r '.assets[].name'`.

**Image Registration Issues:**
```bash
# Check Glance service
openstack service list | grep glance
openstack endpoint list --service glance

# Verify disk space
openstack quota show --class
df -h /var/lib/glance/images/
```

**VM Boot Issues:**
```bash
# Check console logs
openstack console log show <VM_ID>

# Verify flavor requirements
openstack flavor show <FLAVOR_ID>
openstack image show loxilb-vm-image | grep -E "min_disk|min_ram"
```

## Additional Resources

- **LoxiLB Documentation**: https://github.com/loxilb-io/loxilb/wiki
- **OpenStack Glance**: https://docs.openstack.org/glance/latest/
- **Cloud-init**: https://cloudinit.readthedocs.io/
- **QEMU/KVM**: https://www.qemu.org/documentation/

---

**For support with custom image requirements or distribution issues, please contact the LoxiLB team through GitHub issues.**