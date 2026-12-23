import { describe, expect, it } from 'vitest';
import { baseUrlLink, parseSpoolCode } from './spoolCode';

describe('parseSpoolCode', () => {
	it('reads new labels, which hold only the path', () => {
		expect(parseSpoolCode('/spool/show/95')).toEqual({ kind: 'spool', id: 95 });
		expect(parseSpoolCode('/filament/show/12')).toEqual({ kind: 'filament', id: 12 });
	});
	it('still reads older labels with a full link or the compact code', () => {
		expect(parseSpoolCode('https://192.168.1.81/spool/show/95')).toEqual({ kind: 'spool', id: 95 });
		expect(parseSpoolCode('http://host:7912/sub/spool/show/95')).toEqual({ kind: 'spool', id: 95 });
		expect(parseSpoolCode('WEB+SPOOLMAN:S-95')).toEqual({ kind: 'spool', id: 95 });
	});
	it('ignores other codes', () => {
		for (const code of ['A:2:1', '/spool/show/', '/spool/show/x', '/other/show/1', 'https://example.com/'])
			expect(parseSpoolCode(code)).toBeNull();
	});
});

describe('baseUrlLink', () => {
	const site = 'https://192.168.1.81/';
	it('adds the base URL when it is another address than the site we are on', () => {
		expect(baseUrlLink('/spool/show/95', 'https://10.0.0.5', site)).toBe('https://10.0.0.5/spool/show/95');
		expect(baseUrlLink('/spool/show/95', 'https://host/sub/', site)).toBe('https://host/sub/spool/show/95');
	});
	it('opens in the app when the base URL is this site, unset or unusable', () => {
		for (const base of ['https://192.168.1.81', 'https://192.168.1.81/', '', '192.168.1.81'])
			expect(baseUrlLink('/spool/show/95', base, site)).toBeNull();
	});
	it('leaves full links and compact codes alone', () => {
		expect(baseUrlLink('https://old/spool/show/95', 'https://10.0.0.5', site)).toBeNull();
		expect(baseUrlLink('WEB+SPOOLMAN:S-95', 'https://10.0.0.5', site)).toBeNull();
	});
});
