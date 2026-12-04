import { number } from './i18n.mjs';

// 00:00 Europe/Rome on 1 April 2027 is 22:00 UTC on 31 March (summer time).
export const LAUNCH_AT = Date.parse('2027-04-01T00:00:00+02:00');

export function remainingTime(now = Date.now()) {
  const total = Math.max(0, Math.ceil((LAUNCH_AT - now) / 1000));
  return {
    days: Math.floor(total / 86400),
    hours: Math.floor(total / 3600) % 24,
    minutes: Math.floor(total / 60) % 60,
    seconds: total % 60,
  };
}

export function initCountdown(root, { now = Date.now, every = globalThis.setInterval, cancel = globalThis.clearInterval } = {}) {
  if (!root) return;
  const clock = root.querySelector('.launch-clock');
  const units = [...clock.querySelectorAll('[data-unit]')];
  let interval;
  function update() {
    const current = now();
    clock.hidden = current >= LAUNCH_AT;
    if (clock.hidden || root.hidden) {
      if (interval !== undefined) cancel(interval);
      return false;
    }
    const remaining = remainingTime(current);
    for (const unit of units) unit.textContent = number(remaining[unit.dataset.unit], { minimumIntegerDigits: 2 });
    return true;
  }
  if (update()) interval = every(update, 1000);
}

if (typeof window !== 'undefined') initCountdown(document.getElementById('launch-countdown'));
