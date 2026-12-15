/**
 * The spools ticked on the label page's Print tab, kept per browser so they
 * survive leaving the page: "Print labels" on another spool then adds to the
 * selection instead of replacing it.
 */
const KEY = 'spoolman.labelSpoolSelection';

function storage(): Storage | null {
	try {
		return typeof localStorage === 'undefined' ? null : localStorage;
	} catch {
		return null;
	}
}

export function loadSpoolSelection(): number[] {
	try {
		const raw = storage()?.getItem(KEY);
		const v: unknown = raw ? JSON.parse(raw) : [];
		return Array.isArray(v) ? v.filter((n): n is number => Number.isInteger(n) && n > 0) : [];
	} catch {
		return [];
	}
}

export function saveSpoolSelection(ids: Iterable<number>): void {
	try {
		storage()?.setItem(KEY, JSON.stringify([...ids]));
	} catch {
		// storage full or unavailable: the selection just won't be remembered
	}
}

/** Previously ticked spools plus the ones the page was opened for. */
export function initialSpoolSelection(preselected: number[]): Set<number> {
	return new Set([...loadSpoolSelection(), ...preselected]);
}
