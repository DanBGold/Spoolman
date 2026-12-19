import Konva from 'konva';
import { labelKind, type LabelDesign, type PrintLayout } from './types';
import type { LabelBinding } from './template';
import { elementToShape, fittedTextConfig, qrLogoBox } from './render';
import { elementLogoId, fitInBox, fitInSquare, loadLogoImages } from './logo';
import { labelLogos } from '$lib/stores/labelLogos.svelte';
import { layoutMargin, paperSize, sheetGrid, pxPerMmForDpi } from './paper';
import { resolveExportFormat, type ExportedFile, type RenderedLabel } from './export';

// Renders a design to high-DPI raster images and lays them out for printing.
// Rendering is done imperatively with raw Konva (sharing elementToShape with the
// declarative editor) so we can rasterize many spools without mounting Svelte
// components. Output is composed into an off-screen print container measured in
// millimeters, then handed to the browser's print dialog. The same rasters back
// the file export, which downloads one file per label instead — in whichever
// format the layout selects (see ./export for the format registry).

/** Used for designs saved before `dpi` existed, and as the floor/ceiling guard. */
const DEFAULT_DPI = 300;
const MIN_DPI = 72;
const MAX_DPI = 1200;

/** Clamp a layout's dpi to something we can actually rasterize. */
export function resolveDpi(layout: Pick<PrintLayout, 'dpi'>): number {
	const dpi = layout.dpi ?? DEFAULT_DPI;
	if (!Number.isFinite(dpi)) return DEFAULT_DPI;
	return Math.min(MAX_DPI, Math.max(MIN_DPI, Math.round(dpi)));
}

/** Rasterize one label (bound to a spool) to a PNG data URL at the given DPI. */
/** Grey level (0-255) at or below which a dot prints black in monochrome mode. A
 * little above the midpoint, so thin strokes keep their weight instead of thinning. */
export const MONO_CUTOFF = 160;

/**
 * Turn RGBA pixels into pure black/white in place (luminance at or below `cutoff`
 * becomes black, anything else white, fully opaque).
 */
export function thresholdToMono(data: Uint8ClampedArray, cutoff = MONO_CUTOFF): void {
	for (let i = 0; i < data.length; i += 4) {
		// Composite over white first so transparent pixels count as paper.
		const a = data[i + 3] / 255;
		const r = data[i] * a + 255 * (1 - a);
		const g = data[i + 1] * a + 255 * (1 - a);
		const b = data[i + 2] * a + 255 * (1 - a);
		const v = 0.299 * r + 0.587 * g + 0.114 * b <= cutoff ? 0 : 255;
		data[i] = data[i + 1] = data[i + 2] = v;
		data[i + 3] = 255;
	}
}

/** The logo images a design's QR codes need, loaded ahead of rendering. */
export async function designLogos(
	design: LabelDesign,
	bindings: LabelBinding[]
): Promise<Map<string, HTMLImageElement>> {
	// "Vendor's logo" needs each label's own vendor logo, so resolve per label.
	const ids = design.elements.flatMap((el) =>
		(bindings.length ? bindings : [{}]).flatMap((b: LabelBinding) => {
			const id = elementLogoId(el, b.vendor);
			return id ? [id] : [];
		})
	);
	if (ids.length === 0) return new Map();
	await labelLogos.load();
	return loadLogoImages(ids, labelLogos.logos);
}

export function renderLabelDataUrl(
	design: LabelDesign,
	binding: LabelBinding,
	baseUrl: string,
	logos: Map<string, HTMLImageElement>,
	dpi: number = DEFAULT_DPI,
	monochrome = false
): string {
	const canvas = renderLabelCanvas(design, binding, baseUrl, logos, dpi);
	if (monochrome) {
		const ctx = canvas.getContext('2d');
		if (ctx) {
			const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
			thresholdToMono(img.data);
			ctx.putImageData(img, 0, 0);
		}
	}
	return canvas.toDataURL('image/png');
}

/** Rasterize one label onto a canvas at the given DPI (white background). */
export function renderLabelCanvas(
	design: LabelDesign,
	binding: LabelBinding,
	baseUrl: string,
	logos: Map<string, HTMLImageElement>,
	dpi: number = DEFAULT_DPI
): HTMLCanvasElement {
	const pxPerMm = pxPerMmForDpi(dpi);
	const width = design.label.w * pxPerMm;
	const height = design.label.h * pxPerMm;

	const container = document.createElement('div');
	container.style.cssText = 'position:absolute;left:-100000px;top:0;';
	document.body.appendChild(container);

	const stage = new Konva.Stage({ container, width, height });
	const layer = new Konva.Layer({ scaleX: pxPerMm, scaleY: pxPerMm });
	// White paper background so the QR always has quiet-zone contrast.
	layer.add(new Konva.Rect({ x: 0, y: 0, width: design.label.w, height: design.label.h, fill: '#ffffff' }));

	const kind = labelKind(design);
	for (const el of design.elements) {
		const spec = elementToShape(el, { binding, baseUrl, kind });
		if (spec.kind === 'qr') {
			const group = new Konva.Group({ x: spec.x, y: spec.y });
			group.add(new Konva.Rect({ x: 0, y: 0, width: spec.size, height: spec.size, fill: '#ffffff' }));
			group.add(new Konva.Path({ data: spec.pathData, fill: '#000000' }));
			const logoImage = spec.logo ? logos.get(spec.logo) : undefined;
			if (logoImage) {
				const box = qrLogoBox(spec.size);
				const fit = fitInSquare(logoImage.naturalWidth, logoImage.naturalHeight, box.logo);
				group.add(
					new Konva.Rect({ x: box.padXY, y: box.padXY, width: box.pad, height: box.pad, fill: '#ffffff' })
				);
				group.add(
					new Konva.Image({
						image: logoImage,
						x: box.logoXY + fit.dx,
						y: box.logoXY + fit.dy,
						width: fit.w,
						height: fit.h
					})
				);
			}
			layer.add(group);
		} else if (spec.kind === 'text') {
			layer.add(new Konva.Text(spec.config));
		} else if (spec.kind === 'textclip') {
			const group = new Konva.Group({
				x: spec.x,
				y: spec.y,
				clipX: 0,
				clipY: 0,
				clipWidth: spec.width,
				clipHeight: spec.clipHeight
			});
			group.add(new Konva.Text(spec.config));
			layer.add(group);
		} else if (spec.kind === 'logo') {
			const logoImage = spec.logo ? logos.get(spec.logo) : undefined;
			if (logoImage) {
				const fit = fitInBox(logoImage.naturalWidth, logoImage.naturalHeight, spec.w, spec.h);
				layer.add(
					new Konva.Image({
						image: logoImage,
						x: spec.x + fit.dx,
						y: spec.y + fit.dy,
						width: fit.w,
						height: fit.h
					})
				);
			} else if (spec.fallbackText) {
				layer.add(new Konva.Text(fittedTextConfig(spec.fallbackText, spec.x, spec.y, spec.w, spec.h)));
			}
		} else {
			layer.add(new Konva.Rect(spec.config));
		}
	}
	stage.add(layer);
	layer.draw();

	const canvas = stage.toCanvas({ pixelRatio: 1 });
	stage.destroy();
	container.remove();
	return canvas;
}

function waitForImages(root: HTMLElement): Promise<void> {
	const imgs = Array.from(root.querySelectorAll('img'));
	return Promise.all(
		imgs.map(
			(img) =>
				new Promise<void>((resolve) => {
					if (img.complete) resolve();
					else {
						img.onload = () => resolve();
						img.onerror = () => resolve();
					}
				})
		)
	).then(() => undefined);
}

interface PrintJob {
	design: LabelDesign;
	bindings: LabelBinding[];
	layout: PrintLayout;
	baseUrl: string;
}

/**
 * Render the selected spools' labels and open the print dialog. Sheet mode tiles
 * many labels per page (honoring margins/spacing/skip); label mode emits one
 * exact-size page per label.
 */
/** One raster per selected label, repeated for the layout's copies. */
async function renderItems({ design, bindings, layout, baseUrl }: PrintJob): Promise<(string | null)[]> {
	const logoImages = await designLogos(design, bindings);
	const dpi = resolveDpi(layout);
	const urls = bindings.map((b) =>
		renderLabelDataUrl(design, b, baseUrl, logoImages, dpi, layout.monochrome)
	);
	const items: (string | null)[] = [];
	for (const url of urls) for (let c = 0; c < Math.max(1, layout.copies); c++) items.push(url);
	return items;
}

/**
 * The same pages as `printLabels`, as one self-contained HTML document (the label
 * images are inlined) for printing on the server's printer. Unlike the browser
 * dialog, a server-side renderer can't ask which paper is loaded, so sheet mode
 * gets an explicit page size from the layout's paper.
 */
export async function buildLabelPrintDocument(job: PrintJob): Promise<string> {
	const { design, layout } = job;
	const items = await renderItems(job);
	const root = document.createElement('div');
	root.className = layout.monochrome ? 'label-print-root mono' : 'label-print-root';
	let size: string;
	if (layout.mode === 'label') {
		buildLabelPages(root, items, design);
		size = `${design.label.w}mm ${design.label.h}mm`;
	} else {
		buildSheetPages(root, items, design, layout);
		const paper = paperSize(layout);
		size = `${paper.w}mm ${paper.h}mm`;
	}
	const css =
		`@page { size: ${size}; margin: 0; } ` +
		'html, body { margin: 0; padding: 0; background: #fff; } ' +
		'.label-print-page { page-break-after: always; break-after: page; } ' +
		'.label-print-page:last-child { page-break-after: auto; break-after: auto; } ' +
		// Black & white labels are drawn dot-for-dot: scale without smoothing.
		'.mono img { image-rendering: pixelated; }';
	return (
		'<!DOCTYPE html><html><head><meta charset="utf-8"><title>Spoolman labels</title>' +
		`<style>${css}</style></head><body>${root.outerHTML}</body></html>`
	);
}

/**
 * Render the selected spools' labels and open the print dialog. Sheet mode tiles
 * many labels per page (honoring margins/spacing/skip); label mode emits one
 * exact-size page per label.
 */
export async function printLabels(job: PrintJob): Promise<void> {
	const { design, layout } = job;
	// One raster per spool, reused across copies.
	const items = await renderItems(job);

	const root = document.createElement('div');
	root.className = layout.monochrome ? 'label-print-root mono' : 'label-print-root';

	const style = document.createElement('style');
	if (layout.mode === 'label') {
		buildLabelPages(root, items, design);
		style.textContent = pageCss(`${design.label.w}mm ${design.label.h}mm`);
	} else {
		buildSheetPages(root, items, design, layout);
		// `size: auto`, as v1 did. A fixed size makes the browser pick the orientation
		// and (in Chromium) hide the picker, and label printer drivers disagree on which
		// way round a roll is, so any fixed choice prints rotated for someone (#1149).
		style.textContent = pageCss('auto');
	}

	document.body.appendChild(style);
	document.body.appendChild(root);
	await waitForImages(root);

	const cleanup = () => {
		root.remove();
		style.remove();
		window.removeEventListener('afterprint', cleanup);
	};
	window.addEventListener('afterprint', cleanup);
	window.print();
	// Fallback cleanup for browsers that don't fire afterprint.
	setTimeout(cleanup, 60000);
}

/**
 * Above this many labels, deliver a single zip instead of a burst of downloads.
 * Browsers throttle (and eventually drop) rapid programmatic downloads, and a
 * dozen separate "keep/discard" prompts is miserable anyway — but for a couple of
 * labels a plain PNG is friendlier than making the user unzip something.
 */
export const ZIP_THRESHOLD = 5;

/** Trigger a browser download of `url` under the given filename. */
function downloadUrl(url: string, filename: string) {
	const link = document.createElement('a');
	link.href = url;
	link.download = filename;
	document.body.appendChild(link);
	link.click();
	link.remove();
}

/** Download `bytes` as a file, cleaning the object URL up afterwards. */
function downloadBytes(bytes: Uint8Array, name: string, mimeType: string) {
	const url = URL.createObjectURL(new Blob([bytes as BlobPart], { type: mimeType }));
	downloadUrl(url, name);
	// Revoking immediately can cancel an in-flight download in some browsers.
	setTimeout(() => URL.revokeObjectURL(url), 60000);
}

/**
 * Render the selected spools' labels and encode them into the layout's export
 * format, one file per label, each sized by the design. Only `dpi` and
 * `exportFormat` are read from the layout — the sheet geometry is deliberately
 * ignored, since an exported file is meant to be fed to a label printer app or an
 * image editor, where a tiled A4 sheet would just have to be cut apart again.
 * Copies are ignored too: the files would be byte-identical.
 *
 * Small exports download as individual files; anything past `ZIP_THRESHOLD`
 * arrives as one zip.
 */
export async function exportLabels({ design, bindings, layout, baseUrl }: PrintJob): Promise<void> {
	if (bindings.length === 0) return;
	const logoImages = await designLogos(design, bindings);
	const dpi = resolveDpi(layout);
	const kind = labelKind(design);
	const format = resolveExportFormat(layout.exportFormat);

	// Subject ids are unique (the selection is a Set), so these names never collide.
	const files: ExportedFile[] = [];
	for (const b of bindings) {
		const subject =
			kind === 'location'
				? (b.location?.name ?? '').replace(/[^\w.-]+/g, '_')
				: kind === 'filament'
					? b.filament?.id
					: b.spool?.id;
		const name = `spoolman-${kind}-label-${subject}`;
		const dataUrl = renderLabelDataUrl(design, b, baseUrl, logoImages, dpi, layout.monochrome);
		const rendered: RenderedLabel = {
			name,
			dataUrl,
			base64: dataUrl.slice(dataUrl.indexOf(',') + 1),
			widthMm: design.label.w,
			heightMm: design.label.h,
			dpi
		};
		files.push({
			name: `${name}.${format.extension}`,
			bytes: await format.encode(rendered),
			mimeType: format.mimeType
		});
	}

	if (files.length <= ZIP_THRESHOLD) {
		for (const f of files) {
			downloadBytes(f.bytes, f.name, f.mimeType);
			// Space the clicks out so the browser actually delivers every file.
			if (files.length > 1) await new Promise((r) => setTimeout(r, 150));
		}
		return;
	}

	// Loaded on demand: a zip encoder is dead weight for everyone who never
	// exports a large batch.
	const { zipSync } = await import('fflate');
	const entries: Record<string, Uint8Array> = {};
	for (const f of files) entries[f.name] = f.bytes;
	const zipped = zipSync(entries, { level: format.zipLevel });
	downloadBytes(zipped, 'spoolman-labels.zip', 'application/zip');
}

/** Insets in mm to push a label's content in from each edge (for the safe-zone). */
interface Inset {
	t: number;
	r: number;
	b: number;
	l: number;
}

function labelImg(url: string, w: number, h: number, inset?: Inset): HTMLImageElement {
	const img = document.createElement('img');
	img.src = url;
	const t = inset?.t ?? 0;
	const r = inset?.r ?? 0;
	const b = inset?.b ?? 0;
	const l = inset?.l ?? 0;
	// Shrink and offset the raster to keep the whole label inside the printable
	// area of an edge cell; interior cells get no inset and render at full size.
	// The raster has a fixed aspect ratio, so the inset box gets `object-fit:
	// contain` — sizing width and height independently would squash the label
	// (a 1.5mm top/bottom safe-zone on a 34mm label is a 9% vertical squeeze).
	// Clamped so a box that an over-large inset drove negative just disappears
	// instead of falling back to the intrinsic size.
	const boxW = Math.max(0, w - l - r);
	const boxH = Math.max(0, h - t - b);
	img.style.cssText = `width:${boxW}mm;height:${boxH}mm;object-fit:contain;margin:${t}mm ${r}mm ${b}mm ${l}mm;display:block;`;
	return img;
}

function buildLabelPages(root: HTMLElement, items: (string | null)[], design: LabelDesign) {
	for (const url of items) {
		if (!url) continue;
		const page = document.createElement('div');
		page.className = 'label-print-page';
		page.style.cssText = `width:${design.label.w}mm;height:${design.label.h}mm;overflow:hidden;`;
		page.appendChild(labelImg(url, design.label.w, design.label.h));
		root.appendChild(page);
	}
}

function buildSheetPages(
	root: HTMLElement,
	items: (string | null)[],
	design: LabelDesign,
	layout: PrintLayout
) {
	const grid = sheetGrid(layout, design.label);
	const page = paperSize(layout);
	const margin = layoutMargin(layout);
	const { w: lw, h: lh } = design.label;

	// The label size is fixed by the design, so we place those fixed-size labels on
	// a grid anchored at the top-left margin, with the user's column count and gaps.
	// Sticker sheets are die-cut at fixed positions, so we align to the margin rather
	// than centering. The safe-zone (`layout.safe`) never moves this grid — it only
	// pushes the content of the outer labels inward by however much it exceeds the
	// corresponding margin, so a printer that can't reach the paper edge won't clip
	// them (matches the v1 behavior).
	const overSafe = (safe: number, margin: number) => Math.max(0, safe - margin);
	const lastRow = grid.rows - 1;
	const lastCol = grid.cols - 1;

	// Prepend blank cells so labels start after the skipped positions.
	const cells: (string | null)[] = [...Array(Math.max(0, layout.skip)).fill(null), ...items];
	const pageCount = Math.max(1, Math.ceil(cells.length / grid.perPage));

	for (let p = 0; p < pageCount; p++) {
		const pageEl = document.createElement('div');
		pageEl.className = 'label-print-page';
		pageEl.style.cssText = `position:relative;width:${page.w}mm;height:${page.h}mm;overflow:hidden;`;

		for (let i = 0; i < grid.perPage; i++) {
			const url = cells[p * grid.perPage + i];
			if (!url) continue;
			const col = i % grid.cols;
			const row = Math.floor(i / grid.cols);
			const x = margin.l + col * (lw + layout.spacing.h);
			const y = margin.t + row * (lh + layout.spacing.v);
			const inset: Inset = {
				l: col === 0 ? overSafe(layout.safe.l, margin.l) : 0,
				r: col === lastCol ? overSafe(layout.safe.r, margin.r) : 0,
				t: row === 0 ? overSafe(layout.safe.t, margin.t) : 0,
				b: row === lastRow ? overSafe(layout.safe.b, margin.b) : 0
			};
			const cell = document.createElement('div');
			cell.style.cssText =
				`position:absolute;left:${x}mm;top:${y}mm;width:${lw}mm;height:${lh}mm;overflow:hidden;` +
				(layout.border === 'border' ? 'outline:0.2mm solid #bbb;' : '');
			cell.appendChild(labelImg(url, lw, lh, inset));
			pageEl.appendChild(cell);
		}
		root.appendChild(pageEl);
	}
}

function pageCss(size: string): string {
	return `
		@media screen { .label-print-root { display: none; } }
		@media print {
			@page { size: ${size}; margin: 0; }
			html, body { margin: 0 !important; padding: 0 !important; background: #fff !important; }
			body > *:not(.label-print-root) { display: none !important; }
			.label-print-root { display: block !important; }
			.label-print-page { page-break-after: always; break-after: page; }
			.label-print-page:last-child { page-break-after: auto; break-after: auto; }
			.label-print-root.mono img { image-rendering: pixelated; }
		}
	`;
}
