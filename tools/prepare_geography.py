#!/usr/bin/env python3
"""One-time preparation: .venv/bin/python tools/prepare_geography.py (requires pyshp)."""
import hashlib
import io
import json
from pathlib import Path
import zipfile

import pyproj
from pyproj import CRS, Transformer
import shapefile
import shapely
from shapely import transform
from shapely.geometry import MultiPolygon, Point, mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
SOURCES = [
    ('Limiti01012026.zip', 'Reg01012026/Reg01012026_WGS84', 'italy_land.geojson'),
    ('World_12NM_v4_20231025.zip', 'World_12NM_v4_20231025/eez_12nm_v4', None),
    ('World_Internal_Waters_v4_20231025.zip', 'World_Internal_Waters_v4_20231025/eez_internal_waters_v4', None),
]


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    report = {'versions': {'shapely': shapely.__version__, 'pyproj': pyproj.__version__,
                            'pyshp': shapefile.__version__, 'GEOS': shapely.geos_version_string,
                            'PROJ': pyproj.proj_version_str}, 'sources': [], 'outputs': {}}
    water_parts = []
    land = None
    for archive, member, output in SOURCES:
        path = DATA / 'raw' / archive
        if not path.exists():
            raise SystemExit(f'Missing {path}; obtain the specified source, do not substitute.')
        with zipfile.ZipFile(path) as z:
            reader = shapefile.Reader(**{ext: io.BytesIO(z.read(member + '.' + ext))
                                        for ext in ('shp', 'shx', 'dbf')}, encoding='utf-8')
            crs = CRS.from_wkt(z.read(member + '.prj').decode())
            project = Transformer.from_crs(crs, 4326, always_xy=True).transform
            geometries = []
            selected = []
            for record in reader.iterShapeRecords():
                attributes = record.record.as_dict()
                if output is None and not (attributes.get('ISO_TER1') == 'ITA' and
                                           attributes.get('ISO_SOV1') == 'ITA'):
                    continue
                geometry = shape(record.shape.__geo_interface__)
                if not geometry.is_valid:
                    raise ValueError(f'Invalid source geometry: {archive}, {attributes}')
                geometries.append(geometry)
                selected.append(attributes)
            if len(geometries) != (20 if output else 1):
                raise ValueError(f'Unexpected feature selection for {archive}')
            dissolved = transform(unary_union(geometries), project, interleaved=False)
            if not dissolved.is_valid:
                raise ValueError(f'Invalid transformed geometry: {archive}')
            report['sources'].append({'file': archive, 'sha256': checksum(path),
                                      'crs': crs.to_string(), 'selected': selected,
                                      'repairs': 'none'})
            if output:
                land = dissolved
            else:
                water_parts.append(dissolved)
    waters = unary_union(water_parts)
    for filename, geometry in [('italy_land.geojson', land), ('italy_waters.geojson', waters)]:
        if geometry.geom_type == 'Polygon':
            geometry = MultiPolygon([geometry])
        if geometry.geom_type != 'MultiPolygon' or not geometry.is_valid or geometry.is_empty:
            raise ValueError(f'Invalid output {filename}')
        minx, miny, maxx, maxy = geometry.bounds
        if not (5 < minx < 8 and 34 < miny < 37 and 18 < maxx < 20 and 45 < maxy < 48):
            raise ValueError(f'Unexpected geographical extent: {geometry.bounds}')
        path = DATA / filename
        path.write_text(json.dumps({'type': 'Feature', 'properties': {
            'source': 'ISTAT 2026' if 'land' in filename else 'VLIZ 2023 v4, doi:10.14284/633 and doi:10.14284/631',
            'license': 'CC BY 4.0'}, 'geometry': mapping(geometry)},
            separators=(',', ':'), allow_nan=False) + '\n')
        report['outputs'][filename] = {'sha256': checksum(path), 'bounds': geometry.bounds,
                                       'polygons': len(geometry.geoms),
                                       'vertices': int(shapely.get_num_coordinates(geometry))}
    # Cover mainland and islands of several sizes; no components are removed.
    for name, xy in {'Rome': (12.4964, 41.9028), 'Sicily': (14, 37.5), 'Sardinia': (9, 40),
                     'Elba': (10.3, 42.78), 'Lampedusa': (12.6, 35.5),
                     'Pantelleria': (11.97, 36.78), 'Stromboli': (15.213, 38.793)}.items():
        if not land.covers(Point(*xy)):
            raise ValueError(f'Missing land coverage: {name}')
    geod = pyproj.Geod(ellps='WGS84')
    # Independent sources disagree near coasts. Measure, retain, and report; do not snap/buffer.
    report['consistency'] = {
        'land_water_overlap_km2': abs(geod.geometry_area_perimeter(land.intersection(waters))[0]) / 1e6,
        'water_components': len(waters.geoms),
        'land_components': len(land.geoms),
        'policy': 'No snapping, buffering, simplification or geometry repairs; land takes priority.',
    }
    (DATA / 'manifest.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({'outputs': report['outputs'], 'consistency': report['consistency']}, indent=2))


if __name__ == '__main__':
    main()
