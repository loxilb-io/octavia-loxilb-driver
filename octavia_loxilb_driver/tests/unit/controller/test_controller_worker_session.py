"""Unit tests for controller_worker DB session lifecycle (#40 pool leak).

Root cause (live c5.metal 2026-06-02): the controller worker acquired DB
sessions via ~40 inline ``db_apis.get_session()`` calls whose returned
SQLAlchemy ``Session`` was never closed. Under oslo.db's enginefacade each
open session holds a checked-out connection until it is closed, so the
QueuePool (size 10 + overflow 20) was permanently exhausted (88 leaked idle
'Sleep' octavia connections observed) and even a single calm LB create failed
with ``QueuePool limit of size 10 overflow 20 reached``.

The fix routes every repo access through ``_repo_get`` / ``_repo_update``
helpers that wrap ``db_apis.get_session()`` in a ``with`` block so the session
is deterministically closed (connection returned to the pool) on every path,
including the error path. ``BaseRepository.get()`` returns a detached
``to_data_model()`` POPO, so closing the session immediately after the call is
safe (no lazy-load / DetachedInstanceError).

These tests assert the session is context-exited (closed) after each helper
call, including when the repo operation raises.

NOTE: importing ``controller_worker`` requires the octavia runtime, so these
tests run in the box venv (/opt/stack/data/venv), not the local macOS env.
"""

import unittest
from unittest import mock


def _bootstrap_octavia_config():
    """Register octavia config opts so the flow import chain succeeds.

    Importing ``controller_worker`` pulls the flow modules, which in turn import
    ``octavia.controller.worker.task_utils`` whose class body reads
    ``CONF.controller_worker.*`` at definition time. Those opts must be
    registered first. Returns True on success, False if octavia is unavailable
    (local macOS dev env) so the tests can skip cleanly.
    """
    try:
        from octavia.common import config as octavia_config
        from oslo_config import cfg

        octavia_config.register_cli_opts()
        cfg.CONF(
            ["--config-file", "/etc/octavia/octavia.conf"], project="octavia"
        )
        return True
    except Exception:
        return False


_OCTAVIA_OK = _bootstrap_octavia_config()


def _make_worker():
    """Build LoxiLBControllerWorker without running __init__ (which does I/O)."""
    from octavia_loxilb_driver.controller import controller_worker

    worker = controller_worker.LoxiLBControllerWorker.__new__(
        controller_worker.LoxiLBControllerWorker
    )
    return controller_worker, worker


@unittest.skipUnless(
    _OCTAVIA_OK, "octavia runtime not importable in this env (run on box venv)"
)


class _CtxSession:
    """A stand-in SQLAlchemy Session supporting the context-manager protocol.

    Records whether __exit__ (i.e. close) was invoked so the test can assert
    the session was deterministically released.
    """

    def __init__(self):
        self.entered = False
        self.exited = False

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, exc_type, exc, tb):
        self.exited = True
        return False  # never suppress exceptions


class TestControllerWorkerSessionLifecycle(unittest.TestCase):
    def setUp(self):
        self.module, self.worker = _make_worker()

    def test_repo_get_closes_session(self):
        """_repo_get must context-exit the session after a successful get."""
        sess = _CtxSession()
        repo = mock.MagicMock()
        repo.get.return_value = mock.sentinel.obj

        with mock.patch.object(
            self.module.db_apis, "get_session", return_value=sess
        ):
            result = self.worker._repo_get(repo, "obj-id")

        self.assertIs(result, mock.sentinel.obj)
        repo.get.assert_called_once_with(sess, id="obj-id")
        self.assertTrue(sess.exited, "session was not closed by _repo_get")

    def test_repo_get_closes_session_on_error(self):
        """_repo_get must close the session even when repo.get raises."""
        sess = _CtxSession()
        repo = mock.MagicMock()
        repo.get.side_effect = RuntimeError("boom")

        with mock.patch.object(
            self.module.db_apis, "get_session", return_value=sess
        ), self.assertRaises(RuntimeError):
            self.worker._repo_get(repo, "obj-id")

        self.assertTrue(
            sess.exited, "session was not closed on the error path"
        )

    def test_repo_update_closes_session(self):
        """_repo_update must context-exit the session after a successful update."""
        sess = _CtxSession()
        repo = mock.MagicMock()

        with mock.patch.object(
            self.module.db_apis, "get_session", return_value=sess
        ):
            self.worker._repo_update(
                repo, "obj-id", provisioning_status="ERROR"
            )

        repo.update.assert_called_once_with(
            sess, "obj-id", provisioning_status="ERROR"
        )
        self.assertTrue(sess.exited, "session was not closed by _repo_update")

    def test_repo_update_closes_session_on_error(self):
        """_repo_update must close the session even when repo.update raises."""
        sess = _CtxSession()
        repo = mock.MagicMock()
        repo.update.side_effect = RuntimeError("boom")

        with mock.patch.object(
            self.module.db_apis, "get_session", return_value=sess
        ), self.assertRaises(RuntimeError):
            self.worker._repo_update(repo, "obj-id", x=1)

        self.assertTrue(
            sess.exited, "session was not closed on the error path"
        )


if __name__ == "__main__":
    unittest.main()
