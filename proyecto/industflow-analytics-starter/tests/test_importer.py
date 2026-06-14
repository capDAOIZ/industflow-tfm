import pytest

from industflow_starter.db import COLLECTIONS, file_for_collection
from industflow_starter.importer import validate_import_inputs


def test_import_preflight_requires_complete_delivery(tmp_path):
    with pytest.raises(FileNotFoundError):
        validate_import_inputs(str(tmp_path), batch_size=1000)

    for collection in COLLECTIONS:
        path = tmp_path / file_for_collection("", collection)
        path.write_text("{}\n", encoding="utf-8")

    paths = validate_import_inputs(str(tmp_path), batch_size=1000)

    assert len(paths) == len(COLLECTIONS)


def test_import_preflight_rejects_invalid_batch_size(tmp_path):
    with pytest.raises(ValueError):
        validate_import_inputs(str(tmp_path), batch_size=0)
