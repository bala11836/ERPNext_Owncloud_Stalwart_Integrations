// P369: each mailbox a person reaches is a tab of the Desk's row; this page then shows that mailbox alone. The rules, without a
// screen (tests/test_webmail_mailbox_tabs.py runs them in Node.js). The messages are in components/cloud-mailbox-tabs.tsx.

/** An account of the sign-in, as the mail server describes it. `group`: null when it did not say of which kind it is. */
export interface Box { id: string; address: string; name: string; own: boolean; group: boolean | null; readOnly: boolean }
export interface Row { id: string; name: string; unread: number }
interface Folder { id: string; accountId?: string; isShared?: boolean; role?: string; unreadEmails?: number }

export const LEFT = ' (left)';

/** Whether a mailbox is a tab. A group (a shared mailbox) always is, whatever its rights; somebody's own mailbox only when they have left:
 * one that is open for a while for another reason (docs/guides/content-privacy.md, section 3) stays under the own folders, as before. */
export function isTab(box: Box): boolean {
  return box.own || box.group === true || box.name.endsWith(LEFT) || (box.group === null && !box.readOnly);
}

/** The Desk's row: the own mailbox first, the others by name. Two with one name are told apart by the address. */
export function rowOf(boxes: Box[], folders: Folder[]): Row[] {
  const tabs = boxes.filter(isTab);
  const named = (box: Box) => (box.name && tabs.filter((b) => b.name === box.name).length === 1 ? box.name : box.address).slice(0, 200);
  const unread = (box: Box) => folders.find((f) => f.role === 'inbox' && ownerOf(f, boxes) === box.id)?.unreadEmails || 0;
  return tabs.map((box) => ({ box, row: { id: box.id, name: named(box), unread: unread(box) } }))
    .sort((a, b) => Number(b.box.own) - Number(a.box.own) || a.row.name.localeCompare(b.row.name)).slice(0, 100).map((one) => one.row);
}

export function ownerOf(folder: Folder | undefined, boxes: Box[]): string | undefined {
  if (!folder) return undefined;
  return folder.isShared ? folder.accountId : boxes.find((b) => b.own)?.id;
}

/** What the folder pane shows. `alone`: the one other mailbox; `apart`: the others that are tabs, which the own one leaves out.
 * As it starts, everything stands in the pane as upstream draws it. */
export interface Shown { alone: string | null; apart: string[] }

/** The pane's tree. A mailbox shown alone is drawn like the own one, not as an entry below "Shared"; its folders keep saying whose they are,
 * because moving a mail into them asks for that. */
export function paneTree<F extends Folder, N extends { isShared?: boolean; children: N[] }>(build: (folders: F[]) => N[], folders: F[], shown: Shown): N[] {
  if (!shown.alone) return build(shown.apart.length ? folders.filter((f) => !f.isShared || !shown.apart.includes(f.accountId || '')) : folders);
  const shared = (nodes: N[]): N[] => nodes.map((n) => ({ ...n, isShared: true, children: shared(n.children) }));
  return shared(build(folders.filter((f) => f.isShared && f.accountId === shown.alone).map((f) => ({ ...f, isShared: false }))));
}

/** The folder to open in a mailbox: the one last open there, else its inbox. */
export function folderFor(id: string, last: string | undefined, boxes: Box[], folders: Folder[]): string | undefined {
  const there = folders.filter((f) => ownerOf(f, boxes) === id);
  return (there.find((f) => f.id === last) || there.find((f) => f.role === 'inbox') || there[0])?.id;
}

/** The Desk's word to show a mailbox, or null when it is not one: the round is a whole number and rises. */
export function asked(data: unknown, before: number): { round: number; id: string } | null {
  const d = data as { kind?: unknown; round?: unknown; id?: unknown } | null;
  return d && d.kind === 'mailbox' && Number.isSafeInteger(d.round) && (d.round as number) > before && typeof d.id === 'string'
    ? { round: d.round as number, id: d.id } : null;
}
