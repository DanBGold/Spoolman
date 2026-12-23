import { describe, expect, it } from 'vitest';
import { nextRack, parsePrinters, printerProblem, sortPrinters, type Printer3d } from './printers3d';

const p = (id: string, room: string, rack: string, name = id): Printer3d => ({
	id,
	name,
	brand: 'Creality',
	model: 'K2 Plus',
	room,
	rack,
	address: '',
	connection: ''
});

describe('parsePrinters', () => {
	it('keeps printers and drops anything else', () => {
		expect(parsePrinters('x')).toEqual([]);
		expect(
			parsePrinters([
				null,
				3,
				{ name: 'no id' },
				{ id: 'a', name: 'A', brand: 'B', model: 'M', room: 'K3', rack: 1 }
			])
		).toEqual([
			{ id: 'a', name: 'A', brand: 'B', model: 'M', room: 'K3', rack: '1', address: '', connection: '' }
		]);
	});
});

describe('nextRack', () => {
	it('numbers the only printer of a type 1', () => {
		expect(nextRack([p('a', 'K3', '1')], 'U1')).toBe('1');
	});
	it('takes the lowest free number of that type', () => {
		const list = [p('a', 'K3', '1'), p('b', 'K3', '3'), p('c', 'U1', '2')];
		expect(nextRack(list, 'K3')).toBe('2');
		expect(nextRack(list, 'U1')).toBe('1');
	});
	it('ignores the printer being edited', () => {
		expect(nextRack([p('a', 'K3', '1')], 'K3', 'a')).toBe('1');
	});
	it('is empty when 1 to 9 are taken', () => {
		const list = Array.from({ length: 9 }, (_, i) => p(String(i), 'K3', String(i + 1)));
		expect(nextRack(list, 'K3')).toBe('');
	});
});

describe('printerProblem', () => {
	const list = [p('a', 'K3', '1')];
	it('accepts a complete printer at a free location', () => {
		expect(printerProblem(p('b', 'K3', '2'), list)).toBeNull();
		expect(printerProblem(p('a', 'K3', '1'), list)).toBeNull();
	});
	it('names what is missing or clashing', () => {
		expect(printerProblem(p('b', 'K3', '2', ' '), list)).toBe('name');
		expect(printerProblem(p('b', '', '2'), list)).toBe('room');
		expect(printerProblem(p('b', 'K3', ''), list)).toBe('rack');
		expect(printerProblem(p('b', 'K3', '12'), list)).toBe('rack');
		expect(printerProblem(p('b', 'K3', '1'), list)).toBe('taken');
		expect(printerProblem({ ...p('b', 'K3', '2'), connection: 'creality_k' }, list)).toBe('address');
		expect(printerProblem({ ...p('b', 'K3', '2'), address: 'http://x' }, list)).toBe('address');
		expect(
			printerProblem({ ...p('b', 'K3', '2'), address: '192.168.1.138', connection: 'creality_k' }, list)
		).toBeNull();
		expect(printerProblem({ ...p('b', 'U1', '1'), connection: 'snapmaker_u1' }, list)).toBe('address');
	});
});

describe('sortPrinters', () => {
	it('sorts by type then number', () => {
		const list = [p('a', 'U1', '1'), p('b', 'K3', '2'), p('c', 'K3', '1')];
		expect(sortPrinters(list).map((x) => x.id)).toEqual(['c', 'b', 'a']);
	});
});
