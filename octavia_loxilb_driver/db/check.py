# octavia_loxilb_driver/db/check.py
"""Boot-time schema-head verification for the LoxiLB driver DB layer.

Raises MigrationRequiredError if the connected DB is not at the latest Alembic
revision. Called from cmd/loxilb_controller_worker.py BEFORE cotyledon starts so
failures surface as a clean systemd 'Service entered failed state' rather than an
infinite cotyledon restart loop (RESEARCH Pattern 5, Assumption A7, T-02-04).
"""

import os

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from oslo_log import log as logging
from sqlalchemy.engine import Engine

from octavia_loxilb_driver.db import exceptions as db_exc

LOG = logging.getLogger(__name__)

# Derive the migrations directory relative to this file's location so the path
# is stable regardless of the process working directory.
_HERE = os.path.dirname(os.path.abspath(__file__))
ALEMBIC_INI_PATH = os.path.join(_HERE, "alembic.ini")
SCRIPT_LOCATION = os.path.join(_HERE, "migrations")


def assert_schema_at_head(engine: Engine) -> None:
    """Raise MigrationRequiredError if DB schema is not at the latest head revision.

    Uses 'loxilb_alembic_version' as the version table — NOT the default
    'alembic_version' which is owned by Octavia core (RESEARCH Pitfall 3).

    Args:
        engine: SQLAlchemy Engine pointing at the Octavia DB.

    Returns:
        None on success.

    Raises:
        MigrationRequiredError: if current revision != head_rev.
    """
    alembic_cfg = Config(ALEMBIC_INI_PATH)
    alembic_cfg.set_main_option("script_location", SCRIPT_LOCATION)
    alembic_cfg.set_main_option("version_table", "loxilb_alembic_version")

    script = ScriptDirectory.from_config(alembic_cfg)
    head_rev = script.get_current_head()

    with engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn, opts={"version_table": "loxilb_alembic_version"}
        )
        current_rev = ctx.get_current_revision()

    if current_rev != head_rev:
        msg = (
            f"LoxiLB DB schema mismatch: current={current_rev}, "
            f"expected={head_rev}. "
            "Run: octavia-loxilb-db-manage upgrade head"
        )
        LOG.error(msg)
        raise db_exc.MigrationRequiredError(msg)

    LOG.info(
        "loxilb:LoxiLB DB schema at head revision %s", head_rev
    )
    return None
