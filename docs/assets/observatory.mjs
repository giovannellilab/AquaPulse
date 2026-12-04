import { t, number } from './i18n.mjs';
import { parseCatalogue, selectPeriod, statistics, markerStyle, eventState, magnitudeLabel, dateLabel, sourceLink } from './catalogue.mjs';

const CATALOGUE_URL = new URL('../data/catalogue.geojson', import.meta.url);
const TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const knownClasses = new Set(['onshore', 'nearshore', 'offshore', 'outside']);
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function text(value) { return typeof value === 'string' && value.trim() ? value : t('Unavailable'); }

// Use textContent, never catalogue-supplied HTML, including in Leaflet popups.
export function recordContent(feature, synthetic) {
  const properties = feature.properties;
  const [lon, lat] = feature.geometry.coordinates;
  const node = element('div');
  node.append(element('p', synthetic ? t('SYNTHETIC RECORD · NOT AN OBSERVATION') : t('Published catalogue record'), 'eyebrow'));
  node.append(element('h3', magnitudeLabel(properties)));
  node.append(element('p', text(properties.location)));
  const values = [
    [t('Origin'), dateLabel(properties.origin_time)],
    [t('Depth'), typeof properties.depth_km === 'number' && Number.isFinite(properties.depth_km) ? `${number(properties.depth_km)} km` : t('Unavailable')],
    [t('Coordinates'), t('{lat}°, {lon}° (latitude, longitude)', { lat: number(lat), lon: number(lon) })],
    [t('INGV event ID'), synthetic ? t('Not applicable (synthetic fixture)') : String(properties.event_id ?? t('Unavailable'))],
    [t('Geographical class'), knownClasses.has(properties.geographic_class) ? t(properties.geographic_class) : t('Unavailable')],
    [t('PULSE eligibility'), properties.pulse_event === true || properties.pulse_event === 1 ? t('Candidate for scientific assessment') :
      properties.pulse_event === false || properties.pulse_event === 0 ? t('Not a candidate') : t('Not supplied')],
    [t('Response state'), eventState(feature) === 'activated' ? (synthetic ? t('Illustrative activated response') : t('Activated scientific response')) : t('No activated response recorded')],
  ];
  const details = element('dl');
  for (const [label, value] of values) details.append(element('dt', label), element('dd', value));
  node.append(details);
  const url = sourceLink(feature, synthetic);
  if (url) {
    const link = element('a', t('Original INGV catalogue entry'));
    link.href = url;
    node.append(link);
  }
  return node;
}

export async function initObservatory() {
  const get = id => document.getElementById(id);
  const buttons = [...get('period-control').querySelectorAll('button')];
  const status = get('catalogue-status');
  const mapNotice = get('map-notice');
  let map, markers;
  const showMapNotice = message => { mapNotice.textContent = message; mapNotice.hidden = false; };
  if (typeof globalThis.L !== 'undefined') {
    try {
      map = globalThis.L.map('map', { scrollWheelZoom: false, minZoom: 3, maxZoom: 14, zoomControl: false });
      globalThis.L.control.zoom?.({ zoomInTitle: t('Zoom in'), zoomOutTitle: t('Zoom out') }).addTo(map);
      map.fitBounds([[35, 6], [47.5, 20.5]], { padding: [10, 10] });
      const leafletCredit = map.attributionControl?.getContainer()?.querySelector('a[href="https://leafletjs.com"]');
      if (leafletCredit) leafletCredit.title = t('A JavaScript library for interactive maps');
      globalThis.L.tileLayer(TILE_URL, { maxZoom: 19,
        attribution: `&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> ${t('contributors')}`,
      }).on('tileerror', () => showMapNotice(t('Some basemap tiles are unavailable. The basemap does not indicate earthquake activity.'))).addTo(map);
      markers = globalThis.L.layerGroup().addTo(map);
      globalThis.L.control.scale({ imperial: false }).addTo(map);
    } catch {
      showMapNotice(t('The interactive map could not be initialized. See the catalogue status below.'));
    }
  } else {
    showMapNotice(t('The map library is unavailable. See the catalogue status below.'));
  }
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    let data;
    try {
      const response = await fetch(CATALOGUE_URL, { signal: controller.signal });
      if (!response.ok) throw new Error('Catalogue request failed.');
      data = await response.json();
    } finally { clearTimeout(timeout); }
    const catalogue = parseCatalogue(data);
    const synthetic = catalogue.metadata.dataset_kind === 'synthetic';
    const preOperational = catalogue.metadata.dataset_kind === 'pre-operational';
    get('launch-countdown').hidden = !preOperational;
    get('map-demo-label').hidden = preOperational;
    get('catalogue-notice').textContent = preOperational
      ? t('Monitoring infrastructure currently under testing. Live earthquake observations will become available following the operational launch.')
      : synthetic
      ? t('Synthetic demonstration. All earthquakes and response states shown here are illustrative, not real observations or campaigns.')
      : t('Published catalogue. Candidate status is supplied by the scientific export; it is not an automatic deployment decision.');
    get('map-demo-label').textContent = preOperational ? t('OBSERVATIONS NOT YET AVAILABLE') : synthetic ? t('SYNTHETIC DATA · NOT LIVE') : t('PUBLISHED CATALOGUE');
    const labels = get('statistics').querySelectorAll('div > span:last-child');
    ['Earthquakes', 'PULSE candidates', 'Activated campaigns'].forEach((label, index) => {
      labels[index].textContent = t(synthetic ? ['Illustrative earthquakes', 'Illustrative PULSE candidates', 'Illustrative activated campaigns'][index] : label);
    });
    get('catalogue-source').textContent = t('Catalogue source: {source} · Policy: {policy}', { source: t(catalogue.metadata.source), policy: catalogue.metadata.policy_id });
    if (preOperational) get('catalogue-source').textContent = t('Public earthquake observations are not yet available.');
    get('published-at').textContent = preOperational ? '—' : dateLabel(catalogue.metadata.published_at);
    get('published-at').dateTime = preOperational ? '' : catalogue.metadata.published_at;

    function render(days) {
      if (preOperational) {
        for (const key of ['monitored', 'candidates', 'campaigns']) get(`count-${key}`).textContent = '—';
        get('event-records').replaceChildren();
        markers?.clearLayers();
        get('record-summary').textContent = t('not yet available');
        status.textContent = t('No public earthquake observations are available yet. The empty map does not mean that no earthquakes have occurred.');
        buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.days === String(days))));
        return;
      }
      const features = selectPeriod(catalogue, days);
      const counts = statistics(features);
      for (const key of ['monitored', 'candidates', 'campaigns']) get(`count-${key}`).textContent = number(counts[key]);
      get('event-records').replaceChildren();
      markers?.clearLayers();
      const sorted = [...features].sort((a, b) => (Date.parse(b.properties.origin_time) || 0) - (Date.parse(a.properties.origin_time) || 0));
      for (const feature of sorted) {
        const item = element('li');
        item.append(recordContent(feature, synthetic));
        get('event-records').append(item);
        if (markers) {
          const [lon, lat] = feature.geometry.coordinates;
          const marker = globalThis.L.circleMarker([lat, lon], markerStyle(feature));
          marker.bindPopup(recordContent(feature, synthetic), { maxWidth: 300 });
          marker.on('popupopen', event => {
            const close = event.popup.getElement()?.querySelector('.leaflet-popup-close-button');
            if (close) { close.setAttribute('aria-label', t('Close popup')); close.title = t('Close popup'); }
          });
          marker.on('add', () => {
            const path = marker.getElement();
            if (!path) return;
            path.setAttribute('tabindex', '0');
            path.setAttribute('role', 'button');
            path.setAttribute('aria-label', t(synthetic ? 'Synthetic {magnitude}, {location}. Open earthquake metadata.' : '{magnitude}, {location}. Open earthquake metadata.', { magnitude: magnitudeLabel(feature.properties), location: text(feature.properties.location) }));
            path.addEventListener('keydown', event => {
              if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); marker.openPopup(); }
            });
          });
          marker.addTo(markers);
        }
      }
      get('record-summary').textContent = t(synthetic ? '({count} synthetic records)' : '({count} records)', { count: number(features.length) });
      const countText = features.length === 0 ? (catalogue.features.length === 0 ? t('This catalogue is empty.') : t('No earthquakes fall within this period.')) :
        t(synthetic ? '{count} synthetic earthquake records shown. Marker size increases with reported magnitude.' : '{count} earthquake records shown. Marker size increases with reported magnitude.', { count: number(features.length) });
      status.textContent = countText + (catalogue.omitted ? t(' {count} invalid or duplicate records were omitted.', { count: number(catalogue.omitted) }) : '') +
        (days === 'all' ? t(' Records with unavailable origin times are included.') : t(' Records with unavailable origin times appear under All available.'));
      buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.days === String(days))));
    }
    for (const button of buttons) {
      button.disabled = false;
      button.addEventListener('click', () => render(button.dataset.days));
    }
    render('7');
  } catch {
    markers?.clearLayers();
    buttons.forEach(button => { button.disabled = true; });
    status.textContent = t('Catalogue unavailable. Earthquake counts and records cannot be displayed. Please reload this page to retry.');
    get('published-at').textContent = t('Unavailable');
    get('catalogue-source').textContent = t('Catalogue source: unavailable; no observations are inferred.');
    for (const key of ['monitored', 'candidates', 'campaigns']) get(`count-${key}`).textContent = '—';
    get('event-records').replaceChildren();
  }
}
if (typeof window !== 'undefined') initObservatory();
