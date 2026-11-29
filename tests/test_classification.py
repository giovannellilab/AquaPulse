import json
from pathlib import Path

import pytest
from pyproj import Geod, Transformer
from shapely import segmentize, transform
from shapely.geometry import MultiPolygon, Point, Polygon, box

import aquapulse as app
from classification import FILTER_DEFAULTS, Geography, load_geography
from test_aquapulse import NOW, checkpoint, feature, response, session, state


@pytest.fixture
def geography():
    # A mainland, separate island, overlapping waters and a coastal gap.
    return Geography(MultiPolygon([box(12, 41, 13, 43), box(14, 42, 14.1, 42.1)]),
                     box(12.5, 40.5, 14.5, 43.5))


def event(lon=12.8, lat=42, mag=4, depth=10):
    item = feature()
    item['properties'].update(mag=mag, magType='ML', type='earthquake', place='Synthetic')
    item['geometry']['coordinates'] = [lon, lat, depth]
    return item


def test_membership_boundaries_island_and_axis_order(geography):
    for xy in [(12.8, 42), (13, 42), (14.05, 42.05)]:
        assert geography.classify(event(*xy), FILTER_DEFAULTS) == ('onshore', 0, 1, 1)
    assert geography.classify(event(42, 12.8), FILTER_DEFAULTS) == ('outside', None, 0, 0)
    assert geography.classify(event(15, 42), FILTER_DEFAULTS) == ('outside', None, 0, 0)
    assert geography.classify(event(14.5, 43), FILTER_DEFAULTS)[0] == 'offshore'


def test_independent_boundaries_no_tolerance(geography):
    # Land outside the independently sourced waters is still onshore.
    assert geography.classify(event(12.1, 42), FILTER_DEFAULTS)[0] == 'onshore'
    # Waters overlap land: land wins. No automatic snapping across an uncovered gap.
    assert geography.classify(event(12.9, 42), FILTER_DEFAULTS)[0] == 'onshore'
    assert geography.classify(event(12.49, 40.9), FILTER_DEFAULTS)[0] == 'outside'
    assert geography.classify(event(12.5, 40.9), FILTER_DEFAULTS)[2] == 1


def test_distance_geodesic_and_inclusive_offshore_threshold(geography):
    item = event(13.05, 42)
    result = geography.classify(item, FILTER_DEFAULTS)
    # Meridian land edge: geodesic distance to a sampled edge is an independent check.
    geod = Geod(ellps='WGS84')
    reference = min(geod.inv(13.05, 42, 13, 41.999 + i * .000001)[2] for i in range(2001)) / 1000
    assert result[0] == 'nearshore'
    assert result[1] == pytest.approx(reference, abs=.001)
    threshold = FILTER_DEFAULTS | {'max_offshore_distance_km': result[1]}
    assert geography.classify(item, threshold)[3] == 1
    assert geography.classify(item, threshold | {'max_offshore_distance_km': result[1] - .000001})[0] == 'offshore'
    far = geography.classify(event(13.4, 42), FILTER_DEFAULTS)
    assert far[0] == 'offshore' and far[2:] == (1, 0)
    assert geography.classify(event(13.4, 42), FILTER_DEFAULTS | {'max_offshore_distance_km': None})[0::3] == ('nearshore', 1)


@pytest.mark.parametrize('updates,mag,depth,expected', [
    ({'min_magnitude': 4, 'max_magnitude': 4, 'min_depth_km': 10, 'max_depth_km': 10}, 4, 10, 1),
    ({}, 3.999, 10, 0), ({'max_magnitude': 4}, 4.01, 10, 0),
    ({'min_depth_km': 10}, 4, 9.99, 0), ({'max_depth_km': 10}, 4, 10.01, 0),
    ({}, None, 10, 0), ({}, True, 10, 0), ({}, float('nan'), 10, 0),
    ({}, '4', 10, 0), ({'min_magnitude': None}, None, 10, 1),
    ({'max_depth_km': 10}, 4, None, 0), ({}, 4, None, 1),
    ({'include_onshore': False}, 4, 10, 0), ({'magnitude_types': ['Mw']}, 4, 10, 0),
    ({'magnitude_types': ['ML']}, 4, 10, 1), ({'event_types': []}, 4, 10, 0),
])
def test_scientific_constraints(geography, updates, mag, depth, expected):
    assert geography.classify(event(mag=mag, depth=depth), FILTER_DEFAULTS | updates)[3] == expected


def test_types_missing_and_disabled(geography):
    item = event()
    del item['properties']['type']
    del item['properties']['magType']
    assert geography.classify(item, FILTER_DEFAULTS)[3] == 0
    assert geography.classify(item, FILTER_DEFAULTS | {'event_types': None, 'magnitude_types': None})[3] == 1
    assert geography.classify(event(13.05, 42), FILTER_DEFAULTS | {'include_offshore': False})[3] == 0


@pytest.mark.parametrize('section,value', [
    ('filters', None), ('filters', {'unexpected': 1}), ('filters', {'min_magnitude': True}),
    ('filters', {'max_magnitude': float('inf')}), ('filters', {'min_depth_km': -1}),
    ('filters', {'max_offshore_distance_km': -1}), ('filters', {'include_onshore': 1}),
    ('filters', {'magnitude_types': 'ML'}), ('filters', {'event_types': [None]}),
    ('filters', {'min_magnitude': 5, 'max_magnitude': 4}),
    ('filters', {'min_depth_km': 20, 'max_depth_km': 10}),
    ('geography', {'land_polygon': 'missing.geojson'}), ('geography', {'waters_polygon': None}),
])
def test_config_rejections(tmp_path, section, value):
    path = tmp_path / 'config.yaml'
    path.write_text(app.yaml.safe_dump({section: value}))
    with pytest.raises(ValueError):
        app.load_config(path)


def test_paths_and_disabled_constraints(tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text('filters:\n  min_magnitude: null\n  event_types: null\n  max_offshore_distance_km: null\n')
    config = app.load_config(path)
    assert config['geography']['land_polygon'] == str(tmp_path / 'data/italy_land.geojson')
    assert config['filters']['min_magnitude'] is None
    geography, policy = load_geography(config)
    assert geography.classify(event(mag=None), config['filters'])[3] == 1
    assert json.loads(policy)['resource_sha256']['land_polygon']


@pytest.mark.parametrize('land', [Point(12, 42), Polygon(), Polygon([(12, 41), (13, 42), (12, 42), (13, 41), (12, 41)]), box(200, 40, 201, 41)])
def test_resource_validation(land):
    with pytest.raises(ValueError):
        Geography(land, box(12, 40, 15, 44))


def test_revisions_classification_delay_and_no_duplicates(tmp_path, geography, caplog):
    db = app.open_database(tmp_path / 'revisions.sqlite3')
    config = app.DEFAULTS
    item = event(mag=3)
    with caplog.at_level('INFO'):
        app.poll_once(db, config, session(response([item])), NOW, geography)
        delay = db.execute('SELECT detection_delay_s FROM earthquake_catalogue').fetchone()[0]
        item['properties']['mag'] = 4
        app.poll_once(db, config, session(response([item])), NOW, geography)
        assert 'PulseEvent entered reason=revision' in caplog.text
        item['properties']['time'] = '2026-11-28T19:00:00'
        app.poll_once(db, config, session(response([item])), NOW, geography)
        assert db.execute('SELECT detection_delay_s FROM earthquake_catalogue').fetchone()[0] == delay
        assert db.execute('SELECT origin_time FROM earthquake_catalogue').fetchone()[0] == item['properties']['time']
        item['geometry']['coordinates'][2] = 30
        restricted = config | {'filters': FILTER_DEFAULTS | {'max_depth_km': 20}}
        app.poll_once(db, restricted, session(response([item])), NOW, geography)
        assert db.execute('SELECT pulse_event FROM events').fetchone()[0] == 0
        item['geometry']['coordinates'][2] = 10
        app.poll_once(db, config, session(response([item])), NOW, geography)
        item['geometry']['coordinates'][0] = 16
        app.poll_once(db, config, session(response([item])), NOW, geography)
        assert db.execute('SELECT geographic_class, pulse_event FROM events').fetchone() == ('outside', 0)
        before = caplog.text.count('PulseEvent')
        app.poll_once(db, config, session(response([item])), NOW, geography)
        assert caplog.text.count('PulseEvent') == before
    assert db.execute('SELECT count(*) FROM events').fetchone()[0] == 1
    assert db.execute('SELECT count(*) FROM revisions').fetchone()[0] == 6
    db.close()


def test_startup_reclassification_atomicity(tmp_path, geography, caplog):
    db = app.open_database(tmp_path / 'restart.sqlite3')
    app.poll_once(db, app.DEFAULTS, session(response([event()])), NOW, geography)
    originals = db.execute('SELECT * FROM revisions').fetchall(), checkpoint(db)
    restricted = app.DEFAULTS | {'filters': FILTER_DEFAULTS | {'min_magnitude': 5}}
    with caplog.at_level('INFO'):
        app.reclassify(db, restricted, geography, '{"test_policy":1}')
    assert 'PulseEvent left reason=startup reclassification' in caplog.text
    assert db.execute('SELECT pulse_event FROM events').fetchone()[0] == 0
    assert (db.execute('SELECT * FROM revisions').fetchall(), checkpoint(db)) == originals
    db.close()
    db = app.open_database(tmp_path / 'restart.sqlite3')
    with caplog.at_level('INFO'):
        app.reclassify(db, app.DEFAULTS, geography, '{"test_policy":2}')
    assert db.execute('SELECT pulse_event FROM events').fetchone()[0] == 1
    assert len([key for key in state(db) if key.startswith('classification_policy:')]) == 2
    db.execute("CREATE TRIGGER refuse BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'blocked'); END")
    before = state(db)
    with pytest.raises(app.sqlite3.Error):
        app.reclassify(db, restricted, geography, '{"test_policy":3}')
    assert state(db) == before
    assert db.execute('SELECT pulse_event FROM events').fetchone()[0] == 1
    db.close()


def test_failed_poll_rolls_back_classification_and_logs(tmp_path, geography, caplog):
    db = app.open_database(tmp_path / 'atomic.sqlite3')
    app.poll_once(db, app.DEFAULTS, session(response([event(mag=3)])), NOW, geography)
    before = db.execute('SELECT * FROM events').fetchall(), checkpoint(db)
    db.execute("CREATE TRIGGER fail_checkpoint BEFORE INSERT ON state WHEN NEW.key='checkpoint' BEGIN SELECT RAISE(ABORT, 'checkpoint failed'); END")
    with caplog.at_level('INFO'), pytest.raises(app.sqlite3.Error):
        app.poll_once(db, app.DEFAULTS, session(response([event()])), NOW, geography)
    assert (db.execute('SELECT * FROM events').fetchall(), checkpoint(db)) == before
    assert 'PulseEvent entered' not in caplog.text
    assert db.execute('SELECT count(*) FROM revisions').fetchone()[0] == 1
    db.close()


@pytest.fixture(scope='module')
def real_geography():
    root = Path(__file__).resolve().parents[1]
    config = app.load_config(root / 'config.yaml')
    return load_geography(config)[0]


@pytest.mark.parametrize('name,lon,lat,expected', [
    ('Rome',12.4964,41.9028,'onshore'), ('Sicily',14,37.5,'onshore'),
    ('Sardinia',9,40,'onshore'), ('Elba',10.3,42.78,'onshore'),
    ('Lampedusa',12.6,35.5,'onshore'), ('Pantelleria',11.97,36.78,'onshore'),
    ('Stromboli',15.213,38.793,'onshore'), ('France',5.37,43.3,'outside'),
    ('Slovenia',14.5058,46.0569,'outside'), ('international Tyrrhenian',11,39,'outside'),
    ('Ostia coastal water',12.2,41.7,'nearshore'),
])
def test_real_locations(real_geography, name, lon, lat, expected):
    assert real_geography.classify(event(lon,lat), FILTER_DEFAULTS)[0] == expected


def test_real_water_sources_and_distance_convergence(real_geography):
    # Points are selected from each actual Italian source, not invented substitute polygons.
    import io
    import zipfile
    shapefile = pytest.importorskip("shapefile", reason="source validation needs preparation-only pyshp")
    from shapely.geometry import shape
    root = Path(__file__).resolve().parents[1]
    if not (root / 'data/raw/World_12NM_v4_20231025.zip').exists() or not (root / 'data/raw/World_Internal_Waters_v4_20231025.zip').exists():
        pytest.skip('raw Marine Regions archives are intentionally not redistributed')
    for archive in ['World_12NM_v4_20231025.zip', 'World_Internal_Waters_v4_20231025.zip']:
        with zipfile.ZipFile(root / 'data/raw' / archive) as z:
            name = next(n[:-4] for n in z.namelist() if n.endswith('.shp'))
            reader = shapefile.Reader(**{ext:io.BytesIO(z.read(name+'.'+ext)) for ext in ('shp','shx','dbf')})
            source = next(shape(r.shape.__geo_interface__) for r in reader.iterShapeRecords() if r.record.as_dict()['ISO_TER1']=='ITA')
            water = source.difference(real_geography.land).representative_point()
            result = real_geography.classify(event(water.x,water.y), FILTER_DEFAULTS)
            assert result[2] == 1 and result[0] in ('nearshore','offshore')
            local = Transformer.from_crs(4326, f'+proj=aeqd +lat_0={water.y} +lon_0={water.x} +datum=WGS84 +units=m', always_xy=True)
            fine = transform(segmentize(real_geography.land, .001), local.transform, interleaved=False)
            assert abs(Point(0,0).distance(fine)/1000 - result[1]) < .001


def test_new_qualifier_logged_once(tmp_path, geography, caplog):
    db = app.open_database(tmp_path / 'new.sqlite3')
    with caplog.at_level('INFO'):
        app.poll_once(db, app.DEFAULTS, session(response([event()])), NOW, geography)
        app.poll_once(db, app.DEFAULTS, session(response([event()])), NOW, geography)
    assert caplog.text.count('PulseEvent entered reason=new') == 1
    assert 'event_id=1' in caplog.text and 'magnitude_type=ML' in caplog.text
    assert 'geographic_class=onshore' in caplog.text
    assert db.execute('SELECT count(*) FROM revisions').fetchone()[0] == 1
    db.close()


def test_real_exact_coastal_vertex(real_geography):
    # A source boundary coordinate must be included without adding an epsilon.
    coast = max(real_geography.land.geoms, key=lambda part: part.area).exterior.coords[0]
    assert real_geography.classify(event(*coast), FILTER_DEFAULTS)[0] == 'onshore'


def test_legacy_view_replaced_without_losing_records(tmp_path):
    db = app.open_database(tmp_path / 'oldview.sqlite3')
    app.poll_once(db, app.DEFAULTS, session(response([event()])), NOW)
    db.execute('DROP VIEW earthquake_catalogue')
    db.execute('CREATE VIEW earthquake_catalogue AS SELECT event_id FROM events')
    db.close()
    db = app.open_database(tmp_path / 'oldview.sqlite3')
    assert db.execute('SELECT event_id, detection_delay_s FROM earthquake_catalogue').fetchone() == ('1', 0)
    assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    db.close()
