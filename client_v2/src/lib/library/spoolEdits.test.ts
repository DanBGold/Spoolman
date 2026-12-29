import { describe, expect, it } from 'vitest';
import type { Spool } from '$lib/types';
import { editsSince, hasEdits, type Edits } from './edits';
import { withSpoolEdits } from './spoolEdits';

const NO_EDITS: Edits<Spool> = { fields: {}, extra: {} };

const spool = {
	id: 1,
	initial: 1000,
	initialOverride: 1000,
	usedWeight: 300,
	remaining: 700,
	unused: false,
	lot: 'A1',
	price: 20,
	extra: { room: '"B"', shelf: '"1"' }
} as unknown as Spool;

describe('withSpoolEdits', () => {
	it('returns the spool itself when nothing was edited', () => {
		expect(withSpoolEdits(spool, NO_EDITS, 1000)).toBe(spool);
	});

	it('shows edited and cleared fields without touching the stored spool', () => {
		const out = withSpoolEdits(
			spool,
			{ fields: { lot: 'B2', price: undefined }, extra: { shelf: null } },
			1000
		);
		expect(out.lot).toBe('B2');
		expect(out.price).toBeUndefined();
		expect(out.extra).toEqual({ room: '"B"' });
		expect(spool.lot).toBe('A1');
		expect(spool.extra).toEqual({ room: '"B"', shelf: '"1"' });
	});

	it('keeps the used weight when only the full weight changes', () => {
		const out = withSpoolEdits(spool, { fields: { initial: 500 }, extra: {} }, 1000);
		expect([out.initial, out.remaining, out.usedWeight]).toEqual([500, 200, 300]);
	});

	it('falls back to the filament when the full weight is cleared', () => {
		const out = withSpoolEdits(spool, { fields: { initial: undefined }, extra: {} }, 750);
		expect([out.initialOverride, out.initial, out.remaining]).toEqual([undefined, 750, 450]);
	});

	it('works the used weight out from the remaining weight', () => {
		const out = withSpoolEdits(spool, { fields: { initial: 1200, remaining: 1200 }, extra: {} }, 1000);
		expect([out.remaining, out.usedWeight, out.unused]).toEqual([1200, 0, true]);
	});
});

describe('editsSince', () => {
	it('drops what was sent and keeps what was edited meanwhile', () => {
		const sent: Edits<Spool> = { fields: { lot: 'B', price: undefined }, extra: { room: '"C"' } };
		const now: Edits<Spool> = {
			fields: { lot: 'BC', price: undefined },
			extra: { room: '"C"', shelf: null }
		};
		expect(editsSince(now, sent)).toEqual({ fields: { lot: 'BC' }, extra: { shelf: null } });
		expect(hasEdits(editsSince(sent, sent))).toBe(false);
	});
});
