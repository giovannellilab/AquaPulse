# AquaPulse — Future Design Notes

This document describes the planned architecture and scientific design of AquaPulse, the event-driven earthquake response software developed within the ERC AQUA project to support PULSE field campaigns.

The architecture is divided into five modules, each supporting a distinct scientific or operational objective. These notes describe the intended development direction rather than the currently implemented functionality.

## AquaPulse architecture

![AquaPulse architecture](figures/AquaPulse_architecture.png)

*Figure 1. Conceptual architecture of AquaPulse, from continuous earthquake monitoring and team activation to event characterization, field deployment and long-term scientific data acquisition. The live monitoring dashboard and campaign records shown are illustrative.*

### Continuous monitoring

**INGV earthquake catalogue**

- **01 — AquaPulse Listener:** Acquisition, filtering and revision tracking.
- **PULSE team alert:** Prepare personnel and equipment.

### Event-specific response

- **02 — Earthquake characterization:** Origin, focal mechanism, faults and rupture geometry.
- **03 — Spring selection:** Hydrogeological and geochemical targets. Produces a sampling plan for the PULSE field team.
- **04 — Array design:** Geophysical monitoring geometry. Produces deployment coordinates for the STRYDE array.
- **05 — Event observatory:** Aftershocks, meteorology, hydrology, historical data and field observations.

A dedicated scientific archive is initialized for each PULSE campaign at activation and enriched throughout the response.

## 1. Listening and activation

This module should remain deliberately simple. Its purpose is to minimize the time between earthquake detection and team mobilization.

It does not need to understand the earthquake's geological significance in detail. It only needs to determine whether an event satisfies the initial activation criteria.

The output is an operational alert containing the available earthquake parameters and an indication that further characterization is underway.

Three operational states are envisaged:

| State | Meaning |
| --- | --- |
| Detected | Earthquake satisfies the initial selection criteria |
| Standby | PULSE team alerted; preparations begin |
| Activated | Decision taken to respond with a field campaign |

A human decision should be retained between standby and activation. Given the logistical and financial costs of deploying the team, this is particularly appropriate considering the expected maximum of three to five campaigns per year.

## 2. Earthquake characterization

This module becomes the shared scientific foundation for both spring selection and geophysical array design.

Its output should include:

| Information | Scientific relevance |
| --- | --- |
| Refined hypocentral solution | Source location and depth |
| Location uncertainties | Spatial confidence |
| Focal mechanism | Fault orientation and kinematics |
| Moment tensor | Source characterization |
| Candidate activated faults | Geological context |
| Rupture geometry | Spatial extent of the seismic source |
| Estimated damage zone | Potential fracturing and fresh mineral surfaces |
| Static stress perturbation | Changes in fracture permeability and connectivity |
| Dynamic shaking distribution | Potential fluid and gas mobilization |
| Regional geology | Lithological controls on hydrogen production |

The characterization should be progressive. Initially, only the hypocentre and magnitude may be available, followed by a focal mechanism and a more reliable fault association as additional information becomes available.

Neither spring selection nor array design should necessarily wait for complete characterization. Both should be able to produce preliminary results and refine them as additional information becomes available.

Throughout the characterization process, observed, inferred and modelled parameters should remain explicitly distinguishable.

## 3. Spring selection

Spring selection is a dedicated scientific algorithm, independent of the listening software.

Its purpose is to identify the springs with the highest potential scientific return, considering several dimensions:

- Potential for earthquake-induced hydrogen production.
- Potential for mobilization of pre-existing geological hydrogen.
- Hydraulic connectivity to affected structures.
- Geological and lithological context.
- Availability of pre-earthquake geochemical observations.
- Accessibility and sampling logistics.

The optimal sampling strategy is not simply a ranking of the most promising springs.

Reference sites, spatial gradients and contrasting geological settings are also required. A scientifically robust campaign might include springs expected to respond strongly, springs expected to respond weakly, and springs outside the principal perturbation zone.

The output is therefore a **sampling design**, not merely a list of springs.

## 4. Geophysical array design

This module has a different optimization objective.

Whereas spring selection seeks to maximize the ability to detect and interpret geochemical responses, the STRYDE array should maximize our ability to characterize seismicity and subsurface structures relevant to the campaign.

Its design could consider hypocentral uncertainty, candidate fault planes, anticipated aftershock distribution, existing seismic stations, topography, accessibility and the number of available geophones.

There is also an opportunity to integrate the two designs. Some geophones could be strategically positioned near selected springs to investigate local relationships between seismic activity and geochemical signals.

Spring selection and array design should nevertheless remain independent algorithms, sharing the same earthquake characterization.

## 5. Event observatory and dedicated database

The event observatory represents a scientific deliverable of PULSE in its own right.

Each earthquake campaign becomes a temporary multidisciplinary observatory, combining retrospective information, ongoing monitoring and field observations.

| Data domain | Information |
| --- | --- |
| Seismology | Mainshock revisions, aftershocks, focal mechanisms, seismicity migration |
| Meteorology | Precipitation, snow, temperature, wind, atmospheric pressure |
| Hydrology | River discharge, groundwater levels, spring discharge, antecedent precipitation |
| Geology | Faults, lithology, structural and hydrogeological maps |
| Geochemistry | Historical spring composition, gas measurements, hydrogen concentrations |
| Geophysics | STRYDE deployment coordinates, acquisition metadata, processing results |
| Field operations | Sampling locations, dates, personnel, observations |
| Scientific models | Rupture estimates, stress calculations, spring rankings and array designs |

For meteorological and hydrological data, the retrospective component is especially important. Rainfall during the preceding weeks or months, snow accumulation and melt, and antecedent groundwater conditions may explain geochemical changes that could otherwise be incorrectly attributed to the earthquake.

Atmospheric pressure should also be included because of its potential influence on gas discharge and measured gas fluxes.

### Dedicated event archives

Given the expected number of campaigns, separate event-specific databases and associated files will be maintained.

Conceptually, the information will be organized as follows:

- **AquaPulse master catalogue**
  - All INGV earthquakes acquired since monitoring began.
  - Earthquake revisions.
  - Filtering and activation status.
- **PULSE campaign 001**
  - Dedicated event database.
  - Earthquake characterization.
  - Seismicity and aftershocks.
  - Meteorology and hydrology.
  - Spring selection and sampling.
  - Geophysical array and deployment.
  - Models, maps and scientific outputs.
- **PULSE campaign 002**
  - Dedicated event database and associated files.
- **PULSE campaign 003**
  - Dedicated event database and associated files.
- **Subsequent PULSE campaigns**

Each campaign should be associated with its initiating INGV `eventId`, but should have an independent PULSE campaign identifier. A campaign may eventually encompass several significant earthquakes belonging to the same seismic sequence, rather than a single mainshock.

Large files such as seismic waveforms, raster maps and geophysical outputs will remain ordinary files associated with the event database, rather than being embedded inside SQLite.

### Public campaign records — agreed v0.4 design (not implemented)

A PULSE campaign is a scientific investigation initiated in response to a seismic perturbation. It may encompass multiple related earthquakes, multiple sampling locations and repeated field deployments over several months.

Each campaign will have an independent, permanent identifier, for example `PULSE-2027-001`, and a dedicated public page at `/campaigns/PULSE-2027-001/`. This is an identifier/path example, not an activated campaign.

Future campaign cards will include a representative field photograph, campaign identifier and geographical title, trigger earthquake magnitude and date, campaign status, numbers of sampling sites and field deployments, a brief scientific description and a link to the individual campaign page.

The four agreed public campaign statuses are **Rapid response**, **Monitoring ongoing**, **Analysis ongoing** and **Completed**. They describe the scientific campaign lifecycle, independently of AquaPulse earthquake classifications and activation states. The operational phases below describe activities rather than additional public statuses.

Individual campaign pages will progressively incorporate:

- **Overview:** trigger earthquake, geological setting and scientific objectives.
- **Field operations:** deployment timeline, photographs and field reports.
- **Observatory:** earthquake sequence, sampling locations and seismic array.
- **Scientific observations:** geochemical and microbiological findings.
- **Research outputs:** publications, datasets and associated repositories.
- **Contributors:** participating researchers and institutions.

The first real campaign will establish the reusable page structure. No campaign management software, database tables, page generators, templates or additional infrastructure are implemented at this stage.

### Campaign lifetime

The lifetime of a PULSE campaign should be distinguished from the lifetime of its field deployment.

| Phase | Activity |
| --- | --- |
| Pre-event | Retrospective data acquisition |
| Immediate response | Alert, characterization and mobilization |
| Field deployment | Spring sampling and geophone installation |
| Follow-up | Repeated sampling and continuous environmental monitoring |
| Post-deployment | Continued seismicity and environmental data acquisition |
| Closure | Final scientific archive |

A field campaign might last days or weeks, while the associated observatory could remain active for months.

This is particularly relevant to AQUA because hydrogen production, transport and microbial consumption may operate on very different timescales from the mechanical perturbation itself.

## Additional design considerations for Module 1

### Forward-looking earthquake acquisition

AquaPulse is intended to support rapid responses to newly occurring earthquakes rather than to reconstruct historical seismic catalogues.

On its first startup, AquaPulse should begin monitoring from the current UTC time, without acquiring historical earthquakes.

During normal operation, polling should retain a short temporal overlap to capture delayed publications and revisions.

Following an interruption, AquaPulse should resume from its last successful checkpoint and recover earthquakes missed during downtime. Earthquakes recovered after prolonged interruptions should be distinguished according to whether they remain eligible for PULSE activation.

The distinction between earthquake origin time and catalogue publication time must be preserved.

### Operational reliability

Given the rarity of PULSE target earthquakes, silent monitoring failure represents a significant operational risk.

Three complementary mechanisms are envisaged:

| Mechanism | Purpose |
| --- | --- |
| Automatic restart | Recover from application crashes and machine reboots |
| Failure notification | Inform the team when repeated API or database failures prevent successful monitoring |
| External heartbeat | Detect complete machine failure, power loss or loss of internet connectivity |

An unsuccessful poll must be distinguished from an empty poll. Receiving zero earthquakes is normal; being unable to contact INGV is not.

Provisional operational parameters:

| Parameter | Proposed value |
| --- | --- |
| Polling interval | 5 minutes |
| Failure notification | After 3 consecutive failed polls |
| External heartbeat alarm | After 20 minutes without successful monitoring |
| Recovery notification | When normal monitoring resumes |

These parameters remain subject to discussion and validation.

### Confirmed notification and monitoring decisions (v0.3)

Telegram is the operational notification channel for the private PULSE response team. The bot is outgoing and informational only: no incoming commands, acknowledgements, authorization hierarchy or interactive activation workflow. Scientific response decisions remain with the team. Email is deferred for institutional communications.

Healthchecks.io provides independent missing-heartbeat detection and its own Telegram integration. AquaPulse sends a success heartbeat after committed acquisition, independently of local event/map delivery. Local acquisition-failure/recovery messages complement the external check; neither replaces the other.

A future public PULSE website is planned on GitHub Pages, with approximately hourly map updates. It is outside the v0.3 implementation and must remain independent of listener acquisition and private operational notifications.

### Live earthquake monitoring map

A lightweight browser-based dashboard should provide a live visualization of earthquake acquisition and PULSE activation status, reading directly from the AquaPulse master catalogue.

The map should be centred on Italy and surrounding regions.

Earthquakes should be displayed using the following visual hierarchy:

| Colour | Earthquake status |
| --- | --- |
| Light grey | All acquired earthquakes |
| Bright orange | Earthquakes satisfying PULSE activation criteria |
| Red | Earthquakes selected for an active or completed PULSE campaign |

Marker size should scale with earthquake magnitude.

Selecting an earthquake should display its available parameters, acquisition delay, revisions and operational status.

The dashboard should provide:

- Interactive map of Italy and surrounding regions.
- Temporal selection: last 24 hours, 7 days, 30 days or all.
- Latest acquired earthquake.
- Latest qualifying earthquake.
- Listener operational status.
- Time of the last successful poll.
- Number of acquired, filtered and responded earthquakes.
- Automatic refresh following polling cycles.

The dashboard must remain independent of the listener. A visualization failure must never interrupt earthquake acquisition.

## Development strategy

The five-module structure defines the intended architecture of AquaPulse. Additional major modules are not currently envisaged.

Development will proceed sequentially, prioritizing the completion and operational reliability of Module 1 before developing Modules 2–5 individually.

Two principles should guide the development of subsequent modules:

- Treat earthquake characterization as progressive, allowing downstream scientific designs to be updated as knowledge improves.
- Treat each activated earthquake sequence as a persistent scientific campaign, rather than a one-off alert or deployment.

This preserves the simplicity of AquaPulse while providing a coherent infrastructure for collecting comparable, multidisciplinary datasets across multiple earthquake campaigns over the lifetime of AQUA.
### Public bilingual website — v0.4 local implementation

The public website now has a root language entry point and independent `/en/` and `/it/` static pages. On root access, a stored explicit language choice takes precedence over the browser’s first preferred language (Italian selects Italian; all others select English). Direct language URLs stay in the requested language. Native IT / EN links work without JavaScript; with JavaScript they remember the explicit choice and preserve the section anchor.

Both pages share styles, logos, photographs, funding identity, catalogue and one observatory implementation. A small presentation dictionary localizes dynamic labels, dates, numbers and error messages using the document language. Scientific data, source place descriptions, classifications and filtering are unchanged. Static relative paths support domain-root and repository-prefix hosting. No build system, CMS, translation service or geolocation is used.

The finalized Team and Open Science sections are published in both local pages; team profiles remain on the AQUA project website. The Italian science figure is available and used. Campaign page architecture above remains planned, with no campaign management infrastructure. Publication, real public catalogue export, DNS and rendered desktop/mobile acceptance remain pending; this revision neither deploys nor changes the operational listener.

### First bilingual release preparation — pre-operational Observatory

The initial English/Italian public release is prepared from the existing `docs/` Pages source folder. The earlier synthetic public demonstration is superseded: its regression data now lives outside the publication directory in `tests/fixtures/`. The public GeoJSON is an empty FeatureCollection with `dataset_kind=pre-operational` and `published_at=null`. This state requires no events, unavailable counters (em dashes), no fabricated catalogue date and explicit messaging that the empty map is not evidence of no earthquakes. The basemap, extent, attribution, legend and period controls remain available. No live catalogue publication is implemented.

The existing single catalogue loader and observed-catalogue interface are retained for subsequent integration. Future live publication must provide validated observed metadata and the approved public scientific policy, independently of operational test settings; scientific criteria are not changed here. Actual empty observed catalogues can report zero; the pre-operational release cannot. Public map failure must continue to be independent of listener acquisition and private notifications.

GitHub Pages source configuration excludes development/test/operations documentation, explicitly includes bundled Leaflet assets and supports repository-prefix and custom-domain paths. No Pages settings, deployment, DNS or listener changes are performed. The funding graphic was actually 250 px wide; 125 px would undershoot the nominal 1 cm embedded-emblem minimum, so shared CSS uses 150 px (about 44.5 px embedded-flag height) with retained clear space and unchanged acknowledgements. Final desktop/mobile legibility and the hosted Pages output remain release checks; numerical sizing is not visual acceptance.

### v0.4 public website release

v0.4 releases the finalized bilingual public website, with the approved scientific/editorial content, branding and map launch countdown. It does not mark the operational launch, scheduled for 1 April 2027 at 00:00 Europe/Rome. AquaPulse remains under operational testing; the public catalogue is empty and explicitly pre-operational, and live public export remains deferred. Countdown expiry never activates live data.

The release publication source is `main:/docs`. Relative paths already support the future `pulse.projectaqua.eu` domain, but no CNAME/custom-domain activation is included until DNS is ready. Operational listener code, scientific criteria, configuration, data, notifications, services and Raspberry Pi deployment are outside this release. Public campaign management remains planned rather than implemented.
