# Copyright 2025 LoxiLB
# Licensed under the Apache License, Version 2.0

from octavia.db import repositories as repo
from oslo_log import log as logging
from taskflow import task

LOG = logging.getLogger(__name__)


class UpdateLoadBalancerInDB(task.Task):
    """Task to update load balancer status in database."""

    def __init__(self, provisioning_status=None, operating_status=None, **kwargs):
        self.provisioning_status = provisioning_status
        self.operating_status = operating_status
        super().__init__(**kwargs)
        self.lb_repo = repo.LoadBalancerRepository()

    def execute(self, loadbalancer, **kwargs):
        """No-op status placeholder — driver-agent owns LB status (bug #11).

        Status is pushed solely via the LoxiLBStatusListener -> Octavia
        driver-agent socket. The previous direct DB write here used a
        non-committing ``db_apis.get_session()`` that never committed and
        leaked a row lock on the ``load_balancer`` row, blocking the
        driver-agent's own status write (30s UpdateStatusError -> LB stuck
        PENDING_CREATE). Retained as a flow placeholder so existing
        requires/provides wiring is unchanged.
        """
        # Bug #18: this no-op runs inside flows that may bind ``loadbalancer``
        # to None (e.g. the delete flow). Never dereference .id unguarded — a
        # crash here would fail the entire flow for a task that does nothing.
        LOG.debug(
            "loxilb: UpdateLoadBalancerInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(loadbalancer, "id", None),
        )


class MarkLoadBalancerDeletedInDB(task.Task):
    """Task to mark load balancer as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.lb_repo = repo.LoadBalancerRepository()

    def execute(self, loadbalancer, **kwargs):
        """No-op DELETED placeholder — driver-agent owns status (bugs #11/#22).

        Bug #22: the previous direct ``repo.update(... DELETED)`` here used a
        non-committing ``db_apis.get_session()`` that leaked a row lock on the
        ``load_balancer`` row and DEADLOCKED against the driver-agent's own
        status write (DBDeadlock: Lock wait timeout). The terminal DELETED
        status is pushed solely via the LoxiLBStatusListener (operation=
        'delete') -> driver-agent, exactly as create/update ACTIVE is. Retained
        as a flow placeholder so requires/provides wiring is unchanged.
        """
        LOG.debug(
            "loxilb: MarkLoadBalancerDeletedInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(loadbalancer, "id", None),
        )
        
class UpdateListenerInDB(task.Task):
    """Task to update listener status in database."""

    def __init__(self, provisioning_status=None, operating_status=None, **kwargs):
        self.provisioning_status = provisioning_status
        self.operating_status = operating_status
        super().__init__(**kwargs)
        self.listener_repo = repo.ListenerRepository()

    def execute(self, listener, **kwargs):
        """No-op status placeholder — driver-agent owns listener status (bug #11)."""
        LOG.debug(
            "loxilb: UpdateListenerInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(listener, "id", None),
        )


class MarkListenerDeletedInDB(task.Task):
    """Task to mark listener as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.listener_repo = repo.ListenerRepository()

    def execute(self, listener, **kwargs):
        """No-op DELETED placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkListenerDeletedInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(listener, "id", None),
        )


class UpdatePoolInDB(task.Task):
    """Task to update pool status in database."""

    def __init__(self, provisioning_status=None, operating_status=None, **kwargs):
        self.provisioning_status = provisioning_status
        self.operating_status = operating_status
        super().__init__(**kwargs)
        self.pool_repo = repo.PoolRepository()

    def execute(self, pool, **kwargs):
        """No-op status placeholder — driver-agent owns pool status (bug #11)."""
        LOG.debug(
            "loxilb: UpdatePoolInDB no-op for %s (status owned by driver-agent)",
            getattr(pool, "id", None),
        )


class MarkPoolDeletedInDB(task.Task):
    """Task to mark pool as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.pool_repo = repo.PoolRepository()

    def execute(self, pool, **kwargs):
        """No-op DELETED placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkPoolDeletedInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(pool, "id", None),
        )


class UpdateMemberInDB(task.Task):
    """Task to update member status in database."""

    def __init__(self, provisioning_status=None, operating_status=None, **kwargs):
        self.provisioning_status = provisioning_status
        self.operating_status = operating_status
        super().__init__(**kwargs)
        self.member_repo = repo.MemberRepository()

    def execute(self, member, **kwargs):
        """No-op status placeholder — driver-agent owns member status (bug #11)."""
        LOG.debug(
            "loxilb: UpdateMemberInDB no-op for %s (status owned by driver-agent)",
            getattr(member, "id", None),
        )


class MarkMemberDeletedInDB(task.Task):
    """Task to mark member as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.member_repo = repo.MemberRepository()

    def execute(self, member, **kwargs):
        """No-op DELETED placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkMemberDeletedInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(member, "id", None),
        )


class UpdateHealthMonitorInDB(task.Task):
    """Task to update health monitor status in database."""

    def __init__(self, provisioning_status=None, operating_status=None, **kwargs):
        self.provisioning_status = provisioning_status
        self.operating_status = operating_status
        super().__init__(**kwargs)
        self.health_mon_repo = repo.HealthMonitorRepository()

    def execute(self, health_monitor, **kwargs):
        """No-op status placeholder — driver-agent owns HM status (bug #11)."""
        LOG.debug(
            "loxilb: UpdateHealthMonitorInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(health_monitor, "id", None),
        )


class MarkHealthMonitorDeletedInDB(task.Task):
    """Task to mark health monitor as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.health_mon_repo = repo.HealthMonitorRepository()

    def execute(self, health_monitor, **kwargs):
        """No-op DELETED placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkHealthMonitorDeletedInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(health_monitor, "id", None),
        )


class UpdateL7PolicyInDB(task.Task):
    """Task to update L7 policy status in database."""

    def __init__(self, provisioning_status=None, operating_status=None, **kwargs):
        self.provisioning_status = provisioning_status
        self.operating_status = operating_status
        super().__init__(**kwargs)
        self.l7policy_repo = repo.L7PolicyRepository()

    def execute(self, l7policy, **kwargs):
        """No-op status placeholder — driver-agent owns L7 policy status (bug #11)."""
        LOG.debug(
            "loxilb: UpdateL7PolicyInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(l7policy, "id", None),
        )


class MarkL7PolicyDeletedInDB(task.Task):
    """Task to mark L7 policy as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.l7policy_repo = repo.L7PolicyRepository()

    def execute(self, l7policy, **kwargs):
        """No-op DELETED placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkL7PolicyDeletedInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(l7policy, "id", None),
        )


class UpdateL7RuleInDB(task.Task):
    """Task to update L7 rule status in database."""

    def __init__(self, provisioning_status=None, operating_status=None, **kwargs):
        self.provisioning_status = provisioning_status
        self.operating_status = operating_status
        super().__init__(**kwargs)
        self.l7rule_repo = repo.L7RuleRepository()

    def execute(self, l7rule, **kwargs):
        """No-op status placeholder — driver-agent owns L7 rule status (bug #11)."""
        LOG.debug(
            "loxilb: UpdateL7RuleInDB no-op for %s (status owned by driver-agent)",
            getattr(l7rule, "id", None),
        )


class MarkL7RuleDeletedInDB(task.Task):
    """Task to mark L7 rule as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.l7rule_repo = repo.L7RuleRepository()

    def execute(self, l7rule, **kwargs):
        """No-op DELETED placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkL7RuleDeletedInDB no-op for %s "
            "(status owned by driver-agent)",
            getattr(l7rule, "id", None),
        )


class MarkChildObjectsDeletedInDB(task.Task):
    """Task to mark all child objects of a load balancer as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.listener_repo = repo.ListenerRepository()
        self.pool_repo = repo.PoolRepository()
        self.l7policy_repo = repo.L7PolicyRepository()

    def execute(self, loadbalancer, **kwargs):
        """No-op placeholder — driver-agent owns status (bugs #11/#22).

        Bug #22: the per-child ``repo.update(... DELETED)`` writes here used
        non-committing sessions that leaked row locks and deadlocked against
        the driver-agent. The cascade subtree is now reported DELETED via the
        LoxiLBStatusListener batch push (controller_worker collects the child
        IDs and passes them to the listener).
        """
        LOG.debug(
            "loxilb: MarkChildObjectsDeletedInDB no-op for lb=%s "
            "(status owned by driver-agent)",
            getattr(loadbalancer, "id", None),
        )


class MarkL7PoliciesDeletedInDB(task.Task):
    """Task to mark all L7 policies of a listener as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.l7policy_repo = repo.L7PolicyRepository()
        self.l7rule_repo = repo.L7RuleRepository()

    def execute(self, listener, **kwargs):
        """No-op placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkL7PoliciesDeletedInDB no-op for listener=%s "
            "(status owned by driver-agent)",
            getattr(listener, "id", None),
        )


class MarkL7RulesDeletedInDB(task.Task):
    """Task to mark all L7 rules of an L7 policy as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.l7rule_repo = repo.L7RuleRepository()

    def execute(self, l7policy, **kwargs):
        """No-op placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkL7RulesDeletedInDB no-op for l7policy=%s "
            "(status owned by driver-agent)",
            getattr(l7policy, "id", None),
        )


class MarkPoolChildrenDeletedInDB(task.Task):
    """Task to mark all child objects of a pool as deleted in database."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.member_repo = repo.MemberRepository()
        self.health_mon_repo = repo.HealthMonitorRepository()

    def execute(self, pool, **kwargs):
        """No-op placeholder — driver-agent owns status (bugs #11/#22)."""
        LOG.debug(
            "loxilb: MarkPoolChildrenDeletedInDB no-op for pool=%s "
            "(status owned by driver-agent)",
            getattr(pool, "id", None),
        )