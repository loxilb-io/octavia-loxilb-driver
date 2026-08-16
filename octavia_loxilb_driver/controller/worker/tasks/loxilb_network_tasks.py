# Copyright 2025 NetLOX Inc
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

from oslo_config import cfg
from oslo_log import log as logging
from taskflow import task
from taskflow.types import failure

from octavia_loxilb_driver.common import constants as loxilb_constants
from octavia_loxilb_driver.common import exceptions, openstack_sdk_utils

CONF = cfg.CONF
LOG = logging.getLogger(__name__)


class BaseLoxiLBNetworkTask(task.Task):
    """Base task for LoxiLB network operations."""
    def __init__(self, **kwargs):
        LOG.info(f"CONF config files: {CONF.config_file}")
        from octavia_loxilb_driver.common import config
        config.register_opts(CONF)
        super().__init__(**kwargs)
        self.sdk = openstack_sdk_utils.get_sdk_connection()


class LoxiLBAllocateVIP(BaseLoxiLBNetworkTask):
    """Allocate (retrieve) the VIP port for the LoxiLB load balancer.

    Only needs ``lb_id`` (to find the Octavia-created ``octavia-lb-<lb_id>`` port);
    ``loxilb_server`` was a declared-but-UNUSED requirement that forced a taskflow
    dependency on a single ``loxilb_server`` symbol. That broke the A/S pair flows,
    which provide per-node ``loxilb_server_0``/``loxilb_server_1`` (and the failover
    flow ``loxilb_server_rebuild``) — taskflow raised MissingDependencies for the
    plain ``loxilb_server``. Dropping the unused arg makes this task work in the
    SINGLE, pair-bootstrap, and failover flows alike (ordering for the single flow
    is preserved by linear_flow add-order; PlugVIPPort still gates on the server)."""
    def execute(self, lb_id, vip_subnet_id):
        LOG.info(f"Retrieving existing VIP Port for LB {lb_id}")
        try:
            if not lb_id:
                raise exceptions.LoxiLBAPIException("lb_id is required for retrieving VIP Port")

            # Retrieve the existing VIP port created by Octavia
            # The VIP port name follows the pattern: octavia-lb-{lb_id}
            vip_port_name = f"octavia-lb-{lb_id}"
            LOG.info(f"Looking for existing VIP port with name: {vip_port_name}")

            # Search for the VIP port by name
            ports = list(self.sdk.network.ports(name=vip_port_name))
            if not ports:
                # Fallback: search by device_owner pattern
                LOG.info("Port not found by name, searching by device_owner pattern")
                ports = list(self.sdk.network.ports(device_owner="neutron:LOADBALANCERV2"))
                # Filter by load balancer ID in description or tags
                vip_port = None
                for port in ports:
                    if lb_id in (port.description or "") or lb_id in str(port.tags or []):
                        vip_port = port
                        break
                if not vip_port:
                    raise exceptions.LoxiLBAPIException(f"Could not find VIP port for load balancer {lb_id}")
            else:
                vip_port = ports[0]

            LOG.info(f"Found existing VIP port {vip_port.id} with IP {vip_port.fixed_ips[0]['ip_address']} for LB {lb_id}")
            return vip_port
        except Exception as e:
            LOG.error("Failed to retrieve VIP port for load balancer %s: %s", lb_id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to retrieve VIP port: {e!s}") from e

    def revert(self, result, lb_id, *args, **kwargs):
        if isinstance(result, failure.Failure):
            return
        vip_port = result
        LOG.warning(f"Reverting VIP allocation for LB {lb_id}, deleting port {vip_port.id}")
        try:
            openstack_sdk_utils.delete_port(self.sdk, vip_port.id)
        except Exception:
            LOG.exception("Failed to delete VIP port during revert")


class LoxiLBPlugVIPPort(BaseLoxiLBNetworkTask):
    """Plug VIP port to LoxiLB VM using Allowed Address Pairs approach (similar to Amphora's PlugVIPAmphora)."""
    def execute(
        self,
        loxilb_server,
        loxilb_vip_port,
        vip_subnet_id,
        loadbalancer_topology=None,
    ):
        LOG.info(f"Plugging VIP port {loxilb_vip_port.id} to LoxiLB server {loxilb_server.id} using AAP approach")
        try:
            if not loxilb_server or not loxilb_vip_port or not vip_subnet_id:
                raise exceptions.LoxiLBAPIException("loxilb_server, loxilb_vip_port, and vip_subnet_id are required for plugging VIP port")

            # Debug: Check VIP port status before attachment
            LOG.info("VIP port details before plugging:")
            LOG.info(f"  Port ID: {loxilb_vip_port.id}")
            LOG.info(f"  Port status: {loxilb_vip_port.status}")
            LOG.info(f"  Network ID: {loxilb_vip_port.network_id}")
            LOG.info(f"  Fixed IPs: {loxilb_vip_port.fixed_ips}")
            LOG.info(f"  VIP Subnet ID: {vip_subnet_id}")

            # Use the new AAP approach similar to Amphora
            amp_data = openstack_sdk_utils.plug_aap_port(
                self.sdk, loxilb_server.id, loxilb_vip_port, vip_subnet_id
            )

            LOG.info(f"Successfully plugged VIP port {loxilb_vip_port.id} to server {loxilb_server.id} using AAP")
            LOG.info(f"  Base port ID: {amp_data['base_port_id']}")
            LOG.info(f"  VIP IP: {amp_data['vip_ip']}")
            LOG.info(f"  Allowed address pairs: {amp_data['allowed_address_pairs']}")

            # #36 (cross-subnet): configure the VIP-subnet NIC in-guest.
            #
            # plug_aap_port only attaches the VIP-subnet NIC to the loxilb VM and
            # registers the VIP as an allowed-address-pair in Neutron — but the
            # loxilb OSS VM does NOT auto-configure attached NICs (proven in #36:
            # ens7 needed an explicit POST /config/ipv4address). The in-guest
            # VIP/route config (#36-II/IV) historically ran ONLY on the
            # member-subnet attach (controller_worker.create_member) behind a
            # "VIP in this subnet" guard that is FALSE when the VIP and members
            # live on separate router-joined subnets — the real tempest topology.
            # Result: the VIP-subnet NIC had no base IP, no VIP/32 and no default
            # route, so loxilb could neither receive client traffic to the VIP
            # nor return it (FIP->VIP->backend failed).
            #
            # Fix: after the AAP attach, plumb the VIP-subnet NIC in-guest via
            # the LoxiLB API (MAC-keyed on the plugged base port):
            #   (a) base fixed IP, (b) VIP/32, (c) default route via the VIP
            # subnet gateway. The VIP-subnet gateway is the client-return path,
            # so it owns the default route (H2). loxilb reaches backends via the
            # member-subnet NIC (member-add attach); fullnat returns symmetric.
            # Best-effort: a config failure must not fail the task (matches #36).
            self._configure_vip_nic_inguest(
                loxilb_server,
                loxilb_vip_port,
                vip_subnet_id,
                amp_data,
                loadbalancer_topology=loadbalancer_topology,
            )

            return amp_data

        except Exception as e:
            LOG.error("Failed to plug VIP port %s to server %s using AAP: %s", loxilb_vip_port.id, loxilb_server.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to plug VIP port using AAP: {e!s}") from e

    def _configure_vip_nic_inguest(
        self,
        loxilb_server,
        loxilb_vip_port,
        vip_subnet_id,
        amp_data,
        loadbalancer_topology=None,
    ):
        """Best-effort in-guest plumbing of the VIP-subnet NIC (#36 cross-subnet).

        Assigns the base fixed IP + VIP/32 + default route (via the VIP subnet
        gateway) onto the loxilb VIP-subnet NIC, keyed on the plugged base port
        MAC so the VIP NIC (not the member NIC) is configured (H3). Any failure
        is logged and swallowed so it never breaks the plug task (#36 pattern).
        """
        # Lazy import to avoid an import cycle at module load.
        from octavia_loxilb_driver.common import loxilb_network_config

        try:
            # Resolve the loxilb VM management IP for the LoxiLB REST API.
            mgmt_ip = openstack_sdk_utils.get_server_ip(loxilb_server)
            if not mgmt_ip:
                LOG.warning(
                    "loxilb: could not determine management IP for server %s; "
                    "skipping in-guest VIP-NIC config (cross-subnet VIP may be "
                    "unreachable)", loxilb_server.id
                )
                return

            # Fetch the plugged base port (carries the VIP-subnet NIC) so we can
            # MAC-key the in-guest interface lookup (H3 — target the VIP NIC, not
            # the member NIC).
            base_port_id = amp_data.get("base_port_id")
            base_port = self.sdk.network.get_port(base_port_id)
            if not base_port:
                LOG.warning(
                    "loxilb: base port %s for VIP NIC not found; skipping "
                    "in-guest VIP-NIC config", base_port_id
                )
                return

            # Fetch the VIP subnet for its CIDR + gateway. The VIP-subnet gateway
            # is the client-return path and therefore owns the default route (H2).
            vip_subnet = self.sdk.network.get_subnet(vip_subnet_id)
            if not vip_subnet:
                LOG.warning(
                    "loxilb: VIP subnet %s not found; skipping in-guest "
                    "VIP-NIC config", vip_subnet_id
                )
                return

            vip_address = amp_data.get("vip_ip")
            if not vip_address and loxilb_vip_port.fixed_ips:
                vip_address = loxilb_vip_port.fixed_ips[0].get("ip_address")
            gateway_ip = getattr(vip_subnet, "gateway_ip", None)

            # B3 (debug: as-vip-arp-master-only-pin): in ACTIVE_STANDBY
            # the VIP/32 must live on EXACTLY ONE node's data NIC (the
            # elected MASTER) or OVN ARP-resolves it to the BACKUP and the
            # VIP black-holes. This per-node plug task runs on BOTH nodes,
            # so it must NOT pin the VIP here for A/S — the base IP +
            # default route are still configured (needed on both nodes),
            # but the VIP/32 is owned by
            # AmphoraStyleStrategy._pin_vip_on_master (master-only, moved
            # on failover). SINGLE / l2_aap single-node always pins: one
            # node never elects MASTER, so the static VIP pin is correct.
            #
            # The gate keys on the PER-LB topology (flavor
            # `loadbalancer_topology`, threaded in via the flow store), NOT
            # the cloud-wide CONF.loxilb.default_topology. On a cloud whose
            # default is ACTIVE_STANDBY, a per-LB SINGLE LB would otherwise
            # set vip_for_inguest=None and defer to the A/S master-only hook
            # that never runs for a single node — so the VIP/32 was never
            # pinned, OVN could not ARP-resolve the VIP, and client->VIP
            # traffic black-holed. We mirror controller_worker
            # ._resolve_lb_topology's FALLBACK discipline (defensive, never
            # raises): use the passed-in per-LB topology when truthy, else
            # degrade to CONF.loxilb.default_topology, else "SINGLE". This is
            # the SECOND fix of the per-LB-vs-cloud-wide bug class (the first
            # was commit 6a61351, the role hook in the strategy layer).
            effective_topology = loadbalancer_topology
            if not effective_topology:
                try:
                    effective_topology = (
                        getattr(CONF.loxilb, "default_topology", None) or "SINGLE"
                    )
                except Exception:
                    effective_topology = "SINGLE"
            vip_for_inguest = (
                None if effective_topology == "ACTIVE_STANDBY" else vip_address
            )
            if effective_topology == "ACTIVE_STANDBY":
                LOG.info(
                    "loxilb: A/S topology — deferring VIP/32 pin to the "
                    "master-only strategy hook (B3); plumbing base IP + "
                    "default route only on %s",
                    mgmt_ip,
                )

            LOG.info(
                "loxilb: plumbing VIP-subnet NIC in-guest on %s (port %s, vip %s, "
                "gw %s) for cross-subnet VIP reachability",
                mgmt_ip, base_port_id, vip_for_inguest, gateway_ip
            )

            success = loxilb_network_config.configure_loxilb_interface(
                loxilb_ip=mgmt_ip,
                openstack_port=base_port,
                subnet_info=vip_subnet,
                api_port=loxilb_constants.DEFAULT_API_PORT,
                vip_address=vip_for_inguest,
                gateway_ip=gateway_ip,
            )
            if success:
                LOG.info(
                    "loxilb: successfully plumbed VIP-subnet NIC in-guest for "
                    "VIP %s via %s", vip_address, mgmt_ip
                )
            else:
                LOG.warning(
                    "loxilb: in-guest VIP-subnet NIC config returned failure for "
                    "VIP %s via %s; continuing (best-effort)", vip_address, mgmt_ip
                )
        except Exception as e:
            # Best-effort: never let in-guest plumbing fail the plug task (#36).
            LOG.warning(
                "loxilb: in-guest VIP-subnet NIC config raised for server %s: %s; "
                "continuing (best-effort)", loxilb_server.id, str(e)
            )

    def revert(self, result, loxilb_server, loxilb_vip_port, vip_subnet_id, *args, **kwargs):
        if isinstance(result, failure.Failure):
            return
        amp_data = result
        LOG.warning(f"Reverting VIP port plugging for server {loxilb_server.id}, removing AAP configuration")
        try:
            # Use the unplug function to clean up AAP configuration
            openstack_sdk_utils.unplug_aap_port(
                self.sdk, loxilb_server.id, loxilb_vip_port, amp_data['base_port_id']
            )
            LOG.info(f"Successfully reverted VIP port plugging for server {loxilb_server.id}")
        except Exception:
            LOG.exception("Failed to revert VIP port plugging during revert")


def _listener_proto_port(listener):
    """Extract (protocol, port) from an Octavia listener object/dict (#41)."""
    if isinstance(listener, dict):
        return (
            listener.get("protocol"),
            listener.get("protocol_port") or listener.get("port"),
        )
    return (
        getattr(listener, "protocol", None),
        getattr(listener, "protocol_port", None),
    )


def _vip_network_id(loadbalancer):
    """Resolve the VIP network id from an Octavia LB object/dict (#41)."""
    vip = None
    if isinstance(loadbalancer, dict):
        vip = loadbalancer.get("vip")
    else:
        vip = getattr(loadbalancer, "vip", None)
    if vip is None:
        return None
    if isinstance(vip, dict):
        return vip.get("network_id")
    return getattr(vip, "network_id", None)


class LoxiLBOpenListenerSG(BaseLoxiLBNetworkTask):
    """Open the loxilb VM's VIP-NIC security group for a listener port (#41).

    In amphora_style/l2_aap the loxilb VM's VIP-NIC port carries the default
    lb-mgmt SG (SSH + ICMP only), so inbound client -> VIP:<listener_port> is
    dropped by Neutron until a matching ingress rule exists. This task resolves
    the VIP-NIC SG(s) and idempotently opens the listener protocol+port.

    No-op (best-effort) when there is no driver-managed loxilb VM
    (external-cluster mode) or the VIP network / port cannot be resolved — the
    SG belongs to an operator-managed cluster in that case.
    """

    def execute(self, listener, loadbalancer, **kwargs):
        protocol, port = _listener_proto_port(listener)
        vip_net = _vip_network_id(loadbalancer)
        lb_id = getattr(loadbalancer, "id", None) or (
            loadbalancer.get("id") if isinstance(loadbalancer, dict) else None
        )
        if not port or not vip_net or not lb_id:
            LOG.info(
                "loxilb: skipping listener SG-open (port=%s vip_net=%s lb=%s)",
                port, vip_net, lb_id,
            )
            return
        try:
            server = openstack_sdk_utils.get_loxilb_server_by_lb_id(
                self.sdk, lb_id
            )
            if not server:
                LOG.info(
                    "loxilb: no driver-managed VM for LB %s; skipping SG-open",
                    lb_id,
                )
                return
            sg_ids = openstack_sdk_utils.find_loxilb_vip_nic_sg_ids(
                self.sdk, server, vip_net
            )
            for sg_id in sg_ids:
                openstack_sdk_utils.ensure_listener_security_group_rule(
                    self.sdk, sg_id, protocol, port
                )
        except Exception as e:
            # Best-effort: an SG failure must not wedge the listener flow; the
            # listener SG rule is idempotently retried on the next listener op.
            LOG.warning(
                "loxilb: failed to open listener SG for LB %s port %s: %s",
                lb_id, port, str(e),
            )

    def revert(self, *args, **kwargs):
        # The rule is idempotent and harmless if left; do not attempt removal on
        # revert (the close path handles delete). No-op keeps revert safe.
        return None


class LoxiLBCloseListenerSG(BaseLoxiLBNetworkTask):
    """Remove the loxilb VM's VIP-NIC listener-port SG rule on delete (#41).

    Symmetric to :class:`LoxiLBOpenListenerSG`. Best-effort: no rule leak on
    cascade, no error if the rule / VM is already gone.
    """

    def execute(self, listener, loadbalancer, **kwargs):
        protocol, port = _listener_proto_port(listener)
        vip_net = _vip_network_id(loadbalancer)
        lb_id = getattr(loadbalancer, "id", None) or (
            loadbalancer.get("id") if isinstance(loadbalancer, dict) else None
        )
        if not port or not vip_net or not lb_id:
            LOG.info(
                "loxilb: skipping listener SG-close (port=%s vip_net=%s lb=%s)",
                port, vip_net, lb_id,
            )
            return
        try:
            server = openstack_sdk_utils.get_loxilb_server_by_lb_id(
                self.sdk, lb_id
            )
            if not server:
                return
            sg_ids = openstack_sdk_utils.find_loxilb_vip_nic_sg_ids(
                self.sdk, server, vip_net
            )
            for sg_id in sg_ids:
                # #41 shared-SG safety: driver-managed loxilb VMs share the
                # default lb-mgmt security group, so a listener-port rule may be
                # needed by sibling LBs. Only remove the rule when this VIP-NIC
                # is the SOLE port using the SG; otherwise leave it (the open
                # path is idempotent and the rule is harmless once this LB's VIP
                # port is deallocated). This prevents a listener-delete on one LB
                # from breaking traffic on another LB sharing the SG.
                users = openstack_sdk_utils.count_ports_using_sg(
                    self.sdk, sg_id
                )
                if users > 1:
                    LOG.info(
                        "loxilb: SG %s shared by %d ports; keeping ingress "
                        "%s/%s rule (sibling LBs may need it)",
                        sg_id, users, protocol, port,
                    )
                    continue
                openstack_sdk_utils.remove_listener_security_group_rule(
                    self.sdk, sg_id, protocol, port
                )
        except Exception as e:
            LOG.warning(
                "loxilb: failed to close listener SG for LB %s port %s: %s",
                lb_id, port, str(e),
            )


class LoxiLBDeallocateVIP(BaseLoxiLBNetworkTask):
    """Deallocate a VIP port."""
    def execute(self, vip_port_id):
        LOG.info(f"Deallocating VIP port {vip_port_id}")
        try:
            if not vip_port_id:
                raise exceptions.LoxiLBAPIException("vip_port_id is required for deleting LoxiLB VIP Port")

            LOG.info(f"Found vip_port_id {vip_port_id} ")
            vip_port = openstack_sdk_utils.delete_port(self.sdk, vip_port_id)
            return vip_port
        except Exception as e:
            LOG.error("Failed to delete VIP port %s in LoxiLB: %s", vip_port_id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to delete VIP port: {e!s}") from e
