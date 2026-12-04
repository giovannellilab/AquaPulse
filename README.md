# AquaPulse

<p align="center">
  <a href="https://www.projectaqua.eu/">
    <img src="https://raw.githubusercontent.com/giovannellilab/AquaBrand/main/logos/pulse.svg" alt="PULSE — ERC AQUA Project — Earthquake Fast Response Team" width="420">
  </a>
</p>

### The Earth moves. We pay attention.

[![Project](https://img.shields.io/badge/PROJECT-ERC_AQUA-237E96?style=flat-square&labelColor=05263B)](https://www.projectaqua.eu/)
[![Lab](https://img.shields.io/badge/MADE_BY-GIOVANNELLI_LAB-blue?style=flat-square&labelColor=05263B)](https://github.com/giovannellilab)
[![funded-by-erc](https://img.shields.io/badge/Funded%20by-ERC-ff6400.svg)](https://erc.europa.eu/homepage)
[![Status](https://img.shields.io/badge/STATUS-IN_DEVELOPMENT-FBB43C?style=flat-square&labelColor=05263B)]()
[![Science](https://img.shields.io/badge/POSSIBLY_A_BAD_IDEA-DEFINITELY_WORTH_TESTING-EF6234?style=flat-square&labelColor=05263B)]()
[![License: MIT](https://img.shields.io/badge/LICENSE-MIT-237E96?style=flat-square&labelColor=05263B)](LICENSE)

[![forthebadge](https://forthebadge.com/images/badges/made-with-python.svg)](https://forthebadge.com)
[![forthebadge](https://forthebadge.com/images/badges/powered-by-coffee.svg)](https://forthebadge.com)
[![forthebadge](https://forthebadge.com/images/badges/built-with-science.svg)](https://forthebadge.com)
[![forthebadge](https://forthebadge.com/images/badges/60-percent-of-the-time-works-every-time.svg)](https://forthebadge.com)

[![Fault tolerant, geologically speaking](https://raw.githubusercontent.com/giovannellilab/AquaBrand/main/badges/AquaPulse/fault-tolerant.svg)](https://www.projectaqua.eu/)
[![Listening to trouble since 2026](https://raw.githubusercontent.com/giovannellilab/AquaBrand/main/badges/AquaPulse/listening-to-trouble.svg)](https://www.projectaqua.eu/)
[![Always listening, rarely sleeping](https://raw.githubusercontent.com/giovannellilab/AquaBrand/main/badges/AquaPulse/always-listening.svg)](https://www.projectaqua.eu/)

**AquaPulse** is a seismic event monitoring and rapid-response software framework developed within the European Research Council (ERC) project [AQUA](https://www.projectaqua.eu/).

It is designed to continuously monitor seismic activity, identify earthquakes of potential scientific interest, and trigger downstream analytical and fieldwork workflows to investigate the relationship between tectonic activity, geological hydrogen dynamics, and subsurface microbial processes.

Earthquakes rarely consult our fieldwork schedule. We decided to listen anyway.

## Scientific rationale

The Earth's crust is a dynamic biogeochemical reactor. Tectonic processes can modify rock permeability, fluid circulation, water–rock interactions, and the production and transport of geological hydrogen. These processes may, in turn, influence the activity of subsurface microbial ecosystems.

Investigating these relationships requires capturing transient geochemical and biological responses to seismic events, rather than relying exclusively on conventional sampling campaigns.

AquaPulse is being developed to support event-driven science, reducing the time between earthquake detection, scientific assessment, and field deployment.

## Current capabilities — v0.3

- Continuous INGV earthquake acquisition, deduplication and revision tracking in SQLite.
- Forward-looking monitoring with persistent checkpoints and recovery after downtime.
- Italian land/waters classification and configurable scientific candidate filters.
- Outgoing Telegram alerts for new candidates, material revisions, withdrawals and monitoring health.
- Regional topographic maps and exact-coordinate navigation links.
- Independent Healthchecks.io monitoring of successful acquisition.

A PulseEvent is a candidate for scientific assessment, not an automatic deployment decision.

## Architecture and roadmap

| Module | Function | Status |
|---|---|---|
| 1. Listening and filtering | Acquisition, registry, candidate classification and alerts | Implemented |
| 2. Source characterization | Focal mechanisms, rupture geometry and fault context | Planned |
| 3. Spring selection | Prioritized sampling and reference sites | Planned |
| 4. Seismic array design | Field geophone deployment coordinates | Planned |
| 5. Campaign monitoring | Aftershocks, weather and campaign records | Planned |

AquaPulse is intended for continuous operation on Linux servers and low-power Raspberry Pi hardware. See [future design notes](future_design_notes.md) for the roadmap.

## Getting started

Python 3.11+ is required. Runtime dependencies: Requests, PyYAML, Shapely, PyProj and Pillow, plus Python's SQLite support.

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python aquapulse.py --once
python aquapulse.py
```

Stop continuous monitoring with Ctrl-C. The default configuration polls every five minutes and retains all monitored earthquakes, regardless of candidate eligibility. Edit `config.yaml` to change settings; restart to apply changes.

| Setting | Default |
|---|---|
| Polling interval | 300 s |
| Acquisition overlap | 10 min |
| Candidate minimum magnitude | 4.0 |
| Maximum offshore distance from land | 10 km |
| Telegram / heartbeat | Disabled |

Scientific thresholds are provisional. Credentials must remain outside the repository. See the operations guide before enabling integrations or installing the systemd service.

## Documentation and validation

- [Operations and technical reference](docs/operations.md): acquisition, database, configuration, classification, Telegram, Healthchecks, synthetic notification test and systemd.
- [Geographical resources](data/README.md): data provenance, licences and preparation.
- [Changelog](CHANGELOG.md): implementation, validation and limitations.
- [Future design notes](future_design_notes.md): planned scientific modules.

Run offline tests from the repository root:

```bash
python -m pytest -q
```

v0.3: 161 offline tests passed, one opt-in live API test skipped (implementation report). The initial live synthetic Telegram photo notification succeeded. Full live listener notification, restart/reboot and Raspberry Pi validation remain pending.

## Data and map attribution

Earthquake data: [INGV FDSN event service](https://webservices.ingv.it/fdsnws/event/1/query). Italian geographical resources: Istat 2026 and VLIZ Marine Regions v4 (2023), CC BY 4.0; see [data documentation](data/README.md).

Regional maps: [OpenMaps.fr](https://openmaps.fr/) / [OpenTopoMap-R](https://github.com/sletuffe/OpenTopoMap), © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), SRTM, CC BY-SA 3.0. See the [tile usage policy](https://openmaps.fr/tile-usage-policy.html) and [support the map provider](https://openmaps.fr/donate).

## About AQUA

**Planets have a water problem.**

AQUA investigates how microbial hydrogen oxidation modulates hydrogen escape and the long-term fate of planetary water. The project explores the connections between geological hydrogen production, microbial metabolism, and planetary habitability, from processes occurring deep within the Earth's crust to their consequences over geological time.

AquaPulse is part of the AQUA research software ecosystem.

More about the project: [www.projectaqua.eu](https://www.projectaqua.eu/)

## Development and contributions

AquaPulse is developed by the [Giovannelli Lab](https://www.donatogiovannelli.com).

Scientific and technical contributions are welcome. Please use GitHub Issues to report bugs, suggest features, or discuss potential developments.

## Citation

Citation information will be provided with the first public release.

## License

AquaPulse is released under the MIT License.
See [LICENSE](LICENSE) for details.

The AQUA name, logos, and visual identity are not
covered by the software license.

## Funding

AquaPulse is developed within AQUA, funded by the European Research Council (ERC) under the European Union's Horizon Europe research and innovation programme (Grant Agreement No. 101229475, ERC-2025-CoG).

**Listening to trouble since 2026.**

## Public PULSE website — v0.4

The buildless bilingual website lives in [`docs/`](docs/index.html): a root language entry point, complete English (`en/`) and Italian (`it/`) pages, shared CSS/JavaScript and locally bundled Leaflet. It uses the approved PULSE identity and a **pre-operational Observatory**: the interactive basemap is retained, with an empty public catalogue, unavailable counts shown as em dashes and no invented update timestamp. The empty map does not indicate an absence of earthquakes; AquaPulse is undergoing operational testing. Synthetic records are retained only in `tests/fixtures/`, outside the website. Public candidate classifications must come from a future export using the public scientific policy (currently magnitude ≥ 4.0 and Italian waters within 5 km of land), independently of temporary operational test settings.

Preview from the repository root without starting or changing AquaPulse:

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs
```

Open `http://127.0.0.1:8000/` for language selection, or `/en/` and `/it/` directly. The root follows the browser’s preferred language unless an explicit IT / EN selection was stored locally; direct language URLs always stay in that language. Ctrl-C stops only that preview server. No build, package installation, credentials or database connection is required. Website-only checks: `node --test docs/tests/*.test.mjs`. See [`docs/README.md`](docs/README.md) for the fixture contract, attribution, fallback behaviour and verification limits. [`docs/operations.md`](docs/operations.md) is preserved. The first bilingual public website release uses GitHub Pages with `main:/docs`. This website release is separate from the PULSE operational launch scheduled for **1 April 2027 at midnight Europe/Rome**; AquaPulse remains under operational testing and live public catalogue integration is deferred. `docs/_config.yml` excludes development/test/operational documentation and explicitly includes bundled Leaflet assets. Relative paths support both `https://giovannellilab.github.io/AquaPulse/` and `https://pulse.projectaqua.eu/`. Custom-domain activation remains deferred until DNS is ready. The public website release does not update or restart the operational listener or Raspberry Pi. The complete validation results and distinction between source checks and deployment verification are recorded in the changelog and release report.
