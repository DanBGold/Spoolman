// Unsaved edits of a spool, filament or manufacturer, as its panel holds them until Save
// is pressed. They are kept apart from the inventory cache, so the lists go on showing
// what is stored and a live update never overwrites (or gets mixed up with) what was typed.

import type { Extra, ExtraPatch } from '$lib/types';

export interface Edits<F extends object> {
	/** A key that is present was edited, even if to undefined. */
	fields: Partial<F>;
	/** Extra fields by key; null clears one. */
	extra: ExtraPatch;
}

export function hasEdits<F extends object>(e: Edits<F>): boolean {
	return Object.keys(e.fields).length > 0 || Object.keys(e.extra).length > 0;
}

/** `entity` as it will be once `edits` are saved. */
export function withEdits<T extends { extra: Extra }>(entity: T, edits: Edits<T>): T {
	if (!hasEdits(edits)) return entity;
	const extra: Extra = { ...entity.extra };
	for (const [key, json] of Object.entries(edits.extra)) {
		if (json === null) delete extra[key];
		else extra[key] = json;
	}
	return { ...entity, ...edits.fields, extra };
}

/** What is left to save after `sent` was: anything edited again while it was on its way. */
export function editsSince<F extends object>(now: Edits<F>, sent: Edits<F>): Edits<F> {
	const changed = <T extends object>(a: T, b: T) =>
		Object.fromEntries(
			Object.entries(a).filter(([k, v]) => !(k in b) || (b as Record<string, unknown>)[k] !== v)
		) as T;
	return { fields: changed(now.fields, sent.fields), extra: changed(now.extra, sent.extra) };
}
