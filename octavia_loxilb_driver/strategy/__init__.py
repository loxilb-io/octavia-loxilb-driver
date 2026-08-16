"""Strategy package for LoxiLB backend deployment topologies (ARCH-01).

Public re-exports:

- ``BackendStrategy`` — abstract base class defining the strategy interface.
- ``SubDrivers`` — ``NamedTuple`` of (lb, listener, pool, member, healthmonitor).
- ``ExternalClusterStrategy`` — functional Phase-3 default (no-op bootstrap/teardown).
- ``AmphoraStyleStrategy`` — Phase-4 placeholder (all methods raise NotImplementedError).
"""

from octavia_loxilb_driver.strategy.amphora_style import AmphoraStyleStrategy
from octavia_loxilb_driver.strategy.base import BackendStrategy, SubDrivers
from octavia_loxilb_driver.strategy.external_cluster import ExternalClusterStrategy

__all__ = [
    "AmphoraStyleStrategy",
    "BackendStrategy",
    "ExternalClusterStrategy",
    "SubDrivers",
]
