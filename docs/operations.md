# AquaPulse — Operations and technical reference

For installation and project context, see the [README](../README.md).

Edit `config.yaml` to change operational settings. Use `--config /path/to/config.yaml` for another configuration. Relative database paths resolve against the configuration file's directory, whose parent must already exist. Defaults are a 300-second polling interval, a 10-minute overlap, a failure warning after 3 consecutive failed polls, a 60-second request timeout, and pages of 1,000 events. No magnitude, depth, or geographical filters are sent. Logs go to stderr with UTC timestamps; `--once` exits with status 1 on failure.

## Acquisition and storage

Each request uses `format=geojson` and `updatedafter`. On first-ever startup, the current UTC poll start is persisted as `monitoring_start` **before contacting INGV**, even if the initial request fails. New event IDs are stored only when their earthquake origin is at or after this boundary. The removed `initial_lookback_hours` setting must also be removed from any custom configuration.

On subsequent polls, the update window begins at the last successful checkpoint minus the overlap, including after a restart or outage. Without a checkpoint, retries use the original monitoring start. This recovers events published during downtime and delayed publications whose API update falls within the query window. The boundary remains unchanged across restarts.

For an existing database without `monitoring_start`, startup initializes it from the earliest recorded `first_seen`. Existing events and revisions are preserved. **All previously stored event IDs remain eligible for revisions**, even when their origin precedes the monitoring boundary or a revised origin moves across it.

An explicit `starttime=1000-01-01T00:00:00` overrides the service's implicit occurrence-time window, which otherwise excluded yesterday's events in live checks. It keeps revisions of older stored events accessible; the monitoring boundary is applied locally only to previously unknown event IDs. No magnitude, depth or geographical selection is applied to acquisition; local classification does not discard stored events. Requests use `orderby=time-asc`, `limit`, and one-based `offset` until a short page or HTTP 204. Repeated IDs or the configurable `max_pages` safety cap cause the poll to fail rather than silently accepting incomplete results.

The checkpoint records the successful poll's **start time**, not completion time or earthquake origin time. All pages must validate before any event writes. Event changes, revisions, successful health state and the checkpoint commit in one SQLite transaction; a failed poll leaves the prior checkpoint available for retry. HTTP 204 and empty FeatureCollections are successful empty polls. HTTP errors (including 429/503), connection failures, timeouts, malformed JSON, and invalid event structures are logged; continuous mode retries on the next interval. There are no immediate retry bursts.

The database contains:

| Table | Contents |
|---|---|
| `events` | Latest distinct payload, content hash, first/last observation times, and observed revision count per INGV `properties.eventId` |
| `revisions` | Initial observation and every subsequent content change, with local revision number and observation time |
| `state` | Monitoring boundary, successful checkpoint, policies and operational health |
| `notifications` | Persistent pending/delivered/superseded alert intents, retries and last successfully notified solutions |
| `earthquake_catalogue` (view) | Readable latest earthquake parameters and detection delay, extracted from the original JSON |

Every distinct event payload is preserved as complete JSON, including original metadata and any unknown fields. JSON whitespace is not preserved. An unchanged response updates `last_seen` without appending another revision. Revision comparison hashes the entire Feature except `properties.geojson_creationTime`, which changes when a response is generated. `originId` and `version` remain in the comparison; neither alone is treated as a reliable revision counter. Payload reversions are recorded as new observations. The database retains observed revisions, not revisions published between polls that INGV no longer returns.

The `earthquake_catalogue` view exposes `event_id`, `origin_id`, `origin_time`, `longitude`, `latitude`, `depth_km`, `magnitude`, `magnitude_type`, `author`, `magnitude_author`, `event_type`, `location`, `version`, `first_seen`, `last_seen`, `revision_count` and `detection_delay_s`. Coordinates are longitude, latitude and hypocentral depth in kilometres, positive downwards. Missing optional fields are SQL `NULL`, never substituted with zero. The view reads the latest stored JSON without duplicating it; SQLite JSON functions are required (included in standard modern Ubuntu/Raspberry Pi SQLite builds).

Detection delay is `first_seen − origin time in revision 1` (fixed in v0.2), interpreting timezone-free INGV origin times as UTC. SQLite Julian-day arithmetic retains fractional seconds at approximately millisecond precision, with small floating-point rounding error. Observation timestamps record the poll's start, not HTTP completion; `geojson_creationTime` is API response generation time. These three times are distinct. The catalogue `origin_time` continues to show the latest solution, while detection delay stays tied to the first observed solution.

## Geographical and scientific classification (v0.2)

The checked-in [`data/italy_land.geojson`](../data/italy_land.geojson) and [`data/italy_waters.geojson`](../data/italy_waters.geojson) derive from detailed Istat 2026 regions and VLIZ territorial seas/internal waters v4 (2023). See [`data/README.md`](../data/README.md) for attribution, CC BY 4.0 licences, preparation, checksums, distance accuracy and source discrepancies. Raw global archives are not redistributed. No network geographical service, GeoPandas, GDAL or spatial database is needed by the listener.

Resources are loaded and validated once per startup. Membership includes polygon boundaries, uses longitude/latitude order, and evaluates land before waters:

| Class | Rule | Distance to land |
|---|---|---|
| `onshore` | Within/on Italian land | 0 km |
| `nearshore` | Outside land, within/on Italian waters, and distance ≤ configured maximum | Computed km |
| `offshore` | Within/on waters but beyond the maximum | Computed km |
| `outside` | Outside both polygons | SQL NULL |

When `max_offshore_distance_km` is null, all water-only events are `nearshore` and eligible if offshore inclusion is enabled. Distance is measured to all Italian land/islands using an epicentre-centred WGS84 azimuthal equidistant projection, not by treating coordinate degrees as kilometres. The independent land and maritime sources overlap by about 875 km² and can have coastal gaps. They are not snapped or buffered; land takes priority and uncovered gaps remain outside.

`filters` in `config.yaml` controls candidate status:

| Parameter | Default | Meaning |
|---|---|---|
| `min_magnitude`, `max_magnitude` | 4.0, null | Inclusive reported-magnitude range |
| `min_depth_km`, `max_depth_km` | null, null | Inclusive depth range, positive down |
| `include_onshore`, `include_offshore` | true, true | Enable onshore / nearshore candidates |
| `max_offshore_distance_km` | 10.0 | Inclusive maximum land distance for water candidates |
| `magnitude_types` | null | Allowed reported types, without magnitude-scale conversion |
| `event_types` | `[earthquake]` | Allowed INGV event types |

Null disables the corresponding constraint; an empty type list allows no types. Type comparisons use exact reported strings. Boolean settings must be actual YAML booleans. Numeric limits must be finite; depth and distance limits must be nonnegative, and each minimum must not exceed its maximum. Negative reported magnitudes and negative magnitude thresholds are permitted. Missing/invalid magnitude or type values cannot satisfy an enabled constraint. Acquisition's pre-existing validation still rejects malformed epicentre/depth coordinates rather than guessing a solution.

Both `geography.land_polygon` and `geography.waters_polygon` must point to valid EPSG:4326 Polygon/MultiPolygon GeoJSON resources. Relative resource paths resolve against the configuration file, like the database path. Changes take effect on restart; there is no hot reload.

An event becomes a **PulseEvent** only when geographically eligible and all enabled scientific constraints pass. Magnitude **4.0** and distance **10 km** are provisional working thresholds requiring scientific review. A PulseEvent is a candidate for assessment, not an automatic deployment decision.

The existing `events` table gains four nullable classification columns; the catalogue view exposes them too: `geographic_class`, `distance_to_land_km`, `italy_event`, `pulse_event`. SQLite booleans are integers **0=false, 1=true**. `italy_event` is true for membership in either polygon, independent of scientific filters and distance cutoff. Migration leaves classification NULL until startup reclassification completes; a successfully started listener has classified all existing events. The v0.2 classification migration introduced no tables; v0.3 adds only the notification-delivery table. Original event payloads, revisions, observation times, health and checkpoints are preserved.

Every listener startup reclassifies existing current solutions in one transaction before polling. It does not create earthquake revisions or advance the acquisition checkpoint. New or revised payloads receive classification atomically with event/revision storage and the successful checkpoint. Unchanged payloads retain the startup/current classification and are not logged repeatedly as new PulseEvents. Entry/exit logs distinguish `new`, `revision` and `startup reclassification`; poll summaries count the classified new/revised solutions.

Distinct classification policies (filters, resource SHA-256 hashes, software version and distance method) are retained in `state` as `classification_policy:<hash>`, with `classification_policy` pointing to the current one. Logs identify startup policy hashes. Together with original GeoJSON revisions and matching resource versions, these support retrospective reassessment. The database stores current classification, not a per-revision eligibility history or a per-revision policy association. Archive configurations/resources and logs for a complete historical operational audit.

## Operational health and shutdown

The existing `state` table stores `monitoring_start`, `last_attempted_poll`, `last_successful_poll`, `consecutive_failed_polls`, `most_recent_error` and `checkpoint`. Attempt time is saved before acquisition. Success time and checkpoint are absent until a successful poll (or derived from an existing checkpoint during migration). An HTTP 204 or empty FeatureCollection is a success and resets the failure counter and error. A failed poll retains the successful checkpoint and persists its error and incremented counter across restarts.

`failure_warning_threshold` defaults to 3. The warning is logged when the counter first reaches that threshold; subsequent failures log their errors without repeating the threshold warning. Successful polling logs recovery if the previous counter had reached the threshold. Database errors are logged too: when SQLite cannot accept writes, health persistence is unavailable and logs remain the diagnostic record. Startup database failures exit nonzero for systemd to retry; poll-time database and API failures retain the polling loop. Version 0.3 optionally sends local failure/recovery notifications and independent success heartbeats as documented below.

The command-line listener takes a Linux `flock` on `<resolved-database-path>.lock` before opening SQLite, including with `--once`. A second listener exits with an error. The lock is released on shutdown or process death. Leave the small lock file in place: deleting it while running would defeat exclusion. Use the same database path for manual and systemd execution; do not use hard-link aliases. This is an advisory lock: older AquaPulse versions and other SQLite clients do not participate. Stop an older listener manually before deploying this version.

SIGTERM and Ctrl-C unwind the current acquisition, roll back any incomplete event transaction, close SQLite and release the lock. A transaction that has already committed remains successful. Database, lock and log files are ignored by Git; do not commit operational data.

## Telegram notifications and independent monitoring (v0.3)

Both integrations are **disabled by default**, independently controlled by `notifications.telegram.enabled` and `heartbeat.enabled`. Disabled integrations need no credentials and make no notification, tile or heartbeat requests. The default scientific minimum magnitude remains **4.0**.

### Credentials and private group

The project PI has already created `@ERCAquaPulseBot`, the private PULSE team group and an independently tested Healthchecks Telegram integration. Add/retain the bot in the private group with permission to send messages/photos; no incoming commands, acknowledgement workflow or bot administrator hierarchy is implemented. Use the group's numeric chat ID.

Store credentials outside this repository at `~/.config/aquapulse/secrets.env`, with ordinary `NAME=value` assignments for `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` and `HEALTHCHECKS_PING_URL`. Do not include shell `export` prefixes in the shared systemd file. Quote values where needed using syntax accepted by both the shell and systemd; do not rely on variable expansion inside the file. Never paste its contents into logs, issues or chat.

```bash
chmod 700 "$HOME/.config/aquapulse"
chmod 600 "$HOME/.config/aquapulse/secrets.env"
set -a
. "$HOME/.config/aquapulse/secrets.env"
set +a
```

Python reads environment variables directly, never parses the file. An enabled integration with missing/invalid credentials fails at startup before opening the database. Telegram requires both its token and numeric private chat ID. Heartbeat requires an HTTPS `hc-ping.com/<check-UUID>` success URL with no `/fail` or other status suffix. No dotenv package is used. HTTP errors are logged as sanitized summaries, never raw Telegram response descriptions or secret URLs; credentials are never stored in SQLite. HTTP-library debug logging is suppressed for this reason. Avoid shell tracing (`set -x`), HTTP debug tooling and printing the environment.

The service template uses native `EnvironmentFile=/home/YOUR_USER/.config/aquapulse/secrets.env`. Set this to the service account's actual absolute path (systemd does not expand `~`), adjust ownership to that account, and keep mode 600. It is a required file for the template even when integrations are disabled; an empty file suffices in that case. No service installation or activation is performed by the application.

### Settings and triggers

```yaml
notifications:
  telegram:
    enabled: false
  include_map: true
  map_width_km: 100.0
  revision_thresholds:
    magnitude: 0.3
    epicentre_km: 5.0
    depth_km: 5.0
  retry_interval_seconds: 300
heartbeat:
  enabled: false
```

Switches must be YAML booleans; numerical values must be finite. Revision thresholds are nonnegative, retry interval is positive, and map width is bounded to 1–1000 km to keep the regional renderer within its intended scope. These are notification/rendering settings, independent of the scientific candidate criteria, and apply on restart.

- **New PulseEvent:** a newly acquired event qualifies, or a newly observed revision first makes it eligible. Eligibility renewed after a delivered withdrawal is explicitly identified.
- **PulseEvent update:** a previously notified candidate remains eligible and its magnitude/depth change or WGS84 geodesic epicentre displacement reaches the configured inclusive threshold, measured against the **last successfully notified solution**. Small intervening revisions therefore accumulate. A reported magnitude-type change is always an update; different scales are labelled explicitly and never converted or directly subtracted. Metadata-only changes do not produce updates.
- **PulseEvent withdrawn:** an actually notified candidate becomes ineligible following an INGV revision, with geographical/scientific reasons where determinable.
- **Monitoring failure:** one alert per persisted acquisition-failure episode when the existing failure threshold is reached, with count, last successful acquisition and sanitized error.
- **Monitoring recovered:** one alert after acquisition resumes following a locally recorded delivered failure alert, with elapsed time since the last success (or first known failure). Unsent failure alerts are superseded on recovery rather than delivering an obsolete failure/recovery pair.

Earthquake messages preserve reported magnitude types, unknown values, observed revision number, current classification and first-revision detection delay. They show both UTC and Europe/Rome time with CET/CEST handled by the system timezone database (install the OS `tzdata` package if missing). Buttons link to `https://terremoti.ingv.it/event/<eventId>` (the official [INGV event-page pattern](https://ont.ingv.it/monitoraggio-e-sorveglianza/il-servizio-di-sorveglianza-sismica/sorveglianza-sismica-del-territorio-nazionale)), plus Google Maps epicentre and directions URLs using the exact reported latitude and longitude. No location/business-name lookup is used. Messages are informational scientific candidates; the team decides whether to respond.

### Delivery and restart behaviour

One SQLite `notifications` table stores a unique intent identity, type, optional earthquake ID/revision, JSON payload (current and previous notified solutions), policy hash, status, creation/delivery timestamps, attempt count, next-attempt time and sanitized last error. Status is `pending`, `delivered` or `superseded`. Original earthquake/revision storage is unchanged. The latest delivered earthquake notification identifies its last successfully notified solution, including delivered withdrawal status.

Earthquake alert creation is atomic with the corresponding acquisition/classification/checkpoint transaction. Network delivery occurs afterwards, outside SQLite transactions. Pending intents survive restart. New revisions replace stale unsent event intents; an unreported candidate that becomes ineligible is cancelled without an unknown withdrawal. Startup reclassification never creates retrospective earthquake intents. In particular, lowering magnitude 4.0 to 2.0 does not notify existing newly eligible catalogue entries. Such entries must undergo a newly observed eligibility transition before a first candidate alert; already notified events still receive relevant solution updates. Existing pending intents are checked against the latest revision and eligibility before sending, refreshed with the active policy's classification, or superseded.

The existing policy mechanism identifies scientific configuration/resources for each intent. Retry state is persistent, with default spacing 300 seconds, checked on polling cycles. Telegram `retry_after` instructions impose a persisted bot-wide hold, including across restarts and superseding revisions. API rejections remain retryable so correcting credentials/group permissions can recover delivery. At most two due intents are processed per cycle, with a 30-second scheduling budget, bounded requests timeouts and no retry sleep inside the acquisition loop. A photo failure can add one text request. Notification queue failures are logged without undoing an already committed acquisition. A severely unavailable SQLite database can prevent local failure alerts from being queued; the external monitor covers this gap.

Remote delivery is **not exactly once**: Telegram may accept a request whose HTTP response is lost, or the process may die before SQLite records success. Retrying (including ambiguous photo failure followed by text fallback) can duplicate a remote message. The inverse uncertainty can also prevent a local recovery alert when receipt of the failure alert could not be confirmed. Request timeouts are connection/read-idle limits, not hard end-to-end OS/DNS deadlines. Delivery history is retained in SQLite; automatic pruning is not implemented.

### Regional topographic maps

Maps are generated only for new/update earthquake alerts that fit Telegram's photo-caption limit; withdrawals and health alerts use text. The image is north-up, approximately the configured width at the epicentre latitude, with an epicentral marker, WGS84-ground-calibrated scale bar at the bar's own latitude, and visible attribution. Telegram captions are limited to 1024 UTF-16 units and text to 4096; long alerts use text without downloading tiles.

OpenMaps.fr supplies the OpenTopoMap-R basemap at `https://tile.openmaps.fr/opentopomap/{z}/{x}/{y}.png`. Its [published usage policy](https://openmaps.fr/tile-usage-policy.html) permits reasonable noncommercial use, requires an identifiable User-Agent, visible OpenStreetMap/style attribution and a donation link, and prohibits bulk downloading/prefetching. The [provider](https://openmaps.fr/about-openmaps.fr.html) states limits of 5000 tiles/IP/hour and 500,000 tiles/month with best-effort availability. Reviewed 29 November 2026; future policy changes may require review.

AquaPulse sends `AquaPulse/0.3 (+https://www.projectaqua.eu/)`, requests at most nine tiles per image under a nominal 12-second map budget and retains no permanent tile database. Images credit OpenStreetMap contributors, OpenTopoMap-R, SRTM and CC BY-SA 3.0. Telegram captions omit the additional map-source links; full links are in the [README](../README.md), and attribution and the donation URL remain visible in the image. Confirm that this presentation satisfies the provider’s donation-link requirement before routine operation. Provider-supplied tiles may contain a donation notice. Data/style licences apply to the composed maps. Missing/invalid tiles and HTTP/image failures fall back to a text alert with working buttons; photo rejection falls back to text, while a rate limit defers text until the prescribed retry time.

### Independent Healthchecks monitoring

After **every successful committed acquisition**, including an empty catalogue or HTTP 204, AquaPulse sends a short success ping before map or Telegram delivery. Failed acquisition/storage never sends a success heartbeat. Heartbeat failure is logged without invalidating acquisition, and is not replayed later as an old success. Connection/read timeouts are 2/3 seconds; Telegram uses 2/5 seconds. Responses are checked for HTTP 200 and `OK`, following the [Healthchecks ping API](https://healthchecks.io/docs/http_api/).

Keep the external check at a five-minute period and 15-minute grace, giving an approximate 20-minute missing-heartbeat alarm. Its own Telegram integration remains independent of AquaPulse's bot. Local acquisition-failure alerts and external missing-heartbeat alerts are complementary and may both reach the group during a long outage. A broken local Telegram path or a stopped/powered-off machine must not disable the external check.

For planned downtime, pause the check in Healthchecks **before** stopping the listener and resume it when monitoring should restart. By default, a new ping resumes a paused check; Healthchecks also offers a sticky pause setting that ignores pings until manually resumed ([pause behaviour](https://healthchecks.io/docs/configuring_checks/)). Disabling `heartbeat.enabled` does not pause the external check. Do not disable its independent integration as a substitute for testing failure detection. With PI approval, test missing-heartbeat detection by leaving the check active, stopping AquaPulse and waiting beyond the grace window, then restart and verify recovery. Integrated missing-heartbeat testing remains pending. Routine successful pings do not generate Telegram notifications; status changes do.

### Synthetic Telegram notification test

Run from the repository root with the virtual environment active and credentials loaded as above. This sends a real message to the private group, without starting the listener, writing SQLite or pinging Healthchecks.

```bash
python - <<'PY'
from datetime import datetime, timezone, timedelta
import os
import requests
from notifications import format_message, telegram_request
from earthquake_map import regional_map, USER_AGENT

lon, lat = 13.0960, 42.7930
delay = 780
payload = {
    "solution": {
        "feature": {
            "type": "Feature",
            "properties": {
                "eventId": 0,
                "time": (datetime.now(timezone.utc)
                         - timedelta(seconds=delay)).isoformat(),
                "mag": 4.8,
                "magType": "ML",
                "place": "Norcia (PG) — simulated earthquake"
            },
            "geometry": {
                "type": "Point",
                "coordinates": [lon, lat, 9.2]
            }
        },
        "revision": 1,
        "geographic_class": "onshore",
        "distance_to_land_km": 0.0,
        "eligible": True,
        "detection_delay_s": delay
    },
    "previous": None,
    "changes": [],
    "renewed": False
}
credentials = {
    key: os.environ[key]
    for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
}
text, buttons = format_message("new", payload)
text = "TEST ONLY — SIMULATED EARTHQUAKE\n\n" + text
buttons["inline_keyboard"][0].pop(0)  # No real INGV event ID.
with requests.Session() as session:
    session.headers["User-Agent"] = USER_AGENT
    photo = regional_map(lon, lat, 100.0, session)
    telegram_request(session, credentials, text, buttons, photo)
print("Test notification delivered successfully.")
PY
```

The initial synthetic map/photo test succeeded on 29 November 2026. The command above omits the extra caption links. Check the map, timestamps and coordinate buttons. The INGV button is intentionally absent. This bypasses acquisition, classification, persistent delivery and retry handling; it does not validate the full listener pipeline.

### Controlled live listener validation

Stop the existing listener first. Pause Healthchecks during planned downtime. Back up the database while the listener is stopped. Temporarily edit `config.yaml`: set `filters.min_magnitude` to `2.0`, `notifications.telegram.enabled` and `heartbeat.enabled` to `true`, preserving all other settings. Load credentials as described above.

```bash
mkdir -p logs backups
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
cp aquapulse.sqlite3 "backups/aquapulse_${STAMP}.sqlite3"
systemd-inhibit --what=sleep:idle --why="AquaPulse live validation" \
    python -u aquapulse.py --config config.yaml \
    2>&1 | tee "logs/aquapulse_v03_${STAMP}.log"
```

These commands assume the default database path and Linux with systemd. They perform real acquisition, migration, notifications and heartbeats. Verify new qualifying events, maps, all three navigation buttons, delivery records, heartbeat status, restart deduplication and polling cadence. Nearshore and revision-driven transitions require actual observations to count as live validation. Stop with Ctrl-C, pause Healthchecks for planned downtime, and restore the original settings (M 4.0, integrations disabled unless intentionally deploying). Pending current alerts may still be delivered when Telegram is re-enabled. Test missing-heartbeat and recovery separately with PI approval.

## Running with systemd

The separate [`aquapulse.service`](../aquapulse.service) template supports Ubuntu and Raspberry Pi OS with systemd. Installation is optional and requires administrator access; the listener itself runs as an ordinary user.

1. Copy the template to a temporary location and edit it. Replace `YOUR_USER` with the unprivileged service account, and replace `/ABSOLUTE/PATH/TO/AquaPulse` everywhere with the repository location. Set `EnvironmentFile` to the absolute secrets path described above. Set the absolute Python executable to the existing environment (normally `<repository>/.venv/bin/python`) and use the existing absolute configuration path. The account must be able to read the repository/environment and write the database directory, database and lock file. Use a repository path without spaces or apply systemd path quoting/escaping.
2. Stop any existing manual listener with Ctrl-C before starting the service. Validate the edited template with `systemd-analyze verify /path/to/edited/aquapulse.service`.
3. Install and manage it with the following commands, **only when ready to activate it**:

```bash
sudo install -m 644 /path/to/edited/aquapulse.service /etc/systemd/system/aquapulse.service
sudo systemctl daemon-reload
sudo systemctl enable aquapulse.service       # automatic startup after reboot
sudo systemctl start aquapulse.service
sudo systemctl status aquapulse.service
journalctl -u aquapulse.service -f            # live application logs
sudo systemctl restart aquapulse.service
sudo systemctl stop aquapulse.service        # clean stop; no automatic restart
```

`Restart=on-failure` restarts unexpected failures after 10 seconds. `StartLimitIntervalSec=0` prevents repeated failures from exhausting systemd's restart allowance. These follow the official [service restart](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html) and [unit rate-limit](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html) semantics. Logs go to the journal. Acquisition resumes from the persisted checkpoint; network-online ordering does not guarantee internet access, so API retry handling remains necessary.

To return to manual development, run `sudo systemctl disable --now aquapulse.service`, then activate `.venv` and run `python aquapulse.py --config /absolute/path/to/config.yaml`. Re-enable and start the service when ready to resume unattended operation. No Python watchdog is used.

## Tests

```bash
python -m pytest -q
AQUAPULSE_LIVE_TEST=1 python -m pytest -q -s
```

The offline suite uses temporary databases and mocked HTTP responses, including legacy-schema migration, forward acquisition, failure/recovery health, catalogue extraction, process exclusion and shutdown rollback. The opt-in live test uses 10-event pages and reopens a temporary database; an empty forward-looking catalogue is valid, and consecutive responses may contain new or revised solutions. It does not assume an immutable upstream catalogue. It requires network access and never writes the operational database. Classification tests use synthetic geometries plus selected real mainland/island/coastal locations. Raw-source validation additionally needs `requirements-geography.txt` and the original archives; it is explicitly skipped when they are unavailable. All Telegram, tile and heartbeat tests use mocked network services and temporary databases. No real integration test is automatically initiated. See [CHANGELOG.md](../CHANGELOG.md) for executed validation results.

## INGV API verification (28 November 2026)

The [official OpenAPI document](https://ingv.github.io/openapi/fdsnws/event/0.0.1/event.yaml) documents `updatedafter`, pagination, and HTTP error responses, but its format enum lists only XML/text. Live unauthenticated requests to the [official query endpoint](https://webservices.ingv.it/fdsnws/event/1/query) confirmed GeoJSON support:

- HTTP 200 returns a `FeatureCollection`; Features use numeric `properties.eventId`, with no top-level Feature `id` in observed responses. Coordinates are longitude, latitude, and depth; metadata includes `originId`, `version`, `time`, magnitude fields, and `geojson_creationTime`.
- A recent-update query returned an earthquake whose origin time preceded the update threshold, confirming that the threshold is not simply origin time. No explicit per-event last-modified timestamp was present. Observed versions included 100 and 1000.
- A future `updatedafter` returned HTTP 204 with an empty body. An invalid timestamp returned HTTP 400.
- `limit=0` and `limit=20001` returned HTTP 400; the service reported an upper limit of 20,000. One-based offset and ascending-time ordering worked in live checks.
- Omitting `starttime` returned 34 events for a tested update window; setting an early start returned 40, including yesterday's events. The application therefore explicitly broadens the occurrence window.
- Responses advertised `Cache-Control: public, max-age=60`. Documented rate-limit headers were absent in observed responses, so an actual request quota was not established.
- A single-event lookup returned different depth/magnitude-author values from a bulk query for the same event and origin ID. AquaPulse consistently uses bulk update queries and preserves exactly their event content.

Limitations: the API does not expose a snapshot token or a verified upper update-time bound. Offset pagination can shift if the catalog changes mid-poll; overlap and duplicate detection reduce this risk but cannot guarantee a snapshot. Updates indexed later than the configured overlap may be missed. Deletions are not inferred from absence. No exhaustive catalog capacity test, natural revision over time, or Raspberry Pi hardware test has been performed.

