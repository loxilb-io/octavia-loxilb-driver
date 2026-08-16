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

from octavia_loxilb_driver.common import exceptions, openstack_sdk_utils

CONF = cfg.CONF
LOG = logging.getLogger(__name__)


class BaseLoxiLBComputeTask(task.Task):
    """Base task for LoxiLB compute operations."""
    def __init__(self, **kwargs):
        # WR-06: DEBUG, not INFO. A single pair_bootstrap constructs 6+ compute/
        # network tasks at flow-build time, each emitting this line — at INFO it
        # spammed the log with identical lines per LB create, obscuring real
        # lifecycle events.
        LOG.debug("loxilb: CONF config files: %s", CONF.config_file)
        from octavia_loxilb_driver.common import config
        config.register_opts(CONF)
        super().__init__(**kwargs)
        self.sdk = openstack_sdk_utils.get_sdk_connection()


class LoxiLBComputeCreate(BaseLoxiLBComputeTask):
    """Create a VM for LoxiLB load balancer with dual network interfaces.

    Phase 9 (HA-AS-02): parameterized by a node ``idx`` (0/1), per-node
    ``user_data`` (cloud-init from common/ha_config), and ``scheduler_hints``
    (anti-affinity group from openstack_sdk_utils.create_server_group) so the
    09-04 pair_bootstrap can call this once per A/S node. All three are optional
    and default to the legacy SINGLE behavior (no user_data / no hints; idx 0).
    The VM name stays ``loxilb-{lb_id}`` so the existing lb-id matchers
    (list_loxilb_server_lb_ids / get_loxilb_server_by_lb_id) still resolve it;
    per-node VM disambiguation is owned by 09-04.
    """
    def execute(self, lb_id, image_tag, flavor_name, vip_subnet_id,
                idx=0, user_data=None, scheduler_hints=None,
                availability_zone=None):
        LOG.info(
            f"Provisioning LoxiLB VM for LB {lb_id} (node idx={idx})"
        )
        try:
            # Validate VIP subnet ID
            if not vip_subnet_id:
                raise exceptions.LoxiLBAPIException("vip_subnet_id is required for provisioning LoxiLB VM")
            
            # Get VIP network ID from subnet
            vip_subnet = self.sdk.network.get_subnet(vip_subnet_id)
            if not vip_subnet:
                raise exceptions.LoxiLBAPIException(f"Could not find subnet with id {vip_subnet_id}")
            vip_network_id = vip_subnet.network_id
            LOG.info(f"Found VIP network_id {vip_network_id} for vip_subnet_id {vip_subnet_id}")

            # Read the registered [loxilb] security_group_ids ListOpt (config.py:302).
            # A prior bug read CONF.loxilb.security_group (singular, unregistered ->
            # always None), silently ignoring operator config and falling back to the
            # Octavia management SG. Use the real list option so the VM's API
            # (port 11111) and VIP traffic are reachable per the configured SGs.
            security_group_ids = list(
                getattr(CONF.loxilb, "security_group_ids", []) or []
            )
            if security_group_ids:
                LOG.info(
                    f"Using security_group_ids from CONF.loxilb: {security_group_ids}"
                )
            else:
                security_group_ids = ["lb-mgmt-sec-grp"]
                LOG.warning(
                    "loxilb:[loxilb] security_group_ids is not set; falling back to "
                    "'lb-mgmt-sec-grp'. Set security_group_ids so the LoxiLB VM API "
                    "(port 11111) and VIP traffic are reachable."
                )

            key_name = getattr(CONF.loxilb, "key_name", "")
            if not key_name:
                # CR-05: when no key is configured, create the VM WITHOUT a key
                # (key_name=None). The prior code substituted a hardcoded
                # "octavia_ssh_key", which either (a) failed with KeypairNotFound
                # when that key does not exist, or (b) injected an unintended key
                # an attacker could hold the private half of. create_vm only
                # passes key_name through when non-None.
                LOG.info(
                    "loxilb: No SSH key configured; VM will be created without "
                    "key injection."
                )
                key_name = None
            else:
                LOG.info(f"Using SSH key: {key_name}")
            
            # Use management network as primary (VIP port will be attached separately)
            use_mgmt_network = CONF.loxilb.use_mgmt_network
            mgmt_network_id = CONF.loxilb.mgmt_network_id            
        
            if use_mgmt_network and mgmt_network_id:
                LOG.info(f"Creating VM with management network {mgmt_network_id} as primary network")
                primary_network_id = mgmt_network_id
            else:
                LOG.info(f"No management network configured, using VIP network {vip_network_id} as primary network")
                primary_network_id = vip_network_id
        
            # CR-03: stamp the BFD --self index (0/1) into Nova server metadata.
            # Both A/S pair VMs share the loxilb-{lb_id} name, so this tag is the
            # ONLY deterministic way failover_pair's _teardown_dead_node can map a
            # server back to its HA identity and delete the DEAD node by id —
            # never the surviving MASTER by Nova list position (election is not
            # index-deterministic, 09-SPIKE).
            server_metadata = {
                openstack_sdk_utils.LOXILB_SELF_IDX_META_KEY: str(idx)
            }

            # Create VM with primary network only
            # The VIP port will be attached separately by LoxiLBAttachVIPPort task
            server = openstack_sdk_utils.create_vm(
                self.sdk,
                name=f"loxilb-{lb_id}",
                image_tag=image_tag,
                flavor_name=flavor_name,
                network_id=primary_network_id,
                key_name=key_name,
                security_groups=security_group_ids if security_group_ids else None,
                user_data=user_data,
                scheduler_hints=scheduler_hints,
                metadata=server_metadata,
                # CR-02: pair_bootstrap stores availability_zone in the flow
                # store but the prior execute() signature omitted it, so TaskFlow
                # silently dropped it and BOTH A/S VMs ignored AZ placement
                # (defeating anti-affinity if both landed in the same AZ). Thread
                # it through; "" / None -> create_vm leaves AZ unset (SINGLE path
                # unchanged).
                availability_zone=availability_zone or None,
            )
        
            LOG.info(f"Created LoxiLB VM {server.id} with primary network {primary_network_id}. VIP port will be attached separately.")
            
            return server
        except Exception as e:
            LOG.error("Failed to create load balancer %s in LoxiLB: %s", lb_id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to create load balancer: {e!s}") from e

    def revert(self, result, lb_id, *args, **kwargs):
        if isinstance(result, failure.Failure):
            return
        server = result
        LOG.warning(f"Reverting LoxiLB VM create for LB {lb_id}, deleting VM {server.id}")
        # #47: delete driver-created Neutron ports (loxilb-base-* /
        # loxilb-member-port-*) attached to this VM BEFORE deleting the VM,
        # while its interfaces are still enumerable. Nova does not auto-delete
        # these externally-created ports, so a reverted create leaks them and
        # pins the tenant networks -> Neutron 409 on delete_network/subnet ->
        # tempest tearDownClass RetryError(Conflict). Best-effort: never aborts
        # the VM delete below.
        try:
            openstack_sdk_utils.delete_loxilb_ports_for_server(self.sdk, server.id)
        except Exception as e:
            LOG.warning(
                "loxilb: driver-port cleanup for server %s failed "
                "(best-effort, continuing to VM delete): %s",
                server.id,
                e,
            )
        try:
            openstack_sdk_utils.delete_vm(self.sdk, server.id)
        except Exception:
            LOG.exception("Failed to delete LoxiLB VM during revert")


class LoxiLBComputeDelete(BaseLoxiLBComputeTask):
    """Delete a LoxiLB VM."""
    def execute(self, lb_id):
        LOG.info(f"Deleting LoxiLB VM for LB {lb_id}")
        try:
            # Find the server by name convention (e.g., 'loxilb-<lb_id>')
            server_name = f"loxilb-{lb_id}"
            servers = list(self.sdk.compute.servers(name=server_name))
            if not servers:
                LOG.warning(f"No LoxiLB VM found for LB {lb_id} (name: {server_name})")
                return
            for server in servers:
                # #47: delete driver-created Neutron ports (loxilb-base-* /
                # loxilb-member-port-*) attached to this VM BEFORE deleting the
                # VM, while its interfaces are still enumerable. Nova does not
                # auto-delete these externally-created ports, so leaving them
                # orphans the ports and pins the tenant networks -> Neutron 409
                # on delete_network/subnet -> tempest tearDownClass
                # RetryError(Conflict). Best-effort: never aborts VM delete.
                try:
                    openstack_sdk_utils.delete_loxilb_ports_for_server(
                        self.sdk, server.id
                    )
                except Exception as e:
                    LOG.warning(
                        "loxilb: driver-port cleanup for server %s failed "
                        "(best-effort, continuing to VM delete): %s",
                        server.id,
                        e,
                    )
                LOG.info(f"Deleting server {server.id} for LB {lb_id}")
                openstack_sdk_utils.delete_vm(self.sdk, server.id)
        except Exception as e:
            LOG.error(f"Failed to delete LoxiLB VM for LB {lb_id}: {e}")
            raise exceptions.LoxiLBAPIException(f"Failed to delete load balancer VM: {e!s}") from e
