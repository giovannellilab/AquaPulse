"""Persistent, outgoing-only Telegram alerts and independent success heartbeats."""
from datetime import datetime, timedelta, timezone
import json
import logging
import math
import os
import re
import time
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

from pyproj import Geod
import requests

from classification import finite_number
from earthquake_map import USER_AGENT, regional_map

LOG = logging.getLogger('aquapulse')
DEFAULTS = {
    'telegram': {'enabled': False}, 'include_map': True, 'map_width_km': 100.0,
    'revision_thresholds': {'magnitude': .3, 'epicentre_km': 5.0, 'depth_km': 5.0},
    'retry_interval_seconds': 300,
}


def utc(value=None):
    if value is None:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def validate_config(config):
    supplied = config.get('notifications', {})
    if not isinstance(supplied, dict) or set(supplied) - DEFAULTS.keys():
        raise ValueError('Invalid notifications configuration')
    options = DEFAULTS | supplied
    for key, defaults in [('telegram', {'enabled': False}), ('revision_thresholds', DEFAULTS['revision_thresholds'])]:
        values = options[key]
        if not isinstance(values, dict) or set(values) - defaults.keys():
            raise ValueError(f'Invalid notifications.{key}')
        options[key] = defaults | values
    heartbeat = config.get('heartbeat', {'enabled': False})
    if not isinstance(heartbeat, dict) or set(heartbeat) != {'enabled'}:
        raise ValueError('Invalid heartbeat configuration')
    for value in (options['telegram']['enabled'], options['include_map'], heartbeat['enabled']):
        if type(value) is not bool:
            raise ValueError('Integration enabled/include_map settings must be boolean')
    for key in ('map_width_km', 'retry_interval_seconds'):
        if not finite_number(options[key]) or options[key] <= 0:
            raise ValueError(f'{key} must be a positive finite number')
    if not 1 <= options['map_width_km'] <= 1000:
        raise ValueError('map_width_km must be between 1 and 1000 km')
    for value in options['revision_thresholds'].values():
        if not finite_number(value) or value < 0:
            raise ValueError('Notification revision thresholds must be finite and nonnegative')
    config['notifications'], config['heartbeat'] = options, dict(heartbeat)


def load_credentials(config):
    """Never read the secrets file: systemd or the invoking shell exports it."""
    credentials = {}
    for enabled, names in [(config['notifications']['telegram']['enabled'], ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID')),
                           (config['heartbeat']['enabled'], ('HEALTHCHECKS_PING_URL',))]:
        if enabled:
            for name in names:
                value = os.environ.get(name, '').strip()
                if not value:
                    raise ValueError(f'Enabled integration requires {name}')
                credentials[name] = value
    if 'TELEGRAM_BOT_TOKEN' in credentials and not re.fullmatch(r'\d+:[A-Za-z0-9_-]+', credentials['TELEGRAM_BOT_TOKEN']):
        raise ValueError('Invalid TELEGRAM_BOT_TOKEN format')
    if 'TELEGRAM_CHAT_ID' in credentials and not re.fullmatch(r'-?\d+', credentials['TELEGRAM_CHAT_ID']):
        raise ValueError('TELEGRAM_CHAT_ID must be the numeric private group ID')
    if 'HEALTHCHECKS_PING_URL' in credentials:
        parts = urlsplit(credentials['HEALTHCHECKS_PING_URL'])
        if parts.scheme != 'https' or parts.hostname != 'hc-ping.com' or parts.username or parts.query or parts.fragment:
            raise ValueError('HEALTHCHECKS_PING_URL must be an HTTPS hc-ping.com success URL')
        if not re.fullmatch(r'/[0-9a-fA-F-]{36}', parts.path):
            raise ValueError('HEALTHCHECKS_PING_URL must use the check UUID, without a status suffix')
    # HTTP debug logs can include secret URL paths. Never enable them for these services.
    logging.getLogger('urllib3').setLevel(logging.WARNING)
    return credentials


def safe_error(error):
    """Never include a request URL, HTTP response body, or credential in a diagnostic."""
    if isinstance(error, requests.RequestException):
        return f'{type(error).__name__}: HTTP request failed (details omitted)'
    text = str(error)
    for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID', 'HEALTHCHECKS_PING_URL'):
        value = os.environ.get(key)
        if value:
            text = text.replace(value, '[redacted]')
    text = re.sub(r'https?://\S+', '[URL redacted]', text)
    return text[:300]


def create_table(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY,
        identity TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL,
        event_id TEXT REFERENCES events(event_id),
        revision_number INTEGER,
        payload_json TEXT NOT NULL,
        policy_hash TEXT,
        status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','delivered','superseded')),
        created_at TEXT NOT NULL,
        delivered_at TEXT,
        attempts INTEGER NOT NULL DEFAULT 0,
        next_attempt_at TEXT NOT NULL,
        last_error TEXT
    )''')
    connection.execute('CREATE INDEX IF NOT EXISTS notifications_due ON notifications(status, next_attempt_at)')
    connection.execute('CREATE INDEX IF NOT EXISTS notifications_event ON notifications(event_id, status, id)')


def enabled(config):
    return config.get('notifications', DEFAULTS)['telegram']['enabled']


def get_state(connection, key):
    row = connection.execute('SELECT value FROM state WHERE key=?', (key,)).fetchone()
    return row[0] if row else None


def set_state(connection, key, value):
    connection.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (key, value))


def enqueue(connection, identity, kind, payload, now, event_id=None, revision=None, next_attempt=None):
    connection.execute('''INSERT OR IGNORE INTO notifications
        (identity,kind,event_id,revision_number,payload_json,policy_hash,created_at,next_attempt_at)
        VALUES (?,?,?,?,?,?,?,?)''', (identity, kind, event_id, revision,
        json.dumps(payload, ensure_ascii=False, allow_nan=False), get_state(connection, 'classification_policy'),
        utc(now).isoformat(), next_attempt or utc(now).isoformat()))


def snapshot(connection, event_id):
    row = connection.execute('''SELECT e.payload_json,e.revision_count,e.geographic_class,
        e.distance_to_land_km,e.pulse_event,c.detection_delay_s
        FROM events e JOIN earthquake_catalogue c ON e.event_id=c.event_id WHERE e.event_id=?''', (event_id,)).fetchone()
    return dict(feature=json.loads(row[0]), revision=row[1], geographic_class=row[2],
                distance_to_land_km=row[3], eligible=bool(row[4]), detection_delay_s=row[5])


def last_notified(connection, event_id):
    row = connection.execute('''SELECT payload_json FROM notifications WHERE event_id=?
        AND status='delivered' ORDER BY id DESC LIMIT 1''', (event_id,)).fetchone()
    return json.loads(row[0])['solution'] if row else None


def material_changes(old, new, thresholds):
    a, b = old['feature'], new['feature']
    ap, bp = a['properties'], b['properties']
    changes = []
    old_type, new_type = ap.get('magType'), bp.get('magType')
    if old_type != new_type:
        changes.append(f"Magnitude scale: {old_type or 'unknown'} → {new_type or 'unknown'} (scales not converted)")
    for name, x, y, threshold, unit in [
        ('Magnitude', ap.get('mag'), bp.get('mag'), thresholds['magnitude'], ''),
        ('Depth', a['geometry']['coordinates'][2], b['geometry']['coordinates'][2], thresholds['depth_km'], ' km')]:
        if name == 'Magnitude' and old_type != new_type:
            changes.append(f"Reported magnitude: {display(x)} {old_type or '?'} → {display(y)} {new_type or '?'}")
        elif finite_number(x) and finite_number(y):
            # Do not notify exact duplicates even with a configured zero threshold.
            if x != y and abs(y-x) + 1e-12 >= threshold:
                changes.append(f'{name}: {display(x)} → {display(y)}{unit}')
        elif x != y:
            changes.append(f'{name}: {display(x)} → {display(y)}{unit}')
    ac, bc = a['geometry']['coordinates'], b['geometry']['coordinates']
    distance = Geod(ellps='WGS84').inv(ac[0], ac[1], bc[0], bc[1])[2] / 1000
    if distance > 0 and distance + 1e-12 >= thresholds['epicentre_km']:
        changes.append(f'Epicentre: {ac[1]:.5f},{ac[0]:.5f} → {bc[1]:.5f},{bc[0]:.5f} ({distance:.2f} km)')
    return changes


def withdrawal_reason(solution, config):
    props = solution['feature']['properties']
    depth = solution['feature']['geometry']['coordinates'][2]
    filters = config['filters']
    reasons = []
    geographic = solution['geographic_class']
    if geographic not in ('onshore','nearshore'):
        reasons.append(f'geographical class is {geographic}')
    elif not filters['include_onshore' if geographic == 'onshore' else 'include_offshore']:
        reasons.append(f'{geographic} inclusion disabled')
    for label, value, low, high in [('magnitude',props.get('mag'),filters['min_magnitude'],filters['max_magnitude']),
                                   ('depth',depth,filters['min_depth_km'],filters['max_depth_km'])]:
        if (low is not None or high is not None) and (not finite_number(value) or
                (low is not None and value < low) or (high is not None and value > high)):
            reasons.append(f'{label} outside configured range or unavailable')
    for label, value, allowed in [('magnitude type',props.get('magType'),filters['magnitude_types']),
                                  ('event type',props.get('type'),filters['event_types'])]:
        if allowed is not None and value not in allowed:
            reasons.append(f'{label} not allowed or unavailable')
    return '; '.join(reasons) or 'no longer satisfies the current candidate criteria'


def queue_event(connection, config, event_id, previously_eligible, now):
    """Called only for newly stored solutions, within the acquisition transaction."""
    if not enabled(config):
        return
    solution = snapshot(connection, event_id)
    previous = last_notified(connection, event_id)
    pending = connection.execute("SELECT kind,next_attempt_at FROM notifications WHERE event_id=? AND status='pending'", (event_id,)).fetchall()
    # Coalesce unsent revisions, keeping backoff rather than resetting it every revision.
    due = max([utc(now).isoformat()] + [r[1] for r in pending])
    connection.execute("UPDATE notifications SET status='superseded' WHERE event_id=? AND status='pending'", (event_id,))
    kind, changes = None, []
    if solution['eligible']:
        if previous is None and (not previously_eligible or any(r[0]=='new' for r in pending)):
            kind = 'new'
        elif previous is not None and not previous['eligible']:
            kind = 'new'  # renewed eligibility after an actually delivered withdrawal
        elif previous is not None:
            changes = material_changes(previous, solution, config['notifications']['revision_thresholds'])
            if changes:
                kind = 'update'
    elif previous is not None and previous['eligible']:
        kind = 'withdrawn'
        changes = [withdrawal_reason(solution, config)]
    if kind:
        payload = {'solution': solution, 'previous': previous, 'changes': changes,
                   'renewed': bool(kind=='new' and previous is not None)}
        enqueue(connection, f'event:{event_id}:{solution["revision"]}:{kind}', kind, payload,
                now, event_id, solution['revision'], due)


def queue_failure(connection, config, failures, error, now):
    first = get_state(connection, 'failure_started_at')
    if not first:
        first = utc(now).isoformat()
        set_state(connection, 'failure_started_at', first)
    if not enabled(config) or failures < config['failure_warning_threshold']:
        return
    episode = get_state(connection, 'notification_failure_episode') or first
    set_state(connection, 'notification_failure_episode', episode)
    enqueue(connection, 'failure:' + episode, 'failure',
            {'failure_count': failures, 'last_success': get_state(connection,'last_successful_poll'),
             'error': safe_error(error), 'start': first, 'episode': episode}, now)


def queue_recovery(connection, config, now):
    episode = get_state(connection, 'notification_failure_episode')
    if episode:
        row = connection.execute('SELECT status,payload_json FROM notifications WHERE identity=?', ('failure:'+episode,)).fetchone()
        if enabled(config) and row and row[0] == 'delivered':
            failure = json.loads(row[1])
            start = failure.get('last_success') or failure['start']
            enqueue(connection, 'recovery:'+episode, 'recovered',
                    {'start': start, 'recovered_at': utc(now).isoformat(),
                     'duration_s': (utc(now)-utc(start)).total_seconds()}, now)
        connection.execute("UPDATE notifications SET status='superseded' WHERE identity=? AND status='pending'", ('failure:'+episode,))
    connection.execute("DELETE FROM state WHERE key IN ('notification_failure_episode','failure_started_at')")


def reconcile_pending(connection, notification_id=None):
    """Cancel stale intents after policy changes; never generate retrospective alerts."""
    with connection:
        sql = "SELECT id,event_id,revision_number,kind,payload_json FROM notifications WHERE status='pending' AND event_id IS NOT NULL"
        if notification_id is not None:
            sql += ' AND id=?'
        for row in connection.execute(sql, () if notification_id is None else (notification_id,)).fetchall():
            identity, event_id, revision, kind, raw = row
            latest = snapshot(connection, event_id)
            if latest['revision'] != revision or latest['eligible'] != (kind != 'withdrawn'):
                connection.execute("UPDATE notifications SET status='superseded' WHERE id=?", (identity,))
            else:
                payload = json.loads(raw)
                payload['solution'] = latest
                connection.execute('UPDATE notifications SET payload_json=?,policy_hash=? WHERE id=?',
                    (json.dumps(payload,ensure_ascii=False),get_state(connection,'classification_policy'),identity))


def display(value):
    if value is None or isinstance(value, bool) or (isinstance(value, float) and not math.isfinite(value)):
        return 'unavailable'
    return str(value)[:100]


def duration(seconds):
    if not finite_number(seconds):
        return 'unavailable'
    sign = '-' if seconds < 0 else ''
    minutes, sec = divmod(round(abs(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f'{sign}{hours} h {minutes} min {sec} s' if hours else f'{sign}{minutes} min {sec} s'


def format_message(kind, payload):
    headings = {'new':'🟠 NEW PULSE EVENT','update':'🔄 PULSE EVENT UPDATE','withdrawn':'⚪ PULSE EVENT WITHDRAWN',
                'failure':'🔴 MONITORING FAILURE','recovered':'🟢 MONITORING RECOVERED'}
    heading = headings[kind]
    if kind == 'failure':
        return (f"{heading}\n\nConsecutive failed polls: {payload['failure_count']}\n"
                f"Last successful acquisition (UTC): {payload['last_success'] or 'none recorded'}\n"
                f"Error: {payload['error']}", None)
    if kind == 'recovered':
        return (f"{heading}\n\nAcquisition resumed (UTC): {payload['recovered_at']}\n"
                f"Interruption since {payload['start']}: {duration(payload['duration_s'])}", None)
    solution = payload['solution']
    props = solution['feature']['properties']
    lon, lat, depth = solution['feature']['geometry']['coordinates']
    try:
        origin = utc(props['time'])
        dates = f"Origin: {origin.astimezone(ZoneInfo('Europe/Rome')):%d %b %Y, %H:%M:%S %Z}\nUTC: {origin:%d %b %Y, %H:%M:%S}"
    except (KeyError, TypeError, ValueError):
        dates = 'Origin: unavailable\nUTC: unavailable'
    title = heading + (' — RENEWED ELIGIBILITY' if payload.get('renewed') else '')
    changes = '\n'.join(payload.get('changes', []))
    text = (f"{title}\n\n{display(props.get('magType'))} {display(props.get('mag'))}\n"
            f"{str(props.get('place') or 'Location unavailable')[:150]}\n\n{dates}\n"
            f"Depth: {display(depth)} km\nCoordinates: {lat}°, {lon}° (latitude, longitude)\n"
            f"Classification: {solution['geographic_class'] or 'unavailable'}\n"
            f"Distance from land: {display(solution['distance_to_land_km'])} km\n"
            f"Detection delay: {duration(solution['detection_delay_s'])}\n"
            f"INGV event ID: {props['eventId']}\nObserved revision: {solution['revision']}\n"
            + (f'\n{changes}\n' if changes else '') + '\nCandidate identified automatically by AquaPulse. Human assessment required.')
    coordinates = f'{lat},{lon}'
    buttons = {'inline_keyboard': [[
        {'text':'INGV event','url':f"https://terremoti.ingv.it/event/{props['eventId']}"},
        {'text':'Epicentre','url':'https://www.google.com/maps/search/?'+urlencode({'api':1,'query':coordinates})},
        {'text':'Directions','url':'https://www.google.com/maps/dir/?'+urlencode({'api':1,'destination':coordinates})}]]}
    # Telegram counts UTF-16 code units; keep working buttons even for excessive metadata.
    if len(text.encode('utf-16-le')) > 8192:
        text = text.encode('utf-16-le')[:8100].decode('utf-16-le', errors='ignore') + '\n[message truncated]'
    return text, buttons


class DeliveryError(Exception):
    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after = retry_after


def telegram_request(session, credentials, text, buttons, photo=None):
    method = 'sendPhoto' if photo else 'sendMessage'
    url = 'https://api.telegram.org/bot' + credentials['TELEGRAM_BOT_TOKEN'] + '/' + method
    data = {'chat_id':credentials['TELEGRAM_CHAT_ID'], 'caption' if photo else 'text':text}
    if buttons:
        data['reply_markup'] = json.dumps(buttons)
    try:
        with session.post(url, data=data, files={'photo':('aquapulse.png',photo,'image/png')} if photo else None,
                          headers={'User-Agent':USER_AGENT}, timeout=(2,5), allow_redirects=False) as response:
            header = response.headers.get('Retry-After')
            try:
                header = float(header) if isinstance(header, (str, int, float)) else 0
            except ValueError:
                header = 0
            header = header if finite_number(header) and header > 0 else 0
            if response.status_code == 429:
                header = max(1, header)
            try:
                result = response.json()
            except ValueError:
                raise DeliveryError('Telegram returned invalid JSON', header) from None
            if not isinstance(result, dict):
                raise DeliveryError('Telegram returned an invalid response', header)
            if response.status_code != 200 or result.get('ok') is not True:
                retry = result.get('parameters',{}).get('retry_after',0) if isinstance(result.get('parameters',{}),dict) else 0
                retry = retry if finite_number(retry) and retry > 0 else 0
                retry = max(header, retry)
                if response.status_code == 429 or result.get('error_code') == 429:
                    retry = max(1, retry)  # Never immediately fall back/retry after a rate limit.
                # Do not log/store provider descriptions: they may echo request contents.
                code = response.status_code if response.status_code != 200 else result.get('error_code')
                code = code if isinstance(code,int) else 'rejection'
                raise DeliveryError(f'Telegram API error {code}', retry)
    except requests.RequestException as exc:
        raise DeliveryError(safe_error(exc)) from None


def deliver_pending(connection, config, credentials, session, now=None):
    if not enabled(config):
        return
    supplied_now = now
    now = utc(now)
    blocked = get_state(connection, 'telegram_retry_after')
    if blocked and utc(blocked) > now:
        return
    deadline = time.monotonic() + 30
    rows = connection.execute("""SELECT id,kind,payload_json FROM notifications
        WHERE status='pending' AND next_attempt_at<=? ORDER BY id LIMIT 2""", (now.isoformat(),)).fetchall()
    for identity, kind, raw in rows:
        if time.monotonic() >= deadline:
            break
        reconcile_pending(connection, identity)
        current = connection.execute('SELECT status,payload_json FROM notifications WHERE id=?', (identity,)).fetchone()
        if current[0] != 'pending':
            continue
        payload = json.loads(current[1])
        text, buttons = format_message(kind, payload)
        error, retry = None, 0
        photo = None
        # A caption must fit before spending any requests on tiles.
        caption = text
        if (kind in ('new','update') and config['notifications']['include_map'] and
                not payload.get('text_only') and len(caption.encode('utf-16-le'))//2 <= 1024):
            lon, lat, _ = payload['solution']['feature']['geometry']['coordinates']
            try:
                photo = regional_map(lon,lat,config['notifications']['map_width_km'],session,deadline)
            except (requests.RequestException, OSError, ValueError):
                LOG.warning('Earthquake map unavailable; falling back to text')
        # Mark the attempt before the HTTP request, in its own short transaction.
        with connection:
            connection.execute('UPDATE notifications SET attempts=attempts+1 WHERE id=?', (identity,))
        try:
            telegram_request(session, credentials, caption if photo else text, buttons, photo)
        except DeliveryError as exc:
            if photo:
                payload['text_only'] = True
                if not exc.retry_after:
                    try:
                        telegram_request(session,credentials,text,buttons)
                    except DeliveryError as fallback:
                        error,retry = str(fallback),fallback.retry_after
                else:
                    error,retry = str(exc),exc.retry_after
            else:
                error,retry = str(exc),exc.retry_after
        with connection:
            if error:
                retry_base = utc(supplied_now) if supplied_now is not None else utc()
                next_attempt = retry_base + timedelta(seconds=max(config['notifications']['retry_interval_seconds'],retry))
                connection.execute('''UPDATE notifications SET next_attempt_at=?,last_error=?,payload_json=? WHERE id=?''',
                                   (next_attempt.isoformat(),error,json.dumps(payload,ensure_ascii=False),identity))
                if retry:
                    set_state(connection,'telegram_retry_after',(retry_base+timedelta(seconds=retry)).isoformat())
                LOG.warning('Notification delivery failed; retry scheduled: %s',error)
            else:
                connection.execute("UPDATE notifications SET status='delivered',delivered_at=?,last_error=NULL WHERE id=?",(utc().isoformat(),identity))
        if retry:
            break


def heartbeat(config, credentials, session):
    if not config.get('heartbeat',{}).get('enabled',False):
        return
    try:
        with session.get(credentials['HEALTHCHECKS_PING_URL'], timeout=(2,3), allow_redirects=False,
                         headers={'User-Agent':USER_AGENT}) as response:
            if response.status_code != 200 or response.text.strip() != 'OK':
                LOG.warning('Heartbeat rejected; check external monitor configuration')
    except requests.RequestException:
        LOG.warning('Heartbeat transmission failed (request details omitted)')
