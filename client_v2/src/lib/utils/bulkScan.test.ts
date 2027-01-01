import { describe, expect, it } from 'vitest';
import { readBulkScan, repeatFilter } from './bulkScan';

describe('readBulkScan', () => {
	it('reads every form of spool label', () => {
		for (const code of ['WEB+SPOOLMAN:S-12', '/spool/show/12', 'http://192.168.1.2:7912/spool/show/12'])
			expect(readBulkScan(code)).toEqual({ kind: 'spool', id: 12 });
	});

	it('reads a location label', () => {
		expect(readBulkScan(' A:2:1 ')).toEqual({ kind: 'location', name: 'A:2:1' });
	});

	it('takes a bare number as a spool only where spools are typed', () => {
		expect(readBulkScan('12', true)).toEqual({ kind: 'spool', id: 12 });
		expect(readBulkScan('#12', true)).toEqual({ kind: 'spool', id: 12 });
		expect(readBulkScan('12')).toEqual({ kind: 'location', name: '12' });
		expect(readBulkScan('A:2:1', true)).toEqual({ kind: 'location', name: 'A:2:1' });
	});

	it('tells filament labels and other codes apart', () => {
		expect(readBulkScan('WEB+SPOOLMAN:F-3')).toEqual({ kind: 'filament' });
		expect(readBulkScan('https://example.com/x')).toEqual({ kind: 'unknown' });
		expect(readBulkScan('')).toEqual({ kind: 'unknown' });
	});
});

describe('repeatFilter', () => {
	it('lets a code in view through once', () => {
		const fresh = repeatFilter();
		expect(fresh('a', 0)).toBe(true);
		expect(fresh('a', 2000)).toBe(false);
		expect(fresh('a', 4000)).toBe(false);
		expect(fresh('b', 4100)).toBe(true);
		expect(fresh('b', 8000)).toBe(true);
	});
});
