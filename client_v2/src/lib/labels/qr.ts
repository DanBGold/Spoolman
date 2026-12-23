import QRCode from 'qrcode';
import type { QrElement, LabelKind } from './types';
import { resolveTemplate, type LabelBinding } from './template';

// QR content + geometry. The QR encodes a link back to the label's subject — a
// spool for spool labels, a filament for filament labels. The first two forms are
// understood by Spoolman's scanner ($lib/utils/spoolCode.ts):
//   scheme → WEB+SPOOLMAN:S-<id> / F-<id>              (compact custom URI)
//   url    → /spool/show/<id> or /filament/show/<id>   (no host, so a label stays
//            valid when the server's address changes; the scanner adds the base URL)
//   custom → the element's urlTemplate                 (user-supplied, {id} and
//            label fields like {filament.id} substituted)
// A custom target is meant for a third-party app or host and won't scan back
// into Spoolman.
// A location label's QR holds only the location text (e.g. `A:2:1`), whatever
// the encoding: it's scanned from a spool to assign the spool there.

export interface QrContext {
	baseUrl: string;
	/** Whether the {id} refers to a spool or a filament. Defaults to `spool`. */
	kind?: LabelKind;
}

/** Build the string encoded in a QR element for a given subject id. */
export function qrContent(
	el: QrElement,
	id: number | string,
	ctx: QrContext,
	binding?: LabelBinding
): string {
	if (ctx.kind === 'location') return String(id);
	const content = qrTemplate(el, ctx).replace('{id}', String(id));
	// A custom target can also reference label fields, e.g. a spool label whose QR
	// opens the filament page via {filament.id} (#1152).
	return el.encoding === 'custom' && binding ? resolveTemplate(content, binding) : content;
}

/**
 * The same string as {@link qrContent}, but with a literal `{id}` where the
 * subject id goes — used for the encoding preview in the element inspector.
 */
export function qrTemplate(el: QrElement, ctx: QrContext): string {
	if (ctx.kind === 'location') return '{id}';
	if (el.encoding === 'custom') {
		return el.urlTemplate ?? '';
	}
	if (el.encoding === 'url') {
		return pathTemplate(ctx);
	}
	return `WEB+SPOOLMAN:${schemePrefix(ctx)}-{id}`;
}

/** Site-relative path of the label's subject, with a literal `{id}`. */
function pathTemplate(ctx: QrContext): string {
	return `/${showPath(ctx)}/show/{id}`;
}

/** The full web link to the label's subject, with a literal `{id}`. Used as the
 * starting point when the user switches an element to a custom template. */
export function defaultUrlTemplate(ctx: QrContext): string {
	return webRoot(ctx) + pathTemplate(ctx);
}

function webRoot(ctx: QrContext): string {
	const root = ctx.baseUrl || (typeof window !== 'undefined' ? window.location.origin : '');
	return root.replace(/\/$/, '');
}
/** Route segment for the browser link: `spool` or `filament`. */
function showPath(ctx: QrContext): 'spool' | 'filament' {
	return ctx.kind === 'filament' ? 'filament' : 'spool';
}
/** Compact-scheme entity prefix: `S` for spools, `F` for filaments. */
function schemePrefix(ctx: QrContext): 'S' | 'F' {
	return ctx.kind === 'filament' ? 'F' : 'S';
}

/** A square boolean module grid for the given text. */
export function qrModules(
	text: string,
	ec: QrElement['ec']
): { count: number; dark: (r: number, c: number) => boolean } {
	const qr = QRCode.create(text || ' ', { errorCorrectionLevel: ec });
	const count = qr.modules.size;
	const data = qr.modules.data;
	return {
		count,
		dark: (r, c) => data[r * count + c] === 1
	};
}

/**
 * SVG path `data` (in mm) for the dark modules of a QR code that fits in a
 * `sizeMm × sizeMm` box. Rendered as a single Konva.Path so it stays crisp at
 * any export DPI. Returns an empty string if the text can't be encoded.
 */
export function qrPathData(text: string, ec: QrElement['ec'], sizeMm: number): string {
	let grid: { count: number; dark: (r: number, c: number) => boolean };
	try {
		grid = qrModules(text, ec);
	} catch {
		return '';
	}
	const m = sizeMm / grid.count;
	let d = '';
	for (let r = 0; r < grid.count; r++) {
		for (let c = 0; c < grid.count; c++) {
			if (grid.dark(r, c)) {
				const x = c * m;
				const y = r * m;
				d += `M${x} ${y}h${m}v${m}h${-m}z`;
			}
		}
	}
	return d;
}
