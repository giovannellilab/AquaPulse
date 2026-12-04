// Run with node --test docs/tests/*.test.mjs. No packages or external requests.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { parseCatalogue, selectPeriod, statistics, markerStyle, eventState, dateLabel, sourceLink } from '../assets/catalogue.mjs';
const fixture = JSON.parse(await readFile(new URL('../../tests/fixtures/catalogue-synthetic.geojson', import.meta.url), 'utf8'));
const fresh = () => structuredClone(fixture);

test('fixture is explicitly synthetic and spans all three marker states', () => {
  const catalogue = parseCatalogue(fresh());
  assert.equal(catalogue.metadata.dataset_kind, 'synthetic');
  assert.ok(catalogue.metadata.source.includes('no INGV observations'));
  assert.deepEqual(new Set(catalogue.features.map(eventState)), new Set(['monitored', 'candidate', 'activated']));
  assert.ok(catalogue.features.every(feature => feature.properties.event_id === null));
  assert.deepEqual(catalogue.metadata.public_criteria, { min_magnitude: 4, max_offshore_distance_km: 5 });
});
for (const [days, expected] of [['1', [2, 1, 0]], ['7', [4, 2, 1]], ['30', [6, 3, 1]], ['all', [8, 4, 1]]]) {
  test(`${days}-day filter and statistics use the publication anchor and distinct campaign IDs`, () => {
    const counts = statistics(selectPeriod(parseCatalogue(fresh()), days));
    assert.deepEqual(Object.values(counts), expected);
  });
}
test('time boundaries are inclusive, future origins excluded from finite periods', () => {
  const data = fresh();
  const end = Date.parse(data.metadata.published_at);
  data.features = data.features.slice(0, 4);
  [end, end - 86400000, end - 86400001, end + 1].forEach((date, i) => {
    data.features[i].properties.origin_time = new Date(date).toISOString();
  });
  assert.equal(selectPeriod(parseCatalogue(data), '1').length, 2);
});
test('optional metadata remains missing; unknown origins are available under All', () => {
  const data = fresh();
  data.features = [data.features[0]];
  data.features[0].properties = { origin_time: null };
  const catalogue = parseCatalogue(data);
  assert.equal(selectPeriod(catalogue, '7').length, 0);
  assert.equal(selectPeriod(catalogue, 'all').length, 1);
  assert.equal(eventState(catalogue.features[0]), 'monitored');
  assert.equal(markerStyle(catalogue.features[0]).radius, 4.5);
  assert.equal(dateLabel(null), 'Unavailable');
});
test('empty collection gives real zeros, rather than unavailable counts', () => {
  const data = fresh(); data.features = [];
  assert.deepEqual(statistics(selectPeriod(parseCatalogue(data), '7')), { monitored: 0, candidates: 0, campaigns: 0 });
});
test('malformed records, repeated IDs and unidentifiable campaigns are reported, not fabricated', () => {
  const data = fresh();
  const malformed = structuredClone(data.features[0]); malformed.id = 'bad'; malformed.geometry.coordinates = [190, 42];
  const campaign = structuredClone(data.features[2]); campaign.id = 'missing-campaign'; campaign.properties.campaign_id = null;
  data.features.push(structuredClone(data.features[0]), malformed, {}, campaign);
  const parsed = parseCatalogue(data);
  assert.equal(parsed.features.length, 8);
  assert.equal(parsed.omitted, 4);
});
test('publication metadata is mandatory and explicitly zoned', () => {
  for (const change of [{ published_at: 'bad' }, { published_at: '2026-11-29T12:00:00' }, { dataset_kind: null }, { schema_version: 2 }, { source: '' }, { policy_id: '' }]) {
    const data = fresh(); Object.assign(data.metadata, change);
    assert.throws(() => parseCatalogue(data));
  }
  assert.throws(() => parseCatalogue({ type: 'FeatureCollection' }));
});
test('marker colour uses supplied flags, with activated state taking priority', () => {
  const feature = fresh().features[0];
  assert.equal(markerStyle(feature).fillColor, '#626a70');
  feature.properties.magnitude = 0.1;
  feature.properties.pulse_event = true;
  assert.equal(markerStyle(feature).fillColor, '#ff6500'); // No scientific reclassification in JS.
  feature.properties.response_status = 'activated';
  assert.equal(markerStyle(feature).fillColor, '#bb2525');
  feature.properties.magnitude = 6;
  assert.ok(markerStyle(feature).radius > markerStyle({ properties: { magnitude: 2 } }).radius);
  feature.properties.magnitude = '9';
  assert.equal(markerStyle(feature).radius, 4.5);
});
test('only real numeric event IDs link to INGV, never synthetic records', () => {
  const feature = fresh().features[0]; feature.properties.event_id = '12345678';
  assert.equal(sourceLink(feature, true), null);
  assert.equal(sourceLink(feature, false), 'https://terremoti.ingv.it/event/12345678');
  feature.properties.event_id = 'javascript:alert(1)';
  assert.equal(sourceLink(feature, false), null);
});
test('date display uses UTC rather than the browser locale timezone', () => {
  assert.ok(dateLabel('2026-07-01T14:00:00+02:00').includes('12:00:00 UTC'));
});

test('pre-operational public catalogue is empty without a fabricated publication time', async () => {
  const data = JSON.parse(await readFile(new URL('../data/catalogue.geojson', import.meta.url), 'utf8'));
  const catalogue = parseCatalogue(data);
  assert.equal(catalogue.metadata.dataset_kind, 'pre-operational');
  assert.equal(catalogue.metadata.published_at, null);
  assert.deepEqual(catalogue.features, []);
  for (const days of ['1', '7', '30', 'all']) assert.deepEqual(selectPeriod(catalogue, days), []);
  const nonempty = structuredClone(data); nonempty.features = fresh().features;
  assert.throws(() => parseCatalogue(nonempty));
  for (const timestamp of ['2026-12-04T00:00:00Z', undefined]) {
    const invalid = structuredClone(data); invalid.metadata.published_at = timestamp;
    assert.throws(() => parseCatalogue(invalid));
  }
});
