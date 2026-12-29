import type { Spool } from '$lib/types';
import { USED_EPSILON_GRAMS } from '$lib/api/map';
import { withEdits, type Edits } from './edits';

/**
 * The spool as it will be once `edits` are saved. The full, remaining and used weights
 * hang together the way the server computes them: changing the full weight keeps the used
 * weight, unless the remaining weight was entered as well, which then decides it.
 */
export function withSpoolEdits(spool: Spool, edits: Edits<Spool>, filamentWeight: number): Spool {
	const { initial, remaining } = edits.fields;
	const out = withEdits(spool, edits);
	if (!('initial' in edits.fields) && remaining === undefined) return out;
	const next = { ...out, initial: spool.initial, remaining: spool.remaining };
	if ('initial' in edits.fields) {
		next.initialOverride = initial;
		next.initial = initial ?? filamentWeight;
		next.remaining = Math.max(next.initial - spool.usedWeight, 0);
	}
	if (remaining !== undefined) {
		next.remaining = remaining;
		next.usedWeight = Math.max(next.initial - remaining, 0);
		next.unused = next.usedWeight < USED_EPSILON_GRAMS;
	}
	return next;
}
