// Keys in every window of the Web app (its sites' pages, in every frame, and the tab strip's own page, tabs.html).
// Ctrl+PageUp / Ctrl+PageDown move to the previous / next tab of the strip (owner, 20 December 2026: "keep
// Ctrl+Pg.up/down on image to change between tabs of one app"; replaces P276's Alt+PageUp / Alt+PageDown). Chromium
// gives keys to the page first in an app window (--app), and every Web window is one; the key is taken here, before
// the site's own script sees it. Only a real key press counts (isTrusted). Written with AI assistance (Claude).
(() => {
  const ask = (msg) => { try { chrome.runtime.sendMessage(msg, () => void chrome.runtime.lastError); } catch (e) { /* reloaded */ } };
  window.addEventListener('keydown', (e) => {
    if (!e.isTrusted || e.altKey || e.metaKey || e.shiftKey || !e.ctrlKey) return;
    if (e.key !== 'PageUp' && e.key !== 'PageDown') return;
    e.preventDefault();
    e.stopImmediatePropagation();
    ask({cmd: 'step', by: e.key === 'PageUp' ? -1 : 1});
  }, true);
})();
