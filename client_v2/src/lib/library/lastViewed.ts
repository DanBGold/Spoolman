import type { FieldDef } from '$lib/api/fields';
import { locationFields } from '$lib/labels/location';
import type { Extra } from '$lib/types';

// New spools start out with the location, RFID and spool type of the spool that was
// looked at last, since spools are usually put away next to one another.

const KEY = 'spoolman-v2-last-viewed-spool';
/** The extra fields carried over besides the ones that make up the location. */
const CARRIED_KEYS = ['rfid', 'spool_type'];

/** Remember, on this device, the spool whose panel was opened last. */
export function rememberViewedSpool(id: number): void {
	try {
		localStorage.setItem(KEY, String(id));
	} catch {
		// Storage is off or full: new spools then start from the defaults.
	}
}

/** The id of the spool viewed last, or null when there is none or storage is off. */
export function lastViewedSpoolId(): number | null {
	try {
		return Number(localStorage.getItem(KEY)) || null;
	} catch {
		return null;
	}
}

/**
 * `current` with the location, RFID and spool type of a spool (`from`) put in, except for
 * the fields in `keep`. The location is taken or kept as a whole, never mixed.
 */
export function withCarriedFields(current: Extra, from: Extra, defs: FieldDef[], keep: string[] = []): Extra {
	const isSet = (key: string) => key in from;
	const isKept = (key: string) => keep.includes(key);

	const out = { ...current };
	const locationKeys = locationFields(defs).map((f) => f.key);
	if (locationKeys.some(isSet) && !locationKeys.some(isKept)) {
		for (const key of locationKeys) delete out[key];
		for (const key of locationKeys.filter(isSet)) out[key] = from[key];
	}

	const otherKeys = defs.map((f) => f.key).filter((key) => CARRIED_KEYS.includes(key));
	for (const key of otherKeys) {
		if (isSet(key) && !isKept(key)) out[key] = from[key];
	}
	return out;
}
