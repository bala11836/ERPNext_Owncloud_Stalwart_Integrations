// The sign-in page reloads itself once when a part of it fails to load (owner, 21 December 2026, next-build list).
// Seen on a laptop's second start of v1.13: the sign-in page stopped at "Failed to fetch dynamically imported module:
// .../flow/stages/identification/chunks/<name>.js" while the network was still coming up; the same file loaded a moment
// later. Runs in the page's own world (the manifest's "world": "MAIN") from document_start, in the top frame only, on
// the sign-in service's flow pages (path /if/flow/...) and nowhere else. No text of its own: the page simply loads again.
//
// Once: a mark in the tab's session storage (kept across a reload, per tab and site). A page opened afresh (a link, a
// redirect, the Desk sending the person to sign in) clears it, so every new sign-in has its one reload; the reload this
// script makes keeps it, so a part that fails again leaves the page as it is (no loop).
(() => {
  if (!/^\/if\/flow\//.test(location.pathname)) return;
  const MARK = 'thinclient-signin-reloaded';
  let navigation = '';
  try { navigation = (performance.getEntriesByType('navigation')[0] || {}).type || ''; } catch (e) { /* older */ }
  try { if (navigation !== 'reload') sessionStorage.removeItem(MARK); } catch (e) { return; }
  // Chromium's text for a module that could not be fetched, with Firefox's and Safari's for completeness.
  const FAILED = /Failed to fetch dynamically imported module|error loading dynamically imported module|Importing a module script failed/;
  const once = () => {
    try {
      if (sessionStorage.getItem(MARK)) return;
      sessionStorage.setItem(MARK, String(Date.now()));
    } catch (e) { return; }
    location.reload();
  };
  const text = (value) => String((value && (value.message || value.reason)) || value || '');
  window.addEventListener('unhandledrejection', (e) => { if (FAILED.test(text(e.reason))) once(); });
  window.addEventListener('error', (e) => {
    const t = e.target;
    if (t && t !== window && (t.tagName === 'SCRIPT' || (t.tagName === 'LINK' && /stylesheet|modulepreload/.test(t.rel)))) {
      if (new URL(t.src || t.href, location.href).origin === location.origin) once();   // the page's own part
    } else if (FAILED.test(text(e.message) + ' ' + text(e.error))) {
      once();
    }
  }, true);
})();
