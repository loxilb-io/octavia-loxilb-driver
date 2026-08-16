# octavia_loxilb_driver/tests/unit/common/test_protocol_service_key_roundtrip.py
"""WR-01 regression guard: protocol canonical-form + service-key round-trip.

The dict-native translator (``octavia_to_loxilb._map_protocol``) and the
service-key helper path (``utils.map_octavia_protocol_to_loxilb``) must emit the
SAME canonical lowercase LoxiLB protocol string, otherwise the LB-tier and
listener-tier mapping keys for the same LoxiLB service diverge and later
``get_by_octavia_id`` -> service-key -> ``parse_loxilb_service_key`` round-trips
spuriously raise LoxiLBResourceNotFoundException. These tests pin both
invariants so a future drift between the two protocol maps fails loudly.
"""

import unittest

from octavia_loxilb_driver.common import utils
from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
    _map_protocol,
)

COMMON_PROTOCOLS = [
    "HTTP",
    "HTTPS",
    "TCP",
    "UDP",
    "PROXY",
    "TERMINATED_HTTPS",
    "SCTP",
]


class TestProtocolCanonicalForm(unittest.TestCase):
    """Both protocol-mapping helpers must agree on the LoxiLB string."""

    def test_helpers_agree_on_canonical_protocol(self):
        for proto in COMMON_PROTOCOLS:
            utils_form = utils.map_octavia_protocol_to_loxilb(proto)
            translator_form = _map_protocol(proto).value
            self.assertEqual(
                utils_form,
                translator_form,
                msg=(
                    f"protocol {proto}: utils helper produced {utils_form!r} "
                    f"but translator produced {translator_form!r}; the two "
                    f"service-key construction paths would diverge (WR-01)"
                ),
            )

    def test_canonical_protocol_is_lowercase(self):
        for proto in COMMON_PROTOCOLS:
            self.assertEqual(
                _map_protocol(proto).value,
                _map_protocol(proto).value.lower(),
            )


class TestServiceKeyRoundTrip(unittest.TestCase):
    """get_loxilb_service_key / parse_loxilb_service_key must round-trip."""

    def test_roundtrip_recovers_inputs(self):
        for proto in COMMON_PROTOCOLS:
            loxilb_proto = _map_protocol(proto).value
            key = utils.get_loxilb_service_key(
                "192.168.1.100", 80, loxilb_proto
            )
            parsed = utils.parse_loxilb_service_key(key)
            self.assertEqual(parsed["external_ip"], "192.168.1.100")
            self.assertEqual(parsed["port"], 80)
            self.assertEqual(parsed["protocol"], loxilb_proto)


if __name__ == "__main__":
    unittest.main()
