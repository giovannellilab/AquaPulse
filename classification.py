"""Local geographical and scientific classification; no acquisition side effects."""
import hashlib
import json
import math
from pathlib import Path

from pyproj import Transformer
from shapely import prepare, segmentize
from shapely.geometry import Point, shape
from shapely import transform

FILTER_DEFAULTS = {
    'min_magnitude': 4.0, 'max_magnitude': None,
    'min_depth_km': None, 'max_depth_km': None,
    'include_onshore': True, 'include_offshore': True,
    'max_offshore_distance_km': 10.0, 'magnitude_types': None,
    'event_types': ['earthquake'],
}
GEOGRAPHY_DEFAULTS = {'land_polygon': 'data/italy_land.geojson',
                      'waters_polygon': 'data/italy_waters.geojson'}


def finite_number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def validate_config(config, directory):
    for section, defaults in [('filters', FILTER_DEFAULTS), ('geography', GEOGRAPHY_DEFAULTS)]:
        supplied = config.get(section, {})
        if not isinstance(supplied, dict) or set(supplied) - defaults.keys():
            raise ValueError(f'Invalid {section} configuration')
        config[section] = defaults | supplied
    filters = config['filters']
    for key in ('min_magnitude', 'max_magnitude', 'min_depth_km', 'max_depth_km', 'max_offshore_distance_km'):
        value = filters[key]
        if value is not None and (not finite_number(value) or ('magnitude' not in key and value < 0)):
            raise ValueError(f'{key} must be null or a finite number (nonnegative for depth/distance)')
    for low, high in [('min_magnitude', 'max_magnitude'), ('min_depth_km', 'max_depth_km')]:
        if filters[low] is not None and filters[high] is not None and filters[low] > filters[high]:
            raise ValueError(f'{low} cannot exceed {high}')
    for key in ('include_onshore', 'include_offshore'):
        if type(filters[key]) is not bool:
            raise ValueError(f'{key} must be boolean')
    for key in ('magnitude_types', 'event_types'):
        value = filters[key]
        if value is not None and (not isinstance(value, list) or
                                  any(not isinstance(v, str) or not v.strip() for v in value)):
            raise ValueError(f'{key} must be null or a list of nonempty strings')
    for key, value in config['geography'].items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'{key} must be a resource path')
        path = Path(value)
        path = path if path.is_absolute() else directory / path
        if not path.is_file():
            raise ValueError(f'Geographical resource not found: {path}')
        config['geography'][key] = str(path.resolve())


class Geography:
    def __init__(self, land, waters):
        for name, geometry in [('land', land), ('waters', waters)]:
            if geometry.is_empty or geometry.geom_type not in ('Polygon', 'MultiPolygon') or not geometry.is_valid:
                raise ValueError(f'{name} must be a nonempty valid Polygon/MultiPolygon')
            minx, miny, maxx, maxy = geometry.bounds
            if not (-180 <= minx <= maxx <= 180 and -90 <= miny <= maxy <= 90):
                raise ValueError(f'{name} coordinates must be EPSG:4326 longitude/latitude')
        self.land, self.waters = land, waters
        prepare(self.land)
        prepare(self.waters)
        # Densification only for projection accuracy, never for membership tests.
        self.distance_land = segmentize(land, 0.005)

    def classify(self, feature, filters):
        lon, lat, depth = feature['geometry']['coordinates']
        point = Point(lon, lat)
        if self.land.covers(point):
            geographic, distance = 'onshore', 0.0
        elif self.waters.covers(point):
            local = Transformer.from_crs(4326,
                f'+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m', always_xy=True)
            distance = Point(0, 0).distance(transform(self.distance_land, local.transform, interleaved=False)) / 1000
            maximum = filters['max_offshore_distance_km']
            geographic = 'nearshore' if maximum is None or distance <= maximum else 'offshore'
        else:
            geographic, distance = 'outside', None
        eligible = ((geographic == 'onshore' and filters['include_onshore']) or
                    (geographic == 'nearshore' and filters['include_offshore']))
        props = feature['properties']
        for value, low, high in [(props.get('mag'), filters['min_magnitude'], filters['max_magnitude']),
                                  (depth, filters['min_depth_km'], filters['max_depth_km'])]:
            if (low is not None or high is not None) and (
                not finite_number(value) or (low is not None and value < low) or
                (high is not None and value > high)):
                eligible = False
        for field, key in [('magType', 'magnitude_types'), ('type', 'event_types')]:
            allowed = filters[key]
            if allowed is not None and props.get(field) not in allowed:
                eligible = False
        return geographic, distance, int(geographic != 'outside'), int(eligible)


def load_geography(config):
    geometries = []
    hashes = {}
    for key in ('land_polygon', 'waters_polygon'):
        raw = Path(config['geography'][key]).read_bytes()
        data = json.loads(raw)
        if 'crs' in data:
            raise ValueError('Use RFC 7946 EPSG:4326 GeoJSON without a legacy CRS declaration')
        if data.get('type') == 'Feature':
            data = data['geometry']
        geometries.append(shape(data))
        hashes[key] = hashlib.sha256(raw).hexdigest()
    geography = Geography(*geometries)
    policy = {'software_version': '0.3', 'filters': config['filters'], 'resource_sha256': hashes,
              'distance_method': 'epicentre-centred WGS84 AEQD; land segments <=0.005 degrees'}
    return geography, json.dumps(policy, sort_keys=True, allow_nan=False)
