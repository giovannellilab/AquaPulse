import { t, number, language } from './i18n.mjs';

// Public catalogue presentation only. Scientific classifications come from the export.
export const MARKER_COLOURS = { monitored: '#626a70', candidate: '#ff6500', activated: '#bb2525' };
const finite = value => typeof value === 'number' && Number.isFinite(value);
const flag = value => value === true || value === 1;
export function validDate(value) {
  // Published timestamps must state UTC/offset rather than depend on the visitor's timezone.
  if (typeof value !== 'string' || !/(Z|[+-]\d{2}:\d{2})$/.test(value)) return null;
  const time = Date.parse(value);
  return Number.isFinite(time) ? time : null;
}
export function parseCatalogue(data) {
  if (data?.type !== 'FeatureCollection' || !Array.isArray(data.features)) throw new Error('Invalid GeoJSON catalogue.');
  const meta = data.metadata;
  if (meta?.schema_version !== 1 || !['synthetic', 'observed', 'pre-operational'].includes(meta.dataset_kind) ||
      (meta.dataset_kind === 'pre-operational'
        ? data.features.length !== 0 || meta.published_at !== null
        : validDate(meta.published_at) === null) || typeof meta.source !== 'string' || !meta.source.trim() ||
      typeof meta.policy_id !== 'string' || !meta.policy_id.trim()) {
    throw new Error('Catalogue publication metadata is missing or invalid.');
  }
  const seen = new Set();
  const features = [];
  let omitted = 0;
  for (const feature of data.features) {
    const point = feature?.geometry?.coordinates;
    const properties = feature?.properties;
    if (feature?.type !== 'Feature' || feature?.geometry?.type !== 'Point' || !Array.isArray(point) ||
        point.length < 2 || !finite(point[0]) || !finite(point[1]) || Math.abs(point[0]) > 180 || Math.abs(point[1]) > 90 ||
        !properties || typeof properties !== 'object' || Array.isArray(properties) ||
        typeof feature.id !== 'string' || !feature.id || seen.has(feature.id) ||
        (properties.response_status === 'activated' && (typeof properties.campaign_id !== 'string' || !properties.campaign_id.trim()))) {
      omitted += 1;
      continue;
    }
    // Invalid/missing origin times can still be inspected under "All available".
    features.push(feature);
    seen.add(feature.id);
  }
  return { metadata: meta, features, omitted };
}
export function selectPeriod(catalogue, days) {
  if (catalogue.metadata.dataset_kind === 'pre-operational') return [];
  if (days === 'all') return catalogue.features;
  const end = validDate(catalogue.metadata.published_at);
  const start = end - Number(days) * 86400000;
  return catalogue.features.filter(feature => {
    const origin = validDate(feature.properties.origin_time);
    return origin !== null && origin >= start && origin <= end;
  });
}
export function eventState(feature) {
  if (feature.properties.response_status === 'activated') return 'activated';
  return flag(feature.properties.pulse_event) ? 'candidate' : 'monitored';
}
export function markerStyle(feature) {
  const magnitude = feature.properties.magnitude;
  return {
    radius: finite(magnitude) ? Math.max(4.5, Math.min(15, 4 + Math.max(0, magnitude) * 1.6)) : 4.5,
    fillColor: MARKER_COLOURS[eventState(feature)], color: '#ffffff', weight: 1.5,
    fillOpacity: .9, opacity: 1,
  };
}
export function statistics(features) {
  const campaigns = new Set(features.filter(feature => eventState(feature) === 'activated')
    .map(feature => feature.properties.campaign_id).filter(id => typeof id === 'string' && id.trim()));
  return { monitored: features.length, candidates: features.filter(feature => flag(feature.properties.pulse_event)).length,
    campaigns: campaigns.size };
}
export function magnitudeLabel(properties) {
  const type = typeof properties.magnitude_type === 'string' && properties.magnitude_type.trim()
    ? properties.magnitude_type : t('Magnitude type unavailable');
  return `${type} ${finite(properties.magnitude) ? number(Number(properties.magnitude.toFixed(1)), { minimumFractionDigits: 1, maximumFractionDigits: 1 }) : t('unavailable')}`;
}
export function dateLabel(value) {
  const date = validDate(value);
  return date === null ? t('Unavailable') : new Intl.DateTimeFormat(language() === 'it' ? 'it-IT' : 'en-GB', {
    timeZone: 'UTC', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  }).format(date) + ' UTC';
}
export function sourceLink(feature, synthetic) {
  const id = String(feature.properties.event_id ?? '');
  return !synthetic && /^\d+$/.test(id) ? `https://terremoti.ingv.it/event/${id}` : null;
}
