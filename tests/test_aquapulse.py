import copy
from datetime import datetime, timedelta, timezone
import json
import os
from unittest.mock import Mock

import pytest
import requests

import aquapulse as app

NOW = datetime(2026, 11, 28, 20, tzinfo=timezone.utc)


def feature(event_id=1):
    return {"type": "Feature", "properties": {
        "eventId": event_id, "originId": 123, "version": 100,
        "time": "2026-11-28T20:00:00", "mag": 1.2,
        "geojson_creationTime": "2026-11-28T20:00:00",
    }, "geometry": {"type": "Point", "coordinates": [13, 42, 10]}}


def response(features=None, status=200, data=None):
    result = Mock()
    result.__enter__ = Mock(return_value=result)
    result.__exit__ = Mock(return_value=False)
    result.status_code = status
    result.json.return_value = data if data is not None else {"type": "FeatureCollection", "features": features or []}
    return result


@pytest.fixture
def db(tmp_path):
    connection = app.open_database(tmp_path / "test.sqlite3")
    yield connection
    connection.close()


def session(*responses):
    result = Mock()
    result.get.side_effect = responses
    result.headers = {}
    return result


def checkpoint(db):
    return db.execute("SELECT value FROM state WHERE key='checkpoint'").fetchone()


def test_new_unchanged_revised_and_reversion(db):
    original = feature()
    assert app.poll_once(db, app.DEFAULTS, session(response([original])), NOW) == dict(new=1, revised=0, unchanged=0)
    generated = copy.deepcopy(original)
    generated['properties']['geojson_creationTime'] = '2026-11-28T20:05:00'
    assert app.poll_once(db, app.DEFAULTS, session(response([generated])), NOW)['unchanged'] == 1
    changed = copy.deepcopy(generated)
    changed['geometry']['coordinates'][2] = 12
    # Same origin/version can still contain a change.
    assert app.poll_once(db, app.DEFAULTS, session(response([changed])), NOW)['revised'] == 1
    assert app.poll_once(db, app.DEFAULTS, session(response([original])), NOW)['revised'] == 1
    rows = db.execute('SELECT payload_json FROM revisions ORDER BY id').fetchall()
    assert [json.loads(row[0]) for row in rows] == [original, changed, original]
    assert db.execute('SELECT revision_count FROM events').fetchone()[0] == 3


def test_restart_overlap_and_initial_boundary(tmp_path):
    path = tmp_path / 'persistent.sqlite3'
    config = app.DEFAULTS | dict(overlap_minutes=17)
    db = app.open_database(path)
    first = session(response([feature()]))
    app.poll_once(db, config, first, NOW)
    assert first.get.call_args.kwargs['params']['updatedafter'] == app.timestamp(NOW)
    db.close()
    db = app.open_database(path)
    try:
        second = session(response(status=204))
        app.poll_once(db, config, second, NOW + timedelta(minutes=5))
        params = second.get.call_args.kwargs['params']
        assert params['updatedafter'] == app.timestamp(NOW - timedelta(minutes=17))
        assert params['format'] == 'geojson'
        assert params['starttime'] == '1000-01-01T00:00:00'
        assert not any(key in params for key in ('minmag', 'maxmag', 'mindepth', 'maxdepth', 'minlat', 'maxlat'))
        assert datetime.fromisoformat(checkpoint(db)[0]) == NOW + timedelta(minutes=5)
    finally:
        db.close()


@pytest.mark.parametrize('empty', [response(status=204), response([])])
def test_empty_is_success(db, empty):
    assert app.poll_once(db, app.DEFAULTS, session(empty), NOW) == dict(new=0, revised=0, unchanged=0)
    assert checkpoint(db)


@pytest.mark.parametrize('failure', [requests.Timeout('timeout'), requests.ConnectionError('offline'),
                                    requests.HTTPError('429'), requests.HTTPError('503')])
def test_network_failure_keeps_checkpoint(db, failure):
    app.poll_once(db, app.DEFAULTS, session(response([feature()])), NOW)
    before = checkpoint(db)
    with pytest.raises(requests.RequestException):
        app.poll_once(db, app.DEFAULTS, session(failure), NOW + timedelta(minutes=5))
    assert checkpoint(db) == before
    assert db.execute('SELECT count(*) FROM revisions').fetchone()[0] == 1


@pytest.mark.parametrize('data', [{}, {'type': 'FeatureCollection', 'features': None},
                                  {'type': 'FeatureCollection', 'features': [feature(), {}]},
                                  {'type': 'FeatureCollection', 'features': [dict(feature(), properties={})]}])
def test_invalid_response_is_atomic(db, data):
    with pytest.raises(ValueError):
        app.poll_once(db, app.DEFAULTS, session(response(data=data)), NOW)
    assert checkpoint(db) is None
    assert db.execute('SELECT count(*) FROM events').fetchone()[0] == 0


def test_invalid_json_and_http_error(db):
    invalid = response()
    invalid.json.side_effect = requests.exceptions.JSONDecodeError('bad', 'x', 0)
    with pytest.raises(ValueError):
        app.poll_once(db, app.DEFAULTS, session(invalid), NOW)
    bad = response(status=500)
    bad.raise_for_status.side_effect = requests.HTTPError('500')
    with pytest.raises(requests.HTTPError):
        app.poll_once(db, app.DEFAULTS, session(bad), NOW)
    assert checkpoint(db) is None


def test_pagination_and_terminal_204(db):
    config = app.DEFAULTS | dict(page_size=1)
    client = session(response([feature(1)]), response([feature(2)]), response(status=204))
    assert app.poll_once(db, config, client, NOW)['new'] == 2
    assert [c.kwargs['params']['offset'] for c in client.get.call_args_list] == [1, 2, 3]


@pytest.mark.parametrize('tail', [response([feature(1)]), requests.Timeout('page 2 failed')])
def test_failed_or_repeated_page_does_not_save_partial_poll(db, tail):
    with pytest.raises((ValueError, requests.RequestException)):
        app.poll_once(db, app.DEFAULTS | dict(page_size=1), session(response([feature()]), tail), NOW)
    assert checkpoint(db) is None
    assert db.execute('SELECT count(*) FROM events').fetchone()[0] == 0


def test_page_cap_does_not_advance(db):
    with pytest.raises(ValueError, match='max_pages'):
        app.poll_once(db, app.DEFAULTS | dict(page_size=1, max_pages=1), session(response([feature()])), NOW)
    assert checkpoint(db) is None


def test_database_error_rolls_back(db):
    db.execute("CREATE TRIGGER fail BEFORE INSERT ON revisions BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    with pytest.raises(app.sqlite3.Error):
        app.poll_once(db, app.DEFAULTS, session(response([feature()])), NOW)
    assert db.execute('SELECT count(*) FROM events').fetchone()[0] == 0
    assert checkpoint(db) is None


@pytest.mark.parametrize('config', ['[]', 'unknown: true', 'page_size: 20001', 'overlap_minutes: -1',
                                   'timeout_seconds: .nan', 'max_pages: true', 'log_level: BAD'])
def test_bad_config(tmp_path, config):
    path = tmp_path / 'config.yaml'
    path.write_text(config)
    with pytest.raises(ValueError):
        app.load_config(path)


def test_config_path(tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text('database: local.sqlite3\noverlap_minutes: 20\n')
    config = app.load_config(path)
    assert config['database'] == str(tmp_path / 'local.sqlite3')
    assert config['overlap_minutes'] == 20


@pytest.mark.skipif(os.environ.get('AQUAPULSE_LIVE_TEST') != '1', reason='opt-in live INGV test')
def test_live_ingv(tmp_path):
    """Exercise live startup/restart; the upstream catalogue may change between requests."""
    path = tmp_path / 'live.sqlite3'
    config = app.DEFAULTS | dict(page_size=10)
    now = app.utcnow()
    with requests.Session() as client:
        db = app.open_database(path)
        try:
            first = app.poll_once(db, config, client, now)
            count = db.execute('SELECT count(*) FROM events').fetchone()[0]
            assert first['new'] == count
        finally:
            db.close()
        db = app.open_database(path)
        try:
            # An empty forward-looking catalogue is valid; upstream revisions are allowed.
            replay = config | dict(overlap_minutes=24 * 60)
            second = app.poll_once(db, replay, client, now)
            assert db.execute('SELECT count(*) FROM events').fetchone()[0] == count + second['new']
            assert db.execute('SELECT count(*) FROM revisions').fetchone()[0] == count + second['new'] + second['revised']
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert checkpoint(db)
            print(f'Live INGV: {count} new; restart replay: {second}')
        finally:
            db.close()


@pytest.mark.parametrize('fails, expected', [(False, 0), (True, 1)])
def test_once_cli(tmp_path, monkeypatch, fails, expected):
    path = tmp_path / 'config.yaml'
    path.write_text('database: cli.sqlite3\n')
    monkeypatch.setattr('sys.argv', ['aquapulse.py', '--config', str(path), '--once'])
    client = session(requests.Timeout('offline') if fails else response([feature()]))
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(app.requests, 'Session', lambda: client)
    assert app.main() == expected
    db = app.open_database(tmp_path / 'cli.sqlite3')
    try:
        assert bool(checkpoint(db)) is not fails
    finally:
        db.close()


def state(db):
    return dict(db.execute('SELECT key, value FROM state'))


def test_boundary_survives_failed_initial_poll_and_restart(tmp_path):
    path = tmp_path / 'boundary.sqlite3'
    db = app.open_database(path)
    with pytest.raises(requests.Timeout):
        app.poll_once(db, app.DEFAULTS, session(requests.Timeout('offline')), NOW)
    assert state(db)['monitoring_start'] == NOW.isoformat()
    assert checkpoint(db) is None
    db.close()
    db = app.open_database(path)
    try:
        old = feature(2)
        old['properties']['time'] = (NOW - timedelta(microseconds=1)).isoformat()
        client = session(response([old, feature()]))
        app.poll_once(db, app.DEFAULTS, client, NOW + timedelta(hours=2))
        assert client.get.call_args.kwargs['params']['updatedafter'] == app.timestamp(NOW)
        assert db.execute('SELECT event_id FROM events').fetchall() == [('1',)]
        assert state(db)['monitoring_start'] == NOW.isoformat()
    finally:
        db.close()


def test_downtime_and_delayed_publication(db):
    app.poll_once(db, app.DEFAULTS, session(response(status=204)), NOW)
    delayed = feature()
    delayed['properties']['time'] = (NOW + timedelta(minutes=1)).isoformat()
    client = session(response([delayed]))
    app.poll_once(db, app.DEFAULTS, client, NOW + timedelta(days=2))
    assert client.get.call_args.kwargs['params']['updatedafter'] == app.timestamp(NOW - timedelta(minutes=10))
    assert db.execute('SELECT count(*) FROM events').fetchone()[0] == 1


def test_legacy_schema_migration_and_old_revision(tmp_path):
    path = tmp_path / 'legacy.sqlite3'
    db = app.sqlite3.connect(path)
    db.executescript('''
        CREATE TABLE events (event_id TEXT PRIMARY KEY, payload_hash TEXT NOT NULL,
          payload_json TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
          revision_count INTEGER NOT NULL);
        CREATE TABLE revisions (id INTEGER PRIMARY KEY, event_id TEXT NOT NULL REFERENCES events(event_id),
          revision_number INTEGER NOT NULL, observed_at TEXT NOT NULL, payload_hash TEXT NOT NULL,
          payload_json TEXT NOT NULL, UNIQUE(event_id, revision_number));
        CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    ''')
    old = feature()
    old['properties']['time'] = '2020-01-01T00:00:00'
    payload = json.dumps(old)
    digest = app.payload_hash(old)
    db.execute('INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)', ('1', digest, payload, NOW.isoformat(), NOW.isoformat(), 1))
    db.execute('INSERT INTO revisions VALUES (1, ?, 1, ?, ?, ?)', ('1', NOW.isoformat(), digest, payload))
    db.execute("INSERT INTO state VALUES ('checkpoint', ?)", (NOW.isoformat(),))
    db.commit()
    db.close()
    db = app.open_database(path)
    try:
        assert state(db)['monitoring_start'] == NOW.isoformat()
        assert state(db)['last_successful_poll'] == NOW.isoformat()
        old['properties']['mag'] = 2.5
        app.poll_once(db, app.DEFAULTS, session(response([old])), NOW + timedelta(minutes=5))
        assert db.execute('SELECT revision_count FROM events').fetchone()[0] == 2
        assert db.execute('SELECT count(*) FROM revisions').fetchone()[0] == 2
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    finally:
        db.close()


def test_failure_threshold_restart_and_recovery(tmp_path, caplog):
    path = tmp_path / 'health.sqlite3'
    db = app.open_database(path)
    for attempt in range(4):
        with pytest.raises(requests.Timeout):
            app.poll_once(db, app.DEFAULTS, session(requests.Timeout('offline')), NOW + timedelta(minutes=attempt))
        db.close()
        db = app.open_database(path)
        assert state(db)['consecutive_failed_polls'] == str(attempt + 1)
        assert state(db)['most_recent_error'] == app.notifications.safe_error(requests.Timeout('offline'))
        assert checkpoint(db) is None
    assert sum('Monitoring failure:' in r.message for r in caplog.records) == 1
    with caplog.at_level('INFO'):
        app.poll_once(db, app.DEFAULTS, session(response(status=204)), NOW + timedelta(minutes=5))
    assert 'Monitoring recovered after 4' in caplog.text
    health = state(db)
    assert health['consecutive_failed_polls'] == '0'
    assert health['most_recent_error'] == ''
    assert health['last_successful_poll'] == health['checkpoint'] == health['last_attempted_poll']
    db.close()


def test_custom_warning_threshold(db, caplog):
    config = app.DEFAULTS | dict(failure_warning_threshold=1)
    with pytest.raises(requests.Timeout):
        app.poll_once(db, config, session(requests.Timeout('offline')), NOW)
    assert 'Monitoring failure: 1' in caplog.text


def test_health_database_unavailable_is_logged(db, caplog):
    db.execute('PRAGMA query_only=ON')
    with pytest.raises(app.sqlite3.Error):
        app.poll_once(db, app.DEFAULTS, session(response()), NOW)
    assert 'Cannot persist monitoring failure health' in caplog.text
    db.execute('PRAGMA query_only=OFF')
    assert checkpoint(db) is None


def test_catalogue_fields_delay_and_revisions(db):
    original = feature()
    original['properties'].update(time='2026-11-28T20:00:00.125', magType='ML', author='INGV',
                                  magAuthor='mag-author', type='earthquake', place='Test location')
    app.poll_once(db, app.DEFAULTS, session(response([])), NOW)
    observed = NOW + timedelta(seconds=12.75)
    app.poll_once(db, app.DEFAULTS, session(response([original])), observed)
    cursor = db.execute('SELECT * FROM earthquake_catalogue')
    row = dict(zip([d[0] for d in cursor.description], cursor.fetchone()))
    assert list(row) == ['event_id', 'origin_id', 'origin_time', 'longitude', 'latitude', 'depth_km',
                         'magnitude', 'magnitude_type', 'author', 'magnitude_author', 'event_type',
                         'location', 'version', 'first_seen', 'last_seen', 'revision_count', 'detection_delay_s', 'geographic_class', 'distance_to_land_km', 'italy_event', 'pulse_event']
    assert [row[k] for k in ('longitude', 'latitude', 'depth_km')] == [13, 42, 10]
    assert [row[k] for k in ('origin_id', 'magnitude', 'magnitude_type', 'author', 'magnitude_author',
                            'event_type', 'location', 'version')] == [123, 1.2, 'ML', 'INGV', 'mag-author', 'earthquake', 'Test location', 100]
    assert row['first_seen'] == row['last_seen'] == observed.isoformat()
    assert row['detection_delay_s'] == pytest.approx(12.625, abs=0.001)
    original['properties']['mag'] = 3.2
    original['geometry']['coordinates'][2] = 15
    app.poll_once(db, app.DEFAULTS, session(response([original])), observed + timedelta(minutes=5))
    assert db.execute('SELECT magnitude, depth_km, revision_count FROM earthquake_catalogue').fetchone() == (3.2, 15, 2)


def test_catalogue_missing_fields_are_null(db):
    item = feature()
    del item['properties']['mag']
    app.poll_once(db, app.DEFAULTS, session(response([item])), NOW)
    assert db.execute('SELECT magnitude, magnitude_type, author, magnitude_author, event_type, location FROM earthquake_catalogue').fetchone() == (None,) * 6


def test_listener_lock(tmp_path):
    import subprocess
    import sys
    path = tmp_path / 'locked.sqlite3'
    code = 'import aquapulse, sys\nwith aquapulse.listener_lock(sys.argv[1]): pass'
    with app.listener_lock(path):
        result = subprocess.run([sys.executable, '-c', code, str(path)], capture_output=True, text=True)
        assert result.returncode != 0
        assert 'Another AquaPulse listener' in result.stderr
    result = subprocess.run([sys.executable, '-c', code, str(path)], capture_output=True)
    assert result.returncode == 0


def test_sigterm_during_poll_rolls_back(tmp_path, monkeypatch):
    import signal
    path = tmp_path / 'config.yaml'
    path.write_text('database: stopped.sqlite3\n')
    monkeypatch.setattr('sys.argv', ['aquapulse.py', '--config', str(path)])
    original = app.signal.getsignal(signal.SIGTERM)
    client = session()
    def terminate(*args, **kwargs):
        app.signal.raise_signal(signal.SIGTERM)
    client.get.side_effect = terminate
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(app.requests, 'Session', lambda: client)
    assert app.main() == 0
    assert app.signal.getsignal(signal.SIGTERM) == original
    db = app.open_database(tmp_path / 'stopped.sqlite3')
    assert checkpoint(db) is None
    assert db.execute('SELECT count(*) FROM events').fetchone()[0] == 0
    db.close()
    with app.listener_lock(tmp_path / 'stopped.sqlite3'):
        pass


def test_shutdown_mid_storage_rolls_back(db):
    # Simulate shutdown after the event insert but before its revision/checkpoint.
    item = feature()
    class InterruptConnection:
        def __getattr__(self, name):
            return getattr(db, name)
        def __enter__(self):
            return db.__enter__()
        def __exit__(self, *args):
            return db.__exit__(*args)
        def execute(self, sql, params=()):
            if sql.startswith('INSERT INTO revisions'):
                raise KeyboardInterrupt
            return db.execute(sql, params)
    with pytest.raises(KeyboardInterrupt):
        app.poll_once(InterruptConnection(), app.DEFAULTS, session(response([item])), NOW)
    assert db.execute('SELECT count(*) FROM events').fetchone()[0] == 0
    assert checkpoint(db) is None


def test_continuous_mode_survives_failure_then_success(tmp_path, monkeypatch):
    path = tmp_path / 'config.yaml'
    path.write_text('database: continuous.sqlite3\n')
    monkeypatch.setattr('sys.argv', ['aquapulse.py', '--config', str(path)])
    client = session(requests.Timeout('offline'), response(status=204))
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(app.requests, 'Session', lambda: client)
    waits = []
    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            raise KeyboardInterrupt
    monkeypatch.setattr(app.time, 'sleep', wait)
    assert app.main() == 0
    assert client.get.call_count == 2
    assert all(0 < seconds <= 300 for seconds in waits)
    db = app.open_database(tmp_path / 'continuous.sqlite3')
    assert checkpoint(db)
    assert state(db)['consecutive_failed_polls'] == '0'
    db.close()


def test_cli_lock_rejects_before_database_open(tmp_path, monkeypatch):
    path = tmp_path / 'config.yaml'
    path.write_text('database: excluded.sqlite3\n')
    database = tmp_path / 'excluded.sqlite3'
    monkeypatch.setattr('sys.argv', ['aquapulse.py', '--config', str(path), '--once'])
    with app.listener_lock(database):
        assert app.main() == 1
        assert not database.exists()


def test_boundary_uses_utc_and_tracks_origin_revised_before_boundary(db):
    item = feature()
    item['properties']['time'] = '2026-11-28T22:00:00+02:00'
    assert app.poll_once(db, app.DEFAULTS, session(response([item])), NOW)['new'] == 1
    item['properties']['time'] = '2026-11-28T19:59:59.999999'
    assert app.poll_once(db, app.DEFAULTS, session(response([item])), NOW)['revised'] == 1
    assert db.execute('SELECT revision_count FROM events').fetchone()[0] == 2


@pytest.mark.parametrize('value', [0, -1, True, 1.5])
def test_invalid_failure_threshold(tmp_path, value):
    path = tmp_path / 'config.yaml'
    path.write_text(f'failure_warning_threshold: {json.dumps(value)}\n')
    with pytest.raises(ValueError):
        app.load_config(path)
