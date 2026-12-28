import { create } from 'zustand';
import type { Shown } from '@/lib/cloud-mailbox-tabs';
/** P369: which mailbox the folder pane shows (components/cloud-mailbox-tabs.tsx). Never kept: the Desk says it again. */
export const useShownStore = create<Shown>(() => ({ alone: null, apart: [] }));
