import { describe, it, expect } from 'vitest';
import { FieldType, type FieldDef } from '$lib/api/fields';
import {
	LocationPartError,
	locationInfo,
	locationPatch,
	locationLibraryPath,
	parseLocationCode,
	type LocationConfig
} from './location';
import { qrContent } from './qr';
import { getPlaceholderGroups, resolveTemplate } from './template';
import type { QrElement } from './types';

const field = (key: string, name: string, order: number, extra: Partial<FieldDef> = {}): FieldDef => ({
	key,
	name,
	order,
	field_type: FieldType.integer,
	location: true,
	entity_type: 'spool',
	...extra
});

// Like the Pi: Room (choice), Rack, Shelf, Container (integers), joined by ":".
const spoolFields: FieldDef[] = [
	field('rfid', 'RFID', 5, { field_type: FieldType.text, location: false }),
	field('rack', 'Rack', 2),
	field('shelf', 'Shelf', 3),
	field('room', 'Room', 1, { field_type: FieldType.choice, choices: ['A', 'B', 'K2 Plus'] }),
	field('container', 'Container', 4)
];
const config: LocationConfig = { fromExtraFields: true, separator: ':', spoolFields };

describe('locationInfo', () => {
	it('splits a location into its fields, in field order', () => {
		expect(locationInfo('A:2:1', config)).toEqual({
			name: 'A:2:1',
			parts: { room: 'A', rack: '2', shelf: '1' }
		});
	});
	it('has no parts when locations are typed in', () => {
		expect(locationInfo('Shelf 2', { ...config, fromExtraFields: false })).toEqual({
			name: 'Shelf 2',
			parts: {}
		});
	});
});

describe('locationPatch', () => {
	it('fills in the location fields and clears the missing ones', () => {
		expect(locationPatch('A:2:1', config)).toEqual({
			extra: { room: '"A"', rack: '2', shelf: '1', container: null }
		});
		expect(locationPatch('K2 Plus', config)).toEqual({
			extra: { room: '"K2 Plus"', rack: null, shelf: null, container: null }
		});
	});
	it('refuses a part that does not fit its field', () => {
		expect(() => locationPatch('A:x', config)).toThrow(LocationPartError);
		expect(() => locationPatch('Z:1', config)).toThrow(LocationPartError);
	});
	it('sets the location itself when locations are typed in', () => {
		expect(locationPatch('A:2:1', { ...config, fromExtraFields: false })).toEqual({ location: 'A:2:1' });
	});
});

describe('location QR codes', () => {
	const qr = (encoding: QrElement['encoding']): QrElement => ({
		id: 'q',
		type: 'qr',
		x: 0,
		y: 0,
		size: 10,
		ec: 'H',
		encoding,
		logo: false
	});
	const ctx = { baseUrl: 'https://host', kind: 'location' as const };

	it('encode the location and scan back to it', () => {
		for (const name of ['A:2:1', 'K2 Plus', 'Room 5 & co']) {
			const scheme = qrContent(qr('scheme'), name, ctx);
			const url = qrContent(qr('url'), name, ctx);
			expect(scheme.startsWith('WEB+SPOOLMAN:L-')).toBe(true);
			expect(url.startsWith('https://host/?f=location%3A')).toBe(true);
			expect(parseLocationCode(scheme)).toBe(name);
			expect(parseLocationCode(url)).toBe(name);
		}
	});
	it('open the Library filtered the way its own filter links are written', () => {
		const p = new URLSearchParams(locationLibraryPath('A:2:1'));
		const [prop, value] = p.get('f')!.split(':');
		expect(decodeURIComponent(prop)).toBe('location');
		expect(decodeURIComponent(value)).toBe('A:2:1');
	});
	it('ignore spool codes and other text', () => {
		expect(parseLocationCode('WEB+SPOOLMAN:S-12')).toBeNull();
		expect(parseLocationCode('https://host/spool/show/12')).toBeNull();
		expect(parseLocationCode('hello')).toBeNull();
	});
});

describe('location label fields', () => {
	it('resolve the location and its parts', () => {
		const b = { location: locationInfo('A:2:1', config) };
		expect(resolveTemplate('{location} / Rack {location.rack}{ Box {location.container}}', b)).toBe(
			'A:2:1 / Rack 2'
		);
	});
	it('offer only location fields in the palette', () => {
		const groups = getPlaceholderGroups({ spool: spoolFields, filament: [], vendor: [] }, 'location');
		expect(groups.map((g) => g.entity)).toEqual(['location']);
		expect(groups[0].items.map((i) => i.token)).toEqual([
			'location',
			'location.room',
			'location.rack',
			'location.shelf',
			'location.container'
		]);
	});
});
