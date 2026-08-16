# octavia_loxilb_driver/schema/octavia_intent/_adapter.py

"""Adapter: octavia-lib provider data-model object -> intent-model kwargs.

The provider-driver entry points receive ``octavia_lib.api.drivers.data_models``
objects, NOT the clean dicts the Phase-02 intent models were unit-tested against.
Those objects differ from the intent contract in three ways (all live-confirmed
on c5.metal 2026-06-01 — every loxilb LB-create failed at ``model_validate``):

1. **Primary-key name.** octavia-lib names the PK ``<resource>_id``
   (``loadbalancer_id``, ``listener_id``, ``pool_id``, ``member_id``,
   ``healthmonitor_id``); the intent models call it ``id``.
2. **Unset sentinel.** Unprovided optional fields are the ``UnsetType`` sentinel
   (``data_models.Unset``), not ``None`` — ``strict=True`` rejects it. Using
   ``to_dict(render_unsets=False)`` OMITS those so the intent defaults apply.
3. **Superset of fields.** octavia-lib carries fields the v1 intent does not model
   (``flavor``, ``pools``, ``vip_qos_policy_id``, ``vip_sg_ids``,
   ``default_pool_id`` …). ``to_dict`` includes the SET ones, so the intent models
   use ``extra="ignore"`` to tolerate the real (superset) contract — the actual
   v1 policy is enforced by the translator gate, not by ``extra="forbid"``.

``normalize(model_name, obj)`` returns intent-ready kwargs. It is level-aware: it
renames ONLY the PK at each nesting level, so an FK that the child intent legitimately
keeps (e.g. ``Member.pool_id``, ``HealthMonitor.pool_id``) is preserved.
"""

from typing import Any

# Per intent model: (octavia-lib PK field name, {nested_field: child_model_name}).
# Nested children are recursed so their own PKs are renamed too.
_SPEC = {
    "LoadBalancer": ("loadbalancer_id", {"listeners": "Listener"}),
    "Listener": ("listener_id", {"default_pool": "Pool"}),
    "Pool": (
        "pool_id",
        {"members": "Member", "healthmonitor": "HealthMonitor"},
    ),
    "Member": ("member_id", {}),
    "HealthMonitor": ("healthmonitor_id", {}),
}


def _flatten_vip(d: dict) -> None:
    """Flatten a nested ``vip`` mapping into the intent's flat ``vip_*`` fields.

    The provider-side octavia-lib ``LoadBalancer`` carries a flat ``vip_address``,
    but the controller worker rebuilds the intent from Octavia's DB ORM object
    (``octavia.common.data_models.LoadBalancer``), whose ``to_dict`` emits a NESTED
    ``vip`` dict (``{'ip_address': ..., 'subnet_id': ..., 'network_id': ...,
    'port_id': ...}``) and NO flat ``vip_address``. Without this, ``vip_address``
    is "Field required". Live-confirmed c5.metal 2026-06-01.
    """
    vip = d.get("vip")
    if not isinstance(vip, dict):
        return
    mapping = {
        "vip_address": "ip_address",
        "vip_subnet_id": "subnet_id",
        "vip_network_id": "network_id",
        "vip_port_id": "port_id",
    }
    for intent_key, vip_key in mapping.items():
        if d.get(intent_key) in (None, "", {}):
            val = vip.get(vip_key)
            if val is not None:
                d[intent_key] = val


def _to_plain(obj: Any) -> Any:
    """octavia data-model / octavia-lib object -> plain dict.

    Both octavia-lib provider objects and Octavia DB ORM objects expose a
    ``to_dict``; the ORM one accepts ``**kwargs`` so ``render_unsets`` is simply
    ignored. A plain dict (unit tests / clean callers) passes straight through.
    """
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict"):
        return obj.to_dict(recurse=True, render_unsets=False)
    return obj


def merge_update(model_name: str, old_obj: Any, new_obj: Any) -> Any:
    """Intent-ready kwargs for an UPDATE: old state overlaid with the new
    object's SET fields.

    Bug #32: octavia-lib hands the provider an update object carrying ONLY the
    changed attributes — every other field is the ``UnsetType`` sentinel, which
    ``to_dict(render_unsets=False)`` omits. Validating that partial object alone
    raises pydantic ``Field required`` on unchanged-but-required fields (e.g.
    ``project_id`` / ``pool_id`` / ``type`` for HealthMonitor; live-confirmed
    c5.metal 2026-06-01 on the second update in test_RR_HTTP_healthmonitor_update
    and test_http_listener_update). Overlaying the new object's set fields onto
    the OLD full object yields the resulting state with all required fields
    present. The worker re-applies these onto the fresh DB object regardless, so
    sending the merged (rather than delta) intent is behaviourally consistent.
    """
    old_d = _to_plain(old_obj)
    new_d = _to_plain(new_obj)
    if isinstance(old_d, dict) and isinstance(new_d, dict):
        merged: dict[str, Any] = {**old_d, **new_d}
    else:
        merged = new_d
    return normalize(model_name, merged)


def normalize(model_name: str, obj: Any) -> Any:
    """Return intent-ready kwargs for ``model_name`` from an octavia-lib object/dict."""
    d = _to_plain(obj)
    if not isinstance(d, dict):
        return d
    d = dict(d)  # copy — never mutate the caller's object

    pk, nested = _SPEC[model_name]

    # 1. PK rename (only if octavia's PK is present and 'id' not already set).
    if pk in d and "id" not in d:
        d["id"] = d.pop(pk)

    # 1b. Flatten a nested ORM `vip` mapping into the intent's flat vip_* fields
    #     (LoadBalancer only — the ORM emits {'vip': {...}}, not vip_address).
    if model_name == "LoadBalancer":
        _flatten_vip(d)

    # 1c. HealthMonitor.type value normalization (bug #28). octavia-lib's
    #     canonical value for the UDP probe is the HYPHENATED 'UDP-CONNECT'
    #     (lib_consts.HEALTH_MONITOR_UDP_CONNECT), but this driver's intent
    #     Literal and the translator probe-map use the underscored internal
    #     spelling 'UDP_CONNECT'. Translate the inbound value so model_validate
    #     accepts the real Octavia value. Live-confirmed c5.metal 2026-06-01:
    #     a UDP health monitor created via tempest 500'd with a pydantic
    #     literal_error on input_value='UDP-CONNECT'.
    if model_name == "HealthMonitor" and d.get("type") == "UDP-CONNECT":
        d["type"] = "UDP_CONNECT"

    # 2. Drop empty-dict AND None values: the Octavia ORM/octavia-lib objects
    #    carry many fields as {} (e.g. availability_zone) or None (e.g.
    #    connection_limit, description) that a strict intent field rejects
    #    (Optional[str] won't accept {}; int won't accept None). Dropping them
    #    lets the intent model's own default re-apply (e.g. connection_limit=-1,
    #    description=None). A field the intent genuinely requires is unaffected —
    #    it won't be None on a real object, and if it were, "Field required" is
    #    the correct error. Live-confirmed c5.metal 2026-06-01.
    for key in [k for k, v in d.items() if v == {} or v is None]:
        d.pop(key, None)

    # 2b. Drop the EXPANDED flavor/availability_zone metadata DICTs. At the
    #     octavia-lib provider boundary, ``loadbalancer.flavor`` and
    #     ``loadbalancer.availability_zone`` are the fully-expanded metadata
    #     mappings (e.g. {'loadbalancer_topology': 'ACTIVE_STANDBY'} /
    #     {'compute_zone': 'az1'}). The intent model carries only the scalar
    #     ``flavor_id`` and an Optional[str] ``availability_zone`` — a dict here
    #     raises a pydantic string_type error (live-repro 09-02). The expanded
    #     dicts are threaded to the worker via the RPC cast kwargs by
    #     ``loadbalancer_create``, so dropping them from the intent is safe.
    if model_name == "LoadBalancer":
        for meta_key in ("flavor", "availability_zone"):
            if isinstance(d.get(meta_key), dict):
                d.pop(meta_key, None)

    # 3. Recurse into nested children so their PKs are renamed too.
    for field, child in nested.items():
        if field not in d or d[field] is None:
            continue
        val = d[field]
        if isinstance(val, list):
            d[field] = [normalize(child, x) for x in val]
        else:
            d[field] = normalize(child, val)

    return d
