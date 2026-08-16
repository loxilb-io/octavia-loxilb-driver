"""TDD reproduction for debug session ``round2-autoheal-latency``.

Two regressions are pinned here:

1. PRIMARY/CONTRIBUTING — ``_teardown_dead_node`` builds a ``dict`` keyed by the
   raw openstacksdk ``Server`` object. Real ``Server`` objects are UNHASHABLE
   (``__hash__ = None``), so the dict comprehension raises
   ``TypeError: unhashable type: 'Server'`` BEFORE the dead VM is ever
   identified -> the dead VM is never reaped. The existing tests in
   ``test_amphora_style.py`` use ``MagicMock`` servers, which ARE hashable, so
   they go green while production fails (unit-green / contract-wrong). These
   tests use an explicitly UNHASHABLE Server-like stand-in that mirrors
   openstacksdk's ``Server`` so the regression is actually caught.

2. The un-reaped dead VM is why ``_establish_bfd_peering`` resolves "only 1/2
   nodes", BFD never establishes, and the auto-heal ``_wait_bfd_up`` gate spins
   the FULL ``vm_boot_timeout`` (600s) — blocking the single-threaded
   HeartbeatService loop and starving round-2 dead-node detection (~10 min).
   The second test class pins the requirement that auto-heal must NOT block the
   detection loop for the full ``vm_boot_timeout``.
"""

import unittest
from unittest.mock import MagicMock, patch

# Reuse the heavily-stubbed import environment + strategy factory from the main
# amphora_style test module (it installs all the octavia.* / taskflow stubs at
# import time and exposes _make_strategy / _server_with_idx).
from octavia_loxilb_driver.tests.unit.strategy import test_amphora_style as base


class _UnhashableServer:
    """A Nova ``Server`` stand-in that is UNHASHABLE like openstacksdk's Server.

    openstacksdk ``Server`` (a ``resource.Resource`` subclass) sets
    ``__hash__ = None``, so it cannot be used as a dict key or set member. A
    plain ``MagicMock`` is hashable and therefore HIDES the bug — that is
    exactly why the prior unit tests passed while the live worker raised
    ``TypeError: unhashable type: 'Server'``.
    """

    __hash__ = None  # type: ignore[assignment]

    def __init__(self, server_id, self_idx):
        self.id = server_id
        from octavia_loxilb_driver.common import openstack_sdk_utils
        if self_idx is None:
            self.metadata = {}
        else:
            self.metadata = {
                openstack_sdk_utils.LOXILB_SELF_IDX_META_KEY: str(self_idx)
            }


class TestTeardownDeadNodeUnhashableServer(unittest.TestCase):
    """``_teardown_dead_node`` must not choke on unhashable Server objects.

    Reuses ``TestAmphoraStyleStrategy._make_strategy`` (which installs the
    sub-driver patches via ``self.addCleanup``) WITHOUT re-running the whole base
    suite — bind it as an unbound method so only these two cases execute.
    """

    _make_strategy = base.TestAmphoraStyleStrategy._make_strategy

    def test_teardown_dead_node_handles_unhashable_servers(self):
        """REGRESSION (live): a real openstacksdk Server is unhashable, so the
        ``{srv: ...}`` dict comprehension in ``_teardown_dead_node`` raises
        ``TypeError: unhashable type: 'Server'`` and the dead VM is NEVER
        reaped. The method must instead identify and delete the dead node by id.
        """
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-unhash-1"
        survivor = _UnhashableServer("srv-survivor", 0)
        dead = _UnhashableServer("srv-dead", 1)

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            from octavia_loxilb_driver.common import openstack_sdk_utils as real
            mock_sdk.LOXILB_SELF_IDX_META_KEY = real.LOXILB_SELF_IDX_META_KEY
            mock_sdk.get_server_self_idx.side_effect = real.get_server_self_idx
            mock_sdk.list_loxilb_servers_for_lb.return_value = [survivor, dead]

            # Before the fix this raises TypeError: unhashable type inside the
            # dict comprehension; after the fix it deletes the dead node by id.
            strategy._teardown_dead_node(intent, dead_idx=1, conn=MagicMock())

            mock_sdk.delete_vm.assert_called_once()
            self.assertEqual(mock_sdk.delete_vm.call_args.args[1], "srv-dead")

    def test_teardown_dead_node_unhashable_never_deletes_survivor(self):
        """Even with unhashable servers and the dead node listed FIRST, the
        survivor (matched by --self metadata) is never deleted."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-unhash-2"
        dead = _UnhashableServer("srv-dead", 1)        # position 0
        survivor = _UnhashableServer("srv-survivor", 0)  # position 1

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            from octavia_loxilb_driver.common import openstack_sdk_utils as real
            mock_sdk.LOXILB_SELF_IDX_META_KEY = real.LOXILB_SELF_IDX_META_KEY
            mock_sdk.get_server_self_idx.side_effect = real.get_server_self_idx
            mock_sdk.list_loxilb_servers_for_lb.return_value = [dead, survivor]

            strategy._teardown_dead_node(intent, dead_idx=1, conn=MagicMock())

            mock_sdk.delete_vm.assert_called_once()
            self.assertEqual(mock_sdk.delete_vm.call_args.args[1], "srv-dead")


class TestFailoverPairBfdTimeoutBound(unittest.TestCase):
    """debug round2-autoheal-latency PRIMARY fix: failover_pair must thread a
    caller-supplied bfd_timeout into _wait_bfd_up so the auto-heal rebuild does
    not block the single-threaded HeartbeatService loop for the full
    vm_boot_timeout (which delayed round-2 dead-node detection ~10 min live).
    """

    _make_strategy = base.TestAmphoraStyleStrategy._make_strategy

    def test_failover_pair_threads_bfd_timeout_to_wait_bfd_up(self):
        strategy = self._make_strategy()
        # vm_boot_timeout is the (large) default; the auto-heal path must NOT use
        # it — it must use the bounded bfd_timeout passed by the caller.
        self.config.vm_boot_timeout = 600

        intent = MagicMock()
        intent.id = "lb-bound-amph"
        intent.vip_subnet_id = "subnet-x"
        intent.vip_port_id = "port-x"

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ), patch(
            "octavia.db.api.get_session", return_value=MagicMock()
        ), patch(
            "octavia.db.repositories.LoadBalancerRepository"
        ) as mock_repo, patch(
            "octavia.api.drivers.utils."
            "db_loadbalancer_to_provider_loadbalancer",
            return_value=MagicMock(),
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoadBalancer"
        ) as mock_lb_cls:
            mock_repo.return_value.get.return_value = MagicMock()
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.10"

            # Stub everything the rebuild touches so we isolate the BFD wait.
            strategy._teardown_dead_node = MagicMock()
            strategy._rebuild_node = MagicMock()
            strategy._replay_tree_onto_node = MagicMock()
            strategy._establish_bfd_peering = MagicMock()
            strategy._pin_vip_on_master = MagicMock()
            strategy._wait_bfd_up = MagicMock(return_value=True)

            strategy.failover_pair("lb-bound-amph", dead_idx=1, bfd_timeout=90)

            strategy._wait_bfd_up.assert_called_once()
            _, kwargs = strategy._wait_bfd_up.call_args
            self.assertEqual(kwargs.get("timeout_override"), 90)


if __name__ == "__main__":
    unittest.main()
