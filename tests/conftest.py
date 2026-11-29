"""Temporary resources for CLI/config tests; never use an operational database."""
import json

import pytest
from shapely.geometry import box, mapping


@pytest.fixture(autouse=True)
def config_geography(tmp_path):
    data = tmp_path / 'data'
    data.mkdir()
    for name, geometry in [('land', box(12, 41, 14, 43)), ('waters', box(11, 40, 15, 44))]:
        (data / f'italy_{name}.geojson').write_text(json.dumps(mapping(geometry)))
