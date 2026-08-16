# Octavia LoxiLB Provider Driver

This package provides the LoxiLB provider driver for OpenStack Octavia.

The authoritative public documentation lives in:

- the repository overview: [README.md](../README.md)
- the operator deployment guide: [docs/INSTALL.md](../docs/INSTALL.md)

## Installation

Install the package into the **same Python environment that `octavia-api` and the
Octavia worker use**:

```bash
pip install octavia-loxilb-driver
```

For source checkouts:

```bash
git clone https://github.com/loxilb-io/octavia-loxilb-driver.git
cd octavia-loxilb-driver
pip install -e .
```

Installing the package alone is not a complete deployment. A working Octavia
integration also requires:

- database migrations via `octavia-loxilb-db-manage`
- `loxilb` in `[api_settings] enabled_provider_drivers`
- a complete `[loxilb]` configuration
- a running `octavia-loxilb-controller-worker` service
- an `octavia-api` restart after installation/config changes

For the full operator procedure, including `amphora_style` image/network/auth
requirements, follow [docs/INSTALL.md](../docs/INSTALL.md).

## Minimum Configuration

```ini
[api_settings]
[loxilb]
enabled_provider_drivers = amphora:The Octavia Amphora driver.,loxilb:The LoxiLB provider driver.
```

```bash
octavia-loxilb-db-manage --config-file /etc/octavia/octavia.conf upgrade head
sudo systemctl enable --now octavia-loxilb-controller-worker
sudo systemctl restart <your-octavia-api-service>
```

## License

Apache License 2.0
