// P281: Bluetooth shared between the desks of one PC (owner, 18 December 2026). Runs in the page's own world (the
// manifest's "world": "MAIN"), before the page's scripts. When a page asks for a passkey (navigator.credentials.get
// with publicKey; not the address bar's passkey suggestions, mediation "conditional"), the desk first borrows the PC's
// Bluetooth for the phone sign-in: bluetooth.js asks the desk and draws the agreed texts. Then the browser's own passkey
// prompt opens, as before. When it ends (signed in, cancelled or failed), the Bluetooth goes back to the PC.
// Outside a desk VM the answer is "none" and the prompt opens at once, as before.
// P310 (owner, 20 December 2026: lend it to the desk whose website asks for a passkey, the same way as for our own
// sign-in): also navigator.credentials.create (a site making a passkey), in every frame (a site's sign-in inside
// another site's frame), and in the Web app's browser too (the same file in its extension). Chromium decides whether
// the phone option exists when the request starts, so the real call waits until the desk has the Bluetooth.
(() => {
  const creds = navigator.credentials;
  if (!creds) return;
  let seq = 0;

  function ask(what) {
    return new Promise((resolve) => {
      const id = `thinclient-bt-${Date.now()}-${++seq}`;
      const timer = setTimeout(() => { window.removeEventListener('message', on); resolve('none'); }, 4000);
      function on(e) {
        if (e.source !== window || !e.data || e.data.type !== 'thinclient-bt-answer' || e.data.id !== id) return;
        clearTimeout(timer);
        window.removeEventListener('message', on);
        resolve(typeof e.data.state === 'string' ? e.data.state : 'none');
      }
      window.addEventListener('message', on);
      // '/': this frame's own origin, also when it is opaque (a sandboxed frame), where location.origin is "null"
      window.postMessage({type: 'thinclient-bt-ask', ask: what, id}, '/');
    });
  }

  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  async function borrow(signal) {
    for (;;) {
      if (signal && signal.aborted) return;
      const state = await ask('want');
      // ready: the desk has the Bluetooth; none: not a desk VM; unavailable: the text is shown, the prompt opens anyway
      // (a security key still works)
      if (state !== 'wait' && state !== 'busy') return;
      await pause(state === 'busy' ? 3000 : 700);   // busy: "It will be free in a moment." and the page tries again
    }
  }

  function wrap(name) {
    if (typeof creds[name] !== 'function') return;
    const original = creds[name].bind(creds);
    creds[name] = ({[name](options) {   // keeps the function's own name ("get", "create")
      if (!options || !options.publicKey || options.mediation === 'conditional') return original(options);
      return borrow(options.signal).then(() => original(options)).finally(() => { ask('done'); });
    }})[name];
  }

  wrap('get');
  wrap('create');
})();
