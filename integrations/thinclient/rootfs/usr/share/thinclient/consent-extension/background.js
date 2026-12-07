// The consent extension's link to the support gate (P194). Only this extension can reach the helper (native
// messaging, allowed for this extension's identity only); web pages cannot. Messages from the gate go to the page
// the person sees; their answer comes back only from a real click in the prompt (content.js checks isTrusted).
let port = null;
let last = null;   // the latest request or banner, so a page opened meanwhile shows it too

function connect() {
  port = chrome.runtime.connectNative('in.unformat.thinclient_consent');
  port.onMessage.addListener((msg) => {
    last = (msg.type === 'ended' || msg.type === 'withdrawn') ? null : msg;
    chrome.tabs.query({}, (tabs) => tabs.forEach((t) => chrome.tabs.sendMessage(t.id, msg, () => void chrome.runtime.lastError)));
  });
  port.onDisconnect.addListener(() => { port = null; last = null; setTimeout(connect, 5000); });
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!sender.tab || sender.id !== chrome.runtime.id) return;
  if (msg && msg.type === 'hello') { reply(last); return; }
  if (port && msg && (msg.type === 'answer' || msg.type === 'end')) port.postMessage(msg);
});

connect();
