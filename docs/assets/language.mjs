const LANGUAGE_KEY = 'pulse-language';

export function preferredLanguage(saved, browserLanguage) {
  return ['it', 'en'].includes(saved) ? saved : /^it(?:-|$)/i.test(browserLanguage || '') ? 'it' : 'en';
}

export function languageUrl(base, language, hash = '') {
  const url = new URL(`${language}/`, base);
  url.hash = hash;
  return url;
}

if (typeof document !== 'undefined') {
  const entry = document.documentElement.dataset.languageEntry === 'true';
  const base = new URL(entry ? './' : '../', window.location.href);
  const links = [...document.querySelectorAll('[data-language]')];
  function updateLinks() {
    for (const link of links) link.href = languageUrl(base, link.dataset.language, window.location.hash).href;
  }
  updateLinks();
  window.addEventListener('hashchange', updateLinks);
  for (const link of links) {
    link.addEventListener('click', () => {
      try { window.localStorage.setItem(LANGUAGE_KEY, link.dataset.language); } catch { /* Links work without storage. */ }
    });
  }
  if (entry) {
    let saved;
    try { saved = window.localStorage.getItem(LANGUAGE_KEY); } catch { /* Browser preference is sufficient. */ }
    const language = preferredLanguage(saved, window.navigator.languages?.[0] || window.navigator.language);
    window.location.replace(languageUrl(base, language, window.location.hash).href);
  }
}
