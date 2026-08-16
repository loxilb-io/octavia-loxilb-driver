"""Regression test for bug #34 (deepest root cause): listener-update task
parameter name must match the flow store key.

Live root cause (debug/listener-update-vm-unreachable.md):
TaskFlow derives a task's requirements from its ``execute()`` parameter names.
The listener-update flow store provides the changed attributes under
``constants.UPDATE_DICT`` ('update_dict'), and every sibling update task
(LB/Pool/Member/HealthMonitor) names that parameter ``update_dict``. But
``UpdateListenerInLoxiLB.execute`` named it ``listener_updates``, so TaskFlow
demanded a store key ``listener_updates`` that nothing produced and raised
``MissingDependencies: requires ['listener_updates']`` — wedging every listener
update in PENDING_UPDATE until the 300s tempest timeout (issue #34).

This test pins the execute() contract without needing a live TaskFlow engine
(taskflow/networkx aren't importable in the pure-python dev env).
"""

import inspect

from octavia_loxilb_driver.tests.unit import base


class TestUpdateListenerTaskRequires(base.TestCase):
    """bug #34 — UpdateListenerInLoxiLB.execute must take ``update_dict``."""

    def test_execute_param_matches_store_key(self):
        # Imported lazily: loxilb_tasks pulls in taskflow, which may be skipped
        # in environments without it. Skip cleanly rather than error.
        try:
            from octavia_loxilb_driver.controller.worker.tasks import (
                loxilb_tasks,
            )
        except Exception as exc:  # pragma: no cover - env-dependent
            self.skipTest(f"loxilb_tasks not importable in this env: {exc}")

        sig = inspect.signature(loxilb_tasks.UpdateListenerInLoxiLB.execute)
        params = set(sig.parameters)
        self.assertIn(
            "update_dict",
            params,
            "UpdateListenerInLoxiLB.execute must accept 'update_dict' to match "
            "the flow store key constants.UPDATE_DICT (bug #34)",
        )
        self.assertNotIn(
            "listener_updates",
            params,
            "UpdateListenerInLoxiLB.execute must NOT use 'listener_updates' — "
            "TaskFlow would demand a non-existent store key (bug #34)",
        )
