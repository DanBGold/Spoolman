import { describe, expect, it } from 'vitest';
import { MONO_CUTOFF, thresholdToMono } from './print';

describe('thresholdToMono', () => {
	it('maps dark to black, light and transparent to white, all opaque', () => {
		const px = new Uint8ClampedArray([
			0,
			0,
			0,
			255, // black
			MONO_CUTOFF,
			MONO_CUTOFF,
			MONO_CUTOFF,
			255, // at cutoff -> black
			200,
			200,
			200,
			255, // light grey
			0,
			0,
			0,
			0, // transparent -> paper
			255,
			0,
			0,
			255 // red (luminance ~76) -> black
		]);
		thresholdToMono(px);
		expect(Array.from(px)).toEqual([
			0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 255, 255, 255, 255, 255, 255, 0, 0, 0, 255
		]);
	});
});
