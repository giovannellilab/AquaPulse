# AquaPulse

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

**AquaPulse** is a seismic event monitoring and rapid-response software framework developed within the European Research Council (ERC) project [AQUA](https://www.projectaqua.eu/).

It is designed to continuously monitor seismic activity, identify earthquakes of potential scientific interest, and trigger downstream analytical and fieldwork workflows to investigate the relationship between tectonic activity, geological hydrogen dynamics, and subsurface microbial processes.

Earthquakes rarely consult our fieldwork schedule. We decided to listen anyway.

## Scientific rationale

The Earth's crust is a dynamic biogeochemical reactor. Tectonic processes can modify rock permeability, fluid circulation, water–rock interactions, and the production and transport of geological hydrogen. These processes may, in turn, influence the activity of subsurface microbial ecosystems.

Investigating these relationships requires capturing transient geochemical and biological responses to seismic events, rather than relying exclusively on conventional sampling campaigns.

AquaPulse is being developed to support event-driven science, reducing the time between earthquake detection, scientific assessment, and field deployment.

## What AquaPulse is designed to do

- Continuously retrieve earthquake data from seismic monitoring services, initially focusing on INGV.
- Identify new seismic events and track revisions to previously reported events.
- Filter events using configurable magnitude, depth, and geographical criteria.
- Retrieve available earthquake source parameters and focal mechanisms.
- Generate notifications for events of potential scientific interest.
- Support the identification and prioritization of field investigation sites.
- Trigger downstream modelling, monitoring, and field deployment workflows.
- Maintain a persistent record of seismic events and associated actions.

## Architecture

AquaPulse is designed around a modular architecture:

| Module | Function |
|---|---|
| Listener | Continuous retrieval of seismic event data |
| Event Registry | Event storage, deduplication, and revision tracking |
| Filter | Configurable scientific event selection |
| Source Analysis | Retrieval and processing of earthquake source parameters |
| Notifier | Automated alerts and notifications |
| Site Selection | Identification of relevant sampling and monitoring locations |
| Response | Integration with downstream field deployment workflows |

The initial implementation focuses on the listening, event filtering, event registry, and notification components, with additional capabilities introduced progressively.

AquaPulse is intended to run continuously on lightweight, low-power hardware, including Raspberry Pi devices, as well as conventional servers.

## Getting started

AquaPulse is currently under active development. Installation instructions, configuration examples, and documentation will be added as the first operational version becomes available.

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
