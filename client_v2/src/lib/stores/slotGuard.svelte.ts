import { findOccupants, type Occupant } from '$lib/api/printer3d';
import { spoolSource } from '$lib/api/spoolSource';
import { toasts } from '$lib/stores/toasts.svelte';
import type { ExtraPatch } from '$lib/types';
import * as m from '$lib/paraglide/messages';

// A 3D printer slot holds one spool. Before a spool is put in a slot, `allow` looks for
// a spool already there and, if there is one, asks what to do with it: its location is
// cleared, and it can be archived at the same time. SlotTakenDialog (in the root layout)
// shows the question, so every way of moving a spool asks it the same way.

export type SlotChoice = 'cancel' | 'clear' | 'archive';

interface SlotPrompt {
	/** The spool being moved in, or null for one that is being added. */
	spoolId: number | null;
	printer: string;
	spools: Occupant[];
}

/** Thrown by moves that were called off because the slot is taken. */
export class SlotMoveCancelled extends Error {}

class SlotGuard {
	prompt = $state<SlotPrompt | null>(null);
	busy = $state(false);
	#answer: ((choice: SlotChoice) => void) | null = null;
	// One question at a time.
	#last: Promise<unknown> = Promise.resolve();

	/**
	 * Whether a spool may move to where `extra` (the location fields being changed) puts
	 * it. Resolves true when the slot is free, isn't a printer slot, or the spool in it was
	 * cleared out of the way; false when the user cancelled or that failed.
	 */
	allow(spoolId: number | null, extra: ExtraPatch): Promise<boolean> {
		const run = this.#last.then(() => this.#check(spoolId, extra));
		this.#last = run.catch(() => {});
		return run;
	}

	choose(choice: SlotChoice) {
		this.#answer?.(choice);
		this.#answer = null;
	}

	async #check(spoolId: number | null, extra: ExtraPatch): Promise<boolean> {
		let found;
		try {
			found = await findOccupants(spoolId, extra);
		} catch (e) {
			// Not knowing is no reason to stop the move.
			console.error('Failed to check the printer slot', e);
			return true;
		}
		if (found.spools.length === 0) return true;

		const answered = new Promise<SlotChoice>((resolve) => (this.#answer = resolve));
		this.prompt = { spoolId, printer: found.printer, spools: found.spools };
		try {
			const choice = await answered;
			if (choice === 'cancel') return false;
			this.busy = true;
			const cleared = Object.fromEntries(found.location_fields.map((key) => [key, null]));
			for (const s of found.spools) {
				await spoolSource.saveSpool(s.id, {
					extra: cleared,
					...(choice === 'archive' ? { archived: true } : {})
				});
			}
			return true;
		} catch (e) {
			console.error('Failed to clear the spool in the printer slot', e);
			toasts.error(m['spool.slotTaken.failed']());
			return false;
		} finally {
			this.busy = false;
			this.prompt = null;
		}
	}
}

export const slotGuard = new SlotGuard();
