import { describe, it, expect } from 'vitest';
import { DEFAULT_PTOUCH_OPTIONS, normalizeOptions, packBitmap, tapeForLabel } from './ptouch';
import { isPtouchPrinter } from './ptouchPrinter';

describe('P-touch printers', () => {
	it('are spotted by name, description or model', () => {
		expect(isPtouchPrinter({ name: 'Brother_PT-D610BT', model: 'Local Raw Printer' })).toBe(true);
		expect(isPtouchPrinter({ name: 'labels', description: 'Brother P-touch' })).toBe(true);
		expect(isPtouchPrinter({ name: 'Zebra_GK420d' })).toBe(false);
		expect(isPtouchPrinter({ name: 'HP_Color_LaserJet_M479', description: 'HP Color LaserJet' })).toBe(false);
	});
});

describe('P-touch options', () => {
	it('fill in defaults for missing or bad values', () => {
		expect(normalizeOptions(undefined)).toEqual(DEFAULT_PTOUCH_OPTIONS);
		expect(normalizeOptions({ copies: 3, highRes: true, mirror: 'yes' })).toEqual({
			...DEFAULT_PTOUCH_OPTIONS,
			copies: 3,
			highRes: true
		});
		expect(normalizeOptions({ copies: 0 }).copies).toBe(1);
		expect(normalizeOptions({ copies: 500 }).copies).toBe(99);
	});
	it('pick the tape from the label height', () => {
		expect(tapeForLabel(24)).toBe(24);
		expect(tapeForLabel(12.7)).toBe(12);
		expect(tapeForLabel(4)).toBe(3.5);
	});
});

describe('packBitmap', () => {
	// A 4x4 RGBA image: left half black, right half white.
	const rgba = new Uint8ClampedArray(4 * 4 * 4);
	for (let y = 0; y < 4; y++)
		for (let x = 0; x < 4; x++) {
			const i = (y * 4 + x) * 4;
			const v = x < 2 ? 0 : 255;
			rgba.set([v, v, v, 255], i);
		}

	it('halves both directions at standard quality', () => {
		const p = packBitmap(rgba, 4, 4, false);
		expect([p.width, p.height]).toEqual([2, 2]);
		expect([...p.bytes]).toEqual([0x80, 0x80]);
	});
	it('keeps the full resolution along the tape in high resolution', () => {
		const p = packBitmap(rgba, 4, 4, true);
		expect([p.width, p.height]).toEqual([4, 2]);
		expect([...p.bytes]).toEqual([0xc0, 0xc0]);
	});
});
