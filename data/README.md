# Italian geographical resources

These are derived scientific classification resources, not legal or navigational boundaries. Both files are RFC 7946 GeoJSON Features with a valid, nonempty national MultiPolygon in EPSG:4326, longitude/latitude order. They retain all resulting components and full coordinate precision.

## Sources, licence and attribution

- **Istat (2026). Confini delle unità amministrative a fini statistici, 1 January 2026, non-generalized.** [Source description](https://www.istat.it/notizia/confini-delle-unita-amministrative-a-fini-statistici-al-1-gennaio-2018-2/), [archive](https://www.istat.it/storage/cartografia/confini_amministrativi/non_generalizzati/2026/Limiti01012026.zip). All 20 regional features from `Reg01012026/Reg01012026_WGS84` are dissolved in their original WGS84 / UTM zone 32N (EPSG:32632), then transformed to EPSG:4326 with explicit x/y order. Despite the filename, the source is projected, not longitude/latitude. [Istat licence](https://www.istat.it/note-legali/): CC BY 4.0.
- **Flanders Marine Institute (2023). Maritime Boundaries Geodatabase: Territorial Seas (12NM), version 4.** Available at Marine Regions, [doi:10.14284/633](https://doi.org/10.14284/633), [download](https://www.marineregions.org/download_file.php?name=World_12NM_v4_20231025.zip).
- **Flanders Marine Institute (2023). Maritime Boundaries Geodatabase: Internal Waters, version 4.** Available at Marine Regions, [doi:10.14284/631](https://doi.org/10.14284/631), [download](https://www.marineregions.org/download_file.php?name=World_Internal_Waters_v4_20231025.zip).

Both Marine Regions archives include licence/terms files specifying [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) and requesting that the original global products not be redistributed. Keep original archives only under ignored `data/raw/`; obtain them from the publisher (registration may be required). Only derived Italian geometries are included here. These transformations are AquaPulse's work and do not imply endorsement by the source organisations. The repository MIT licence does not replace the geographical data licences.

Actual source attributes were inspected. Selection requires both `ISO_TER1 == "ITA"` and `ISO_SOV1 == "ITA"`; this selects one feature per archive:

| Product | MRGID | GEONAME | TERRITORY1 / SOVEREIGN1 |
|---|---:|---|---|
| Territorial seas | 49023 | Italian 12 NM | Italy / Italy |
| Internal waters | 49479 | Italian Internal Waters | Italy / Italy |

Both sources use WGS84 geographic coordinates. Their selected Italian features are dissolved into `italy_waters.geojson`. Full selected attribute records, source CRS, library versions and SHA-256 checksums are in [`manifest.json`](manifest.json).

## Reproduce and validate

```bash
python -m pip install -r requirements-geography.txt
python tools/prepare_geography.py
```

Run from the repository using the existing virtual environment. All three named archives must exist in `data/raw/`. The script refuses missing/invalid inputs and unexpected feature counts; it never substitutes a dataset. PyShp is a preparation-only dependency; Shapely and PyProj are also listener dependencies. For byte-identical output, use the versions recorded in the manifest (GEOS/PROJ upgrades can change coordinate rounding or union order). Two preparation runs on the recorded environment produced identical output hashes.

No simplification, rounding, snapping, buffering, geometry repairs or component-size filtering was applied. The script validates every selected source geometry and each transformed/dissolved output, checks geographical extents and tests land coverage at Rome, Sicily, Sardinia, Elba, Lampedusa, Pantelleria and Stromboli. These spot checks complement retention of every dissolved polygon; they are not a complete gazetteer audit.

| Resource | Components | Vertices | Longitude range | Latitude range |
|---|---:|---:|---|---|
| `italy_land.geojson` | 401 | 480444 | 6.626621–18.520382 | 35.492853–47.091784 |
| `italy_waters.geojson` | 12 | 170349 | 7.528611–18.781724 | 35.292260–45.808914 |

The independently sourced geometries are **not topologically coincident**. Their intersection has approximately **874.8045 km²** of geodesic area; this is an overlap diagnostic, not an estimate of coastline uncertainty. Waters may overlap Istat land and other near-coast locations may fall outside both datasets. The listener evaluates land first and otherwise uses the waters exactly as supplied. No geographical tolerance is applied. It does not fill gaps or infer territorial ownership from proximity alone. Synthetic overlap, gap and boundary tests and real-source integration tests cover this policy. Coastal classification can still depend on source resolution and vintage; review it before defining scientific activation criteria.

## Distance method

For water-only epicentres, PyProj creates a WGS84 ellipsoidal azimuthal equidistant projection centred on the epicentre (`always_xy=True`). Shapely measures shortest planar distance from its origin to **all** Italian land, including islands, in projected metres, then converts to kilometres. Radial distances to transformed vertices are ellipsoidal distances; the intervening coastline segments are represented by projected straight segments.

For this distance calculation only, an in-memory land copy is densified to segments no longer than 0.005 degrees (at most about 557 m over Italy). This adds vertices without changing the source linework or membership geometry. It reduces chord/interpolation error when projecting long segments; it is a numerical resolution parameter, not a membership buffer or scientific cutoff. Densification to 0.001 degrees was tested against the operational resolution at representative points from each maritime source; differences were below 1 m. A synthetic meridian coastline was also checked against independent WGS84 geodesic distances to within 1 m. These tests do not establish a universal error bound or the geographical accuracy of the input coastline. Source uncertainty dominates numerical precision near a hard threshold. No coordinate-degree distance is used as kilometres.

See the [PROJ AEQD documentation](https://proj.org/en/stable/operations/projections/aeqd.html), [PyProj axis-order documentation](https://pyproj4.github.io/pyproj/stable/api/transformer.html) and [Shapely densification documentation](https://shapely.readthedocs.io/en/stable/reference/shapely.segmentize.html).

## SHA-256 checksums

- Source `Limiti01012026.zip`: `a9075f8d839dcb2b409099703da7bdd37cc214f8967fa7372b32305875ad046f`
- Source `World_12NM_v4_20231025.zip`: `1927a50accdb717745e7fe5c39d1e7caf6d2959ca222cb359c615b124f2433c6`
- Source `World_Internal_Waters_v4_20231025.zip`: `9c842a8711a0d84e5710316d5d7f8e7889367daeef40f81c9098f43d26edda97`
- Output `italy_land.geojson`: `26b1316e25967263a75e9fc82748e45d53ec07a751850e34b3c6257d0e50801c`
- Output `italy_waters.geojson`: `a04d508febba4cd56325b6d2cd44742a568cfda6bc998a7addcbe0a7c646c998`
