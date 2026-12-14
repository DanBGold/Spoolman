import { describe, expect, it } from 'vitest';
import { displayStep, formatSize, fromDisplay, toDisplay, unitSuffix } from './units';

describe('label units', () => {
	it('shows mm as-is (to 0.01) and inches to 0.001', () => {
		expect(toDisplay(50.8, 'metric')).toBe(50.8);
		expect(toDisplay(50.8, 'imperial')).toBe(2);
		expect(toDisplay(25, 'imperial')).toBe(0.984);
	});

	it('converts typed inches back to mm', () => {
		expect(fromDisplay(2, 'imperial')).toBe(50.8);
		expect(fromDisplay(0.625, 'imperial')).toBe(15.875);
		expect(fromDisplay(12.5, 'metric')).toBe(12.5);
	});

	it('round-trips a typed inch value through storage unchanged', () => {
		for (const inches of [0.125, 0.5, 1, 1.75, 2, 8.5, 11]) {
			expect(toDisplay(fromDisplay(inches, 'imperial'), 'imperial')).toBe(inches);
		}
	});

	it('labels, steps and sizes', () => {
		expect(unitSuffix('metric')).toBe('mm');
		expect(unitSuffix('imperial')).toBe('in');
		expect(displayStep(0.5, 'metric')).toBe(0.5);
		expect(displayStep(0.5, 'imperial')).toBe(0.01);
		expect(displayStep(undefined, 'imperial')).toBe(0.05);
		expect(formatSize(50.8, 25.4, 'imperial')).toBe('2 × 1 in');
		expect(formatSize(50.8, 25.4, 'metric')).toBe('50.8 × 25.4 mm');
	});
});
