from unittest.mock import Mock

import pytest

from industflow_starter.db import (
    classify_database,
    describe_write_policy,
    require_analytics_write,
    require_explicit_source_import,
)


def _db(name: str):
    value = Mock()
    value.name = name
    return value


def test_database_roles_and_policy():
    assert classify_database("mip") == "source_read_only"
    assert classify_database("mip_demo") == "analytics_writable"
    assert classify_database("mip_demo_test") == "analytics_writable"
    assert describe_write_policy(_db("mip"))["writesAllowed"] is False


def test_operational_write_rejects_source():
    with pytest.raises(RuntimeError, match="requires a writable analytics database"):
        require_analytics_write(_db("mip"), "test operation")
    require_analytics_write(_db("mip_demo_test"), "test operation")


def test_source_import_requires_explicit_confirmation():
    with pytest.raises(RuntimeError, match="--confirm-source-write"):
        require_explicit_source_import(_db("mip"), False)
    require_explicit_source_import(_db("mip"), True)
