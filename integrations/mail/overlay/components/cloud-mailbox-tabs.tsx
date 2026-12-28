'use client';
import { useEffect, useRef } from 'react';
import { useRouter } from '@/i18n/navigation';
import { useAuthStore } from '@/stores/auth-store';
import { useEmailStore } from '@/stores/email-store';
import { useShownStore } from '@/stores/cloud-shown-store';
import { DESK } from '@/lib/cloud-session';
import { openMailLink } from '@/lib/desktop/mail-links';
import { confirmLeave, hasUnsavedChanges } from '@/lib/leave-guard';
import { asked, folderFor, ownerOf, rowOf, type Box } from '@/lib/cloud-mailbox-tabs';

/** What source-patches.json adds to the mail client. */
interface Client { cloudBoxes(): Box[]; cloudLook(): Promise<void>; cloudAccountsChanged: (() => void) | null }
const GOING_MS = 10_000;  // from the calendar to the mail page
const LOOK_MS = 60_000;   // somebody with one mailbox asks the server nothing by themselves; a second one shows within this time

/**
 * P369: the mailboxes as tabs of the Desk's row (docs/guides/desk-portal.md). The Desk asks `tabs?` and says `tab`; this page answers with
 * the whole list, and again whenever something in it changes, at most once a second. Nothing here happens before the Desk has asked, or outside it.
 */
export function CloudMailboxTabs() {
  const router = useRouter();
  const push = useRef(router.push);
  useEffect(() => { push.current = router.push; });
  useEffect(() => {
    if (window.self === window.top) return;
    let on = false, heard = 0, round = 0, shown = '', sent = '', at = 0, over = false;   // round: the last word carried out
    let wish: { round: number; id: string } | null = null;        // said before the folders were read
    let goal: { id: string; till: number } | null = null;         // on the way there: what is open meanwhile is not yet the answer
    let timer: number | undefined, look: number | undefined, client: Client | null = null;
    const last = new Map<string, string>();     // mailbox -> the folder last open there
    const folders = () => useEmailStore.getState().mailboxes;
    const boxes = (): Box[] => client?.cloudBoxes() || [];
    const own = () => boxes().find((b) => b.own)?.id || '';

    const tell = () => {
      timer = undefined;
      if (!on || over) return;
      const list = client && folders().length ? rowOf(boxes(), folders()) : [];
      const text = JSON.stringify({ source: 'cloud-session', type: 'tabs', ready: list.length > 0, round, current: { mailbox: shown }, mailboxes: list });
      if (text === sent) return;
      sent = text; at = Date.now();
      window.parent.postMessage(JSON.parse(text), DESK);
    };
    const later = () => { if (on && timer === undefined) timer = window.setTimeout(tell, Math.max(50, at + 1000 - Date.now())); };
    const now = () => { window.clearTimeout(timer); sent = ''; tell(); };

    // The pane follows: another mailbox alone, or the own one without those that are tabs.
    const draw = () => {
      const me = own(), apart = rowOf(boxes(), folders()).map((r) => r.id).filter((id) => id !== me), was = useShownStore.getState();
      const alone = shown && shown !== me ? shown : null;
      if (was.alone !== alone || was.apart.join() !== apart.join()) useShownStore.setState({ alone, apart });
    };
    // Also after a click in this page (a search result, a link to a mail): the mailbox whose folder is open is the one shown.
    const follow = () => {
      if (!on || !client || !folders().length) return;
      const tabs = rowOf(boxes(), folders()).map((r) => r.id), folder = folders().find((f) => f.id === useEmailStore.getState().selectedMailbox);
      const owner = ownerOf(folder, boxes());
      if (goal && (owner === goal.id || Date.now() > goal.till)) goal = null;
      if (folder && owner && !goal) { shown = tabs.includes(owner) ? owner : own(); last.set(shown, folder.id); }
      if (!tabs.includes(shown)) shown = own();
      draw();
      if (wish) { const word = wish; wish = null; void show(word.id, word.round); } else later();
    };
    const open = (id: string) => {
      const folder = folderFor(id, last.get(id), boxes(), folders());
      if (!folder) return false;
      shown = id; draw();
      goal = { id, till: Date.now() + GOING_MS };
      window.setTimeout(() => { if (!over) follow(); }, GOING_MS + 100);
      openMailLink({ kind: 'folder', ref: folder }, undefined, (path) => push.current(path));
      return true;
    };
    // The Desk's word. A calendar entry or contact being written asks its own question first; "stay" is told as the old mailbox with the new round.
    const show = async (id: string, asking: number) => {
      if (!client || !folders().length) { wish = { round: asking, id }; return; }
      if (id !== shown || !document.querySelector('[data-tour="sidebar"]')) {
        const leave = rowOf(boxes(), folders()).some((r) => r.id === id) && (!hasUnsavedChanges() || await confirmLeave());
        if (over || asking !== heard) return;     // another word came meanwhile
        if (leave) open(id);
      }
      round = asking; now();
    };
    // A mailbox was given or taken away: the folders are read again, and what stood open of one that is gone closes.
    const changed = async () => {
      const mail = useAuthStore.getState().client, before = useEmailStore.getState().selectedMailbox;
      if (!mail || !client) return;
      const gone = (folder: string) => folder.includes(':') && !boxes().some((b) => folder.startsWith(b.id + ':'));
      goal = null;
      if (gone(before) || !boxes().some((b) => b.id === shown)) open(own());
      await useEmailStore.getState().fetchMailboxes(mail);
      follow();
    };
    const attach = () => {
      const next = (useAuthStore.getState().client as unknown as Client | null) || null;
      if (next === client) return;
      if (client) client.cloudAccountsChanged = null;
      client = next; last.clear();
      if (typeof client?.cloudBoxes !== 'function') client = null;
      if (client && on) client.cloudAccountsChanged = () => { void changed(); };
      if (!client) shown = '';
      follow(); later();
    };
    const start = () => {
      if (on) return;
      on = true;
      if (client) client.cloudAccountsChanged = () => { void changed(); };
      look = window.setInterval(() => { void client?.cloudLook(); }, LOOK_MS);
      void client?.cloudLook();
      follow();
    };
    const told = (e: MessageEvent) => {
      if (e.origin !== DESK || e.source !== window.parent || e.data?.source !== 'cloud-desk') return;
      if (e.data.type === 'tabs?') { start(); now(); }
      else if (e.data.type === 'tab') {
        const word = asked(e.data, heard);
        if (!word) return;
        start(); heard = word.round; void show(word.id, word.round);
      }
    };
    attach();
    const auth = useAuthStore.subscribe(attach);
    const mail = useEmailStore.subscribe((s, was) => { if (s.mailboxes !== was.mailboxes || s.selectedMailbox !== was.selectedMailbox) follow(); });
    window.addEventListener('message', told);
    return () => {
      over = true; auth(); mail(); window.removeEventListener('message', told); window.clearTimeout(timer); window.clearInterval(look);
      if (client) client.cloudAccountsChanged = null;
      useShownStore.setState({ alone: null, apart: [] });
    };
  }, []);
  return null;
}
