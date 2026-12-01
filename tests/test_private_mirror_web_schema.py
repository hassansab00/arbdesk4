"""The browser's mirror schema must describe the writer's real row-date columns."""
import json
from pathlib import Path

import private_archive_incremental as writer


def test_private_mirror_browser_schema_tracks_writer():
    root = Path(__file__).resolve().parents[1]
    actual = json.loads((root / "web/lib/mirrorSpecs.json").read_text())
    expected = {
        name: {
            "kind": spec["kind"],
            # The joined date is not serialized into bands CSV records.
            "time_column": None if spec.get("via") else spec.get("time", spec.get("date")),
        }
        for name, spec in writer.TABLES.items()
    }
    assert actual == expected
