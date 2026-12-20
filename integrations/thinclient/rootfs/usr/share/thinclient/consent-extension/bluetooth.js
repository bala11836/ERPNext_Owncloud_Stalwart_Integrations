// P281: the desk's side of a page's passkey sign-in on a PC whose Bluetooth is shared between its desks. Carries the
// asks of bluetooth-main.js (the page's own world) to the extension's helper and back, and shows the agreed texts
// (owner, 18 December 2026), nothing else:
//   another desk is signing in now: "Phone sign-in is in use on another desk. It will be free in a moment." (the page
//   tries again by itself);
//   Bluetooth not working on this PC: "Phone sign-in is not available on this PC right now. Ask your administrator."
// Bluetooth free: nothing new. The text goes away when the sign-in goes on or ends.
// P310 (20 December 2026): the same file runs in the Web app's extension and in every frame; a frame inside the page
// does not draw the text itself: its extension's background sends it to the page's top frame ("bluetooth-show").
(() => {
  const TEXTS = {
    busy: 'Phone sign-in is in use on another desk. It will be free in a moment.',
    unavailable: 'Phone sign-in is not available on this PC right now. Ask your administrator.',
  };
  let host = null;
  let line = null;

  function show(state) {
    const text = TEXTS[state];
    if (!text) {
      if (host) { host.remove(); host = null; line = null; }
      return;
    }
    if (!host) {
      host = document.createElement('div');
      // At the bottom: the browser's own passkey prompt opens at the top centre and covered the text there (seen in the
      // virtual-PC round of 18 December 2026).
      host.style.cssText = 'all:initial;position:fixed;z-index:2147483646;left:0;right:0;bottom:0;pointer-events:none';
      const root = host.attachShadow({mode: 'closed'});
      const style = document.createElement('style');
      style.textContent = '.bar{margin:16px auto;max-width:640px;background:#1f2937;color:#fff;border-radius:10px;' +
        'padding:14px 20px;font:18px sans-serif;text-align:center;box-shadow:0 6px 24px rgba(0,0,0,.35)}';
      line = document.createElement('div');
      line.className = 'bar';
      line.setAttribute('role', 'status');
      root.append(style, line);
      (document.body || document.documentElement).append(host);
    }
    line.textContent = text;
  }

  const topFrame = window === window.top;
  if (topFrame) {
    chrome.runtime.onMessage.addListener((msg) => {
      if (msg && msg.type === 'bluetooth-show') show(typeof msg.state === 'string' ? msg.state : '');
    });
  }

  window.addEventListener('message', (e) => {
    if (e.source !== window || !e.data || e.data.type !== 'thinclient-bt-ask') return;
    const {ask, id} = e.data;
    if ((ask !== 'want' && ask !== 'done') || typeof id !== 'string') return;
    chrome.runtime.sendMessage({type: 'bluetooth', ask}, (reply) => {
      void chrome.runtime.lastError;
      const state = reply && typeof reply.state === 'string' ? reply.state : 'none';
      if (topFrame) show(ask === 'done' ? '' : state);
      window.postMessage({type: 'thinclient-bt-answer', id, state}, '/');
    });
  });
})();
