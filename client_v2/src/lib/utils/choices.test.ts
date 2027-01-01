import { describe, expect, it } from 'vitest';
import { toggledChoices } from './choices';

describe('toggledChoices', () => {
	it('clears everything else when NONE is ticked', () => {
		expect(toggledChoices(['Creality', 'TigerTag'], 'NONE', true)).toEqual(['NONE']);
	});
	it('clears NONE when another choice is ticked', () => {
		expect(toggledChoices(['NONE'], 'Creality', true)).toEqual(['Creality']);
		expect(toggledChoices(['NONE', 'TigerTag'], 'Creality', true)).toEqual(['TigerTag', 'Creality']);
	});
	it('keeps the other choices together', () => {
		expect(toggledChoices(['Creality'], 'TigerTag', true)).toEqual(['Creality', 'TigerTag']);
	});
	it('only removes the choice that is cleared', () => {
		expect(toggledChoices(['Creality', 'TigerTag'], 'Creality', false)).toEqual(['TigerTag']);
		expect(toggledChoices(['NONE'], 'NONE', false)).toEqual([]);
	});
});
