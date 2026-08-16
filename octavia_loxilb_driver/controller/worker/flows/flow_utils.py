#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.
"""flow_utils — lazy accessors for amphora-style flow factories (RUNTIME-12).

Module-level singleton construction (LB_FLOWS = LoadBalancerFlows() etc.) has been
replaced with lazy ``_get_*_flows()`` accessor functions so a loxilb-only deployment
without amphora config can boot the controller-worker without importing
``octavia.controller.worker.v2.flows.*`` at module-import time.

LOXILB-specific singletons (LOXILB_FLOWS, LOXILB_LB_FLOWS) have been converted to
lazy accessor functions (WR-10) to prevent cfg.NoSuchOptError when the module is
imported before register_opts(CONF) is called.

T-03-04b-03 mitigation: LOG.info() is emitted on first lazy-load of each
amphora flow factory so operators see when the amphora stack is touched.
"""

from octavia.api.drivers import utils as provider_utils
from oslo_log import log as logging

from octavia_loxilb_driver.controller.worker.flows import (
    loxilb_flows,
    loxilb_load_balancer_flows,
)

LOG = logging.getLogger(__name__)

# WR-10: LOXILB_FLOWS / LOXILB_LB_FLOWS moved to lazy singletons.
# Constructing them at import time was unsafe because LoxiLBLoadBalancerFlows
# imports loxilb_compute_tasks which reads CONF.loxilb at __init__ time; if
# flow_utils.py is imported before register_opts(CONF) is called the import
# raises cfg.NoSuchOptError.  The same lazy-accessor pattern used for amphora
# flows (RUNTIME-12) is now applied to the LoxiLB-native flows.
_loxilb_flows_singleton = None
_loxilb_lb_flows_singleton = None


def _get_loxilb_flows():
    global _loxilb_flows_singleton
    if _loxilb_flows_singleton is None:
        _loxilb_flows_singleton = loxilb_flows.LoxiLBFlows()
    return _loxilb_flows_singleton


def _get_loxilb_lb_flows():
    global _loxilb_lb_flows_singleton
    if _loxilb_lb_flows_singleton is None:
        _loxilb_lb_flows_singleton = loxilb_load_balancer_flows.LoxiLBLoadBalancerFlows()
    return _loxilb_lb_flows_singleton

# ---------------------------------------------------------------------------
# RUNTIME-12: lazy amphora-flow module-level sentinel variables.
# None sentinel = not yet loaded.  Accessor functions lazy-load on first call.
# Variable names are lowercase to avoid clashing with the old uppercase
# singletons and to satisfy the done-criteria grep:
#   ! grep -E '^[A-Z_]+_FLOWS\s*=\s*[A-Z]' flow_utils.py
# which catches uppercase-named singletons initialised with a class call.
# ---------------------------------------------------------------------------
_lb_flows_singleton = None
_amp_flows_singleton = None
_hm_flows_singleton = None
_l7_policy_flows_singleton = None
_l7_rules_flows_singleton = None
_listener_flows_singleton = None
_m_flows_singleton = None
_p_flows_singleton = None


def _get_lb_flows():
    global _lb_flows_singleton
    if _lb_flows_singleton is None:
        LOG.info("loxilb: lazy-loading amphora flow factories for load_balancer_flows")
        from octavia.controller.worker.v2.flows import load_balancer_flows
        _lb_flows_singleton = load_balancer_flows.LoadBalancerFlows()
    return _lb_flows_singleton


def _get_amp_flows():
    global _amp_flows_singleton
    if _amp_flows_singleton is None:
        LOG.info("loxilb: lazy-loading amphora flow factories for amphora_flows")
        from octavia.controller.worker.v2.flows import amphora_flows
        _amp_flows_singleton = amphora_flows.AmphoraFlows()
    return _amp_flows_singleton


def _get_hm_flows():
    global _hm_flows_singleton
    if _hm_flows_singleton is None:
        LOG.info("loxilb: lazy-loading amphora flow factories for health_monitor_flows")
        from octavia.controller.worker.v2.flows import health_monitor_flows
        _hm_flows_singleton = health_monitor_flows.HealthMonitorFlows()
    return _hm_flows_singleton


def _get_l7_policy_flows():
    global _l7_policy_flows_singleton
    if _l7_policy_flows_singleton is None:
        LOG.info("loxilb: lazy-loading amphora flow factories for l7policy_flows")
        from octavia.controller.worker.v2.flows import l7policy_flows
        _l7_policy_flows_singleton = l7policy_flows.L7PolicyFlows()
    return _l7_policy_flows_singleton


def _get_l7_rules_flows():
    global _l7_rules_flows_singleton
    if _l7_rules_flows_singleton is None:
        LOG.info("loxilb: lazy-loading amphora flow factories for l7rule_flows")
        from octavia.controller.worker.v2.flows import l7rule_flows
        _l7_rules_flows_singleton = l7rule_flows.L7RuleFlows()
    return _l7_rules_flows_singleton


def _get_listener_flows():
    global _listener_flows_singleton
    if _listener_flows_singleton is None:
        LOG.info("loxilb: lazy-loading amphora flow factories for listener_flows")
        from octavia.controller.worker.v2.flows import listener_flows
        _listener_flows_singleton = listener_flows.ListenerFlows()
    return _listener_flows_singleton


def _get_m_flows():
    global _m_flows_singleton
    if _m_flows_singleton is None:
        LOG.info("loxilb: lazy-loading amphora flow factories for member_flows")
        from octavia.controller.worker.v2.flows import member_flows
        _m_flows_singleton = member_flows.MemberFlows()
    return _m_flows_singleton


def _get_p_flows():
    global _p_flows_singleton
    if _p_flows_singleton is None:
        LOG.info("loxilb: lazy-loading amphora flow factories for pool_flows")
        from octavia.controller.worker.v2.flows import pool_flows
        _p_flows_singleton = pool_flows.PoolFlows()
    return _p_flows_singleton


# ---------------------------------------------------------------------------
# LoxiLB-specific flow factories
# ---------------------------------------------------------------------------

def get_create_loxilb_load_balancer_flow():
    return _get_loxilb_lb_flows().get_create_load_balancer_flow()


def get_delete_loxilb_load_balancer_flow():
    return _get_loxilb_lb_flows().get_delete_load_balancer_flow()


def get_create_loxilb_flow():
    return _get_loxilb_flows().get_create_loxilb_flow()


def get_delete_loxilb_flow():
    return _get_loxilb_flows().get_delete_loxilb_flow()


# ---------------------------------------------------------------------------
# Amphora-style flow accessor functions (lazy-load on first call)
# ---------------------------------------------------------------------------

def get_create_load_balancer_flow(topology, listeners=None, flavor_dict=None):
    return _get_lb_flows().get_create_load_balancer_flow(
        topology, listeners=listeners, flavor_dict=flavor_dict)


def get_delete_load_balancer_flow(lb):
    return _get_lb_flows().get_delete_load_balancer_flow(lb)


def get_listeners_on_lb(db_lb, for_delete=False):
    """Get a list of the listeners on a load balancer.

    :param db_lb: A load balancer database model object.
    :param for_delete: Skip errors on tls certs loading.
    :returns: A list of provider dict format listeners.
    """
    listener_dicts = []
    for listener in db_lb.listeners:
        prov_listener = provider_utils.db_listener_to_provider_listener(
            listener, for_delete)
        listener_dicts.append(prov_listener.to_dict())
    return listener_dicts


def get_pools_on_lb(db_lb, for_delete=False):
    """Get a list of the pools on a load balancer.

    :param db_lb: A load balancer database model object.
    :param for_delete: Skip errors on tls certs loading.
    :returns: A list of provider dict format pools.
    """
    pool_dicts = []
    for pool in db_lb.pools:
        prov_pool = provider_utils.db_pool_to_provider_pool(pool, for_delete)
        pool_dicts.append(prov_pool.to_dict())
    return pool_dicts


def get_cascade_delete_load_balancer_flow(lb, listeners=(), pools=()):
    return _get_lb_flows().get_cascade_delete_load_balancer_flow(lb, listeners, pools)


def get_update_load_balancer_flow():
    return _get_lb_flows().get_update_load_balancer_flow()


def get_create_amphora_flow():
    return _get_amp_flows().get_create_amphora_flow()


def get_delete_amphora_flow(amphora, retry_attempts=None, retry_interval=None):
    return _get_amp_flows().get_delete_amphora_flow(amphora, retry_attempts,
                                                    retry_interval)


def get_failover_LB_flow(amps, lb):
    return _get_lb_flows().get_failover_LB_flow(amps, lb)


def get_failover_amphora_flow(amphora_dict, lb_amp_count, flavor_dict=None):
    return _get_amp_flows().get_failover_amphora_flow(amphora_dict, lb_amp_count,
                                                      flavor_dict=flavor_dict)


def cert_rotate_amphora_flow():
    return _get_amp_flows().cert_rotate_amphora_flow()


def update_amphora_config_flow():
    return _get_amp_flows().update_amphora_config_flow()


def get_create_health_monitor_flow():
    return _get_hm_flows().get_create_health_monitor_flow()


def get_delete_health_monitor_flow():
    return _get_hm_flows().get_delete_health_monitor_flow()


def get_update_health_monitor_flow():
    return _get_hm_flows().get_update_health_monitor_flow()


def get_create_l7policy_flow():
    return _get_l7_policy_flows().get_create_l7policy_flow()


def get_delete_l7policy_flow():
    return _get_l7_policy_flows().get_delete_l7policy_flow()


def get_update_l7policy_flow():
    return _get_l7_policy_flows().get_update_l7policy_flow()


def get_create_l7rule_flow():
    return _get_l7_rules_flows().get_create_l7rule_flow()


def get_delete_l7rule_flow():
    return _get_l7_rules_flows().get_delete_l7rule_flow()


def get_update_l7rule_flow():
    return _get_l7_rules_flows().get_update_l7rule_flow()


def get_create_listener_flow(flavor_dict=None):
    return _get_listener_flows().get_create_listener_flow(flavor_dict=flavor_dict)


def get_create_all_listeners_flow(flavor_dict=None):
    return _get_listener_flows().get_create_all_listeners_flow(
        flavor_dict=flavor_dict)


def get_delete_listener_flow(flavor_dict=None):
    return _get_listener_flows().get_delete_listener_flow(flavor_dict=flavor_dict)


def get_update_listener_flow(flavor_dict=None):
    return _get_listener_flows().get_update_listener_flow(flavor_dict=flavor_dict)


def get_create_member_flow():
    return _get_m_flows().get_create_member_flow()


def get_delete_member_flow():
    return _get_m_flows().get_delete_member_flow()


def get_update_member_flow():
    return _get_m_flows().get_update_member_flow()


def get_batch_update_members_flow(old_members, new_members, updated_members):
    return _get_m_flows().get_batch_update_members_flow(old_members, new_members,
                                                        updated_members)


def get_create_pool_flow():
    return _get_p_flows().get_create_pool_flow()


def get_delete_pool_flow():
    return _get_p_flows().get_delete_pool_flow()


def get_update_pool_flow():
    return _get_p_flows().get_update_pool_flow()
