# Copyright 2025 LoxiLB
# Licensed under the Apache License, Version 2.0

import oslo_messaging as messaging
from oslo_concurrency import lockutils
from oslo_config import cfg
from oslo_log import log as logging

from octavia_loxilb_driver.common import constants as loxilb_constants
from octavia_loxilb_driver.controller.controller_worker import LoxiLBControllerWorker

CONF = cfg.CONF
LOG = logging.getLogger(__name__)


def _resolve_lb_id(kwargs):
    """Extract loadbalancer_id from kwargs, falling back to intent_dict.

    CR-08: sub-resource casts from provider_driver.py pass loadbalancer_id
    inside `intent_dict` but not as a top-level kwarg, so
    ``kwargs.get('loadbalancer_id')`` returns None, causing the per-LB lock
    to degenerate to ``loxilb-lb-None`` and serializing ALL operations.

    Resolution order:
    1. Top-level ``loadbalancer_id`` kwarg (LB endpoints use this).
    2. ``intent_dict['loadbalancer_id']`` (sub-resource endpoints).
    3. ``load_balancer_id`` alias (used by some LB endpoints).
    Returns None (with a WARNING logged at call site) if neither is found.
    """
    lb_id = (
        kwargs.get("loadbalancer_id")
        or (kwargs.get("intent_dict") or {}).get("loadbalancer_id")
        or kwargs.get("load_balancer_id")
    )
    return lb_id


def _intent(kwargs):
    """Return the cast ``intent_dict`` (always a dict, never None)."""
    return kwargs.get("intent_dict") or {}


def _resource_id(kwargs, flat_key):
    """Resolve a sub-resource PK (bug #12).

    The provider casts every sub-resource op as ``intent_dict=intent.model_dump()``
    whose PK is the adapter-normalized ``id`` — it does NOT send the flat
    ``<resource>_id`` kwarg the worker-side handlers historically read (which
    therefore arrived as None and crashed the worker lookup). Read ``intent_dict
    ['id']`` first, with the legacy flat kwarg as a back-compat fallback.
    """
    return _intent(kwargs).get("id") or kwargs.get(flat_key)


class Endpoints:
    """RPC endpoints for LoxiLB controller worker.

    Every surviving dispatch method body is wrapped with
    ``lockutils.lock(f"loxilb-lb-{lb_id}", external=False)`` to provide
    intra-process serialization per load balancer (D-68 / RUNTIME-08).

    Cross-process serialization is handled by Phase 2
    ``ResourceMappingStore.with_lb_locked`` (SELECT FOR UPDATE).

    L7 worker-side endpoints (l7policy_*, l7rule_*) have been DELETED per
    B-4 hard MUST: CONTRACT-02 (Plan 03-05) makes the provider raise
    UnsupportedOptionError synchronously so worker-side handlers are
    unreachable dead code.
    """

    # Set the namespace for RPC - must match the namespace used in provider_driver.py
    target = messaging.Target(namespace=loxilb_constants.LOXILB_RPC_NAMESPACE, version='1.0')

    def __init__(self, strategy=None):
        """Initialize the endpoints.

        :param strategy: BackendStrategy instance threaded from ConsumerService
            (D-55). The strategy provides get_sub_drivers() which the worker
            uses for resource-level dispatch.
        """
        self.worker = LoxiLBControllerWorker(strategy=strategy)

    # Load Balancer endpoints
    def create_load_balancer(self, context, **kwargs):
        """Create a load balancer.

        :param context: RPC context
        :param kwargs: Additional arguments (load_balancer_id, loadbalancer_id,
            vip_subnet_id, flavor, loadbalancer_id for lock)
        :returns: None
        """
        LOG.info("Received RPC call to create load balancer")
        # The provider casts create_load_balancer(intent_dict=intent.model_dump()),
        # NOT flat load_balancer_id/vip_subnet_id/flavor kwargs. The intent dump
        # uses the intent field names: PK is 'id' (adapter-normalized from
        # octavia-lib's loadbalancer_id), plus 'vip_subnet_id' and 'flavor_id'.
        # Reading the (absent) flat kwargs sent load_balancer_id=None to the worker
        # -> NoResultFound. Extract from intent_dict, with the legacy flat kwargs as
        # a fallback. Live-confirmed c5.metal 2026-06-01.
        intent_dict = kwargs.get('intent_dict') or {}
        load_balancer_id = (
            intent_dict.get('id')
            or kwargs.get('load_balancer_id')
            or kwargs.get('loadbalancer_id')
        )
        vip_subnet_id = intent_dict.get('vip_subnet_id') or kwargs.get('vip_subnet_id')
        # HA-AS-01 / Pitfall 4: the provider now casts the EXPANDED flavor +
        # availability_zone metadata dicts as top-level kwargs (mirrors the
        # amphora benchmark). Prefer those; fall back to the scalar
        # intent_dict['flavor_id'] only when the expanded flavor is absent
        # (legacy/older cast shape).
        flavor = kwargs.get('flavor')
        if flavor is None:
            flavor = intent_dict.get('flavor_id')
        availability_zone = kwargs.get('availability_zone')
        lb_id = load_balancer_id

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.create_load_balancer(
                    load_balancer_id,
                    vip_subnet_id,
                    flavor,
                    availability_zone=availability_zone,
                )
                LOG.info("Successfully created load balancer %s", load_balancer_id)
            except Exception as e:
                LOG.exception("Failed to create load balancer %s: %s",
                              load_balancer_id, str(e))
                raise

    def delete_load_balancer(self, context, **kwargs):
        """Delete a load balancer.

        :param context: RPC context
        :param kwargs: Additional arguments
        :returns: None
        """
        LOG.info("Received RPC call to delete load balancer")
        # Bug #21: the provider casts delete_load_balancer(intent_dict=..., cascade=...)
        # — the PK is intent_dict['id'], NOT a flat loadbalancer_id kwarg (which the
        # provider never sends). Reading the absent kwarg sent load_balancer_id=None to
        # the worker -> repo.get(id=None) returned None -> the delete flow crashed on
        # loadbalancer.id and wedged the LB in PENDING_DELETE. Mirror create_load_balancer's
        # intent_dict extraction. Live-confirmed c5.metal 2026-06-01.
        intent_dict = kwargs.get('intent_dict') or {}
        load_balancer_id = (
            intent_dict.get('id')
            or kwargs.get('loadbalancer_id')
            or kwargs.get('load_balancer_id')
        )
        cascade = kwargs.get('cascade', False)
        lb_id = load_balancer_id

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.delete_load_balancer(load_balancer_id, cascade)
                LOG.info("Successfully deleted load balancer %s", load_balancer_id)
            except Exception as e:
                LOG.exception("Failed to delete load balancer %s: %s",
                              load_balancer_id, str(e))
                raise

    def update_load_balancer(self, context, **kwargs):
        """Update a load balancer.

        :param context: RPC context
        :param kwargs: Additional arguments
        :returns: None
        """
        LOG.info("Received RPC call to update load balancer")
        # Bug #50 (UPDATE twin of #12/#21): the provider casts
        # update_load_balancer(intent_dict=new_intent.model_dump(),
        # old_intent_dict=...) — it does NOT send a flat 'loadbalancer_id' or
        # 'loadbalancer_updates' kwarg. Reading kwargs.get('loadbalancer_id')
        # returned None, which flowed to _get_db_obj_until_pending_update(
        # self._lb_repo, None) -> _repo_get(id=None)=None -> 60s RetryError ->
        # LOADBALANCER=None in the flow store -> the LB wedged PENDING_UPDATE on
        # the enable path. Extract the PK from intent_dict['id'] and the updates
        # from intent_dict, mirroring the 4 working update endpoints
        # (update_listener/pool/member/health_monitor via _resource_id/_intent).
        load_balancer_id = _resource_id(kwargs, 'loadbalancer_id')
        load_balancer_updates = (
            kwargs.get('loadbalancer_updates') or _intent(kwargs)
        )
        lb_id = load_balancer_id

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.update_load_balancer(load_balancer_id, load_balancer_updates)
                LOG.info("Successfully updated load balancer %s", load_balancer_id)
            except Exception as e:
                LOG.exception("Failed to update load balancer %s: %s",
                              load_balancer_id, str(e))
                raise

    # Listener endpoints
    def create_listener(self, context, **kwargs):
        """Create a listener.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to create listener")
        listener_id = _resource_id(kwargs, 'listener_id')
        lb_id = _resolve_lb_id(kwargs)  # CR-08
        if lb_id is None:
            LOG.error("loxilb: create_listener has no loadbalancer_id — cannot acquire per-LB lock")
            raise ValueError("create_listener: loadbalancer_id is required for per-LB locking")

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.create_listener(listener_id)
                LOG.info("Successfully created listener %s", listener_id)
            except Exception as e:
                LOG.exception("Failed to create listener %s: %s", listener_id, str(e))
                raise

    def delete_listener(self, context, **kwargs):
        """Delete a listener.

        :param context: RPC context
        :param kwargs: Additional arguments including listener_id and loadbalancer_id
        :returns: None
        """
        LOG.info("Received RPC call to delete listener")
        listener_id = _resource_id(kwargs, 'listener_id')
        lb_id = _resolve_lb_id(kwargs)  # CR-08

        if not listener_id:
            LOG.error("Cannot delete listener: No listener_id provided in RPC call")
            raise ValueError("listener_id is required for delete_listener RPC call")

        if lb_id is None:
            LOG.error("loxilb: delete_listener has no loadbalancer_id — cannot acquire per-LB lock")
            raise ValueError("delete_listener: loadbalancer_id is required for per-LB locking")

        LOG.info("Processing delete request for listener %s (loadbalancer_id: %s)",
                 listener_id, lb_id)

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.delete_listener(listener_id)
                LOG.info("Successfully deleted listener %s", listener_id)
            except Exception as e:
                LOG.exception("Failed to delete listener %s: %s", listener_id, str(e))
                raise

    def update_listener(self, context, **kwargs):
        """Update a listener.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to update listener")
        listener_id = _resource_id(kwargs, 'listener_id')
        listener_updates = kwargs.get('listener_updates') or _intent(kwargs)
        lb_id = _resolve_lb_id(kwargs)  # CR-08
        if lb_id is None:
            LOG.error("loxilb: update_listener has no loadbalancer_id — cannot acquire per-LB lock")
            raise ValueError("update_listener: loadbalancer_id is required for per-LB locking")

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.update_listener(listener_id, listener_updates)
                LOG.info("Successfully updated listener %s", listener_id)
            except Exception as e:
                LOG.exception("Failed to update listener %s: %s", listener_id, str(e))
                raise

    # Pool endpoints
    def create_pool(self, context, **kwargs):
        """Create a pool.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to create pool")
        pool_id = _resource_id(kwargs, 'pool_id')
        lb_id = _resolve_lb_id(kwargs)  # CR-08
        if lb_id is None:
            LOG.error("loxilb: create_pool has no loadbalancer_id — cannot acquire per-LB lock")
            raise ValueError("create_pool: loadbalancer_id is required for per-LB locking")

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.create_pool(pool_id)
                LOG.info("Successfully created pool %s", pool_id)
            except Exception as e:
                LOG.exception("Failed to create pool %s: %s", pool_id, str(e))
                raise

    def delete_pool(self, context, **kwargs):
        """Delete a pool.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to delete pool")
        pool_id = _resource_id(kwargs, 'pool_id')
        lb_id = _resolve_lb_id(kwargs)  # CR-08
        if lb_id is None:
            LOG.error("loxilb: delete_pool has no loadbalancer_id — cannot acquire per-LB lock")
            raise ValueError("delete_pool: loadbalancer_id is required for per-LB locking")

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.delete_pool(pool_id)
                LOG.info("Successfully deleted pool %s", pool_id)
            except Exception as e:
                LOG.exception("Failed to delete pool %s: %s", pool_id, str(e))
                raise

    def update_pool(self, context, **kwargs):
        """Update a pool.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to update pool")
        pool_id = _resource_id(kwargs, 'pool_id')
        pool_updates = kwargs.get('pool_updates') or _intent(kwargs)
        lb_id = _resolve_lb_id(kwargs)  # CR-08
        if lb_id is None:
            LOG.error("loxilb: update_pool has no loadbalancer_id — cannot acquire per-LB lock")
            raise ValueError("update_pool: loadbalancer_id is required for per-LB locking")

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.update_pool(pool_id, pool_updates)
                LOG.info("Successfully updated pool %s", pool_id)
            except Exception as e:
                LOG.exception("Failed to update pool %s: %s", pool_id, str(e))
                raise

    # Member endpoints
    def create_member(self, context, **kwargs):
        """Create a member.

        :param context: RPC context
        :param kwargs: Additional arguments including subnet_id and loadbalancer_id
        :returns: None
        """
        LOG.info("Received RPC call to create member")
        member_id = _resource_id(kwargs, 'member_id')
        subnet_id = _intent(kwargs).get('subnet_id') or kwargs.get('subnet_id')
        pool_id = _intent(kwargs).get('pool_id') or kwargs.get('pool_id')
        # bug #12: octavia-lib's Member carries only pool_id (no loadbalancer_id),
        # so resolve the LB from the pool via the worker DB for the per-LB lock.
        lb_id = _resolve_lb_id(kwargs) or self.worker.get_loadbalancer_id_for_pool(pool_id)
        if lb_id is None:
            LOG.warning(
                "loxilb: create_member %s — could not resolve loadbalancer_id "
                "(pool=%s); proceeding without per-LB lock", member_id, pool_id)

        LOG.info("Creating member %s in subnet %s for pool %s",
                 member_id, subnet_id, pool_id)

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                # Pass the additional parameters to the worker
                self.worker.create_member(member_id, subnet_id=subnet_id, pool_id=pool_id)
                LOG.info("Successfully created member %s", member_id)
            except Exception as e:
                LOG.exception("Failed to create member %s: %s", member_id, str(e))
                raise

    def delete_member(self, context, **kwargs):
        """Delete a member.

        :param context: RPC context
        :param kwargs: Additional arguments including subnet_id and loadbalancer_id
        :returns: None
        """
        LOG.info("Received RPC call to delete member")
        member_id = _resource_id(kwargs, 'member_id')
        subnet_id = _intent(kwargs).get('subnet_id') or kwargs.get('subnet_id')
        pool_id = _intent(kwargs).get('pool_id') or kwargs.get('pool_id')
        # bug #12: resolve LB from the pool via the worker DB for the per-LB lock.
        lb_id = _resolve_lb_id(kwargs) or self.worker.get_loadbalancer_id_for_pool(pool_id)
        if lb_id is None:
            LOG.warning(
                "loxilb: delete_member %s — could not resolve loadbalancer_id "
                "(pool=%s); proceeding without per-LB lock", member_id, pool_id)

        LOG.info("Deleting member %s from subnet %s for loadbalancer %s",
                 member_id, subnet_id, lb_id)

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                # Pass the additional parameters to the worker
                self.worker.delete_member(member_id, subnet_id=subnet_id,
                                          loadbalancer_id=lb_id)
                LOG.info("Successfully deleted member %s", member_id)
            except Exception as e:
                LOG.exception("Failed to delete member %s: %s", member_id, str(e))
                raise

    def update_member(self, context, **kwargs):
        """Update a member.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to update member")
        member_id = _resource_id(kwargs, 'member_id')
        member_updates = kwargs.get('member_updates') or _intent(kwargs)
        pool_id = _intent(kwargs).get('pool_id') or kwargs.get('pool_id')
        # bug #12: resolve LB from the pool via the worker DB for the per-LB lock.
        lb_id = _resolve_lb_id(kwargs) or self.worker.get_loadbalancer_id_for_pool(pool_id)
        if lb_id is None:
            LOG.warning(
                "loxilb: update_member %s — could not resolve loadbalancer_id "
                "(pool=%s); proceeding without per-LB lock", member_id, pool_id)

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.update_member(member_id, member_updates)
                LOG.info("Successfully updated member %s", member_id)
            except Exception as e:
                LOG.exception("Failed to update member %s: %s", member_id, str(e))
                raise

    def member_batch_update(self, context, **kwargs):
        """Batch update members — CONTRACT-06 desired-state reconcile.

        CR-01 fix: renamed from ``batch_update_members`` to ``member_batch_update``
        to match the cast name used in ``provider_driver.member_batch_update``.
        Also updated the kwarg shape to accept ``pool_id`` + ``members`` (full
        desired-state list) as cast by the provider, rather than the old
        ``old_member_ids / new_member_ids / updated_members`` split.

        The controller worker's ``member_batch_update`` method receives
        ``pool_id`` and ``members`` and reconciles them against the current DB
        state to derive old/new/updated sets internally.

        :param context: RPC context
        :param kwargs: Expected keys: ``pool_id`` (str), ``members`` (list of
            member dicts in Octavia API shape), ``loadbalancer_id`` (str, for lock).
        :returns: None
        """
        LOG.info("Received RPC call to batch update members")
        pool_id = kwargs.get('pool_id')
        members = kwargs.get('members', [])
        lb_id = _resolve_lb_id(kwargs)  # CR-08
        if lb_id is None:
            LOG.warning(
                "loxilb: member_batch_update has no loadbalancer_id; "
                "proceeding without per-LB lock"
            )

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.member_batch_update(pool_id, members)
                LOG.info("Successfully batch updated members for pool %s", pool_id)
            except Exception as e:
                LOG.exception("Failed to batch update members for pool %s: %s",
                              pool_id, str(e))
                raise

    # Health Monitor endpoints
    def create_health_monitor(self, context, **kwargs):
        """Create a health monitor.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to create health monitor")
        health_monitor_id = _resource_id(kwargs, 'healthmonitor_id')
        pool_id = _intent(kwargs).get('pool_id') or kwargs.get('pool_id')
        # bug #12: octavia-lib's HealthMonitor carries only pool_id — resolve the
        # LB from the pool via the worker DB for the per-LB lock.
        lb_id = _resolve_lb_id(kwargs) or self.worker.get_loadbalancer_id_for_pool(pool_id)
        if lb_id is None:
            LOG.warning(
                "loxilb: create_health_monitor %s — could not resolve loadbalancer_id "
                "(pool=%s); proceeding without per-LB lock", health_monitor_id, pool_id)

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.create_health_monitor(health_monitor_id)
                LOG.info("Successfully created health monitor %s", health_monitor_id)
            except Exception as e:
                LOG.exception("Failed to create health monitor %s: %s",
                              health_monitor_id, str(e))
                raise

    def delete_health_monitor(self, context, **kwargs):
        """Delete a health monitor.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to delete health monitor")
        health_monitor_id = _resource_id(kwargs, 'healthmonitor_id')
        pool_id = _intent(kwargs).get('pool_id') or kwargs.get('pool_id')
        # bug #12: resolve LB from the pool via the worker DB for the per-LB lock.
        lb_id = _resolve_lb_id(kwargs) or self.worker.get_loadbalancer_id_for_pool(pool_id)
        if lb_id is None:
            LOG.warning(
                "loxilb: delete_health_monitor %s — could not resolve loadbalancer_id "
                "(pool=%s); proceeding without per-LB lock", health_monitor_id, pool_id)

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.delete_health_monitor(health_monitor_id)
                LOG.info("Successfully deleted health monitor %s", health_monitor_id)
            except Exception as e:
                LOG.exception("Failed to delete health monitor %s: %s",
                              health_monitor_id, str(e))
                raise

    def update_health_monitor(self, context, **kwargs):
        """Update a health monitor.

        :param context: RPC context
        :param kwargs: Additional arguments including loadbalancer_id for lock
        :returns: None
        """
        LOG.info("Received RPC call to update health monitor")
        health_monitor_id = _resource_id(kwargs, 'healthmonitor_id')
        health_monitor_updates = kwargs.get('healthmonitor_updates') or _intent(kwargs)
        pool_id = _intent(kwargs).get('pool_id') or kwargs.get('pool_id')
        # bug #12: resolve LB from the pool via the worker DB for the per-LB lock.
        lb_id = _resolve_lb_id(kwargs) or self.worker.get_loadbalancer_id_for_pool(pool_id)
        if lb_id is None:
            LOG.warning(
                "loxilb: update_health_monitor %s — could not resolve loadbalancer_id "
                "(pool=%s); proceeding without per-LB lock", health_monitor_id, pool_id)

        with lockutils.lock(f"loxilb-lb-{lb_id}", external=False):
            try:
                self.worker.update_health_monitor(health_monitor_id, health_monitor_updates)
                LOG.info("Successfully updated health monitor %s", health_monitor_id)
            except Exception as e:
                LOG.exception("Failed to update health monitor %s: %s",
                              health_monitor_id, str(e))
                raise

    # Load Balancer Failover endpoint (CONTRACT-07)
    def loadbalancer_failover(self, context, **kwargs):
        """Failover a load balancer via the active BackendStrategy.

        Delegates to ``self.worker.failover_load_balancer(loadbalancer_id)``
        which calls ``self._strategy.failover(loadbalancer_id)``.

        ``ExternalClusterStrategy.failover`` is a no-op (EXT-03, Phase 4
        RUNTIME-10 wires the real ACTIVE-status push).  ``BackendStrategy``
        base raises ``DriverError`` for strategies without an override.

        :param context: RPC context
        :param kwargs: Expected key: ``loadbalancer_id``
        :returns: None
        """
        loadbalancer_id = str(kwargs["loadbalancer_id"])
        LOG.info("Received RPC call to failover load balancer %s", loadbalancer_id)

        with lockutils.lock(f"loxilb-lb-{loadbalancer_id}", external=False):
            try:
                self.worker.failover_load_balancer(loadbalancer_id)
                LOG.info(
                    "Failover completed for load balancer %s", loadbalancer_id
                )
            except Exception as e:
                LOG.exception(
                    "Failed to failover load balancer %s: %s",
                    loadbalancer_id,
                    str(e),
                )
                raise

    # NOTE: L7 Policy and L7 Rule worker-side endpoints have been DELETED (B-4 hard MUST).
    # CONTRACT-02 (Plan 03-05) makes the provider driver raise UnsupportedOptionError
    # synchronously on l7policy_*/l7rule_* calls — these worker handlers were unreachable
    # dead code and are now removed.  Do NOT add them back.
