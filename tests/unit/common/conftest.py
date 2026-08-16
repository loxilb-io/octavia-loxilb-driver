# tests/unit/common/conftest.py
"""Fixtures for tests/unit/common/.

Auto-patches ``DriverLibrary._check_for_socket_ready`` to a no-op so that
``driver_lib.DriverLibrary()`` succeeds in unit tests without a running
octavia-driver-agent UNIX socket.  Also resets the ``_DRIVER_LIBRARY``
module-level singleton before each test so that tests are isolated from
one another (status_pusher uses a lazy-init singleton).
"""

from unittest import mock

import pytest


@pytest.fixture(autouse=True)
def _no_driver_agent_socket(monkeypatch):
    """Suppress the socket-existence check in DriverLibrary.__init__.

    Without this fixture, ``driver_lib.DriverLibrary()`` calls
    ``_check_for_socket_ready`` which retries 30x waiting for a UNIX socket
    that does not exist in the CI / unit-test environment.  The resulting
    wait (~274 s) makes the test suite unusably slow.

    This fixture patches the check to a no-op and also resets the
    ``status_pusher._DRIVER_LIBRARY`` singleton so each test starts clean.
    """
    # Suppress the socket check so DriverLibrary() can be constructed.
    with mock.patch(
        "octavia_lib.api.drivers.driver_lib.DriverLibrary._check_for_socket_ready",
        return_value=None,
    ):
        # Reset the singleton so each test is independent.
        try:
            import octavia_loxilb_driver.common.status_pusher as sp

            original = sp._DRIVER_LIBRARY
            sp._DRIVER_LIBRARY = None
        except ImportError:
            original = None
            sp = None

        yield

        # Restore singleton state after the test (important for the reload test).
        if sp is not None:
            sp._DRIVER_LIBRARY = original
