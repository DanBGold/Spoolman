import { beforeEach, describe, expect, it } from 'vitest';
import { initialSpoolSelection, loadSpoolSelection, saveSpoolSelection } from './selection';

class MemStorage {
	m = new Map<string, string>();
	getItem(k: string) {
		return this.m.get(k) ?? null;
	}
	setItem(k: string, v: string) {
		this.m.set(k, v);
	}
}

describe('label spool selection', () => {
	beforeEach(() => {
		(globalThis as unknown as { localStorage: MemStorage }).localStorage = new MemStorage();
	});
	it('adds the opened spool to the remembered ones', () => {
		saveSpoolSelection([3, 5]);
		expect([...initialSpoolSelection([7, 3])]).toEqual([3, 5, 7]);
	});
	it('ignores junk in storage', () => {
		localStorage.setItem('spoolman.labelSpoolSelection', '{bad');
		expect(loadSpoolSelection()).toEqual([]);
		localStorage.setItem('spoolman.labelSpoolSelection', '[1,"x",-2,4]');
		expect(loadSpoolSelection()).toEqual([1, 4]);
	});
});
