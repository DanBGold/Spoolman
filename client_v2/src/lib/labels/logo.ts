import { asset } from '$app/paths';
import type { QrElement } from './types';

// Logos drawn in the centre of QR codes: the built-in Spoolman logo plus any the
// user uploaded (stored in the `label_logos` setting, see stores/labelLogos).

/** Id of the built-in Spoolman logo (static/spoolman.svg). */
export const BUILTIN_LOGO_ID = 'spoolman';
/** QR logo choice meaning "the label's vendor's logo" (Vendor › QR label logo). */
export const VENDOR_LOGO = 'vendor';

/** The logo a label element would draw for one label, before loading: QR codes use the
 * vendor's QR logo, Logo elements the vendor's label logo. */
export function elementLogoId(
	el: { type: string; logo?: boolean; logoId?: string },
	vendor: { labelLogo?: string; labelVendorLogo?: string } | undefined
): string | null {
	if (el.type === 'qr')
		return resolveLogoId(qrLogoId(el as Pick<QrElement, 'logo' | 'logoId'>), vendor?.labelLogo);
	if (el.type === 'logo') return resolveLogoId(el.logoId || null, vendor?.labelVendorLogo);
	return null;
}

/** The actual logo a QR choice draws for one label: the vendor choice resolves to that
 * vendor's logo (none if it has none or there's no vendor). */
export function resolveLogoId(choice: string | null, vendorLogo: string | undefined | null): string | null {
	if (choice === VENDOR_LOGO) return vendorLogo || null;
	return choice;
}

export interface LabelLogo {
	id: string;
	name: string;
	/** A small PNG as a data: URL. */
	dataUrl: string;
}

/** The logo a QR element shows, or null for none. Older designs only have `logo: true`,
 * which meant the Spoolman logo. */
export function qrLogoId(el: Pick<QrElement, 'logo' | 'logoId'>): string | null {
	if (!el.logo) return null;
	return el.logoId || BUILTIN_LOGO_ID;
}

const images = new Map<string, Promise<HTMLImageElement>>();

/** Load an image once per source and reuse it for every canvas and print job. */
export function loadImage(src: string): Promise<HTMLImageElement> {
	let p = images.get(src);
	if (!p) {
		p = new Promise((resolve, reject) => {
			const img = new Image();
			img.onload = () => resolve(img);
			img.onerror = reject;
			img.src = src;
		});
		images.set(src, p);
		p.catch(() => images.delete(src));
	}
	return p;
}

export function getLogoImage(): Promise<HTMLImageElement> {
	return loadImage(asset('/spoolman.svg'));
}

/** Image source for a logo id, or null if it no longer exists. */
export function logoSrc(id: string, uploaded: LabelLogo[]): string | null {
	if (id === BUILTIN_LOGO_ID) return asset('/spoolman.svg');
	return uploaded.find((l) => l.id === id)?.dataUrl ?? null;
}

/** Load the images for these logo ids; missing or broken logos are left out. */
export async function loadLogoImages(
	ids: Iterable<string>,
	uploaded: LabelLogo[]
): Promise<Map<string, HTMLImageElement>> {
	const out = new Map<string, HTMLImageElement>();
	await Promise.all(
		[...new Set(ids)].map(async (id) => {
			const src = logoSrc(id, uploaded);
			if (!src) return;
			try {
				out.set(id, await loadImage(src));
			} catch {
				// a broken image just isn't drawn
			}
		})
	);
	return out;
}

/** Fit an image inside a w×h box (in the box's units), keeping its shape, centred. */
export function fitInBox(imgW: number, imgH: number, boxW: number, boxH: number) {
	const iw = imgW || 1;
	const ih = imgH || 1;
	const scale = Math.min(boxW / iw, boxH / ih);
	const w = iw * scale;
	const h = ih * scale;
	return { w, h, dx: (boxW - w) / 2, dy: (boxH - h) / 2 };
}

/** Fit an image inside a square box (in the box's units), keeping its shape, centred. */
export function fitInSquare(imgW: number, imgH: number, box: number) {
	const scale = box / Math.max(imgW || 1, imgH || 1);
	const w = (imgW || 1) * scale;
	const h = (imgH || 1) * scale;
	return { w, h, dx: (box - w) / 2, dy: (box - h) / 2 };
}

/** Longest side, in pixels, uploaded logos are scaled down to before storing — enough
 * for a logo about an inch across at 600 dpi. */
export const LOGO_MAX_PX = 600;

/**
 * Turn an uploaded image file into a stored logo: decoded, scaled down to at most
 * {@link LOGO_MAX_PX} on its longest side, and saved as PNG when it has transparency
 * (keeps the see-through parts) or as a much smaller JPEG when it doesn't.
 */
export async function fileToLogoDataUrl(file: File): Promise<string> {
	const url = URL.createObjectURL(file);
	try {
		const img = await new Promise<HTMLImageElement>((resolve, reject) => {
			const i = new Image();
			i.onload = () => resolve(i);
			i.onerror = () => reject(new Error('the file is not an image this browser can open'));
			i.src = url;
		});
		// SVGs without a size report 0; draw those at the maximum size.
		const w0 = img.naturalWidth || LOGO_MAX_PX;
		const h0 = img.naturalHeight || LOGO_MAX_PX;
		const scale = Math.min(1, LOGO_MAX_PX / Math.max(w0, h0));
		const canvas = document.createElement('canvas');
		canvas.width = Math.max(1, Math.round(w0 * scale));
		canvas.height = Math.max(1, Math.round(h0 * scale));
		const ctx = canvas.getContext('2d');
		if (!ctx) throw new Error('canvas unavailable');
		ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
		if (hasTransparency(ctx.getImageData(0, 0, canvas.width, canvas.height).data)) {
			return canvas.toDataURL('image/png');
		}
		// JPEG has no transparency: paint on white first so nothing turns black.
		const flat = document.createElement('canvas');
		flat.width = canvas.width;
		flat.height = canvas.height;
		const fctx = flat.getContext('2d');
		if (!fctx) throw new Error('canvas unavailable');
		fctx.fillStyle = '#ffffff';
		fctx.fillRect(0, 0, flat.width, flat.height);
		fctx.drawImage(canvas, 0, 0);
		return flat.toDataURL('image/jpeg', 0.9);
	} finally {
		URL.revokeObjectURL(url);
	}
}

/** Whether any pixel is (partly) see-through. */
export function hasTransparency(rgba: Uint8ClampedArray): boolean {
	for (let i = 3; i < rgba.length; i += 4) if (rgba[i] < 255) return true;
	return false;
}
