// Minimal DOM/Leaflet doubles verify behaviour, not browser layout or rendering.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { initObservatory, recordContent } from '../assets/observatory.mjs';
const fixture = JSON.parse(await readFile(new URL('../../tests/fixtures/catalogue-synthetic.geojson', import.meta.url), 'utf8'));
const html = await readFile(new URL('../en/index.html', import.meta.url), 'utf8');
class Node {
  constructor(tag = 'div') { this.tagName = tag; this.children = []; this.attributes = {}; this.events = {}; this.dataset = {}; this.hidden = true; this.textContent = ''; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(key, value) { this.attributes[key] = value; }
  addEventListener(key, handler) { this.events[key] = handler; }
  querySelectorAll() { return []; }
}
const textOf = node => node.textContent + node.children.map(textOf).join(' ');
function setup(data = fixture, { fail = false, leaflet = true, language = 'en' } = {}) {
  const ids = new Map([...html.matchAll(/id="([^"]+)"/g)].map(match => [match[1], new Node()]));
  const buttons = [...html.matchAll(/data-days="([^"]+)"/g)].map(match => {
    const node = new Node('button'); node.dataset.days = match[1]; node.disabled = true; return node;
  });
  ids.get('period-control').querySelectorAll = () => buttons;
  ids.get('statistics').querySelectorAll = () => [new Node(), new Node(), new Node()];
  globalThis.document = { documentElement: { lang: language }, createElement: tag => new Node(tag), getElementById: id => ids.get(id) };
  const group = { layers: [], addTo() { return this; }, clearLayers() { this.layers = []; } };
  const tileEvents = {};
  const controls = {};
  globalThis.L = leaflet ? {
    map: () => ({ fitBounds: () => {} }),
    tileLayer: () => ({ on(key, handler) { tileEvents[key] = handler; return this; }, addTo() {} }),
    layerGroup: () => group,
    control: { scale: () => ({ addTo() {} }), zoom: options => { controls.zoom = options; return { addTo() {} }; } },
    circleMarker: (coordinates, options) => ({ coordinates, options, events: {}, path: new Node('path'),
      bindPopup(node) { this.popup = node; return this; }, on(key, handler) { this.events[key] = handler; return this; },
      getElement() { return this.path; }, addTo() { group.layers.push(this); this.events.add?.(); return this; },
      openPopup() { this.opened = true; },
    }),
  } : undefined;
  globalThis.fetch = async url => {
    assert.ok(String(url).endsWith('/data/catalogue.geojson'));
    if (fail) throw new Error('mocked network failure');
    return { ok: true, json: async () => structuredClone(data) };
  };
  return { ids, buttons, group, tileEvents, controls };
}
test('initial seven-day state, marker coordinates, popup metadata and buttons agree', async () => {
  const { ids, buttons, group } = setup();
  await initObservatory();
  assert.equal(ids.get('count-monitored').textContent, '4');
  assert.equal(ids.get('count-candidates').textContent, '2');
  assert.equal(ids.get('count-campaigns').textContent, '1');
  assert.equal(group.layers.length, 4);
  assert.equal(ids.get('event-records').children.length, 4);
  assert.ok(ids.get('catalogue-notice').textContent.startsWith('Synthetic demonstration.'));
  assert.equal(ids.get('published-at').dateTime, fixture.metadata.published_at);
  assert.deepEqual(group.layers[0].coordinates, [42, 12.8]);
  assert.ok(textOf(group.layers[0].popup).includes('Not applicable (synthetic fixture)'));
  assert.equal(group.layers[0].path.attributes.tabindex, '0');
  group.layers[0].path.events.keydown({ key: 'Enter', preventDefault() {} });
  assert.equal(group.layers[0].opened, true);
  buttons[0].events.click();
  assert.equal(ids.get('count-monitored').textContent, '2');
  assert.equal(group.layers.length, 2);
  assert.equal(buttons[0].attributes['aria-pressed'], 'true');
  buttons[3].events.click();
  assert.equal(ids.get('count-monitored').textContent, '8');
  assert.equal(ids.get('count-campaigns').textContent, '1');
  assert.equal(group.layers.length, 8);
});
test('empty catalogue displays zero counts and an explanatory message', async () => {
  const data = structuredClone(fixture); data.features = [];
  const { ids, group } = setup(data);
  await initObservatory();
  assert.equal(ids.get('count-monitored').textContent, '0');
  assert.equal(ids.get('count-candidates').textContent, '0');
  assert.equal(ids.get('count-campaigns').textContent, '0');
  assert.ok(ids.get('catalogue-status').textContent.includes('empty'));
  assert.equal(group.layers.length, 0);
});
test('failed request does not claim zero observations or invent a publication time', async () => {
  const { ids, buttons } = setup(fixture, { fail: true });
  await initObservatory();
  assert.equal(ids.get('count-monitored').textContent, '—');
  assert.equal(ids.get('published-at').textContent, 'Unavailable');
  assert.ok(ids.get('catalogue-status').textContent.includes('Catalogue unavailable'));
  assert.ok(buttons.every(button => button.disabled));
});
test('invalid catalogue is surfaced as unavailable', async () => {
  const { ids } = setup({});
  await initObservatory();
  assert.ok(ids.get('catalogue-status').textContent.includes('Catalogue unavailable'));
});
test('tile failure retains records, statistics and markers', async () => {
  const { ids, tileEvents, group } = setup();
  await initObservatory(); tileEvents.tileerror();
  assert.equal(ids.get('map-notice').hidden, false);
  assert.equal(group.layers.length, 4);
  assert.equal(ids.get('count-monitored').textContent, '4');
});
test('missing Leaflet still allows catalogue statistics and readable records', async () => {
  const { ids } = setup(fixture, { leaflet: false });
  await initObservatory();
  assert.ok(ids.get('map-notice').textContent.includes('library is unavailable'));
  assert.equal(ids.get('count-monitored').textContent, '4');
  assert.equal(ids.get('event-records').children.length, 4);
});
test('metadata is inserted as text and missing optional metadata is explicit', () => {
  setup();
  const feature = structuredClone(fixture.features[0]);
  feature.properties.location = '<img src=x onerror=alert(1)>';
  feature.properties.magnitude = null;
  const content = recordContent(feature, true);
  assert.ok(textOf(content).includes('<img src=x onerror=alert(1)>'));
  assert.ok(textOf(content).includes('ML unavailable'));
  assert.ok(content.children.every(child => child.tagName !== 'img'));
});
test('observational catalogue never invents live status and supports source references', async () => {
  const data = structuredClone(fixture);
  data.metadata.dataset_kind = 'observed'; data.metadata.source = 'Published catalogue';
  data.features[0].properties.event_id = 12345678;
  const { ids, group } = setup(data);
  await initObservatory();
  assert.equal(ids.get('map-demo-label').textContent, 'PUBLISHED CATALOGUE');
  assert.equal(ids.get('launch-countdown').hidden, true);
  assert.ok(!ids.get('catalogue-notice').textContent.includes('live'));
  assert.equal(group.layers[0].popup.children.at(-1).href, 'https://terremoti.ingv.it/event/12345678');
});

test('Italian observatory retains filtering/data and translates popup, status and failure UI', async () => {
  const { ids, buttons, group, tileEvents, controls } = setup(fixture, { language: 'it' });
  await initObservatory();
  assert.equal(ids.get('count-monitored').textContent, '4');
  assert.equal(group.layers.length, 4);
  assert.match(ids.get('catalogue-notice').textContent, /dati sintetici/);
  assert.match(ids.get('catalogue-source').textContent, /nessuna osservazione INGV/);
  assert.match(ids.get('catalogue-status').textContent, /eventi sismici sintetici/);
  assert.match(ids.get('record-summary').textContent, /eventi sintetici/);
  const popup = textOf(group.layers[0].popup);
  assert.ok(popup.includes(fixture.features[0].properties.location)); // Preserve source place descriptions.
  assert.match(popup, /Profondità/);
  assert.match(popup, /latitudine, longitudine/);
  assert.match(popup, /ML 2,3/);
  assert.deepEqual(controls.zoom, { zoomInTitle: 'Ingrandisci', zoomOutTitle: 'Riduci' });
  const close = new Node('a');
  group.layers[0].events.popupopen({ popup: { getElement: () => ({ querySelector: () => close }) } });
  assert.equal(close.attributes['aria-label'], 'Chiudi finestra');
  assert.match(group.layers[0].path.attributes['aria-label'], /Apri i metadati/);
  tileEvents.tileerror();
  assert.match(ids.get('map-notice').textContent, /tessere/);
  buttons[3].events.click();
  assert.equal(ids.get('count-monitored').textContent, '8');
  assert.match(ids.get('catalogue-status').textContent, /Sono inclusi/);
  const failed = setup(fixture, { language: 'it', fail: true, leaflet: false });
  await initObservatory();
  assert.equal(failed.ids.get('published-at').textContent, 'Non disponibile');
  assert.match(failed.ids.get('catalogue-status').textContent, /Catalogo non disponibile/);
  assert.match(failed.ids.get('map-notice').textContent, /libreria cartografica/);
});

for (const language of ['en', 'it']) {
  test(`${language} pre-operational observatory retains map/controls with unavailable counts and no timestamp`, async () => {
    const data = JSON.parse(await readFile(new URL('../data/catalogue.geojson', import.meta.url), 'utf8'));
    const { ids, buttons, group, controls } = setup(data, { language });
    await initObservatory();
    assert.ok(controls.zoom);
    assert.equal(ids.get('launch-countdown').hidden, false);
    assert.equal(ids.get('map-demo-label').hidden, true);
    assert.ok(buttons.every(button => !button.disabled));
    for (const button of buttons) {
      button.events.click();
      assert.equal(button.attributes['aria-pressed'], 'true');
      for (const key of ['monitored', 'candidates', 'campaigns']) assert.equal(ids.get(`count-${key}`).textContent, '—');
      assert.equal(group.layers.length, 0);
      assert.equal(ids.get('event-records').children.length, 0);
      assert.equal(ids.get('published-at').textContent, '—');
      assert.equal(ids.get('published-at').dateTime, '');
    }
    const expected = language === 'it'
      ? "Infrastruttura di monitoraggio attualmente in fase di collaudo. Le osservazioni sismiche saranno rese disponibili dopo l'avvio operativo."
      : 'Monitoring infrastructure currently under testing. Live earthquake observations will become available following the operational launch.';
    assert.equal(ids.get('catalogue-notice').textContent, expected);
    assert.match(ids.get('catalogue-status').textContent, language === 'it' ? /non indica che non si siano verificati terremoti/ : /does not mean that no earthquakes have occurred/);
    assert.doesNotMatch(ids.get('catalogue-status').textContent, /synthetic|sintetic/i);
  });
}
