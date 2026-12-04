# AquaPulse Changelog

All significant changes to AquaPulse are documented in this file.

## v0.1 — Earthquake acquisition and operational reliability

November 2026

### Initial implementation

- Real-time earthquake acquisition through the INGV FDSN event API.
- Configurable polling interval, defaulting to five minutes.
- Overlapping acquisition windows to reduce the risk of missed events.
- Persistent SQLite storage of earthquake records and observed revisions.
- Event deduplication using INGV event identifiers.
- Revision detection based on GeoJSON payload hashes.
- Atomic database transactions and persistent acquisition checkpoints.
- YAML configuration.
- Single-poll and continuous monitoring modes.
- API pagination, response validation and error handling.

### Operational refinements

- Persistent UTC monitoring start boundary.
- Forward-looking acquisition without historical catalogue initialization.
- Automatic recovery of missed events following downtime.
- Continued revision tracking of previously acquired earthquakes.
- Readable `earthquake_catalogue` SQLite view.
- Persistent monitoring health and consecutive failure tracking.
- Configurable failure warning threshold and recovery logging.
- Linux process locking to prevent concurrent listeners.
- Graceful termination through SIGTERM.
- Portable systemd service template supporting automatic startup and restart.
- Database backward compatibility.
- Updated configuration and deployment documentation.

### Validation

- Initial implementation: 28 offline tests passed.
- Initial live monitoring: 33 successful polls, 50 earthquake records and no subsequent revisions observed.
- Refined implementation: 46 tests passed; one opt-in live test skipped.
- Database migration validated using a temporary copy containing 50 earthquakes and 50 revisions.
- Systemd service configuration passed static validation.

### Known limitations

- Systemd runtime restart and reboot recovery remain to be tested.
- Raspberry Pi deployment remains to be validated.
- Detection delay currently uses the latest reported earthquake origin time.
- Geographical and scientific event classification are not yet implemented.
- Remote notifications and external heartbeat monitoring are not yet implemented.

## v0.2 — Geographical and scientific event classification

November 2026

### Implemented

- Derived full-detail Italian land from all 20 Istat 2026 regional geometries, and Italian waters from VLIZ Territorial Seas and Internal Waters v4 (2023).
- Added reproducible preparation, source/output checksums, attribution and geometry validation; excluded raw global archives from Git.
- Added Shapely and PyProj runtime dependencies; PyShp is required only for one-time source preparation and optional raw-source tests.
- Added inclusive onshore, nearshore, offshore and outside classification, retaining all acquired earthquakes and original revisions.
- Added configurable candidate magnitude, depth, reported-type and offshore-distance constraints. Magnitude 4.0 and distance 10 km remain provisional, not established activation criteria.
- Added four classification columns to the existing events table and catalogue view, with backward-compatible migration and no new tables.
- Added atomic classification for new/revised solutions and startup reclassification after configuration changes, without new earthquake detections or checkpoint advancement.
- Added PulseEvent entry/exit logs, classification summaries and retained policy definitions/resource hashes in the state table.
- Corrected catalogue detection delay to use the origin time in the first observed revision while retaining the latest catalogue origin time.
- Updated software version and HTTP User-Agent to 0.2 and documented classification, migration and resources.

### Validation

- 102 offline tests passed; one opt-in live API test skipped.
- Tested synthetic polygon boundaries, source overlap/gaps, inclusive scientific limits, missing required values, revisions, duplicate prevention, startup reclassification and transaction rollback.
- Tested prepared resources at mainland, Sicily, Sardinia, Elba, Lampedusa, Pantelleria, Stromboli, coastal water and outside locations, plus exact land boundary membership.
- Tested Italian features from both original maritime sources; projected-distance results agreed with finer coastline densification to within 1 m at the tested representative locations. Synthetic coastal distance agreed with independent geodesic distances to within 1 m.
- Prepared geometries are valid: land has 401 polygon components / 480,444 vertices; waters has 12 components / 170,349 vertices. No repairs, simplification or component removal was applied. Repeated preparation produced identical output checksums.
- Migrated and reclassified a temporary operational-database copy containing 50 events and 50 revisions. Original event fields, revisions, checkpoints and health were preserved; integrity and foreign-key checks passed. The operational database checksum was unchanged.

### Overnight operational validation — 29 November 2026

- Completed 8 hours and 35 minutes of unattended live monitoring, with 104 successful polling cycles and no reported acquisition failures.
- Acquired eight new earthquakes: six onshore, one offshore within Italian waters and one outside Italian territory.
- Correctly excluded an international Mwp 5.5 earthquake and an offshore ML 2.1 earthquake located approximately 22.13 km from Italian land from PulseEvent eligibility.
- No qualifying PulseEvents or subsequent earthquake revisions were observed during the test.
- Maintained the configured five-minute polling cadence.
- Existing records were preserved and database integrity checks passed.
- Independent catalogue completeness, live positive candidate detection, nearshore classification and revision-driven transitions were not independently validated during this run.
- Observed a median earthquake detection delay of approximately 15.7 minutes. This is compatible with the project's target field deployment time of 12 hours.
- Live offshore classification was exercised without apparent operational performance issues.

### Known limitations and scientific review

- Independent land and waters sources overlap by approximately 874.8045 km² and may leave coastal gaps. Land takes priority without buffering/snapping; scientific review of source-boundary effects is needed before operational activation criteria are adopted.
- Distance calculation approximates projected coastline segments after numerical densification. The tested sub-metre convergence is not a universal error bound or a statement of source accuracy.
- Current classification is stored, not a per-revision eligibility history or per-revision policy association. Original payloads and distinct policy definitions are retained for retrospective reassessment with matching resources.
- Live API acquisition and onshore, offshore and international event classification were exercised during overnight monitoring. Positive PulseEvent detection, nearshore classification and revision-driven eligibility transitions were not observed live and remain covered by offline tests.
- Independent catalogue completeness, systemd runtime/reboot recovery and Raspberry Pi deployment remain to be validated.
- Notifications, heartbeat monitoring, dashboards and later scientific modules remain unimplemented.

## v0.3 — Telegram notifications and independent operational monitoring

November 2026

### Implemented

- Added outgoing-only Telegram new-candidate, material update, withdrawal/renewal, monitoring-failure and recovery notifications using Requests. No incoming commands or interactive activation workflow.
- Updates compare against the last successfully notified solution, accumulate small revisions, use WGS84 geodesic displacement and explicitly identify magnitude-scale changes.
- Added one `notifications` table with unique intent identity, event/revision, reproducible solution payloads, active policy hash, pending/delivered/superseded status, timestamps, attempt count, retry schedule and sanitized error.
- Earthquake intent creation shares the acquisition/classification/checkpoint transaction. Delivery occurs outside transactions; pending work persists across restarts, coalesces stale revisions, observes bot-wide Telegram retry instructions and is bounded per polling cycle.
- Startup/configuration reclassification creates no retrospective event alerts. Disabled integrations generate no external requests or credential requirements. The default minimum magnitude remains 4.0.
- Added UTC and Europe/Rome timestamps, coordinate-based Google Maps links and verified INGV event-page links. Actual reported magnitude types and unavailable metadata are preserved.
- Added optional ephemeral regional maps using OpenMaps.fr OpenTopoMap-R, Pillow composition, visible attribution/donation links, epicentral marker, north arrow and latitude-aware scale bar. Maps are restricted to relevant new/update alerts, at most nine tiles each, and failures fall back to text.
- Added independent Healthchecks success pings after every committed acquisition, including HTTP 204/empty catalogues, before supplementary Telegram/map delivery. Ping failures never invalidate acquisition.
- Added environment-only credential handling and native systemd `EnvironmentFile`; sanitized HTTP diagnostics omit secret URLs and provider error bodies. No credentials are stored in SQLite or repository files.
- Updated software/User-Agent to 0.3, deployment/live-test documentation and confirmed design notes. Added Pillow as the only new runtime dependency.
- Reduced the provisional maximum offshore distance from 10 km to 5 km.
- Successfully validated live Telegram delivery using a synthetic earthquake and regional topographic map.
- Simplified notification captions while retaining embedded map attribution.
- Reorganized documentation into README.md and docs/operations.md.
- Integrated the official PULSE logo and AquaBrand illustrated badges.

### Executed validation

- 161 offline tests passed; one opt-in live INGV test skipped. All Telegram, tile and heartbeat services were mocked.
- Covered configuration/credential validation, disabled integrations, all notification types, last-delivered comparison, magnitude-scale changes, withdrawal/renewal, deduplication, stale intents, restart retries, API rejection/timeouts/rate limits, caption limits, map composition/fallback, timezone handling and coordinate links.
- Covered persistent failure/recovery episodes, post-commit/empty-cycle heartbeat transmission, no heartbeat on rollback, nonfatal heartbeat errors, secret redaction, bounded delivery work, acquisition/queue transaction separation and startup without retrospective alerts.
- Validated migration on a temporary operational-database copy containing 58 events and 58 revisions. Existing event fields, classifications, revisions, checkpoints and health were preserved by migration; startup produced zero notifications. Integrity and foreign-key checks passed. The operational database checksum was unchanged.
- Configured systemd template passed `systemd-analyze verify` using a temporary empty environment file. No credentials file was read, service installed, enabled, started or restarted.

### Decisions and remaining validation

- Retained delivered/superseded notification history for last-notified baselines and auditability; automatic pruning is not implemented.
- Process at most two due alerts per cycle under a 30-second scheduling budget, bounded request timeouts and a nominal 12-second map budget. Retry opportunities are quantized to acquisition cycles; timeouts are network-idle limits, not hard OS/DNS deadlines.
- An unsent failure is cancelled on recovery; recovery alerts require a locally recorded delivered failure. Previously acquired candidates made eligible only by a policy change do not generate retrospective first alerts.
- Exactly-once remote delivery is not claimed. Lost HTTP responses or termination before local delivery commit can cause duplicates; an ambiguous photo send followed by text fallback can also duplicate remote information.
- Live Telegram/Pillow-map delivery, Healthchecks pause/resume and missing-heartbeat alarms, live positive/nearshore/revision-driven event notifications, systemd restart/reboot behaviour and Raspberry Pi deployment remain to be validated by the PI. No real Telegram or Healthchecks requests were made during this implementation.
- OpenMaps.fr is a best-effort noncommercial service with usage/attribution obligations; policy changes and source-map accuracy require ongoing review. Map widths are constrained to 1–1000 km for this renderer; scientific thresholds are unchanged.
- Incoming bot commands, email, public website/dashboard, campaign activation and later scientific modules remain unimplemented.

## v0.4 — Bilingual PULSE public website

4 December 2026

### Public website release

- Released the English and Italian PULSE website from `docs/`, with shared plain CSS/JavaScript, a root language entry point, remembered IT / EN selection and section-preserving language links. Relative paths support GitHub Pages at `/AquaPulse/` and the future custom domain.
- Integrated the original approved PULSE and AQUA SVGs and the official combined EU/ERC funding identity, with complete bilingual Horizon Europe/ERC Consolidator Grant acknowledgement (AQUA, Grant Agreement No. 101229475). Source artwork, colours and proportions are preserved.
- Included the approved Science, Rapid Response, Campaigns, Team & Partners and Open Science sections, language-specific return-to-the-mean figures, panoramic fieldwork photograph and native accessible back-to-top link.
- Retained Leaflet’s interactive basemap, Italian geographical extent, attribution, legend and period controls. The public catalogue is a valid empty pre-operational FeatureCollection, with unavailable counts and update time shown as em dashes. An empty map explicitly does not mean no earthquakes occurred.
- Added one bilingual map countdown to **1 April 2027, 00:00 Europe/Rome** (31 March 2027, 22:00 UTC). It uses the current time, never becomes negative and hides only the numerals at expiry; the testing notice remains. Expiry never enables live observations automatically.
- Kept synthetic earthquake records exclusively in offline test fixtures outside `docs/`. Pages configuration excludes tests and development/operational documentation and explicitly includes bundled Leaflet assets. No credentials, operational databases or private notification state are included in website output.
- Documented future campaign identifiers/pages and the independent scientific campaign lifecycle, without adding campaign management infrastructure.

### Website release versus operational launch

This v0.4 release publishes the public website. It is **not the operational launch** of PULSE, scheduled for **1 April 2027**. AquaPulse remains under operational testing, and live public catalogue integration is deferred to a subsequent development phase. The operational listener, scientific selection criteria, configuration, databases, notifications, systemd services and Raspberry Pi deployment are unchanged by this release.

The custom domain `pulse.projectaqua.eu` is supported by relative asset/language paths, but activation is deferred until DNS is ready. The initial publication target is `https://giovannellilab.github.io/AquaPulse/` using `main:/docs`.

### Validation

- Complete Python suite: **161 passed, 1 opt-in live INGV test skipped**. Notifications, heartbeat delivery and upstream tile/API services are mocked in offline tests; no real notifications were sent.
- Website suite: **33 passed**, covering catalogue parsing/filtering, marker/popup presentation, failure handling, bilingual routing/preferences/formatting, pre-operational rendering and countdown accuracy/expiry.
- JavaScript syntax, whitespace, bilingual anchors, intended publication-file checks and HTTP resources under domain-root and repository-prefix hosting passed. Original branding, images, approved scientific content and operational files were preserved.
- Browser automation was unavailable during implementation; rendered desktop/mobile checks and real map interaction are distinct from the static/module checks. Deployment verification is reported separately from release source validation.
