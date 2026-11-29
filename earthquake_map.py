"""Small ephemeral OpenMaps.fr tile composition, only for queued earthquake alerts."""
from io import BytesIO
import math
import time

from PIL import Image, ImageDraw, ImageFont
from pyproj import Geod

USER_AGENT = 'AquaPulse/0.3 (+https://www.projectaqua.eu/)'
TILE_URL = 'https://tile.openmaps.fr/opentopomap/{z}/{x}/{y}.png'


def regional_map(lon, lat, width_km, session, deadline=None):
    """North-up Web Mercator crop; <=9 tiles, no cache, <=12s nominal map budget."""
    deadline = min(deadline or float('inf'), time.monotonic() + 12)
    if not (-85 <= lat <= 85 and -180 <= lon <= 180):
        raise ValueError('Epicentre outside supported Web Mercator domain')
    circumference = 2 * math.pi * 6378137
    zoom = max(0, min(16, math.floor(math.log2(circumference * math.cos(math.radians(lat)) * 512 / (256 * width_km * 1000)))))
    world = 256 * 2 ** zoom
    mpp = circumference * math.cos(math.radians(lat)) / world
    width = max(64, min(512, round(width_km * 1000 / mpp)))
    height = round(width * .75)
    cx = (lon + 180) / 360 * world
    cy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * world
    left, top = round(cx - width / 2), round(cy - height / 2)
    image = Image.new('RGB', (width, height))
    count = 0
    for x in range(left // 256, (left + width - 1) // 256 + 1):
        for y in range(top // 256, (top + height - 1) // 256 + 1):
            count += 1
            remaining = deadline - time.monotonic()
            if count > 9 or remaining <= 0 or not 0 <= y < 2 ** zoom:
                raise ValueError('Map budget or domain exceeded')
            url = TILE_URL.format(z=zoom, x=x % (2 ** zoom), y=y)
            with session.get(url, headers={'User-Agent': USER_AGENT}, timeout=(1, min(2, remaining)),
                             stream=True, allow_redirects=False) as response:
                if response.status_code != 200:
                    raise ValueError('Tile service rejected request')
                content = bytearray()
                for chunk in response.iter_content(1024):
                    content.extend(chunk)
                    if len(content) > 2_000_000 or time.monotonic() > deadline:
                        raise ValueError('Tile response exceeded budget')
                try:
                    tile_image = Image.open(BytesIO(content))
                except Image.DecompressionBombError:
                    raise ValueError('Invalid oversized tile image') from None
                with tile_image as tile:
                    if tile.size != (256, 256):
                        raise ValueError('Unexpected tile dimensions')
                    tile.load()
                    image.paste(tile.convert('RGB'), (x * 256 - left, y * 256 - top))
    image = image.resize((640, 480), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=14)
    marker_x, marker_y = (cx - left) * 640 / width, (cy - top) * 480 / height
    draw.ellipse((marker_x-12, marker_y-12, marker_x+12, marker_y+12), fill='white', outline='black', width=2)
    draw.ellipse((marker_x-7, marker_y-7, marker_x+7, marker_y+7), fill='#e33b19', outline='black')
    draw.rectangle((590, 10, 630, 65), fill='white')
    draw.text((605, 13), 'N', fill='black', font=font)
    draw.line((610, 55, 610, 32), fill='black', width=3)
    draw.polygon([(610, 27), (604, 37), (616, 37)], fill='black')
    # WGS84 ground distance at the bar's own latitude, not equatorial metres/pixel.
    bar_y = 435
    bar_lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (top + bar_y * height / 480) / world))))
    degrees_per_pixel = 360 / world * width / 640
    metres_per_pixel = Geod(ellps='WGS84').inv(lon, bar_lat, lon + degrees_per_pixel, bar_lat)[2]
    desired_km = metres_per_pixel * 140 / 1000
    exponent = 10 ** math.floor(math.log10(desired_km))
    scale_km = max(v * exponent for v in (1, 2, 5) if v * exponent <= desired_km)
    pixels = round(scale_km * 1000 / metres_per_pixel)
    draw.rectangle((12, 410, 35+pixels, 447), fill='white')
    draw.text((20, 412), f'{scale_km:g} km', fill='black', font=font)
    draw.line((20, bar_y, 20 + pixels, bar_y), fill='black', width=4)
    draw.rectangle((0, 448, 640, 480), fill='white')
    draw.text((7, 449), '© OpenStreetMap contributors | © OpenTopoMap-R | SRTM | CC BY-SA 3.0', fill='black', font=font)
    draw.text((7, 464), 'Tiles: openmaps.fr | Donate: https://openmaps.fr/donate', fill='black', font=font)
    result = BytesIO()
    image.save(result, format='PNG')
    return result.getvalue()
