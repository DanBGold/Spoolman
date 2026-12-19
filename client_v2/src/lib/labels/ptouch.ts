import { getJson } from '$lib/api/http';
import { parseSetting, setSetting, type SettingResponse } from '$lib/api/settings';
import type { LabelDesign } from './types';
import type { LabelBinding } from './template';
import { MONO_CUTOFF, designLogos, renderLabelCanvas } from './print';

// Brother P-touch tape printers (e.g. a Windows-shared PT-D610BT on the Pi). The server
// turns each label into the printer's own raster commands (spoolman/ptouch.py); here each
// label becomes a 1-bit bitmap, and Print first asks for the P-touch print options, like
// the P-touch Editor's print dialog, starting from the choices made last time.

export { isPtouchPrinter } from './ptouchPrinter';

export interface PtouchOptions {
	copies: number;
	/** High resolution: 360 dpi along the tape (slower). */
	highRes: boolean;
	/** Cut after each label. */
	autoCut: boolean;
	/** Leave the last label uncut so the next print starts on the same tape (saves tape). */
	chainPrint: boolean;
	/** Never cut, e.g. fabric tape. */
	specialTape: boolean;
	/** Print mirrored, for the back of clear tape. */
	mirror: boolean;
}

export const DEFAULT_PTOUCH_OPTIONS: PtouchOptions = {
	copies: 1,
	highRes: false,
	autoCut: true,
	chainPrint: false,
	specialTape: false,
	mirror: false
};

const SETTING = 'ptouch_print_options';

/** Saved options, with defaults for anything missing or malformed. */
export function normalizeOptions(v: unknown): PtouchOptions {
	const o = (v && typeof v === 'object' ? v : {}) as Record<string, unknown>;
	const bool = (k: keyof PtouchOptions) =>
		typeof o[k] === 'boolean' ? (o[k] as boolean) : (DEFAULT_PTOUCH_OPTIONS[k] as boolean);
	const copies = Number(o.copies);
	return {
		copies: Number.isInteger(copies) && copies >= 1 ? Math.min(99, copies) : 1,
		highRes: bool('highRes'),
		autoCut: bool('autoCut'),
		chainPrint: bool('chainPrint'),
		specialTape: bool('specialTape'),
		mirror: bool('mirror')
	};
}

/** The options used last time (kept on the server, so every device starts from them). */
export async function loadPtouchOptions(): Promise<PtouchOptions> {
	const s = await getJson<SettingResponse>(`/setting/${SETTING}`);
	return normalizeOptions(parseSetting<unknown>(s, {}));
}

export function savePtouchOptions(o: PtouchOptions): Promise<unknown> {
	return setSetting(SETTING, normalizeOptions(o));
}

/** Tape widths the 24 mm P-touch models take, in mm. */
export const TAPE_WIDTHS = [3.5, 6, 9, 12, 18, 24] as const;

/** The tape a label is designed for: the width closest to the label's height. */
export function tapeForLabel(heightMm: number): number {
	return TAPE_WIDTHS.reduce((best, w) => (Math.abs(w - heightMm) < Math.abs(best - heightMm) ? w : best));
}

/** A label as the server wants it: rows top to bottom, 8 pixels per byte, MSB first, 1 = black. */
export interface PtouchBitmap {
	width: number;
	height: number;
	data: string;
}

/**
 * Turn RGBA pixels rendered at 360 dpi into a 1-bit bitmap at 180 dpi across the tape and
 * 180 dpi (or 360 dpi in high resolution) along it, averaging each block before thresholding
 * so small text keeps its shape.
 */
export function packBitmap(
	rgba: Uint8ClampedArray,
	srcW: number,
	srcH: number,
	highRes: boolean
): { width: number; height: number; bytes: Uint8Array } {
	const fx = highRes ? 1 : 2;
	const fy = 2;
	const width = Math.max(1, Math.floor(srcW / fx));
	const height = Math.max(1, Math.floor(srcH / fy));
	const rowBytes = Math.ceil(width / 8);
	const bytes = new Uint8Array(rowBytes * height);
	for (let y = 0; y < height; y++) {
		for (let x = 0; x < width; x++) {
			let sum = 0;
			let n = 0;
			for (let dy = 0; dy < fy; dy++) {
				for (let dx = 0; dx < fx; dx++) {
					const sx = x * fx + dx;
					const sy = y * fy + dy;
					if (sx >= srcW || sy >= srcH) continue;
					const i = (sy * srcW + sx) * 4;
					const a = rgba[i + 3] / 255;
					const r = rgba[i] * a + 255 * (1 - a);
					const g = rgba[i + 1] * a + 255 * (1 - a);
					const b = rgba[i + 2] * a + 255 * (1 - a);
					sum += 0.299 * r + 0.587 * g + 0.114 * b;
					n++;
				}
			}
			if (n && sum / n <= MONO_CUTOFF) bytes[y * rowBytes + (x >> 3)] |= 0x80 >> (x & 7);
		}
	}
	return { width, height, bytes };
}

function toBase64(bytes: Uint8Array): string {
	let s = '';
	for (let i = 0; i < bytes.length; i += 0x8000) {
		s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
	}
	return btoa(s);
}

/** Render each label for a P-touch. */
export async function ptouchBitmaps(
	design: LabelDesign,
	bindings: LabelBinding[],
	baseUrl: string,
	highRes: boolean
): Promise<PtouchBitmap[]> {
	const logos = await designLogos(design, bindings);
	return bindings.map((b) => {
		const canvas = renderLabelCanvas(design, b, baseUrl, logos, 360);
		const ctx = canvas.getContext('2d');
		if (!ctx) throw new Error('Canvas unavailable');
		const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
		const packed = packBitmap(img.data, canvas.width, canvas.height, highRes);
		return { width: packed.width, height: packed.height, data: toBase64(packed.bytes) };
	});
}
