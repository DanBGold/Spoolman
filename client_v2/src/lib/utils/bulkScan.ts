import { parseLocationCode } from '$lib/labels/location';
import { parseSpoolCode } from './spoolCode';

/** What a code scanned or typed on the Bulk Location page stands for. */
export type BulkScan =
	| { kind: 'spool'; id: number }
	| { kind: 'filament' }
	| { kind: 'location'; name: string }
	| { kind: 'unknown' };

/**
 * Read a scanned or typed code. `numberIsSpool` takes a bare number (`12` or `#12`) as
 * a spool's number, for the box where spools are typed in.
 */
export function readBulkScan(raw: string, numberIsSpool = false): BulkScan {
	const text = raw.trim();
	if (numberIsSpool) {
		const id = Number(/^#?([0-9]+)$/.exec(text)?.[1] ?? NaN);
		if (Number.isSafeInteger(id)) return { kind: 'spool', id };
	}
	const ref = parseSpoolCode(text);
	if (ref) return ref.kind === 'spool' ? { kind: 'spool', id: ref.id } : { kind: 'filament' };
	const name = parseLocationCode(text);
	return name === null ? { kind: 'unknown' } : { kind: 'location', name };
}

/** A camera reports a code several times a second for as long as it sees it. */
const REPEAT_MS = 3000;

/** Returns a check that lets a code through once, until it has been out of view for a while. */
export function repeatFilter(): (text: string, now: number) => boolean {
	let last = '';
	let seen = 0;
	return (text, now) => {
		const repeated = text === last && now - seen < REPEAT_MS;
		last = text;
		seen = now;
		return !repeated;
	};
}
