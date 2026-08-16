# octavia_loxilb_driver/db/exceptions.py
"""Custom exceptions for the LoxiLB driver DB layer."""

from octavia_loxilb_driver.common.exceptions import LoxiLBDriverException


class MigrationError(LoxiLBDriverException):
    """Raised on corrupt legacy JSON or other migration failure."""


class MigrationRequiredError(LoxiLBDriverException):
    """Raised when the DB schema is not at the latest head revision."""
