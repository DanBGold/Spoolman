import { describe, expect, it } from 'vitest';
import type { Spool } from '$lib/types';
import { FieldType, type FieldDef } from '$lib/api/fields';
import type { Printer3d } from '$lib/printers3d';
import { mergeOrder, parseShowMode, printerPlaces } from './show';

const def = (key: string, order: number, rest: Partial<FieldDef> = {}) =>
	({
		key,
		name: key,
		order,
		entity_type: 'spool',
		field_type: FieldType.character,
		location: true,
		...rest
	}) as FieldDef;
// Out of order on purpose: the location fields go by `order`, not by position.
const FIELDS = [
	def('container', 4),
	def('shelf', 3),
	def('rack', 2),
	def('room', 1, { field_type: FieldType.choice, choices: ['A', 'B', 'U1', 'K2 Plus'] }),
	def('note', 0, { field_type: FieldType.text, location: false })
];
const printer = (room: string, rack: string) => ({ id: room + rack, name: room, room, rack }) as Printer3d;
const PRINTERS = [printer('K2 Plus', '1'), printer('K2 Plus', '2'), printer('U1', '1')];

const spool = (extra: Record<string, string>) =>
	({
		id: 1,
		extra: Object.fromEntries(Object.entries(extra).map(([k, v]) => [k, JSON.stringify(v)]))
	}) as unknown as Spool;
const loaded = spool({ room: 'K2 Plus', rack: '1', shelf: '2', container: 'B' });
const shelved = spool({ room: 'A', rack: '2', shelf: '4' });

describe('printerPlaces', () => {
	const places = printerPlaces(PRINTERS, FIELDS)!;

	it('splits every spool into on a printer or stored, unassigned ones being stored', () => {
		for (const [s, on] of [
			[loaded, true],
			[shelved, false],
			[spool({}), false]
		] as const) {
			expect(places.matches(s, 'printer')).toBe(on);
			expect(places.matches(s, 'stored')).toBe(!on);
			expect(places.matches(s, 'all')).toBe(true);
		}
	});

	it('asks the API for the same split', () => {
		expect(places.filtersFor('all')).toEqual({});
		expect(places.filtersFor('printer')).toEqual({ 'extra.room': ['K2 Plus', 'U1'] });
		expect(places.filtersFor('stored')).toEqual({ 'extra.room': ['A', 'B', ''] });
	});

	it('gives the CFS and slot, and the unit only among several printers of a type', () => {
		expect(places.slotOf(loaded)).toEqual({ unit: '1', cfs: '2', slot: 'B' });
		expect(places.slotOf(spool({ room: 'U1', rack: '1', container: '3' }))).toEqual({
			unit: '',
			cfs: '',
			slot: '3'
		});
		expect(places.slotOf(shelved)).toBeNull();
	});

	it('is unavailable without printers or without a choice field for the room', () => {
		expect(printerPlaces([], FIELDS)).toBeNull();
		expect(printerPlaces(PRINTERS, [])).toBeNull();
		expect(printerPlaces(PRINTERS, [def('room', 1, { field_type: FieldType.text })])).toBeNull();
	});
});

describe('mergeOrder', () => {
	it('reorders the visible cards and keeps the hidden ones in place', () => {
		expect(mergeOrder(['', 'A', 'K3', 'B', 'U1'], ['U1', 'K3'])).toEqual(['', 'A', 'U1', 'B', 'K3']);
	});
	it('adds visible cards that were not saved yet', () => {
		expect(mergeOrder(['A'], ['K3', 'A'])).toEqual(['K3', 'A']);
	});
});

it('reads only known show modes', () => {
	expect(parseShowMode('stored')).toBe('stored');
	expect(parseShowMode('nonsense')).toBeNull();
	expect(parseShowMode(null)).toBeNull();
});
