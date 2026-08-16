"""Boot connectivity-probe unit tests (quick 260611-gjx).

Live-proven cold-start RPC consumer race (STATE.md RUN 2 root cause): the
controller-worker's W-3 boot connectivity probe used to call
``api_client.health_check()`` INLINE — before ``cotyledon.ServiceManager()`` —
so on a fresh box where LoxiLB is not yet reachable the probe spent ~26s in
tenacity retries against ``localhost:11111`` and the RPC ConsumerService bound
the ``loxilb_octavia`` queue ~26-30s late. A ``create_load_balancer`` cast that
landed in that window hit the topic exchange with no bound queue and was
silently discarded by RabbitMQ → LB wedged at ``PENDING_CREATE``.

The fix runs the probe in a daemon thread so ``main()`` falls straight through
to construct + run ``cotyledon.ServiceManager()`` without waiting on
``health_check()``. This module proves:

  (a) the probe helper NEVER raises and does NOT emit the "verified" INFO when
      ``health_check()`` raises (the misleading-log fix — INFO must be inside
      the try, after a genuine success);
  (b) the helper emits the "verified" INFO when ``health_check()`` succeeds;
  (c) the call site is non-blocking — spawning the probe via the worker's
      thread path returns control immediately even when ``health_check()``
      blocks forever, and the spawned thread is a daemon that is never joined.

Import handling: ``cmd/loxilb_controller_worker.py`` has heavy module-top
imports (octavia, oslo_reports, openstacksdk) that are not all installed in the
local dev env (documented caveat: local-dev-env-missing-runtime-deps). We
install the shared octavia sys.modules stub (by importing test_amphora_style,
which triggers its module-level ``_install_octavia_stub()``) and stub the
remaining missing deps BEFORE importing the worker module, so the real probe
helper is importable and these tests RUN rather than skip.
"""
import sys
import threading
import types
import unittest
from unittest import mock


def _install_missing_dep_stubs():
    """Stub deps the worker module imports that aren't in the local dev env.

    No-op for any dep already importable (so this is harmless when the full
    runtime IS installed, e.g. on the AWS testbed / CI).
    """
    # octavia.common.service / octavia.db.* etc. come from the shared stub.
    from octavia_loxilb_driver.tests.unit.strategy import (  # noqa: F401
        test_amphora_style,
    )

    for name in ("oslo_reports", "openstacksdk"):
        try:
            __import__(name)
        except Exception:
            sys.modules[name] = types.ModuleType(name)

    # oslo_reports.guru_meditation_report is imported as a submodule.
    if "oslo_reports.guru_meditation_report" not in sys.modules:
        try:
            __import__("oslo_reports.guru_meditation_report")
        except Exception:
            gmr = types.ModuleType("oslo_reports.guru_meditation_report")
            sys.modules["oslo_reports.guru_meditation_report"] = gmr
            sys.modules["oslo_reports"].guru_meditation_report = gmr


def _load_worker_module():
    """Import the real worker module, or None if its runtime is unavailable."""
    try:
        _install_missing_dep_stubs()
        from octavia_loxilb_driver.cmd import loxilb_controller_worker
    except Exception:  # pragma: no cover - env-dependent
        return None
    return loxilb_controller_worker


_VERIFIED_FRAGMENT = "connectivity verified"


class TestBootConnectivityProbe(unittest.TestCase):
    """The extracted ``_run_boot_connectivity_probe`` helper (in-thread body)."""

    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        self.module = _load_worker_module()
        if self.module is None:
            self.skipTest(
                "loxilb_controller_worker not importable in this env "
                "(octavia/oslo_reports runtime required)"
            )

    def _info_calls(self, log):
        return [str(c.args[0]) if c.args else "" for c in log.info.call_args_list]

    def _warning_calls(self, log):
        return [
            str(c.args[0]) if c.args else "" for c in log.warning.call_args_list
        ]

    def test_failure_does_not_raise_and_skips_verified_info(self):
        """health_check() raising => no raise, WARNING logged, no 'verified' INFO."""
        api_client = mock.Mock()
        api_client.health_check.side_effect = RuntimeError("RetryError: boom")

        with mock.patch.object(self.module, "LOG") as log:
            # Must not propagate — boot is strictly non-fatal (W-3).
            self.module._run_boot_connectivity_probe(api_client)

        api_client.health_check.assert_called_once_with()
        infos = self._info_calls(log)
        self.assertFalse(
            any(_VERIFIED_FRAGMENT in m for m in infos),
            "the 'verified' INFO must NOT be emitted after a failed health_check",
        )
        warnings = self._warning_calls(log)
        self.assertTrue(
            any("connectivity probe raised" in m for m in warnings),
            "a WARNING must be emitted when the probe raises",
        )

    def test_unhealthy_return_skips_verified_info(self):
        """health_check() returning False => WARNING, no 'verified' INFO.

        Regression for the live bug (box 3.38.129.23): LoxiLBAPIClient.health_check
        returns a bool (False on an unreachable cluster) and does NOT raise, so a
        bare ``try`` logged "verified" against a dead localhost:11111 endpoint.
        Success must be gated on the RETURN VALUE.
        """
        api_client = mock.Mock()
        api_client.health_check.return_value = False

        with mock.patch.object(self.module, "LOG") as log:
            self.module._run_boot_connectivity_probe(api_client)

        api_client.health_check.assert_called_once_with()
        infos = self._info_calls(log)
        self.assertFalse(
            any(_VERIFIED_FRAGMENT in m for m in infos),
            "the 'verified' INFO must NOT be emitted when health_check returns False",
        )
        warnings = self._warning_calls(log)
        self.assertTrue(
            any("unreachable" in m for m in warnings),
            "a WARNING must be emitted when health_check reports unreachable",
        )

    def test_success_emits_verified_info(self):
        """health_check() succeeding => 'verified' INFO emitted, no WARNING."""
        api_client = mock.Mock()
        api_client.health_check.return_value = True

        with mock.patch.object(self.module, "LOG") as log:
            self.module._run_boot_connectivity_probe(api_client)

        api_client.health_check.assert_called_once_with()
        infos = self._info_calls(log)
        self.assertTrue(
            any(_VERIFIED_FRAGMENT in m for m in infos),
            "the 'verified' INFO must be emitted after a successful health_check",
        )
        warnings = self._warning_calls(log)
        self.assertFalse(
            any("connectivity probe failed" in m for m in warnings),
            "no WARNING should be emitted on a successful probe",
        )

    def test_spawn_is_non_blocking_daemon_thread(self):
        """Spawning the probe returns immediately even if health_check blocks.

        Proves the cold-start race fix: a slow/hung health_check (the live
        ~26s tenacity wall) must NOT delay the call site, and the probe thread
        must be a daemon (so it never keeps the process alive / is never
        joined before sm.run()).
        """
        release = threading.Event()
        started = threading.Event()

        def _blocking_health_check():
            started.set()
            # Block until the test explicitly releases — simulates the live
            # ~26s tenacity retry wall against an unreachable localhost:11111.
            release.wait(timeout=5)

        api_client = mock.Mock()
        api_client.health_check.side_effect = _blocking_health_check

        thread = self.module._spawn_boot_connectivity_probe(api_client)

        # Control returned to us while health_check is still blocked => non-blocking.
        self.assertIsInstance(thread, threading.Thread)
        self.assertTrue(
            thread.daemon, "boot probe thread must be a daemon (never joined)"
        )
        # The probe actually started running in the background.
        self.assertTrue(
            started.wait(timeout=2), "probe thread did not start"
        )
        # The blocking call has NOT returned yet — proof the spawn did not wait.
        self.assertTrue(thread.is_alive())

        # Cleanly release the background thread.
        release.set()
        thread.join(timeout=2)
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
