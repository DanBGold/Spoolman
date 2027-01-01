import type { FieldDef } from '$lib/api/fields';
import type { Extra } from '$lib/types';

// New spools start out with the location, RFID and spool type of the spool that was
// looked at last, since spools are usually put away next to one another.

const KEY = 'spoolman-v2-last-viewed-spool';
/** The extra fields carried over besides the ones that make up the location. */
const CARRIED_KEYS = ['rfid', 'spool_type'];

export function rememberViewedSpool(id: number): void {
	try {
		localStorage.setItem(KEY, String(id));
	} catch {
		// Storage is off or full: new spools then start from the defaults.
	}
}

export function lastViewedSpoolId(): number | null {
	try {
		return Number(localStorage.getItem(KEY)) || null;
	} catch {
		return null;
	}
}

/**
 * `current` with the location, RFID and spool type of a spool (`from`) put in. The location is
 * taken as a whole, so none of its parts is left over from `current`. Fields in `keep`
 * stay as they are, and so does the whole location when one of its parts is among them.
 */
export function withCarriedFields(
	current: Extra,
	from: Extra,
	defs: FieldDef[],
	{ location = true, keep = [] }: { location?: boolean; keep?: string[] } = {}
): Extra {
	const out = { ...current };
	const locationKeys = defs.filter((f) => f.location).map((f) => f.key);
	if (location && locationKeys.some((k) => k in from) && !locationKeys.some((k) => keep.includes(k)))
		for (const k of locationKeys) {
			if (k in from) out[k] = from[k];
			else delete out[k];
		}
	for (const { key } of defs)
		if (CARRIED_KEYS.includes(key) && key in from && !keep.includes(key)) out[key] = from[key];
	return out;
}
