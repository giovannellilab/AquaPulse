import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile, access } from 'node:fs/promises';
import { preferredLanguage, languageUrl } from '../assets/language.mjs';
import { dateLabel, magnitudeLabel } from '../assets/catalogue.mjs';

// Model browser APIs to verify routing/persistence; these are not rendered browser tests.
let importId = 0;
async function runLanguage({ entry, href, saved, browser = 'it-IT', blocked = false }) {
  const listeners = {};
  const writes = [];
  const redirects = [];
  const links = ['it', 'en'].map(lang => ({ dataset: { language: lang }, addEventListener(name, callback) { this[name] = callback; } }));
  globalThis.document = { documentElement: { dataset: { languageEntry: String(entry) } }, querySelectorAll: () => links };
  globalThis.window = {
    location: { href, hash: new URL(href).hash, replace: url => redirects.push(url) },
    navigator: { languages: [browser], language: browser },
    addEventListener: (name, callback) => { listeners[name] = callback; },
    localStorage: {
      getItem: () => { if (blocked) throw new Error('Storage disabled'); return saved; },
      setItem: (key, value) => { if (blocked) throw new Error('Storage disabled'); writes.push([key, value]); },
    },
  };
  try {
    await import(`../assets/language.mjs?test=${++importId}`);
    return { links, listeners, writes, redirects, window: globalThis.window };
  } finally { delete globalThis.document; delete globalThis.window; }
}

test('language selection and URL construction support browser preference, stored choice and hosting prefixes', () => {
  assert.equal(preferredLanguage(null, 'it-CH'), 'it');
  assert.equal(preferredLanguage(null, 'fr-FR'), 'en');
  assert.equal(preferredLanguage('en', 'it-IT'), 'en');
  assert.equal(preferredLanguage('it', 'en-US'), 'it');
  assert.equal(preferredLanguage('invalid', 'it-IT'), 'it');
  for (const prefix of ['/', '/AquaPulse/']) {
    assert.equal(languageUrl(`https://example.test${prefix}`, 'it', '#science').href, `https://example.test${prefix}it/#science`);
  }
});

test('root routing tolerates blocked storage; explicit selection persists and switching preserves the latest anchor', async () => {
  const root = await runLanguage({ entry: true, href: 'https://example.test/AquaPulse/#response', blocked: true });
  assert.deepEqual(root.redirects, ['https://example.test/AquaPulse/it/#response']);
  globalThis.window = root.window;
  try { assert.doesNotThrow(() => root.links[0].click()); } finally { delete globalThis.window; }
  const saved = await runLanguage({ entry: true, href: 'https://example.test/', saved: 'en' });
  assert.deepEqual(saved.redirects, ['https://example.test/en/']);
  const italianDirect = await runLanguage({ entry: false, href: 'https://example.test/it/', saved: 'en', browser: 'en-GB' });
  assert.deepEqual(italianDirect.redirects, []);
  const direct = await runLanguage({ entry: false, href: 'https://example.test/AquaPulse/en/#science', saved: 'it' });
  assert.deepEqual(direct.redirects, []);
  assert.equal(direct.links[0].href, 'https://example.test/AquaPulse/it/#science');
  // Event callbacks use the current browser state at activation time.
  globalThis.window = direct.window;
  try {
    direct.window.location.hash = '#campaigns'; direct.listeners.hashchange();
    assert.equal(direct.links[0].href, 'https://example.test/AquaPulse/it/#campaigns');
    direct.links[0].click();
    assert.deepEqual(direct.writes, [['pulse-language', 'it']]);
  } finally { delete globalThis.window; }
});

test('localized pages retain all section IDs, locale-specific figures, usable native links and shared local resources', async () => {
  const pages = await Promise.all(['en', 'it'].map(lang => readFile(new URL(`../${lang}/index.html`, import.meta.url), 'utf8')));
  const ids = html => [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
  assert.deepEqual(ids(pages[0]), ids(pages[1]));
  for (const [index, lang] of ['en', 'it'].entries()) {
    const html = pages[index];
    assert.match(html, new RegExp(`<html lang="${lang}">`));
    assert.ok(html.includes(`../assets/return-to-mean-${lang}.svg`));
    assert.ok(html.includes('class="back-to-top" href="#top"'));
    assert.ok(html.includes(`data-language="${lang}" aria-current="page"`));
    for (const match of html.matchAll(/(?:src|href)="([^"]+)"/g)) {
      const path = match[1];
      if (path.startsWith('#')) { assert.ok(ids(html).includes(path.slice(1))); continue; }
      if (path.startsWith('https:')) continue;
      await access(new URL(`../${lang}/${path}`, import.meta.url));
      for (const prefix of ['/', '/AquaPulse/']) {
        assert.ok(new URL(path, `https://example.test${prefix}${lang}/`).pathname.startsWith(prefix));
      }
    }
  }
  const root = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(root, /href="en\/"/); assert.match(root, /href="it\/"/);
});

test('Italian presentation uses decimal commas and UTC dates without changing scientific values', () => {
  globalThis.document = { documentElement: { lang: 'it' } };
  try {
    assert.equal(magnitudeLabel({ magnitude: 4.2, magnitude_type: 'ML' }), 'ML 4,2');
    assert.equal(dateLabel(null), 'Non disponibile');
    assert.match(dateLabel('2026-07-01T14:00:00+02:00'), /lug.*12:00:00 UTC/);
  } finally { delete globalThis.document; }
});

test('publication source exposes only an empty catalogue and excludes development/operations documents', async () => {
  const { readdir } = await import('node:fs/promises');
  const files = await readdir(new URL('../data/', import.meta.url));
  assert.deepEqual(files, ['catalogue.geojson']);
  const catalogue = JSON.parse(await readFile(new URL('../data/catalogue.geojson', import.meta.url), 'utf8'));
  assert.equal(catalogue.metadata.dataset_kind, 'pre-operational');
  assert.equal(catalogue.metadata.published_at, null);
  assert.deepEqual(catalogue.features, []);
  const config = await readFile(new URL('../_config.yml', import.meta.url), 'utf8');
  for (const excluded of ['README.md', 'operations.md', 'tests']) assert.ok(config.includes(`  - ${excluded}\n`));
  assert.match(config, /include:\s*\n\s*- assets\/vendor/);
  await assert.rejects(access(new URL('../.nojekyll', import.meta.url)));
  for (const lang of ['en', 'it']) {
    const html = await readFile(new URL(`../${lang}/index.html`, import.meta.url), 'utf8');
    assert.doesNotMatch(html, /synthetic|sintetic|demonstration|dimostrazione|catalogue-demo|placeholder/i);
    for (const counter of ['monitored', 'candidates', 'campaigns']) {
      assert.ok(html.includes(`id="count-${counter}" class="stat-number">—</span>`));
    }
    assert.match(html, /<time id="published-at">—<\/time>/);
    assert.match(html, lang === 'en' ? /The empty map does not mean that no earthquakes have occurred\./ : /La mappa vuota non indica che non si siano verificati terremoti\./);
  }
});
