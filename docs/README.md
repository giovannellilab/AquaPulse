# PULSE public website — v0.4

A buildless, responsive bilingual website: two static language pages with shared plain CSS, native JavaScript modules and Leaflet. The Observatory is **pre-operational**, with an empty public GeoJSON catalogue. No earthquake observations or campaign records are published. Unavailable counters and the update time are em dashes; the empty map is explicitly not evidence that no earthquakes occurred. Live catalogue integration is deferred until operational testing is complete.

## Preview and checks

From the repository root:

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs
# Open http://127.0.0.1:8000/ in a browser. Ctrl-C stops only this preview server.
```

Use HTTP rather than opening `index.html` as a `file:` URL: browsers restrict module imports and catalogue fetches from local files. This server serves only `docs/`; do not serve the repository root, which contains operational files. No listener process, credentials or database is needed. No package manager, build step or additional Python dependency is required.

Optional development checks, using Node's built-in test runner (Node is not a website runtime dependency):

```bash
node --test docs/tests/*.test.mjs
node --check docs/assets/catalogue.mjs
node --check docs/assets/observatory.mjs
```

The tests check filters, statistics, marker styling/coordinates, popup content, keyboard activation, catalogue failures, missing metadata, absent Leaflet and tile errors with minimal DOM/Leaflet doubles. They make no external tile requests and do not validate real browser rendering. A human browser check is still required on desktop and mobile, including actual basemap loading, logo rendering, zoom/pan and popups. Browser verification was unavailable in the implementation session because the browser access host was unavailable.

## Languages and static hosting

- `index.html` is the language entry point with functional English/Italian links even without JavaScript. `assets/language.mjs` redirects to Italian when the browser’s first preferred language is Italian, otherwise English; a valid explicit choice stored under `pulse-language` takes precedence. Storage failures fall back to browser preference without breaking native links.
- `en/index.html` and `it/index.html` are complete static pages with the corresponding HTML language, metadata, accessibility text and editorial copy. Direct access never redirects based on stored/browser preferences. Header IT / EN links underline the active language, save explicit selections and carry the latest section hash. Without JavaScript, the links still open the selected page, though the hash cannot be appended dynamically or preferences saved.
- Shared assets stay in `assets/` and the empty public catalogue stays in `data/`; synthetic regression records are outside the website in `tests/fixtures/`. Page resources and language links are relative; module catalogue paths are relative to the module URL. This supports both domain-root hosting and a repository prefix such as `/AquaPulse/`, with no base tag, build system or server rewrite. Publish the entire website directory, retaining both language directories.
- `assets/i18n.mjs` supplies shared Italian observatory presentation strings selected from the document language. Filters, marker classification, catalogue schema and source event/place descriptions stay unchanged. Dates use the appropriate locale and UTC; numbers use locale-specific decimal marks, retaining magnitude precision. IDs and source provenance remain traceable. Known synthetic-fixture provenance is translated for presentation; arbitrary source text remains verbatim.
- The science figure is `assets/return-to-mean-en.svg` or `assets/return-to-mean-it.svg`. Logos and fieldwork/funding images are shared unchanged, including official embedded wording; the surrounding Italian funding statement and alternative text are translated.
- The always-visible native back-to-top link remains outside page containers, targets `#top` in both pages, and respects reduced-motion preferences through CSS.

The 33 Node tests cover the original catalogue/observatory cases plus language routing, stored preference, disabled-storage fallback, anchor propagation, prefix-safe links/resources, locale formatting and Italian observatory states, plus the pre-operational catalogue/rendering and publication-source checks. These are static/module tests with browser API doubles, not observed browser rendering. Before publication manually inspect `/`, `/en/` and `/it/` on desktop and mobile, including IT / EN switching with storage enabled/disabled, popups and period buttons, missing-resource/console checks, footer legibility and the back-to-top link. Browser automation was unavailable during this revision.

## Public catalogue contract (schema version 1)

`assets/observatory.mjs` currently fetches the empty `data/catalogue.geojson`. Its `dataset_kind` is `pre-operational`, `published_at` is explicitly null, and `features` is empty. The parser rejects pre-operational datasets with events or a fabricated publication timestamp. Rendering keeps the map and all period controls while displaying unavailable counters (—), the exact bilingual pre-operational notice and a warning that the empty map does not indicate no earthquakes. A future public exporter can provide the same shape at a different URL by changing the `CATALOGUE_URL` constant. No export, database access, automatic refresh, monitoring-health endpoint or publication job is implemented here. Do not point the public site at an operational database or expose private notification/health state.

The top-level object is a GeoJSON `FeatureCollection` with `features` and this additional `metadata` member:

| Field | Contract |
|---|---|
| `schema_version` | Integer `1` |
| `dataset_kind` | `pre-operational` for the empty release catalogue; `observed` for future public observations; `synthetic` is supported only for offline regression fixtures |
| `published_at` | Null in pre-operational state; actual catalogue publication time with `Z` or explicit timezone offset for observed/synthetic catalogues |
| `source` | Human-readable catalogue provenance |
| `policy_id` | Identity of the public scientific policy used by the exporter |
| `public_criteria` | Optional descriptive metadata; the offline regression fixture records magnitude 4.0 and offshore distance 5 km |

Each feature has a stable unique string `id`, a Point geometry with `[longitude, latitude]` in EPSG:4326, and `properties`:

| Property | Expected content |
|---|---|
| `event_id` | Original INGV event identifier, numeric/string digits; null in the offline synthetic fixture |
| `origin_time` | ISO 8601 timestamp with explicit UTC/offset, or null if unavailable |
| `location` | Reported location description, or null |
| `magnitude`, `magnitude_type` | Original reported magnitude and scale; no conversion |
| `depth_km` | Reported hypocentral depth in kilometres, positive down, or null |
| `geographic_class` | Exported `onshore`, `nearshore`, `offshore` or `outside` |
| `distance_to_land_km`, `italy_event` | Optional exported geographical metadata, retained in the fixture |
| `pulse_event` | Exported eligibility boolean (or SQLite-style 0/1); missing means not supplied, not qualified |
| `response_status` | `activated` or `none`; an exported scientific response state, never inferred from magnitude |
| `campaign_id` | Stable string identifier required for `activated` records; null otherwise |

Optional descriptive/solution fields may be missing or null; popups/list entries display unavailable values explicitly, without substituting zero. Missing/invalid origin times appear under **All available** only. Invalid Point coordinates, missing stable IDs, repeated IDs and activated rows without a campaign identifier are omitted and reported. Invalid collection/publication metadata makes the catalogue unavailable rather than fabricating a publication time or zero observations.

**There is no second scientific classification algorithm in JavaScript.** Marker colour and candidate counts use exported eligibility/activation fields only. The future exporter must independently apply the public scientific policy: currently a minimum reported magnitude of 4.0, and Italian land or Italian waters no more than 5 km from Italian land, alongside the established geographical/scientific constraints. Temporary listener live-test settings must not become public classification policy. Changing public criteria requires a scientifically reviewed export policy and matching explanatory text; editing this website never changes operational criteria.

### Periods and statistics

The default period is seven days. 24-hour, 7-day and 30-day intervals end at the **catalogue publication time**, with inclusive origin-time boundaries; all available records include unknown times. Observed catalogues display the actual artifact publication timestamp in UTC, never fetch time or an invented live clock. The pre-operational release displays no timestamp or zero earthquake counts; all period selections remain unavailable. Future observed exports must expose their true publication timestamp so visitors can assess freshness.

- Monitored count: all valid selected records, including candidates and activated responses.
- Candidate count: selected records with supplied `pulse_event=true/1`, including eligible records associated with an activated response.
- Activated campaigns: distinct nonempty `campaign_id` values on selected activated records, not a count of red markers or invented campaign listings.
- Red overrides orange, orange overrides grey. Marker radius increases with supplied numeric magnitude; unavailable magnitude has a small neutral radius.

The regression fixture at `../tests/fixtures/catalogue-synthetic.geojson` contains eight synthetic records and is not part of the published site. Expected counts (earthquakes / candidates / activated campaign associations): 24 hours **2/1/0**, 7 days **4/2/1**, 30 days **6/3/1**, all available **8/4/1**. `DEMO-RESPONSE-A` is only a demonstration association shared by two markers, not a claimed real campaign. All fixture `event_id` values are null; synthetic popups never link to real INGV event pages. Observational exports may link numeric event IDs to `https://terremoti.ingv.it/event/<eventId>` as source references, not partnership links.

## Identity and third-party assets

- `assets/pulse.svg` is an **unmodified** copy of the [approved AquaBrand PULSE logo](https://raw.githubusercontent.com/giovannellilab/AquaBrand/main/logos/pulse.svg). SHA-256: `05c8ba50b6ee5b43c26ef794b862fbc20f2f6e21435841142d08733c3c9b4a58`.
- Followed AquaBrand's [visual identity](https://github.com/giovannellilab/AquaBrand/blob/main/guidelines/visual-identity.md) and [logo documentation](https://github.com/giovannellilab/AquaBrand/blob/main/logos/README.md): white backgrounds, system sans-serif, restrained flat colours and PULSE black `#101010` / orange `#FF6500`. The final AQUA SVG is used unchanged; no final display typeface is invented.
- `assets/AQUA_logo.svg` is an unmodified copy of the [official AQUA logo](https://raw.githubusercontent.com/giovannellilab/AquaBrand/main/logos/AQUA_logo.svg), linked to the project website in the header and footer. The header includes the IT / EN language selector alongside AQUA. SHA-256: `9a20d6718c8ef641f3b89336d5194c0b654d8c4340f61a5d20a55bd679e4a6bc`.
- Branding rights remain with their respective owners: AquaBrand's [usage terms](https://github.com/giovannellilab/AquaBrand/blob/main/LICENSE.md) intend use in AQUA repositories but do not grant a blanket external licence.
- Leaflet **1.9.4** JavaScript, CSS and standard image assets are bundled locally in `assets/vendor/leaflet/`, with the upstream BSD-2-Clause `LICENSE`. Sources: `https://unpkg.com/leaflet@1.9.4/dist/` and the [official release](https://github.com/Leaflet/Leaflet/tree/v1.9.4). The browser needs no CDN or package manager for Leaflet. The upstream JavaScript's source-map comment is retained; development source maps are not bundled.
- Basemap: `https://tile.openstreetmap.org/{z}/{x}/{y}.png`, with visible linked **© OpenStreetMap contributors** attribution. Normal interactive viewport requests only; no prefetch, scraping, tile proxy, permanent cache or offline map feature. Browser caching, browser User-Agent and an origin Referer are retained under the [OSMF tile usage policy](https://operations.osmfoundation.org/policies/tiles/) (reviewed 29 November 2026). Availability is best-effort; failures leave earthquake markers/records available with an explanatory message. No real tile requests were made by automated tests.
- `assets/erc-eu-horizon-europe.png` is the unmodified combined Horizon Europe funding identity from the [official ERC download page](https://erc.europa.eu/support/logos). The supplied PNG is retained because the combined asset is not offered there as SVG. It appears in a separate footer funding area with clear space and the required Horizon Europe disclaimer; the existing grant acknowledgement remains in Open Science & Funding. Sources, usage conditions, checksum and a copy-ready AquaBrand `funding/` directory are documented in [the prepared funding bundle](../branding/aquabrand/funding/README.md).
- No external fonts, analytics, stock photographs, partner logos or fabricated funding assets are used.

## Observatory launch countdown

Both languages show one pointer-transparent countdown overlay inside the map, replacing the former standalone testing notice. The target is 1 April 2027 at midnight Europe/Rome (`2027-03-31T22:00:00Z`, including summer time). The shared module recalculates from the current clock every second and clamps remaining time to zero. At expiry only the numerals disappear; the launch date and testing notice remain. The countdown never changes catalogue data or enables live observations. A future explicitly observed catalogue hides the launch overlay. Date and notice are readable without JavaScript; the updating timer has live announcements disabled. Actual responsive rendering and map interaction still require manual browser review.

## GitHub Pages publication

The publication source is `main:/docs`. The v0.4 website release is separate from the PULSE operational launch on 1 April 2027; AquaPulse remains under testing and live public catalogue integration is deferred. Custom-domain activation and DNS changes are not part of this release. Relative links work at both `https://giovannellilab.github.io/AquaPulse/` and `https://pulse.projectaqua.eu/`; no hostname or base path is baked into the pages.

Use the normal GitHub Pages branch-source processing so `docs/_config.yml` is honoured. It excludes `README.md`, `operations.md` and `tests/` from output, and includes `assets/vendor` explicitly so Leaflet is not skipped by default vendor-directory filtering. See [GitHub’s source-folder documentation](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site) and [Jekyll include/exclude rules](https://docs.github.com/en/pages/setting-up-a-github-pages-site-with-jekyll/about-github-pages-and-jekyll). Do not add `.nojekyll` or deploy a raw copy of the entire directory: those approaches bypass these exclusions. Raw local HTTP preview intentionally serves source documentation/tests too; it is not the final Pages output.

The original synthetic GeoJSON was moved out of `docs/` into `tests/fixtures/catalogue-synthetic.geojson`. No public page or runtime fetch references it. Only the empty pre-operational FeatureCollection is public. Tests exercise future observed catalogues and failures without publishing observations, accessing SQLite or sending notifications. An empty **observed** catalogue still correctly reports zero; a **pre-operational** catalogue reports unavailable counts. The explicit distinction prevents an operational-testing state being mistaken for no seismicity.

### Final funding graphic size

The actual previous CSS width was 250 px. A 50% reduction would be 125 px. The original 2907 × 1252 PNG contains an EU flag approximately 862 pixels high, so at 125 px its flag is approximately 37.1 CSS px high, below 1 cm (37.8 CSS px). The shared CSS uses 150 px instead: approximately 44.5 CSS px flag height, meeting the nominal minimum and matching/exceeding the roughly 42–44 px height of the adjacent footer project logos. Clear-space margins are retained, the horizontal gap is reduced to 24 px and the complete approved funding statement remains unchanged. No image was edited.

Sources: [EU operational guidelines, pages 9 and 11–12](https://commission.europa.eu/document/download/3192a0ef-6bda-4e1a-81ca-65ade2ffad73_en?filename=eu-emblem-rules_en.pdf), and [ERC combined-identity guidance](https://erc.europa.eu/support/logos). Numerical size checks do not prove on-screen legibility or prominence; inspect the original combined lettering on desktop/mobile before release and increase the width if needed. No claim of visually verified funding compliance is made.

### Validation and deployment verification

Release validation passed: 33 website tests, 161 Python tests (one opt-in live INGV test skipped), JavaScript syntax, static paths/anchors, original-asset checksums and intended-output HTTP resource checks. Browser access remains unavailable in this session: actual desktop/mobile layout, the smaller funding artwork, map tile loading, keyboard/back-to-top behaviour and console errors require manual review. Jekyll is not installed locally; actual GitHub Pages build/output and exclusions must be verified against the hosted deployment, separately from the local intended-output checks. Operational files and credentials were not accessed or included in the prepared publication tree. Live public catalogue export remains a separate future task.
