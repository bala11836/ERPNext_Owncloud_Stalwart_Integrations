// Our module inside the chat screen (Element Web), P73 with P111 and P53. Register entry CHAT-5.
//
// Element Web loads every folder under /modules as a module of its own plug-in interface (the image's
// 18-load-element-modules.sh adds it to config.json's "modules"). This one:
//   * draws one left pane: each space the person is in is a heading that opens a drop-down of its rooms, one-to-one
//     chats under "People", and any other room under "Other rooms"; Element's space strip, room list (with its
//     search box, filter chips and "+"), home page buttons, settings, search dialog and prompts are hidden;
//   * answers the Desk (only when the Desk frames it): "ready", the Desk's mode and font size ("look"), the Desk's
//     search with Chat chosen ("find": Element's own message search over all rooms), "unsaved?" and "signout".
// It changes no file of Element's. It reads Element's own objects (window.mxMatrixClientPeg, mxSettingsStore,
// mxDispatcher), which Element publishes for debugging: an upgrade is checked against this file (CHAT-5).
const DESK = 'https://erp.example.com';
const FRAMED = window.self !== window.top;
const OPEN_KEY = 'uf-chat-open-spaces';
const STYLE = `
.mx_SpacePanel,.mx_LeftPanel_roomListContainer>:not(#uf-chat-pane),.mx_ToastContainer,
.mx_HomePage_default_buttons,.mx_HomePage_default_wrapper>*,.mx_RoomSummaryCard_search,
.mx_UserSettingsDialog,.mx_SpotlightDialog_wrapper,.mx_SpaceCreateMenu_wrapper{display:none!important}
.mx_LeftPanel_roomListContainer{display:flex;flex-direction:column}
.mx_HomePage_default_wrapper::after{content:"Choose a room on the left.";color:var(--cpd-color-text-secondary);font:var(--cpd-font-body-lg-regular)}
#uf-chat-pane{flex:1 1 auto;overflow-y:auto;padding:12px 8px 16px;box-sizing:border-box;font:var(--cpd-font-body-md-regular);color:var(--cpd-color-text-primary)}
#uf-chat-pane .uf-head{display:flex;align-items:center;gap:8px;width:100%;padding:8px 10px;margin:2px 0 0;border:0;border-radius:8px;background:none;color:inherit;font:var(--cpd-font-body-md-semibold);text-align:left;cursor:pointer}
#uf-chat-pane .uf-head:hover,#uf-chat-pane .uf-room:hover{background:var(--cpd-color-bg-subtle-secondary)}
#uf-chat-pane .uf-head .uf-name{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#uf-chat-pane .uf-chev{flex:none;width:16px;height:16px;transition:transform .15s;fill:none;stroke:currentColor;stroke-width:2}
#uf-chat-pane .uf-head[aria-expanded=true] .uf-chev{transform:rotate(90deg)}
#uf-chat-pane ul{list-style:none;margin:0 0 4px;padding:0 0 0 14px}
#uf-chat-pane ul[hidden]{display:none}
#uf-chat-pane .uf-room{display:flex;align-items:center;gap:8px;padding:6px 10px;border-radius:8px;color:inherit;text-decoration:none}
#uf-chat-pane .uf-room .uf-name{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#uf-chat-pane .uf-room[aria-current=page]{background:var(--cpd-color-bg-action-secondary-pressed,var(--cpd-color-bg-subtle-primary));font:var(--cpd-font-body-md-semibold)}
#uf-chat-pane .uf-dot{flex:none;display:grid;place-items:center;width:22px;height:22px;border-radius:50%;background:var(--cpd-color-bg-subtle-primary);font:var(--cpd-font-body-xs-semibold);text-transform:uppercase}
#uf-chat-pane .uf-count{flex:none;min-width:18px;padding:0 6px;border-radius:9px;background:var(--cpd-color-bg-subtle-primary);font:var(--cpd-font-body-xs-semibold);line-height:18px;text-align:center}
#uf-chat-pane .uf-count.uf-loud{background:var(--cpd-color-bg-critical-primary);color:var(--cpd-color-text-on-solid-primary)}
#uf-chat-pane .uf-count.uf-invite{background:var(--cpd-color-bg-accent-rest);color:var(--cpd-color-text-on-solid-primary)}
#uf-chat-pane .uf-empty{padding:6px 10px;color:var(--cpd-color-text-secondary)}
`;

const client = () => {
    try {
        const peg = window.mxMatrixClientPeg;
        return peg && (peg.get ? peg.get() : null);
    } catch (_) {
        return null;
    }
};
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(test, ms) {
    for (let waited = 0; waited <= ms; waited += 200) {
        const value = test();
        if (value) return value;
        await sleep(200);
    }
    return null;
}
const tell = (message) => {
    if (FRAMED) window.parent.postMessage({ source: 'cloud-session', ...message }, DESK);
};
const byName = (a, b) => (a.name || '').localeCompare(b.name || '', undefined, { sensitivity: 'base' });
const joinedOrInvited = (room) => ['join', 'invite'].includes(room.getMyMembership());

/** What the pane shows: spaces with their rooms (in the order the spaces list them), people, other rooms. */
function model(cli) {
    const rooms = cli.getRooms().filter(joinedOrInvited);
    const known = new Map(rooms.map((room) => [room.roomId, room]));
    const directEvent = cli.getAccountData && cli.getAccountData('m.direct');
    const direct = new Set(Object.values((directEvent && directEvent.getContent()) || {}).flat());
    const placed = new Set();
    const spaces = rooms.filter((room) => room.isSpaceRoom()).sort(byName).map((space) => {
        const children = space.currentState.getStateEvents('m.space.child')
            .filter((event) => Array.isArray(event.getContent().via) && event.getContent().via.length)
            .sort((a, b) => String(a.getContent().order || '').localeCompare(String(b.getContent().order || ''))
                || a.getTs() - b.getTs());
        const items = children.map((event) => known.get(event.getStateKey()))
            .filter((room) => room && !room.isSpaceRoom());
        items.forEach((room) => placed.add(room.roomId));
        return { room: space, items };
    });
    const loose = rooms.filter((room) => !room.isSpaceRoom() && !placed.has(room.roomId));
    return {
        spaces,
        people: loose.filter((room) => direct.has(room.roomId)).sort(byName),
        other: loose.filter((room) => !direct.has(room.roomId)).sort(byName),
    };
}

function currentRoomId(cli) {
    const match = /^#\/room\/([^/?]+)/.exec(location.hash);
    if (!match) return null;
    const target = decodeURIComponent(match[1]);
    if (target.startsWith('!')) return target;
    const room = cli.getRooms().find((r) => r.getCanonicalAlias() === target || r.getAltAliases().includes(target));
    return room ? room.roomId : null;
}

const unread = (room) => ({
    total: room.getUnreadNotificationCount('total') || 0,
    loud: (room.getUnreadNotificationCount('highlight') || 0) > 0,
});

function openSpaces() {
    try {
        return new Set(JSON.parse(localStorage.getItem(OPEN_KEY) || '[]'));
    } catch (_) {
        return new Set();
    }
}

function element(tag, attributes, children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes || {})) {
        if (key === 'text') node.textContent = value;
        else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value === true ? '' : value);
    }
    (children || []).forEach((child) => child && node.appendChild(child));
    return node;
}

const CHEVRON = '<svg class="uf-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';

function roomLink(room, current) {
    const invite = room.getMyMembership() === 'invite';
    const { total, loud } = unread(room);
    const link = element('a', {
        class: 'uf-room', href: '#/room/' + encodeURIComponent(room.roomId), 'data-room': room.roomId,
        'aria-current': room.roomId === current ? 'page' : null, title: room.name,
    }, [
        element('span', { class: 'uf-dot', 'aria-hidden': 'true', text: (room.name || '?').trim().charAt(0) }),
        element('span', { class: 'uf-name', text: room.name || '' }),
        invite ? element('span', { class: 'uf-count uf-invite', text: 'new' })
            : total ? element('span', { class: 'uf-count' + (loud ? ' uf-loud' : ''), text: String(total) }) : null,
    ]);
    return element('li', {}, [link]);
}

function group(key, name, items, current, open, total) {
    const expanded = open.has(key) || items.some((room) => room.roomId === current);
    const head = element('button', { class: 'uf-head', type: 'button', 'aria-expanded': String(expanded), 'data-space': key }, [
        element('span', { class: 'uf-name', text: name }),
        !expanded && total ? element('span', { class: 'uf-count', text: String(total) }) : null,
    ]);
    head.insertAdjacentHTML('afterbegin', CHEVRON);
    const list = element('ul', { hidden: !expanded }, items.length ? items.map((room) => roomLink(room, current))
        : [element('li', { class: 'uf-empty', text: 'No rooms yet' })]);
    return element('section', { class: 'uf-space' }, [head, list]);
}

let pane = null;
let queued = false;
function render() {
    queued = false;
    const cli = client();
    const host = document.querySelector('.mx_LeftPanel_roomListContainer');
    if (!cli || !host || !cli.getUserId()) return;
    if (!pane || !pane.isConnected) {
        pane = element('nav', { id: 'uf-chat-pane', 'aria-label': 'Chat' });
        pane.addEventListener('click', onPaneClick);
    }
    if (pane.parentElement !== host) host.insertBefore(pane, host.firstChild);
    const current = currentRoomId(cli);
    const open = openSpaces();
    const { spaces, people, other } = model(cli);
    const sections = spaces.map(({ room, items }) => group(room.roomId, room.name, items, current, open,
        items.reduce((sum, item) => sum + unread(item).total + (item.getMyMembership() === 'invite' ? 1 : 0), 0)));
    if (people.length) sections.push(group('people', 'People', people, current, open, people.reduce((s, r) => s + unread(r).total, 0)));
    if (other.length) sections.push(group('other', 'Other rooms', other, current, open, other.reduce((s, r) => s + unread(r).total, 0)));
    if (!sections.length) sections.push(element('p', { class: 'uf-empty', text: 'You are not in any room yet.' }));
    pane.replaceChildren(...sections);
    // A space has no page of its own here: opening one shows the home view and its drop-down instead.
    const shown = current && cli.getRoom(current);
    if (shown && shown.isSpaceRoom()) location.hash = '#/home';
}
const schedule = () => {
    if (!queued) {
        queued = true;
        requestAnimationFrame(render);
    }
};

function onPaneClick(event) {
    const head = event.target.closest('.uf-head');
    if (head) {
        const open = openSpaces();
        const key = head.dataset.space;
        if (head.getAttribute('aria-expanded') === 'true') open.delete(key);
        else open.add(key);
        localStorage.setItem(OPEN_KEY, JSON.stringify([...open]));
        schedule();
        return;
    }
    const link = event.target.closest('.uf-room');
    const cli = client();
    if (!link || !cli) return;
    const room = cli.getRoom(link.dataset.room);
    if (room && room.getMyMembership() === 'invite') {
        event.preventDefault();
        cli.joinRoom(room.roomId).then(() => { location.hash = '#/room/' + encodeURIComponent(room.roomId); }).catch(() => undefined);
    }
}

/** Element's own settings, search dialog and "create" dialogs are not for people here: close them if opened. */
function closeUnwanted() {
    for (const dialog of document.querySelectorAll('.mx_UserSettingsDialog,.mx_SpotlightDialog,.mx_CreateRoomDialog,.mx_SpaceCreateMenu')) {
        const cancel = dialog.querySelector('.mx_Dialog_cancelButton');
        if (cancel) cancel.click();
        else dialog.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }));
    }
}
window.addEventListener('keydown', (event) => {
    // Ctrl+K (search) and Ctrl+, (settings) do nothing here.
    if ((event.ctrlKey || event.metaKey) && ['k', 'K', ','].includes(event.key)) {
        event.preventDefault();
        event.stopImmediatePropagation();
    }
}, true);

// The Desk's mode and font size, as Element's own settings on this device.
let wantedLook = null;
function applyLook() {
    const store = window.mxSettingsStore;
    if (!wantedLook || !store) return;
    const { font, theme } = wantedLook;
    wantedLook = null;
    try {
        if ([0.9, 1, 1.15].includes(font)) store.setValue('baseFontSizeV2', null, 'device', Math.round(16 * font));
        if (theme === 'dark' || theme === 'light') {
            store.setValue('use_system_theme', null, 'device', false);
            store.setValue('theme', null, 'device', theme);
        } else {
            store.setValue('use_system_theme', null, 'device', true);
        }
    } catch (_) {
        // an older or newer Element without these settings keeps its own look
    }
}

/** The Desk's search with Chat chosen: Element's own message search, over all rooms, on its own results screen. */
async function find(text, round) {
    const reply = (ok, reason) => tell({ type: 'found', round, ok, ...(reason ? { reason } : {}) });
    const cli = client();
    if (!cli || !cli.getUserId()) return reply(false, 'signed-out');
    if (!window.mxDispatcher) return reply(false, 'unsupported');
    await until(() => cli.isInitialSyncComplete && cli.isInitialSyncComplete(), 15000);
    let roomId = currentRoomId(cli);
    if (!roomId || !cli.getRoom(roomId) || cli.getRoom(roomId).isSpaceRoom()) {
        const { spaces, people, other } = model(cli);
        const first = [...spaces.flatMap((space) => space.items), ...people, ...other]
            .find((room) => room.getMyMembership() === 'join');
        if (!first) return reply(false, 'unsupported');
        roomId = first.roomId;
        location.hash = '#/room/' + encodeURIComponent(roomId);
        await until(() => currentRoomId(cli) === roomId && document.querySelector('.mx_RoomView_body'), 8000);
    }
    window.mxDispatcher.dispatch({ action: 'focus_search' });
    const input = await until(() => document.querySelector('input[name=room_message_search]'), 6000);
    if (!input) return reply(false, 'unsupported');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, text);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    // The results start in the open room. The panel above them has two controls: one with words ("Search all
    // rooms", in the person's language) that widens them to all rooms, and the cancel button, which has no words.
    const widen = await until(() => {
        const panel = document.querySelector('.mx_RoomSearchAuxPanel');
        return panel && [...panel.querySelectorAll('button,a,[role=button]')].find((control) => (control.textContent || '').trim());
    }, 8000);
    if (!widen) return reply(false, 'unsupported');
    widen.click();
    reply(true);
}

function onMessage(event) {
    if (!FRAMED || event.origin !== DESK || event.source !== window.parent || !event.data || event.data.source !== 'cloud-desk') return;
    const data = event.data;
    if (data.type === 'look') {
        wantedLook = { font: data.font, theme: data.theme };
        applyLook();
    } else if (data.type === 'find' && typeof data.text === 'string' && data.text.trim()) {
        find(data.text.trim(), data.round).catch(() => tell({ type: 'found', round: data.round, ok: false, reason: 'unsupported' }));
    } else if (data.type === 'unsaved?') {
        const draft = [...document.querySelectorAll('.mx_BasicMessageComposer_input')].some((box) => (box.textContent || '').trim());
        tell({ type: 'unsaved', value: draft });
    } else if (data.type === 'signout') {
        // The Desk's one sign-out ends the chat session too (P53); there is no sign-out inside the chat screen.
        const cli = client();
        if (cli && cli.getUserId() && window.mxDispatcher) window.mxDispatcher.dispatch({ action: 'logout' });
        tell({ type: 'logout' });
    }
}

function start() {
    const style = document.createElement('style');
    style.id = 'uf-chat-style';
    style.textContent = STYLE;
    document.head.appendChild(style);
    window.addEventListener('message', onMessage);
    window.addEventListener('hashchange', schedule);
    tell({ type: 'ready', signedIn: false });
    let watched = null;
    let ready = false;
    const observer = new MutationObserver(() => {
        closeUnwanted();
        if (!pane || !pane.isConnected) schedule();
        applyLook();
        const cli = client();
        if (cli && cli !== watched && cli.getUserId()) {
            watched = cli;
            for (const name of ['Room', 'Room.name', 'Room.myMembership', 'Room.timeline', 'Room.receipt',
                'Room.UnreadNotifications', 'RoomState.events', 'accountData', 'deleteRoom']) cli.on(name, schedule);
            cli.on('sync', (state) => {
                if (!ready && (state === 'PREPARED' || state === 'SYNCING')) {
                    ready = true;
                    tell({ type: 'ready', signedIn: true });
                }
                schedule();
            });
            if (cli.isInitialSyncComplete && cli.isInitialSyncComplete() && !ready) {
                ready = true;
                tell({ type: 'ready', signedIn: true });
            }
            schedule();
        }
    });
    observer.observe(document.documentElement, { childList: true, subtree: true });
}

export default class CloudDesk {
    static moduleApiVersion = '^1.0.0 || ^2.0.0';

    constructor(api) {
        this.api = api;
    }

    async load() {
        start();
    }
}
