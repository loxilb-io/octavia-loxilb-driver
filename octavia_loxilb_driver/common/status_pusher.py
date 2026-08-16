"""Process-wide DriverLibrary status pusher (D-50/D-51)."""

from __future__ import annotations

import threading

import tenacity
from octavia_lib.api.drivers import driver_lib
from octavia_lib.api.drivers import exceptions as driver_exceptions
from oslo_log import log as logging
from tenacity import retry_if_exception_type, stop_after_attempt, wait_exponential

LOG = logging.getLogger(__name__)

_DRIVER_LIBRARY_LOCK = threading.Lock()
_DRIVER_LIBRARY: driver_lib.DriverLibrary | None = None


def _get_driver_library() -> driver_lib.DriverLibrary:
    """Lazily initialise and return the process-wide DriverLibrary singleton.

    Lazy init avoids opening the Octavia driver-agent UNIX socket at
    module-import time, which would fail in unit-test environments.

    Double-checked locking pattern ensures thread-safety under the threading
    RPC executor used by ConsumerService (CR-02 / executor='threading').
    """
    global _DRIVER_LIBRARY
    if _DRIVER_LIBRARY is None:
        with _DRIVER_LIBRARY_LOCK:
            if _DRIVER_LIBRARY is None:
                _DRIVER_LIBRARY = driver_lib.DriverLibrary()
    return _DRIVER_LIBRARY


@tenacity.retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=4),
    reraise=True,
    retry=retry_if_exception_type(driver_exceptions.UpdateStatusError),
)
def _push(status: dict) -> None:
    """Call DriverLibrary.update_loadbalancer_status with tenacity retry.

    Retries up to 3 times on UpdateStatusError with exponential back-off.
    reraise=True so the caller can decide whether to swallow or propagate.
    """
    _get_driver_library().update_loadbalancer_status(status)


def _resource_dict(
    res_id: str,
    provisioning_status: str,
    operating_status: str | None = None,
    fault_string: str | None = None,
) -> dict:
    """Build a single DriverLibrary status resource dict."""
    resource: dict = {"id": res_id, "provisioning_status": provisioning_status}
    if operating_status is not None:
        resource["operating_status"] = operating_status
    if fault_string is not None:
        resource["fault_string"] = fault_string
    return resource


def push_status_batch(payload: dict) -> None:
    """Push a combined multi-resource status payload in a single call.

    Bug #17: a sub-resource operation (member/pool/HM create, update, delete)
    causes octavia-api to flip the WHOLE ancestor chain — LB, listener(s),
    pool — to ``PENDING_UPDATE`` alongside the operated resource. Pushing only
    the resource + parent LB to ACTIVE (the old per-call path) left the
    intermediate listener(s) and pool stuck in PENDING_UPDATE forever, which
    in turn made octavia-api reject any follow-up op on the pool with
    HTTP 409 "Pool is immutable". Sending one combined payload resets the
    entire locked chain atomically.

    ``payload`` is a DriverLibrary status dict keyed by resource collection
    (``loadbalancers`` / ``listeners`` / ``pools`` / ``members`` /
    ``healthmonitors``), each mapping to a list of resource dicts. Empty
    collections are dropped. Never propagates into the TaskFlow engine
    (Pitfall 3).
    """
    payload = {k: v for k, v in payload.items() if v}
    if not payload:
        return
    try:
        _push(payload)
    except driver_exceptions.UpdateStatusError:
        LOG.warning(
            "loxilb: batch status push failed after 3 attempts: %s",
            driver_exceptions.UpdateStatusError.__name__,
        )
    except Exception as exc:
        LOG.warning(
            "loxilb: unexpected batch status push failure: %s",
            type(exc).__name__,
        )


def push_lb_status(
    lb_id: str,
    provisioning_status: str | None,
    operating_status: str | None = None,
    fault_string: str | None = None,
) -> None:
    """Push load-balancer status to Octavia via DriverLibrary.

    Retries 3x on UpdateStatusError, then logs a WARNING and returns None
    (Pitfall 3 — must NOT propagate into TaskFlow engine).

    T-03-02-01 note: fault_string is stored in the payload but must NOT be
    included in log messages to avoid leaking LoxiLB API credentials or
    tokens that may appear in exception tracebacks.

    :param lb_id: Octavia load-balancer UUID.
    :param provisioning_status: e.g. 'ACTIVE', 'ERROR', 'DELETED'.
    :param operating_status: optional e.g. 'ONLINE', 'OFFLINE'.
    :param fault_string: optional user-facing fault detail (Plan 03-06).
    """
    resource: dict = {"id": lb_id}
    # D-11: heartbeat passes provisioning_status=None so the field is OMITTED
    # entirely — heartbeat must NEVER update provisioning_status (T-04-05-01).
    if provisioning_status is not None:
        resource["provisioning_status"] = provisioning_status
    if operating_status is not None:
        resource["operating_status"] = operating_status
    if fault_string is not None:
        resource["fault_string"] = fault_string
    payload: dict = {"loadbalancers": [resource]}
    try:
        _push(payload)
    except driver_exceptions.UpdateStatusError:
        # T-03-02-01: log only the resource id, NOT the fault_string content.
        LOG.warning(
            "loxilb: status push failed for lb=%s after 3 attempts: %s",
            lb_id,
            driver_exceptions.UpdateStatusError.__name__,
        )
    except Exception as exc:
        LOG.warning(
            "loxilb: unexpected status push failure lb=%s: %s",
            lb_id,
            type(exc).__name__,
        )


def push_listener_status(
    listener_id: str,
    provisioning_status: str,
    operating_status: str | None = None,
    fault_string: str | None = None,
) -> None:
    """Push listener status to Octavia via DriverLibrary.

    :param listener_id: Octavia listener UUID.
    :param provisioning_status: e.g. 'ACTIVE', 'ERROR', 'DELETED'.
    :param operating_status: optional e.g. 'ONLINE', 'OFFLINE'.
    :param fault_string: optional user-facing fault detail.
    """
    resource: dict = {
        "id": listener_id,
        "provisioning_status": provisioning_status,
    }
    if operating_status is not None:
        resource["operating_status"] = operating_status
    if fault_string is not None:
        resource["fault_string"] = fault_string
    payload: dict = {"listeners": [resource]}
    try:
        _push(payload)
    except driver_exceptions.UpdateStatusError:
        LOG.warning(
            "loxilb: status push failed for listener=%s after 3 attempts: %s",
            listener_id,
            driver_exceptions.UpdateStatusError.__name__,
        )
    except Exception as exc:
        LOG.warning(
            "loxilb: unexpected status push failure listener=%s: %s",
            listener_id,
            type(exc).__name__,
        )


def push_pool_status(
    pool_id: str,
    provisioning_status: str,
    operating_status: str | None = None,
    fault_string: str | None = None,
) -> None:
    """Push pool status to Octavia via DriverLibrary.

    :param pool_id: Octavia pool UUID.
    :param provisioning_status: e.g. 'ACTIVE', 'ERROR', 'DELETED'.
    :param operating_status: optional e.g. 'ONLINE', 'OFFLINE'.
    :param fault_string: optional user-facing fault detail.
    """
    resource: dict = {
        "id": pool_id,
        "provisioning_status": provisioning_status,
    }
    if operating_status is not None:
        resource["operating_status"] = operating_status
    if fault_string is not None:
        resource["fault_string"] = fault_string
    payload: dict = {"pools": [resource]}
    try:
        _push(payload)
    except driver_exceptions.UpdateStatusError:
        LOG.warning(
            "loxilb: status push failed for pool=%s after 3 attempts: %s",
            pool_id,
            driver_exceptions.UpdateStatusError.__name__,
        )
    except Exception as exc:
        LOG.warning(
            "loxilb: unexpected status push failure pool=%s: %s",
            pool_id,
            type(exc).__name__,
        )


def push_member_status(
    member_id: str,
    provisioning_status: str,
    operating_status: str | None = None,
    fault_string: str | None = None,
) -> None:
    """Push member status to Octavia via DriverLibrary.

    :param member_id: Octavia member UUID.
    :param provisioning_status: e.g. 'ACTIVE', 'ERROR', 'DELETED'.
    :param operating_status: optional e.g. 'ONLINE', 'OFFLINE'.
    :param fault_string: optional user-facing fault detail.
    """
    resource: dict = {
        "id": member_id,
        "provisioning_status": provisioning_status,
    }
    if operating_status is not None:
        resource["operating_status"] = operating_status
    if fault_string is not None:
        resource["fault_string"] = fault_string
    payload: dict = {"members": [resource]}
    try:
        _push(payload)
    except driver_exceptions.UpdateStatusError:
        LOG.warning(
            "loxilb: status push failed for member=%s after 3 attempts: %s",
            member_id,
            driver_exceptions.UpdateStatusError.__name__,
        )
    except Exception as exc:
        LOG.warning(
            "loxilb: unexpected status push failure member=%s: %s",
            member_id,
            type(exc).__name__,
        )


def push_hm_status(
    hm_id: str,
    provisioning_status: str,
    operating_status: str | None = None,
    fault_string: str | None = None,
) -> None:
    """Push health-monitor status to Octavia via DriverLibrary.

    :param hm_id: Octavia health-monitor UUID.
    :param provisioning_status: e.g. 'ACTIVE', 'ERROR', 'DELETED'.
    :param operating_status: optional e.g. 'ONLINE', 'OFFLINE'.
    :param fault_string: optional user-facing fault detail.
    """
    resource: dict = {
        "id": hm_id,
        "provisioning_status": provisioning_status,
    }
    if operating_status is not None:
        resource["operating_status"] = operating_status
    if fault_string is not None:
        resource["fault_string"] = fault_string
    payload: dict = {"healthmonitors": [resource]}
    try:
        _push(payload)
    except driver_exceptions.UpdateStatusError:
        LOG.warning(
            "loxilb: status push failed for healthmonitor=%s after 3 attempts: %s",
            hm_id,
            driver_exceptions.UpdateStatusError.__name__,
        )
    except Exception as exc:
        LOG.warning(
            "loxilb: unexpected status push failure healthmonitor=%s: %s",
            hm_id,
            type(exc).__name__,
        )
