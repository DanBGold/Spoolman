import { beforeEach, describe, expect, it, vi } from 'vitest';
import { postJson } from './http';
import { withoutPrinterSlot } from './printer3d';

vi.mock('./http', () => ({ getJson: vi.fn(), postJson: vi.fn() }));

const EXTRA = { room: '"K3"', rack: '"1"', rfid: '["NONE"]' };
const answer = (printer: string) => ({ printer, location_fields: ['room', 'rack'], spools: [] });

describe('withoutPrinterSlot', () => {
	beforeEach(() => {
		vi.mocked(postJson).mockReset();
	});

	it('leaves out a printer slot, even one with no unarchived spool in it', async () => {
		vi.mocked(postJson).mockResolvedValue(answer('K3'));
		expect(await withoutPrinterSlot(EXTRA)).toEqual({ extra: { rfid: '["NONE"]' }, slotLeftOut: true });
	});
	it('keeps any other location', async () => {
		vi.mocked(postJson).mockResolvedValue(answer(''));
		expect(await withoutPrinterSlot(EXTRA)).toEqual({ extra: EXTRA, slotLeftOut: false });
	});
	it('keeps the location when it cannot be checked', async () => {
		vi.spyOn(console, 'error').mockImplementation(() => {});
		vi.mocked(postJson).mockRejectedValue(new Error('offline'));
		expect(await withoutPrinterSlot(EXTRA)).toEqual({ extra: EXTRA, slotLeftOut: false });
	});
});
