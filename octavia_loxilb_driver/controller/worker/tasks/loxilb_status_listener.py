"""LoxiLBStatusListener — single chokepoint for DriverLibrary pushes (D-49).

This module defines the TaskFlow listener that bridges TaskFlow engine events
to DriverLibrary status updates via ``status_pusher``.  All DriverLibrary
calls from TaskFlow callbacks funnel through this class — no task module
should import ``status_pusher`` directly.

Convention for terminal tasks (Open Question Q2 from 03-RESEARCH.md):
The simplest viable approach is adopted here:

  * ``_flow_receiver`` handles flow-level SUCCESS / FAILURE / REVERTED
    transitions.  This is the primary status-push path and is sufficient for
    Plan 03-06 status-transition tests.
  * ``_task_receiver`` logs at DEBUG level only.  Plan 03-06 will extend it
    if per-task granularity is needed once the terminal-task convention (task
    name suffix vs. flow-store inspection) is settled via the spike documented
    in 03-RESEARCH.md §Open Questions Q2.

Threat model:
  T-03-02-02 — DriverLibrary socket failures are silently swallowed by
  ``status_pusher`` (D-51); this listener must NEVER propagate an exception
  back into the TaskFlow engine (Pitfall 3).
  T-03-06-05 — Buggy listener that raises into TaskFlow could corrupt
  downstream LB state — each push call is wrapped in try/except.
"""

from oslo_log import log as logging
from taskflow.listeners import base as tf_listener_base

from octavia_loxilb_driver.common import status_pusher

LOG = logging.getLogger(__name__)

# Maps resource_type → the appropriate push helper from status_pusher.
_PUSH_FUNCS = {
    "loadbalancer": status_pusher.push_lb_status,
    "listener": status_pusher.push_listener_status,
    "pool": status_pusher.push_pool_status,
    "member": status_pusher.push_member_status,
    "healthmonitor": status_pusher.push_hm_status,
}

# Maps resource_type → the DriverLibrary status-payload collection key.
_PAYLOAD_KEY = {
    "loadbalancer": "loadbalancers",
    "listener": "listeners",
    "pool": "pools",
    "member": "members",
    "healthmonitor": "healthmonitors",
}


class LoxiLBStatusListener(tf_listener_base.Listener):
    """TaskFlow listener that pushes resource status via DriverLibrary.

    Single attachment point for TaskFlow engine state notifications.
    Receives flow- and task-level state changes and translates them into
    DriverLibrary ``update_loadbalancer_status`` calls via ``status_pusher``.

    Extended in Plan 03-06 to cover all 5 resource types and the
    ``operation`` kwarg so the listener knows whether SUCCESS maps to
    ``ACTIVE`` (create/update) or ``DELETED`` (delete).

    On flow SUCCESS:
      - create/update → push ``ACTIVE`` (operating_status=``ONLINE``) for
        the specific resource AND ``ACTIVE`` for the parent LB.
      - delete → push ``DELETED`` for the specific resource AND ``ACTIVE``
        for the parent LB (LB is now consistent after the delete).

    On flow FAILURE/REVERTED:
      - push ``ERROR`` for the specific resource AND ``ERROR`` for the
        parent LB with the fault_string from the result detail.

    Pitfall 3 invariant: every push call is wrapped in try/except so that
    DriverLibrary socket failures NEVER propagate back into the TaskFlow
    engine (T-03-06-05 / T-03-02-02).

    Methods:
        _flow_receiver: Called on flow-level state changes (SUCCESS, FAILURE,
            REVERTED). Primary status-push path.
        _task_receiver: Called on task-level state changes.  DEBUG stub only.
    """

    def __init__(
        self,
        engine,
        lb_id,
        resource_type="loadbalancer",
        resource_id=None,
        operation="create",
        parent_listener_ids=None,
        parent_pool_id=None,
        child_ids=None,
        resource_operating_status="ONLINE",
    ):
        """Initialise the listener.

        :param engine: TaskFlow engine instance to attach to.
        :param lb_id: Octavia load-balancer UUID — used for parent LB status
            pushes on every CRUD outcome regardless of ``resource_type``.
        :param resource_type: One of 'loadbalancer', 'listener', 'pool',
            'member', 'healthmonitor'.  Determines which ``push_*`` helper is
            called on task SUCCESS.
        :param resource_id: UUID of the resource identified by ``resource_type``.
            Defaults to ``lb_id`` when ``resource_type == 'loadbalancer'``.
        :param operation: One of 'create', 'update', 'delete'.  Controls the
            terminal provisioning_status on SUCCESS: 'ACTIVE' for
            create/update, 'DELETED' for delete.
        :param parent_listener_ids: Bug #17 — list of ancestor listener UUIDs
            that octavia-api also flipped to PENDING_UPDATE for this op (e.g.
            the listener(s) above a pool/member/HM). Reset to ACTIVE on SUCCESS
            so the chain does not hang.
        :param parent_pool_id: Bug #17 — ancestor pool UUID locked for this op
            (e.g. the pool above a member/HM). Reset to ACTIVE on SUCCESS.
        :param child_ids: Bug #22 — for a cascade loadbalancer delete, a dict
            of the descendant resource UUIDs ({'listeners': [...], 'pools':
            [...], 'members': [...], 'healthmonitors': [...]}) that must be
            reported DELETED alongside the LB. The flow's direct DB writes were
            removed (deadlock), so the driver-agent push is the sole authority.
        :param resource_operating_status: Bug #29/#31 — the operating_status to
            push for the operated resource on create/update SUCCESS. Octavia's
            API (exercised by octavia-tempest-plugin) expects OFFLINE for an
            admin_state_up=false resource and NO_MONITOR for a member in a pool
            with no health monitor; only the healthy default is ONLINE. The
            caller computes it from the loaded DB object; this listener no longer
            hardcodes ONLINE. Ancestors and the parent LB stay ONLINE.
        """
        super().__init__(engine)
        self._lb_id = lb_id
        self._resource_type = resource_type
        self._resource_id = resource_id if resource_id is not None else lb_id
        self._operation = operation
        self._parent_listener_ids = list(parent_listener_ids or [])
        self._parent_pool_id = parent_pool_id
        self._child_ids = dict(child_ids or {})
        self._resource_operating_status = resource_operating_status or "ONLINE"

    def _task_receiver(self, state, details):
        """Receive task-level state change notifications.

        Currently a DEBUG stub — Plan 03-06 will extend this once the terminal
        task convention (name suffix vs. flow-store inspection) is settled per
        03-RESEARCH.md Open Question Q2.

        :param state: TaskFlow task state string (e.g. 'SUCCESS', 'FAILURE').
        :param details: Mapping of state transition metadata.
        """
        LOG.debug(
            "loxilb: LoxiLBStatusListener._task_receiver state=%s "
            "lb_id=%s resource_type=%s resource_id=%s",
            state,
            self._lb_id,
            self._resource_type,
            self._resource_id,
        )

    def _flow_receiver(self, state, details):
        """Receive flow-level state change notifications.

        Pushes status updates via ``status_pusher``:
          * FAILURE / REVERTED → push ERROR for the resource and parent LB.
          * SUCCESS → push ACTIVE (create/update) or DELETED (delete) for
            the resource, then ACTIVE for the parent LB.

        Every push call is wrapped in try/except so this method NEVER raises
        into TaskFlow (Pitfall 3 invariant / T-03-06-05).

        :param state: TaskFlow flow state string.
        :param details: Mapping of state transition metadata; may include
            'result' key containing the exception that caused failure.
        """
        LOG.debug(
            "loxilb: LoxiLBStatusListener._flow_receiver state=%s "
            "lb_id=%s resource_type=%s resource_id=%s operation=%s",
            state,
            self._lb_id,
            self._resource_type,
            self._resource_id,
            self._operation,
        )

        if state in ("FAILURE", "REVERTED"):
            fault = details.get("result", "unknown error")
            # WR-09: truncate to 256 chars to prevent leaking full tracebacks
            # (which may contain LoxiLB API credentials or internal IPs) into
            # the Octavia DriverLibrary fault_string payload.
            fault_str = str(fault)[:256]
            LOG.warning(
                "loxilb: flow %s for lb=%s resource_type=%s resource_id=%s; "
                "pushing ERROR status",
                state,
                self._lb_id,
                self._resource_type,
                self._resource_id,
            )
            self._push_chain(
                resource_status="ERROR",
                # Bug #17: the operated resource and the parent LB carry the
                # ERROR; intermediate ancestors that octavia-api locked but
                # did NOT fail are released back to ACTIVE so they don't hang.
                lb_status="ERROR",
                ancestor_status="ACTIVE",
                fault_string=fault_str,
            )

        elif state == "SUCCESS":
            resource_status = "DELETED" if self._operation == "delete" else "ACTIVE"
            LOG.debug(
                "loxilb: flow SUCCESS for lb=%s resource_type=%s; pushing %s",
                self._lb_id,
                self._resource_type,
                resource_status,
            )
            self._push_chain(
                resource_status=resource_status,
                lb_status="ACTIVE",
                ancestor_status="ACTIVE",
            )

    def _push_chain(
        self, resource_status, lb_status, ancestor_status, fault_string=None
    ):
        """Push the operated resource, its locked ancestors, and the parent LB
        in a single combined DriverLibrary call.

        Bug #17: octavia-api flips the whole ancestor chain (LB → listener(s)
        → pool → resource) to PENDING_UPDATE for sub-resource ops. Resetting
        only the resource + LB left the intermediate listener(s)/pool stuck,
        triggering HTTP 409 "immutable" on the next op. ``parent_listener_ids``
        / ``parent_pool_id`` are the locked ancestors above this resource.

        Every push is funnelled through the Pitfall-3-safe status_pusher
        helpers (which swallow socket failures), and this method itself never
        raises into the TaskFlow engine.
        """
        try:
            online = "ONLINE" if ancestor_status == "ACTIVE" else None
            payload: dict = {}

            # The operated resource. Bug #29/#31: use the caller-computed
            # operating_status (OFFLINE for admin-down, NO_MONITOR for a member
            # whose pool has no health monitor) instead of a blanket ONLINE.
            res_op = (
                self._resource_operating_status
                if resource_status == "ACTIVE"
                else None
            )
            res_dict = status_pusher._resource_dict(
                self._resource_id,
                resource_status,
                operating_status=res_op,
                fault_string=fault_string if resource_status == "ERROR" else None,
            )
            payload.setdefault(_PAYLOAD_KEY[self._resource_type], []).append(
                res_dict
            )

            # Locked ancestor listener(s).
            for lid in self._parent_listener_ids:
                payload.setdefault("listeners", []).append(
                    status_pusher._resource_dict(
                        lid, ancestor_status, operating_status=online
                    )
                )

            # Locked ancestor pool.
            if self._parent_pool_id:
                payload.setdefault("pools", []).append(
                    status_pusher._resource_dict(
                        self._parent_pool_id,
                        ancestor_status,
                        operating_status=online,
                    )
                )

            # Bug #22: cascade-delete descendants reported with the same
            # terminal status as the operated resource (DELETED for a cascade
            # LB delete). Only the LB-delete path populates child_ids.
            for coll, ids in self._child_ids.items():
                for cid in ids or []:
                    payload.setdefault(coll, []).append(
                        status_pusher._resource_dict(cid, resource_status)
                    )

            # Parent LB (skip when the resource IS the LB — already added).
            if self._resource_type != "loadbalancer":
                lb_online = "ONLINE" if lb_status == "ACTIVE" else None
                payload.setdefault("loadbalancers", []).append(
                    status_pusher._resource_dict(
                        self._lb_id,
                        lb_status,
                        operating_status=lb_online,
                        fault_string=fault_string if lb_status == "ERROR" else None,
                    )
                )

            status_pusher.push_status_batch(payload)
        except Exception as exc:
            # Pitfall 3: never raise into the TaskFlow engine.
            LOG.warning(
                "loxilb: listener chain push (lb=%s %s=%s) failed: %s",
                self._lb_id,
                self._resource_type,
                self._resource_id,
                type(exc).__name__,
            )
