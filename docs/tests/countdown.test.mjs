import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { LAUNCH_AT, remainingTime, initCountdown } from '../assets/countdown.mjs';

test('single launch target is midnight Rome including summer time; time remaining never goes negative', () => {
  assert.equal(new Date(LAUNCH_AT).toISOString(), '2027-03-31T22:00:00.000Z');
  const rome = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Rome', dateStyle: 'short', timeStyle: 'medium', hourCycle: 'h23' });
  assert.equal(rome.format(LAUNCH_AT), '01/04/2027, 00:00:00');
  assert.deepEqual(remainingTime(LAUNCH_AT - (2 * 86400 + 3 * 3600 + 4 * 60 + 5) * 1000), { days: 2, hours: 3, minutes: 4, seconds: 5 });
  assert.equal(remainingTime(LAUNCH_AT - 1).seconds, 1);
  for (const time of [LAUNCH_AT, LAUNCH_AT + 1, LAUNCH_AT + 100000000]) {
    assert.deepEqual(remainingTime(time), { days: 0, hours: 0, minutes: 0, seconds: 0 });
  }
});

test('both locales update from the actual clock every second and hide only numerals at expiration', () => {
  for (const lang of ['en', 'it']) {
    globalThis.document = { documentElement: { lang } };
    try {
      let now = LAUNCH_AT - 90061000;
      let tick;
      let cancelled;
      const units = ['days', 'hours', 'minutes', 'seconds'].map(unit => ({ dataset: { unit } }));
      const clock = { hidden: true, querySelectorAll: () => units };
      const root = { hidden: false, notice: 'Retain the testing notice', querySelector: () => clock };
      initCountdown(root, { now: () => now, every: (callback, delay) => { tick = callback; assert.equal(delay, 1000); return 42; }, cancel: id => { cancelled = id; } });
      assert.equal(clock.hidden, false);
      assert.deepEqual(units.map(unit => unit.textContent), ['01', '01', '01', '01']);
      // A throttled/background tab must use fresh time, not subtract a second per callback.
      now = LAUNCH_AT - 2000; tick();
      assert.deepEqual(units.map(unit => unit.textContent), ['00', '00', '00', '02']);
      now = LAUNCH_AT; tick();
      assert.equal(clock.hidden, true);
      assert.equal(root.hidden, false);
      assert.equal(root.notice, 'Retain the testing notice');
      assert.equal(cancelled, 42);
      let scheduled = false;
      initCountdown(root, { now: () => LAUNCH_AT + 1, every: () => { scheduled = true; } });
      assert.equal(scheduled, false); // Loading after launch never flashes a negative timer.
    } finally { delete globalThis.document; }
  }
});

test('bilingual overlay has one launch date/notice, no-JS fallback, silent timer and pointer-transparent responsive styling', async () => {
  for (const lang of ['en', 'it']) {
    const html = await readFile(new URL(`../${lang}/index.html`, import.meta.url), 'utf8');
    assert.equal([...html.matchAll(/id="launch-countdown"/g)].length, 1);
    assert.equal([...html.matchAll(/id="catalogue-notice"/g)].length, 1);
    assert.match(html, /datetime="2027-04-01T00:00:00\+02:00"/);
    assert.match(html, /class="launch-clock" role="timer" aria-live="off"[^>]+ hidden/);
    const overlayStart = html.indexOf('id="launch-countdown"');
    const notice = html.indexOf('id="catalogue-notice"');
    assert.ok(html.indexOf('class="map-frame"') < overlayStart && overlayStart < notice);
    assert.ok(notice < html.indexOf('id="map-demo-label"'));
    assert.match(html, lang === 'en' ? /Launching 1 April 2027/ : /Avvio operativo: 1° aprile 2027/);
    assert.match(html, lang === 'en' ? /following the operational launch\./ : /dopo l'avvio operativo\./);
  }
  const css = await readFile(new URL('../assets/style.css', import.meta.url), 'utf8');
  assert.match(css, /\.launch-overlay \{[^}]+pointer-events: none;/);
  assert.match(css, /\.launch-clock \{ grid-template-columns: repeat\(2,/);
});
