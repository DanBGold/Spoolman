import { beforeNavigate } from '$app/navigation';
import { page } from '$app/state';
import { HttpError } from '$lib/api/http';
import { toasts } from '$lib/stores/toasts.svelte';
import type { EntityKind } from '$lib/types';
import * as m from '$lib/paraglide/messages';
import { editsSince, hasEdits, type Edits } from './edits';

/**
 * The unsaved edits of the spool, filament or manufacturer a panel shows. Nothing is
 * stored until Save, which sends everything edited as one change.
 *
 * Create it while the panel's component is being set up: it asks about unsaved changes
 * when the panel is about to show something else or go away.
 */
export class PanelEdits<F extends object> {
	#edits = $state.raw<Edits<F>>({ fields: {}, extra: {} });
	/** Text is being typed that the field hasn't handed over yet (some do so on leaving it). */
	typing = $state(false);
	saving = $state(false);
	/** Bumped by Cancel to build the fields anew, without any text they were holding. */
	revision = $state(0);
	dirty = $derived(this.typing || hasEdits(this.#edits));

	constructor(kind: EntityKind, id: () => string | number) {
		// Changing the list beside the panel (search, sorting, paging) navigates too, but
		// keeps the same thing selected.
		beforeNavigate((nav) => {
			if (!this.dirty) return;
			if (nav.type === 'leave') {
				nav.cancel(); // shows the browser's own "leave site?" dialog
				return;
			}
			const to = nav.to?.url;
			if (to?.pathname === page.url.pathname && to.searchParams.get('sel') === `${kind}:${id()}`) return;
			if (!confirm(m['inspector.unsavedConfirm']())) nav.cancel();
		});
	}

	get current(): Edits<F> {
		return this.#edits;
	}

	set = (patch: Partial<F>) => {
		this.#edits = { ...this.#edits, fields: { ...this.#edits.fields, ...patch } };
	};
	setExtra = (key: string, json: string | undefined) => {
		this.#edits = { ...this.#edits, extra: { ...this.#edits.extra, [key]: json ?? null } };
	};

	/** Leave the field being edited, so it hands over what was typed. */
	leaveField() {
		if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
		this.typing = false;
	}

	/** Forget edits without touching the fields: all of them, or the ones named. */
	drop(fields?: (keyof F)[], extra: string[] = []) {
		if (!fields) {
			this.typing = false;
			this.#edits = { fields: {}, extra: {} };
			return;
		}
		const without = <T extends object>(o: T, keys: PropertyKey[]) =>
			Object.fromEntries(Object.entries(o).filter(([k]) => !keys.includes(k))) as T;
		this.#edits = { fields: without(this.#edits.fields, fields), extra: without(this.#edits.extra, extra) };
	}

	cancel = () => {
		this.leaveField();
		this.drop();
		this.revision++;
	};

	/** Send the edits with `persist`, which resolves false when it was called off. */
	async save(persist: (sent: Edits<F>) => Promise<boolean | void>) {
		this.leaveField();
		if (this.saving || !hasEdits(this.#edits)) return;
		this.saving = true;
		const sent = this.#edits;
		try {
			if ((await persist(sent)) === false) return;
			this.#edits = editsSince(this.#edits, sent);
			toasts.success(m['notifications.saveSuccessful']());
		} catch (e) {
			// The edits stay, to be tried again or cancelled.
			console.error('Save failed', e);
			toasts.error(m['notifications.error']({ statusCode: e instanceof HttpError ? e.status : '?' }));
		} finally {
			this.saving = false;
		}
	}
}

/** The edits as the patch that saves them. */
export function editsToPatch<F extends object>(sent: Edits<F>): Partial<F> & { extra?: Edits<F>['extra'] } {
	return { ...sent.fields, ...(Object.keys(sent.extra).length ? { extra: sent.extra } : {}) };
}
