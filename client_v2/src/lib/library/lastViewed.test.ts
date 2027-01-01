import { describe, expect, it } from 'vitest';
import type { FieldDef } from '$lib/api/fields';
import { withCarriedFields } from './lastViewed';

const def = (key: string, location = false) => ({ key, location }) as FieldDef;
const DEFS = [
	def('room', true),
	def('rack', true),
	def('shelf', true),
	def('rfid'),
	def('spool_type'),
	def('other')
];
const DEFAULTS = { room: '"A"', rfid: '["NONE"]', spool_type: '"Refill"' };

describe('withCarriedFields', () => {
	it('takes the location, RFID and spool type, and nothing else', () => {
		const from = { room: '"B"', rack: '"2"', rfid: '["Creality"]', spool_type: '"Fixed"', other: '"x"' };
		expect(withCarriedFields(DEFAULTS, from, DEFS)).toEqual({
			room: '"B"',
			rack: '"2"',
			rfid: '["Creality"]',
			spool_type: '"Fixed"'
		});
	});
	it('does not mix a default into the location', () => {
		expect(withCarriedFields(DEFAULTS, { rack: '"2"' }, DEFS)).toEqual({
			rack: '"2"',
			rfid: '["NONE"]',
			spool_type: '"Refill"'
		});
	});
	it('keeps the defaults for what the spool does not have', () => {
		expect(withCarriedFields(DEFAULTS, {}, DEFS)).toEqual(DEFAULTS);
	});
	it('can leave the location out', () => {
		const from = { room: '"K3"', rack: '"1"', spool_type: '"Fixed"' };
		expect(withCarriedFields(DEFAULTS, from, DEFS, { location: false })).toEqual({
			...DEFAULTS,
			spool_type: '"Fixed"'
		});
	});
	it('leaves alone what was already filled in', () => {
		const from = { room: '"B"', rack: '"2"', rfid: '["Creality"]', spool_type: '"Fixed"' };
		expect(withCarriedFields(DEFAULTS, from, DEFS, { keep: ['room', 'rfid'] })).toEqual({
			...DEFAULTS,
			spool_type: '"Fixed"'
		});
	});
});
