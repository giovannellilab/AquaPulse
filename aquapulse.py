#!/usr/bin/env python3
"""AquaPulse v0.3: poll INGV and retain observed event revisions."""
import argparse
import copy
from contextlib import contextmanager
import fcntl
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
from pathlib import Path
import sqlite3
import signal
import time

import requests
import yaml
import notifications
from pyproj.exceptions import ProjError
from shapely.errors import ShapelyError

from classification import FILTER_DEFAULTS, GEOGRAPHY_DEFAULTS, load_geography, validate_config

__version__ = "0.3"

LOG = logging.getLogger("aquapulse")
DEFAULTS = {
    "api_url": "https://webservices.ingv.it/fdsnws/event/1/query",
    "database": "aquapulse.sqlite3",
    "poll_interval_seconds": 300,
    "overlap_minutes": 10,
    "failure_warning_threshold": 3,
    "timeout_seconds": 60,
    "page_size": 1000,
    "max_pages": 1000,
    "log_level": "INFO",
    "filters": FILTER_DEFAULTS,
    "geography": GEOGRAPHY_DEFAULTS,
    "notifications": notifications.DEFAULTS,
    "heartbeat": {"enabled": False},
}


def utcnow():
    return datetime.now(timezone.utc)


def timestamp(value):
    # INGV accepts UTC timestamps without a suffix; round down for safe replay.
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def load_config(path):
    with open(path, encoding="utf-8") as stream:
        supplied = yaml.safe_load(stream)
    if not isinstance(supplied, dict):
        raise ValueError("Configuration must be a YAML mapping")
    if set(supplied) - DEFAULTS.keys():
        raise ValueError(f"Unknown configuration keys: {set(supplied) - DEFAULTS.keys()}")
    config = DEFAULTS | supplied
    for key in ("poll_interval_seconds", "overlap_minutes", "timeout_seconds"):
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} must be a positive finite number")
    for key in ("page_size", "max_pages", "failure_warning_threshold"):
        if type(config[key]) is not int or config[key] <= 0:
            raise ValueError(f"{key} must be a positive integer")
    if config["page_size"] > 20000:
        raise ValueError("page_size cannot exceed INGV's 20000 event limit")
    for key in ("api_url", "database", "log_level"):
        if not isinstance(config[key], str) or not config[key].strip():
            raise ValueError(f"{key} must be a nonempty string")
    if config["log_level"] not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        raise ValueError("Invalid log_level")
    if not config["api_url"].startswith(("https://", "http://")):
        raise ValueError("api_url must be an HTTP(S) URL")
    db = Path(config["database"])
    if not db.is_absolute():
        config["database"] = str(Path(path).resolve().parent / db)
    validate_config(config, Path(path).resolve().parent)
    notifications.validate_config(config)
    return config


def open_database(path):
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                payload_hash TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                revision_count INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS revisions (
                id INTEGER PRIMARY KEY,
                event_id TEXT NOT NULL REFERENCES events(event_id),
                revision_number INTEGER NOT NULL,
                observed_at TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                UNIQUE(event_id, revision_number)
            );
            CREATE TABLE IF NOT EXISTS state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
        with connection:
            connection.execute('BEGIN')
            columns = {row[1] for row in connection.execute('PRAGMA table_info(events)')}
            for name, definition in [('geographic_class', "TEXT CHECK (geographic_class IN ('onshore','nearshore','offshore','outside'))"),
                                     ('distance_to_land_km', 'REAL'),
                                     ('italy_event', 'INTEGER CHECK (italy_event IN (0,1))'),
                                     ('pulse_event', 'INTEGER CHECK (pulse_event IN (0,1))')]:
                if name not in columns:
                    connection.execute(f'ALTER TABLE events ADD COLUMN {name} {definition}')
            notifications.create_table(connection)
            connection.execute('DROP VIEW IF EXISTS earthquake_catalogue')
            connection.execute("""CREATE VIEW earthquake_catalogue AS
                SELECT e.event_id,
                    json_extract(e.payload_json, '$.properties.originId') AS origin_id,
                    json_extract(e.payload_json, '$.properties.time') AS origin_time,
                    json_extract(e.payload_json, '$.geometry.coordinates[0]') AS longitude,
                    json_extract(e.payload_json, '$.geometry.coordinates[1]') AS latitude,
                    json_extract(e.payload_json, '$.geometry.coordinates[2]') AS depth_km,
                    json_extract(e.payload_json, '$.properties.mag') AS magnitude,
                    json_extract(e.payload_json, '$.properties.magType') AS magnitude_type,
                    json_extract(e.payload_json, '$.properties.author') AS author,
                    json_extract(e.payload_json, '$.properties.magAuthor') AS magnitude_author,
                    json_extract(e.payload_json, '$.properties.type') AS event_type,
                    json_extract(e.payload_json, '$.properties.place') AS location,
                    json_extract(e.payload_json, '$.properties.version') AS version,
                    first_seen, last_seen, revision_count,
                    (julianday(first_seen) - julianday(json_extract(r.payload_json,
                        '$.properties.time'))) * 86400.0 AS detection_delay_s,
                    geographic_class, distance_to_land_km, italy_event, pulse_event
                FROM events e LEFT JOIN revisions r ON r.event_id=e.event_id AND r.revision_number=1""")
        with connection:
            earliest = connection.execute("SELECT min(first_seen) FROM events").fetchone()[0]
            if earliest is not None:
                connection.execute("INSERT OR IGNORE INTO state VALUES ('monitoring_start', ?)", (earliest,))
            connection.execute("INSERT OR IGNORE INTO state VALUES ('consecutive_failed_polls', '0')")
            connection.execute("INSERT OR IGNORE INTO state VALUES ('most_recent_error', '')")
            connection.execute("""INSERT OR IGNORE INTO state SELECT 'last_successful_poll', value
                                  FROM state WHERE key='checkpoint'""")
    except BaseException:
        connection.close()
        raise
    return connection


def parse_utc(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


@contextmanager
def listener_lock(database):
    # Never unlink this file: all contenders must lock the same inode.
    path = str(Path(database).resolve()) + ".lock"
    with open(path, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise OSError(f"Another AquaPulse listener holds {path}") from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def set_state(connection, key, value):
    connection.execute("INSERT OR REPLACE INTO state VALUES (?, ?)", (key, str(value)))


def validate_feature(feature):
    if not isinstance(feature, dict) or feature.get("type") != "Feature":
        raise ValueError("Invalid GeoJSON Feature")
    props = feature.get("properties")
    if not isinstance(props, dict):
        raise ValueError("Missing event properties")
    event_id = props.get("eventId")
    if type(event_id) is not int or event_id <= 0:
        raise ValueError("Missing or invalid INGV properties.eventId")
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise ValueError("Missing Point geometry")
    coords = geometry.get("coordinates")
    if not isinstance(coords, list) or len(coords) != 3 or any(
        isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in coords
    ):
        raise ValueError("Invalid event coordinates")
    if not (-180 <= coords[0] <= 180 and -90 <= coords[1] <= 90):
        raise ValueError("Invalid longitude/latitude")
    try:
        datetime.fromisoformat(props["time"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Missing or invalid event time") from exc
    return str(event_id)


def payload_hash(feature):
    comparable = copy.deepcopy(feature)
    # This is response generation time, NOT an earthquake revision timestamp.
    comparable["properties"].pop("geojson_creationTime", None)
    encoded = json.dumps(comparable, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def fetch_events(config, since, session):
    events = []
    seen = set()
    for page in range(config["max_pages"]):
        params = {
            "format": "geojson", "updatedafter": timestamp(since),
            # Override INGV's implicit occurrence-time window, including old revisions.
            "starttime": "1000-01-01T00:00:00",
            "orderby": "time-asc", "limit": config["page_size"],
            "offset": page * config["page_size"] + 1,
        }
        with session.get(config["api_url"], params=params, timeout=config["timeout_seconds"]) as response:
            if response.status_code == 204:
                return events
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError(f"Unexpected HTTP status {response.status_code}")
            data = response.json()
        if not isinstance(data, dict) or data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
            raise ValueError("Expected a GeoJSON FeatureCollection")
        features = data["features"]
        if len(features) > config["page_size"]:
            raise ValueError("INGV returned more than the requested page size")
        for feature in features:
            event_id = validate_feature(feature)
            if event_id in seen:
                raise ValueError("Repeated event across pages; retry without advancing checkpoint")
            seen.add(event_id)
            events.append(feature)
        if len(features) < config["page_size"]:
            return events
    raise ValueError("max_pages reached; checkpoint retained to avoid losing events")


def poll_once(connection, config, session, now=None, geography=None, credentials=None):
    started = now or utcnow()
    try:
        with connection:
            connection.execute("INSERT OR IGNORE INTO state VALUES ('monitoring_start', ?)",
                               (started.astimezone(timezone.utc).isoformat(),))
            set_state(connection, 'last_attempted_poll', started.astimezone(timezone.utc).isoformat())
        failures = int(connection.execute(
            "SELECT value FROM state WHERE key='consecutive_failed_polls'").fetchone()[0])
        counts = acquire_poll(connection, config, session, started, geography)
    except (requests.RequestException, ValueError, sqlite3.Error, ShapelyError, ProjError) as exc:
        LOG.error("Poll failed; checkpoint retained: %s", notifications.safe_error(exc))
        try:
            with connection:
                row = connection.execute(
                    "SELECT value FROM state WHERE key='consecutive_failed_polls'").fetchone()
                failures = int(row[0]) + 1 if row else 1
                set_state(connection, 'consecutive_failed_polls', failures)
                set_state(connection, 'most_recent_error', notifications.safe_error(exc))
                notifications.queue_failure(connection, config, failures, exc, started)
            if failures == config['failure_warning_threshold']:
                LOG.warning("Monitoring failure: %d consecutive failed polls", failures)
        except (sqlite3.Error, ValueError) as health_error:
            LOG.error("Cannot persist monitoring failure health: %s", notifications.safe_error(health_error))
        raise
    if failures >= config['failure_warning_threshold']:
        LOG.info("Monitoring recovered after %d consecutive failed polls", failures)
    notifications.heartbeat(config, credentials or {}, session)
    return counts


def acquire_poll(connection, config, session, started, geography=None):
    row = connection.execute("SELECT value FROM state WHERE key = 'checkpoint'").fetchone()
    boundary = parse_utc(connection.execute(
        "SELECT value FROM state WHERE key='monitoring_start'").fetchone()[0])
    since = parse_utc(row[0]) - timedelta(minutes=config["overlap_minutes"]) if row else boundary
    if started < (parse_utc(row[0]) if row else boundary):
        raise ValueError("Clock is earlier than persisted checkpoint")
    features = fetch_events(config, since, session)
    counts = dict(new=0, revised=0, unchanged=0)
    observed = started.astimezone(timezone.utc).isoformat()
    transitions = []
    classes = dict(onshore=0, nearshore=0, offshore=0, outside=0, pulse=0)
    # Events, revisions and checkpoint commit together, only after every page validates.
    with connection:
        for feature in features:
            event_id = validate_feature(feature)
            digest = payload_hash(feature)
            payload = json.dumps(feature, ensure_ascii=False, allow_nan=False)
            existing = connection.execute(
                "SELECT payload_hash, revision_count, pulse_event FROM events WHERE event_id = ?", (event_id,)
            ).fetchone()
            if not existing and parse_utc(feature['properties']['time']) < boundary:
                continue
            if existing and existing[0] == digest:
                counts["unchanged"] += 1
                connection.execute("UPDATE events SET last_seen = ? WHERE event_id = ?", (observed, event_id))
                continue
            number = existing[1] + 1 if existing else 1
            counts["revised" if existing else "new"] += 1
            connection.execute("""
                INSERT INTO events (event_id, payload_hash, payload_json, first_seen, last_seen, revision_count)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET payload_hash=excluded.payload_hash,
                    payload_json=excluded.payload_json, last_seen=excluded.last_seen,
                    revision_count=excluded.revision_count
            """, (event_id, digest, payload, observed, observed, number))
            connection.execute("""INSERT INTO revisions
                (event_id, revision_number, observed_at, payload_hash, payload_json)
                VALUES (?, ?, ?, ?, ?)""", (event_id, number, observed, digest, payload))
            if geography is not None:
                classification = geography.classify(feature, config['filters'])
                connection.execute("""UPDATE events SET geographic_class=?, distance_to_land_km=?,
                                   italy_event=?, pulse_event=? WHERE event_id=?""", (*classification, event_id))
                classes[classification[0]] += 1
                classes['pulse'] += classification[3]
                old = existing[2] if existing else 0
                if old != classification[3] and (old is not None or classification[3]):
                    transitions.append((feature, classification, 'revision' if existing else 'new'))
                notifications.queue_event(connection, config, event_id, bool(existing and existing[2]), started)
        notifications.queue_recovery(connection, config, started)
        set_state(connection, 'checkpoint', observed)
        set_state(connection, 'last_successful_poll', observed)
        set_state(connection, 'consecutive_failed_polls', 0)
        set_state(connection, 'most_recent_error', '')
    for feature, classification, reason in transitions:
        log_transition(feature, classification, reason)
    if geography is not None:
        LOG.info("Classification changed solutions: %s", ' '.join(f'{k}={v}' for k, v in classes.items()))
    LOG.info("Poll successful updatedafter=%s new=%d revised=%d unchanged=%d checkpoint=%s",
             timestamp(since), counts["new"], counts["revised"], counts["unchanged"], observed)
    return counts


def log_transition(feature, classification, reason):
    props = feature['properties']
    LOG.info("PulseEvent %s reason=%s event_id=%s origin=%s location=%s magnitude=%s "
             "magnitude_type=%s depth_km=%s geographic_class=%s distance_to_land_km=%s",
             'entered' if classification[3] else 'left', reason, props['eventId'],
             props.get('time'), props.get('place'), props.get('mag'), props.get('magType'),
             feature['geometry']['coordinates'][2], classification[0], classification[1])


def reclassify(connection, config, geography, policy):
    transitions = []
    counts = dict(onshore=0, nearshore=0, offshore=0, outside=0, pulse=0)
    with connection:
        for event_id, payload, old in connection.execute('SELECT event_id, payload_json, pulse_event FROM events'):
            feature = json.loads(payload)
            classification = geography.classify(feature, config['filters'])
            connection.execute("""UPDATE events SET geographic_class=?, distance_to_land_km=?,
                               italy_event=?, pulse_event=? WHERE event_id=?""", (*classification, event_id))
            counts[classification[0]] += 1
            counts['pulse'] += classification[3]
            if old != classification[3] and (old is not None or classification[3]):
                transitions.append((feature, classification))
        # Keep each distinct policy so original revision payloads can be reassessed later.
        policy_hash = hashlib.sha256(policy.encode()).hexdigest()
        set_state(connection, 'classification_policy:' + policy_hash, policy)
        set_state(connection, 'classification_policy', policy_hash)
    for feature, classification in transitions:
        log_transition(feature, classification, 'startup reclassification')
    LOG.info("Startup reclassification policy=%s %s", policy_hash,
             ' '.join(f'{key}={value}' for key, value in counts.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--once", action="store_true", help="Poll once; exit nonzero on failure")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(message)s")
    logging.Formatter.converter = time.gmtime
    try:
        config = load_config(args.config)
        LOG.setLevel(config["log_level"])
        credentials = notifications.load_credentials(config)
        def stop(signum, frame):
            # Interrupt HTTP requests/sleep and unwind any open SQLite transaction.
            raise KeyboardInterrupt

        previous = signal.signal(signal.SIGTERM, stop)
        try:
            with listener_lock(config["database"]):
                geography, policy = load_geography(config)
                connection = open_database(config["database"])
                try:
                    reclassify(connection, config, geography, policy)
                    notifications.reconcile_pending(connection)
                    with requests.Session() as session:
                        session.headers["User-Agent"] = notifications.USER_AGENT
                        while True:
                            tick = time.monotonic()
                            successful = True
                            try:
                                poll_once(connection, config, session, geography=geography, credentials=credentials)
                            except (requests.RequestException, ValueError, sqlite3.Error, ShapelyError, ProjError):
                                successful = False
                            try:
                                notifications.deliver_pending(connection, config, credentials, session)
                            except (sqlite3.Error, ValueError) as exc:
                                LOG.error("Notification queue unavailable: %s", notifications.safe_error(exc))
                            if args.once:
                                return 0 if successful else 1
                            time.sleep(max(0, config["poll_interval_seconds"] - (time.monotonic() - tick)))
                finally:
                    connection.close()
        finally:
            signal.signal(signal.SIGTERM, previous)
    except (OSError, ValueError, yaml.YAMLError, sqlite3.Error, ShapelyError, ProjError) as exc:
        LOG.error("Startup failed: %s", notifications.safe_error(exc))
        return 1
    except KeyboardInterrupt:
        LOG.info("Stopped")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
