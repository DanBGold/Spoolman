<script lang="ts">
	import { untrack } from 'svelte';
	import Button from '$components/Button.svelte';
	import Pagination from '$components/Pagination.svelte';
	import NumberInput from '../NumberInput.svelte';
	import LengthInput from './LengthInput.svelte';
	import { formatSize } from '$lib/labels/units';
	import LabelCanvas from './LabelCanvas.svelte';
	import { labelKind, type LabelKind, type LabelDesign } from '$lib/labels/types';
	import type { LabelBinding } from '$lib/labels/template';
	import { PAPER_NAMES, layoutMargin, paperSize, sheetGrid } from '$lib/labels/paper';
	import { printLabels, exportLabels, buildLabelPrintDocument, ZIP_THRESHOLD } from '$lib/labels/print';
	import { serverPrinter, SYSTEM_PRINT } from '$lib/stores/serverPrinter.svelte';
	import PrintTargetSelect from '$components/PrintTargetSelect.svelte';
	import { EXPORT_FORMATS, resolveExportFormat } from '$lib/labels/export';
	import { spoolSource } from '$lib/api/spoolSource';
	import { searchAll } from '$lib/api/search';
	import { isAbortError } from '$lib/api/http';
	import { inventory } from '$lib/stores/inventory.svelte';
	import { settings } from '$lib/stores/settings.svelte';
	import type { Spool, Filament } from '$lib/types';
	import * as m from '$lib/paraglide/messages';
	import { initialSpoolSelection, saveSpoolSelection } from '$lib/labels/selection';
	import { FieldType } from '$lib/api/fields';
	import {
		locationFields,
		locationFromParts,
		locationProblem,
		type LocationConfig
	} from '$lib/labels/location';
	import { printQueue } from '$lib/stores/printQueue.svelte';
	import { fields } from '$lib/stores/fields.svelte';
	import PtouchPrintDialog from './PtouchPrintDialog.svelte';
	import ConfirmDialog from '$components/ConfirmDialog.svelte';
	import {
		DEFAULT_PTOUCH_OPTIONS,
		loadPtouchOptions,
		ptouchBitmaps,
		savePtouchOptions,
		tapeForLabel,
		type PtouchOptions
	} from '$lib/labels/ptouch';

	interface Props {
		design: LabelDesign;
		preselected?: number[];
	}
	let { design = $bindable(), preselected = [] }: Props = $props();

	// Whether we're picking spools or filaments to print. Spool labels bind to a
	// spool (+ its filament/vendor); filament labels bind directly to a filament.
	const kind = $derived(labelKind(design));

	// The print layout lives on the design itself, so edits here dirty the design
	// and are saved (and recalled) with it — different labels want different sheets.
	const layout = $derived(design.layout);

	// Remembered across visits, so opening the page from another spool adds to it.
	let selected = $state<Set<number>>(initialSpoolSelection(untrack(() => preselected)));
	$effect(() => saveSpoolSelection(selected));

	// Spools marked "needs a new label" (on any device) start out ticked.
	$effect(() => {
		printQueue
			.refresh()
			.then((ids) => {
				if (ids.length) selected = new Set([...untrack(() => selected), ...ids]);
			})
			.catch((e) => console.error('Failed to load the spools marked for printing', e));
	});
	// A ticked spool that isn't on a loaded page (marked elsewhere, or deep-linked) is
	// fetched, so it prints and previews like the rest.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- bookkeeping only, nothing renders from it
	const requested = new Set<number>();
	$effect(() => {
		for (const id of selected) {
			if (requested.has(id) || inventory.spoolById(id)) continue;
			requested.add(id);
			spoolSource.fetchSpool(id).catch((e) => console.error(`Failed to load spool ${id}`, e));
		}
	});
	let search = $state('');
	// Default to newest-first so items you just added sit at the top of the list,
	// the common case when printing labels for a fresh batch.
	let sort = $state<'newest' | 'id'>('newest');
	let loading = $state(true);
	let searching = $state(false);
	let printing = $state(false);
	let saving = $state(false);

	// The full inventory can be thousands of spools or filaments, so loading it all
	// up front was an extremely heavy query. Instead the list shows one page at a time and
	// search pulls in anything else on demand. Pages rather than infinite scroll so
	// "All" stays honest: it adds the page you are looking at.
	const PAGE = 100;
	// "Recent" must still cover every spool added in the last 24h, past the first
	// page too, so it has its own newest-first loader. MAX_RECENT caps it so a huge
	// same-day import can't recreate the original heavy load.
	const MAX_RECENT = 1000;
	// Color-similarity threshold for the search (a query like "#ff0000" or "red"
	// also runs a color match); matches the value used by the library picker.
	const COLOR_THRESHOLD = 20;
	// Printing labels means "every match", not the search box's top few: ask the
	// server for up to its maximum instead of its default of 20 per category.
	const SEARCH_LIMIT = 1000;

	// IDs of the current page, of the recently added spools, and of the current
	// search result (null when not searching). All index into the reactive inventory
	// cache, so the list stays live as spools are edited or removed.
	let pageIds = $state<number[]>([]);
	let pageFIds = $state<string[]>([]);
	let resultFIds = $state<string[] | null>(null);
	let recentIds = $state<number[]>([]);
	let resultIds = $state<number[] | null>(null);
	let pageNo = $state(1);
	let pageSize = $state(PAGE);
	let total = $state(0);
	let listEl = $state<HTMLElement>();

	// Spools registered within this window count as "recently added" for the
	// one-click quick-select.
	const RECENT_WINDOW_MS = 24 * 60 * 60 * 1000;
	function isRecent(s: Spool): boolean {
		if (!s.registered) return false;
		const t = new Date(s.registered).getTime();
		return !Number.isNaN(t) && Date.now() - t <= RECENT_WINDOW_MS;
	}
	// Sort key that is stable even when `registered` is missing: fall back to the
	// spool id, which is monotonic with registration order.
	function recencyKey(s: Spool): number {
		const t = s.registered ? new Date(s.registered).getTime() : NaN;
		return Number.isNaN(t) ? s.id : t;
	}

	// The list pages in its displayed order, so the next page of "newest" holds
	// older spools and the next page of "#" higher ids.
	const dir = $derived(sort === 'newest' ? 'desc' : 'asc');

	$effect(() => {
		void kind;
		untrack(() => (pageNo = 1));
	});

	$effect(() => {
		const ctrl = new AbortController();
		void loadPage(kind, dir, (pageNo - 1) * pageSize, pageSize, ctrl.signal);
		return () => ctrl.abort();
	});
	async function loadPage(
		kind: LabelKind,
		dir: 'asc' | 'desc',
		offset: number,
		limit: number,
		signal: AbortSignal
	) {
		if (kind === 'location') return; // filled in by hand, nothing to load
		loading = true;
		try {
			const query = { sort: [{ field: 'id', dir }], limit, offset, signal };
			const page =
				kind === 'filament'
					? await spoolSource.listFilamentPage(query)
					: await spoolSource.listSpools({ ...query, filters: {}, lowThreshold: settings.lowThreshold });
			if (signal.aborted) return;
			if (kind === 'filament') pageFIds = (page.items as Filament[]).map((f) => f.id);
			else pageIds = (page.items as Spool[]).map((s) => s.id);
			total = page.total;
			listEl?.scrollTo(0, 0);
		} catch (e) {
			// Abandoning the tab mid-load is exactly when cancelling matters most.
			if (isAbortError(e, signal)) return;
			console.error(`Failed to load ${kind}s for printing`, e);
		} finally {
			if (!signal.aborted) loading = false;
		}
	}

	$effect(() => {
		if (kind !== 'spool') return;
		const ctrl = new AbortController();
		void loadRecent(ctrl.signal);
		return () => ctrl.abort();
	});
	async function loadRecent(signal: AbortSignal) {
		try {
			const ids: number[] = [];
			let offset = 0;
			// Page newest-first while the last spool of the batch is still within the
			// 24h window. Sorted by id, which is monotonic with registration, so once a
			// batch reaches past the window everything below it is older too.
			for (;;) {
				const page = await spoolSource.listSpools({
					filters: {},
					sort: [{ field: 'id', dir: 'desc' }],
					limit: PAGE,
					offset,
					lowThreshold: settings.lowThreshold,
					signal
				});
				ids.push(...page.items.filter(isRecent).map((s) => s.id));
				offset += page.items.length;
				const last = page.items.at(-1);
				if (page.items.length < PAGE || offset >= MAX_RECENT || !last || !isRecent(last)) break;
			}
			// A live insert shifts the offsets, so batches can overlap.
			recentIds = [...new Set(ids)];
		} catch (e) {
			if (isAbortError(e, signal)) return;
			console.error('Failed to load recent spools for printing', e);
		}
	}

	// Search hits the backend rather than filtering the preloaded slice, so entities
	// outside the latest batch stay findable. Debounced, and superseded queries are
	// aborted on cleanup.
	$effect(() => {
		const searchKind = kind;
		const q = (searchKind === 'filament' ? fSearch : search).trim();
		if (!q) {
			resultIds = null;
			resultFIds = null;
			searching = false;
			return;
		}
		searching = true;
		const ctrl = new AbortController();
		const timer = setTimeout(() => void runSearch(searchKind, q, ctrl.signal), 250);
		return () => {
			clearTimeout(timer);
			ctrl.abort();
		};
	});
	async function runSearch(kind: LabelKind, q: string, signal: AbortSignal) {
		try {
			const { spools, filaments } = await searchAll(q, COLOR_THRESHOLD, signal, SEARCH_LIMIT);
			if (signal.aborted) return;
			if (kind === 'filament') {
				resultFIds = filaments.map((m) => m.entity.id);
				return;
			}
			// eslint-disable-next-line svelte/prefer-svelte-reactivity -- transient local, not reactive state
			const ids = new Set<number>(spools.map((m) => m.entity.id));
			// The /search spool pass only matches spool-native fields, so also pull
			// the spools of any matched filament — that's how a filament- or
			// vendor-name query (e.g. "bambu petg") turns up printable spools.
			const filamentIds = filaments.map((m) => m.entity.id);
			if (filamentIds.length) {
				const page = await spoolSource.listSpools({
					filters: { filament: filamentIds },
					sort: [{ field: 'id', dir: 'desc' }],
					limit: SEARCH_LIMIT,
					offset: 0,
					lowThreshold: settings.lowThreshold,
					signal
				});
				for (const s of page.items) ids.add(s.id);
			}
			if (!signal.aborted) resultIds = [...ids];
		} catch (e) {
			if (isAbortError(e, signal)) return;
			console.error(`${kind} search failed`, e);
		} finally {
			if (!signal.aborted) searching = false;
		}
	}

	function spoolLabel(s: Spool): string {
		const f = inventory.filamentById(s.filamentId);
		const v = f ? inventory.vendorById(f.vendorId) : undefined;
		const name = f ? `${v ? v.name + ' ' : ''}${f.name}` : m['labels.unknownFilament']();
		return `#${s.id} · ${name}${s.location ? ' · ' + s.location : ''}`;
	}

	// The active id set — search results when searching, otherwise the current page —
	// resolved through the reactive cache (so edits/deletes reflect) and sorted.
	const activeIds = $derived(resultIds ?? pageIds);
	const visibleSpools = $derived(
		activeIds
			.map((id) => inventory.spoolById(id))
			.filter((s): s is Spool => !!s && !s.archived)
			.sort((a, b) => (sort === 'newest' ? recencyKey(b) - recencyKey(a) : a.id - b.id))
	);

	// Spools added in the last 24h (within the results, when searching) — drive the
	// "Recent" quick-select label and whether it's actionable.
	const recentSpools = $derived(
		resultIds
			? visibleSpools.filter(isRecent)
			: recentIds
					.map((id) => inventory.spoolById(id))
					.filter((s): s is Spool => !!s && !s.archived && isRecent(s))
	);
	const recentCount = $derived(recentSpools.length);

	function toggle(id: number) {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- transient local; `selected` updates via reassignment below
		const next = new Set(selected);
		if (next.has(id)) {
			next.delete(id);
			unmark([id]);
		} else next.add(id);
		selected = next;
	}
	/** Take spools off the "needs a new label" list: printed, or deliberately unticked. */
	function unmark(ids: number[]) {
		const marked = ids.filter((id) => printQueue.has(id));
		if (marked.length)
			printQueue.remove(marked).catch((e) => console.error('Failed to update the print list', e));
	}
	// Quick-selects add to the selection rather than replace it, so picks carry
	// across pages.
	function selectAll() {
		selected = new Set([...selected, ...visibleSpools.map((s) => s.id)]);
	}
	function selectRecent() {
		selected = new Set([...selected, ...recentSpools.map((s) => s.id)]);
	}
	function setSort(s: 'newest' | 'id') {
		sort = s;
		pageNo = 1;
	}
	function clearAll() {
		unmark([...selected]);
		selected = new Set();
	}

	function bindingFor(s: Spool): LabelBinding {
		const filament = inventory.filamentById(s.filamentId);
		const vendor = filament ? inventory.vendorById(filament.vendorId) : undefined;
		return { spool: s, filament, vendor };
	}

	// --- Filament selection (filament labels) ------------------------------------
	let selectedF = $state<Set<string>>(new Set());
	let fSearch = $state('');

	function filamentLabel(f: Filament): string {
		const v = inventory.vendorById(f.vendorId);
		const name = `${v ? v.name + ' ' : ''}${f.name}`;
		return `#${f.id} · ${name}${f.material ? ' · ' + f.material : ''}`;
	}

	const visibleFilaments = $derived(
		(resultFIds ?? pageFIds)
			.map((id) => inventory.filamentById(id))
			.filter((f): f is Filament => !!f)
			.sort((a, b) => (sort === 'newest' ? Number(b.id) - Number(a.id) : Number(a.id) - Number(b.id)))
	);

	function toggleF(id: string) {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- transient local; `selectedF` updates via reassignment below
		const next = new Set(selectedF);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		selectedF = next;
	}
	function selectAllF() {
		selectedF = new Set([...selectedF, ...visibleFilaments.map((f) => f.id)]);
	}
	function clearAllF() {
		selectedF = new Set();
	}

	// --- Location (location labels) ---------------------------------------------
	// Filled in field by field (Room, Rack, …), one location at a time; Copies prints
	// more of it. Without location fields the location is typed in whole.
	let locValues = $state<Record<string, string>>({});
	$effect(() => {
		fields.ensure('spool');
	});
	const locConfig = $derived<LocationConfig>({
		fromExtraFields: settings.locationFromExtraFields,
		separator: settings.locationSeparator,
		spoolFields: fields.get('spool')
	});
	const locFields = $derived(settings.locationFromExtraFields ? locationFields(locConfig.spoolFields) : []);
	const locInfo = $derived(
		locFields.length > 0
			? locationFromParts(locValues, locConfig)
			: { name: (locValues.location ?? '').trim(), parts: {} }
	);
	const locIssue = $derived(locFields.length > 0 ? locationProblem(locValues, locConfig) : null);
	function setLoc(key: string, value: string) {
		locValues = { ...locValues, [key]: value };
	}

	// The active binding set drives the preview and the print/save actions; it
	// switches source with the label kind.
	const bindings = $derived<LabelBinding[]>(
		kind === 'location'
			? locInfo.name
				? [{ location: locInfo }]
				: []
			: kind === 'filament'
				? [...selectedF]
						.map((id) => inventory.filamentById(id))
						.filter((f): f is Filament => !!f)
						.map((f) => ({ filament: f, vendor: inventory.vendorById(f.vendorId) }))
				: [...selected]
						.map((id) => inventory.spoolById(id))
						.filter((s): s is Spool => !!s)
						.map(bindingFor)
	);

	// Preview caption: the id of the first selected subject, labelled by kind.
	const previewId = $derived(kind === 'filament' ? bindings[0]?.filament?.id : bindings[0]?.spool?.id);

	/** Labels were made for these spools: they no longer need one. */
	function printed(done: LabelBinding[]) {
		if (kind !== 'spool') return;
		unmark(done.map((b) => b.spool?.id).filter((id): id is number => id !== undefined));
	}

	const grid = $derived(sheetGrid(layout, design.label));

	// After a print, ask whether it came out right. Yes clears what was printed
	// (the ticked spools or filaments, or the location) and, on a label sheet, moves
	// Skip Items past the cells just used so the next print continues on the same
	// sheet. No just closes, leaving everything as it was to print again.
	let printCheck = $state<{ job: LabelBinding[]; count: number } | null>(null);
	function askPrintedOk(job: LabelBinding[], count: number) {
		printCheck = { job, count };
	}
	function confirmPrinted() {
		if (!printCheck) return;
		const { job, count } = printCheck;
		printCheck = null;
		printed(job);
		if (kind === 'location') locValues = {};
		else if (kind === 'filament') clearAllF();
		else clearAll();
		if (layout.mode === 'sheet' && grid.perPage > 0)
			layout.skip = (Math.max(0, layout.skip) + count) % grid.perPage;
	}

	// Preview width: PREVIEW_W at most, less if the column is narrower than that.
	const PREVIEW_W = 260;
	let previewW = $state(0);
	const previewFitW = $derived(previewW > 0 ? Math.min(PREVIEW_W, previewW) : PREVIEW_W);

	async function doPrint() {
		if (bindings.length === 0) return;
		printing = true;
		try {
			const job = bindings;
			await printLabels({ design, bindings: job, layout, baseUrl: settings.baseUrl });
			askPrintedOk(job, job.length * Math.max(1, layout.copies));
		} catch (e) {
			console.error('Print failed', e);
		} finally {
			printing = false;
		}
	}

	// Print goes to the target picked beside the button: a printer on the Spoolman server
	// (same pages, rendered and printed there, so it works from any device) or this
	// device's own print dialog.
	function printSelected() {
		if (!serverPrinter.confirmKind(serverPrinter.target, 'label')) return;
		if (serverPrinter.target === SYSTEM_PRINT) void doPrint();
		else if (serverPrinter.isPtouch(serverPrinter.target)) void openPtouch(serverPrinter.target);
		else void doServerPrint(serverPrinter.target);
	}

	// A Brother P-touch first asks for its print options (copies, quality, cutting),
	// starting from the ones used last time.
	let ptouchPrinter = $state<string | null>(null);
	let ptouchInitial = $state<PtouchOptions>(DEFAULT_PTOUCH_OPTIONS);
	const ptouchTape = $derived(tapeForLabel(design.label.h));
	async function openPtouch(printer: string) {
		if (bindings.length === 0) return;
		try {
			ptouchInitial = await loadPtouchOptions();
		} catch (e) {
			console.error('Failed to load the P-touch print options', e);
		}
		ptouchPrinter = printer;
	}
	async function doPtouchPrint(printer: string, options: PtouchOptions) {
		ptouchPrinter = null;
		savePtouchOptions(options).catch((e) => console.error('Failed to save the P-touch print options', e));
		printing = true;
		try {
			const job = bindings;
			const labels = await ptouchBitmaps(design, job, settings.baseUrl, options.highRes);
			const ok = await serverPrinter.printPtouch({
				printer,
				title: `Spoolman labels (${job.length * options.copies})`,
				tape_mm: ptouchTape,
				labels,
				copies: options.copies,
				high_res: options.highRes,
				auto_cut: options.autoCut && !options.specialTape,
				chain_print: options.chainPrint && !options.specialTape,
				special_tape: options.specialTape,
				mirror: options.mirror
			});
			if (ok) askPrintedOk(job, job.length * options.copies);
		} catch (e) {
			console.error('P-touch print failed', e);
		} finally {
			printing = false;
		}
	}
	async function doServerPrint(printer: string) {
		if (bindings.length === 0) return;
		printing = true;
		try {
			const job = bindings;
			const html = await buildLabelPrintDocument({
				design,
				bindings: job,
				layout,
				baseUrl: settings.baseUrl
			});
			const count = job.length * Math.max(1, layout.copies);
			// On a sheet, page 1 carries the skipped (already used) positions and goes on
			// the part-used sheet on top of the tray, so it must print first.
			const ok = await serverPrinter.print(html, `Spoolman labels (${count})`, printer, {
				firstPageFirst: layout.mode === 'sheet'
			});
			if (ok) askPrintedOk(job, count);
		} catch (e) {
			console.error('Server print failed', e);
		} finally {
			printing = false;
		}
	}

	// The format the file export writes, resolved leniently so a design saved by a
	// newer client naming an unknown format still renders a valid picker state.
	const exportFormat = $derived(resolveExportFormat(layout.exportFormat));

	async function doExport() {
		if (bindings.length === 0) return;
		saving = true;
		try {
			const job = bindings;
			await exportLabels({ design, bindings: job, layout, baseUrl: settings.baseUrl });
			printed(job);
		} catch (e) {
			console.error('Label export failed', e);
		} finally {
			saving = false;
		}
	}

	function setMargin(k: 't' | 'b' | 'l' | 'r', v: number) {
		// Negative margins anchor the grid off the paper: the labels get clipped and
		// the safe-zone inset (safe - margin) balloons past the label itself.
		layout.margin = { ...layout.margin, [k]: Math.max(0, v) };
	}
	function setSafe(k: 't' | 'b' | 'l' | 'r', v: number) {
		layout.safe = { ...layout.safe, [k]: Math.max(0, v) };
	}

	// Solve the fit equation for the label width: pick a width that makes `columns`
	// labels plus their gaps exactly span the usable page width. Height is left to
	// the design (the button only touches width, per its label).
	function fitLabelWidth() {
		const page = paperSize(layout);
		const margin = layoutMargin(layout);
		const usableW = page.w - margin.l - margin.r;
		const cols = Math.max(1, Math.round(layout.columns));
		const w = (usableW - (cols - 1) * layout.spacing.h) / cols;
		if (w > 0) design.label = { ...design.label, w: Math.round(w * 10) / 10 };
	}
</script>

{#snippet sortControls()}
	<div class="seg sort" title={kind === 'spool' ? m['labels.sortHint']() : undefined}>
		<button class:active={sort === 'newest'} onclick={() => setSort('newest')}
			>{m['labels.sortNewest']()}</button
		>
		<button class:active={sort === 'id'} onclick={() => setSort('id')}>{m['labels.sortId']()}</button>
	</div>
{/snippet}

<div class="print-panel">
	<div class="col spools">
		{#if kind === 'location'}
			<div class="col-head">
				<span>{m['spool.fields.location']()}</span>
				<div class="mini-actions">
					<button onclick={() => (locValues = {})}>{m['utilities.locationLabels.clear']()}</button>
				</div>
			</div>
			<div class="loc-form">
				{#if locFields.length > 0}
					{#each locFields as f (f.key)}
						<label class="fld">
							{f.name}
							{#if f.field_type === FieldType.choice && !f.multi_choice}
								<select value={locValues[f.key] ?? ''} onchange={(e) => setLoc(f.key, e.currentTarget.value)}>
									<option value=""></option>
									{#each f.choices ?? [] as c (c)}
										<option value={c}>{c}</option>
									{/each}
								</select>
							{:else if f.field_type === FieldType.boolean}
								<input
									type="checkbox"
									checked={locValues[f.key] === f.name}
									onchange={(e) => setLoc(f.key, e.currentTarget.checked ? f.name : '')}
								/>
							{:else}
								<input
									class="search"
									inputmode={f.field_type === FieldType.integer || f.field_type === FieldType.float
										? 'decimal'
										: undefined}
									maxlength={f.field_type === FieldType.character ? 1 : undefined}
									value={locValues[f.key] ?? ''}
									oninput={(e) => setLoc(f.key, e.currentTarget.value)}
								/>
							{/if}
						</label>
					{/each}
				{:else}
					<label class="fld">
						{m['spool.fields.location']()}
						<input
							class="search"
							value={locValues.location ?? ''}
							oninput={(e) => setLoc('location', e.currentTarget.value)}
						/>
					</label>
				{/if}
			</div>
			{#if locIssue && 'gap' in locIssue}
				<div class="loc-warn">{m['utilities.locationLabels.gap']({ field: locIssue.gap })}</div>
			{:else if locIssue}
				<div class="loc-warn">
					{m['utilities.locationLabels.badValue']({ value: locIssue.value, field: locIssue.field })}
				</div>
			{/if}
			<div class="count">
				{locInfo.name
					? m['utilities.locationLabels.willPrint']({ name: locInfo.name })
					: m['utilities.locationLabels.fillIn']()}
			</div>
		{:else if kind === 'filament'}
			<div class="col-head">
				<span>{m['filament.filament']()}</span>
				<div class="mini-actions">
					<button onclick={selectAllF} disabled={loading || searching}>{m['labels.selectAllShort']()}</button>
					<button onclick={clearAllF}>{m['labels.selectNoneShort']()}</button>
				</div>
			</div>
			<div class="search-row">
				<input class="search" placeholder={m['labels.searchFilaments']()} bind:value={fSearch} />
				{@render sortControls()}
			</div>
			<div class="spool-list" bind:this={listEl}>
				{#if loading || (searching && visibleFilaments.length === 0)}
					<div class="muted">{m.loading()}…</div>
				{:else if visibleFilaments.length === 0}
					<div class="muted">{m['labels.noFilaments']()}</div>
				{:else}
					{#each visibleFilaments as f (f.id)}
						<label class="spool-item">
							<input type="checkbox" checked={selectedF.has(f.id)} onchange={() => toggleF(f.id)} />
							<span class="lbl">{filamentLabel(f)}</span>
							{#if f.registeredLabel}<span class="reg">{f.registeredLabel}</span>{/if}
						</label>
					{/each}
				{/if}
			</div>
			<div class="count">{m['labels.filamentsSelected']({ count: selectedF.size })}</div>
		{:else}
			<div class="col-head">
				<span>{m['spool.spool']()}</span>
				<div class="mini-actions">
					<button onclick={selectAll} disabled={loading || searching}>{m['labels.selectAllShort']()}</button>
					<button onclick={selectRecent} disabled={recentCount === 0} title={m['labels.selectRecentHint']()}
						>{m['labels.selectRecentShort']({ count: recentCount })}</button
					>
					{#if printQueue.ids.length > 0}
						<button
							onclick={() => (selected = new Set([...selected, ...printQueue.ids]))}
							title={m['labels.selectMarkedHint']()}
							>{m['labels.selectMarkedShort']({ count: printQueue.ids.length })}</button
						>
					{/if}
					<button onclick={clearAll}>{m['labels.selectNoneShort']()}</button>
				</div>
			</div>
			<div class="search-row">
				<input class="search" placeholder={m['labels.searchSpools']()} bind:value={search} />
				{@render sortControls()}
			</div>
			<div class="spool-list" bind:this={listEl}>
				{#if loading || (searching && visibleSpools.length === 0)}
					<div class="muted">{m.loading()}…</div>
				{:else if visibleSpools.length === 0}
					<div class="muted">{m['labels.noSpools']()}</div>
				{:else}
					{#each visibleSpools as s (s.id)}
						<label class="spool-item" class:recent={isRecent(s)}>
							<input type="checkbox" checked={selected.has(s.id)} onchange={() => toggle(s.id)} />
							<span class="lbl">{spoolLabel(s)}</span>
							{#if printQueue.has(s.id)}<span class="marked" title={m['labels.markedHint']()}
									>{m['labels.marked']()}</span
								>{/if}
							{#if s.registeredLabel}<span class="reg">{s.registeredLabel}</span>{/if}
						</label>
					{/each}
				{/if}
			</div>
			<div class="count">{m['printing.spoolSelect.selectedTotal']({ count: selected.size })}</div>
		{/if}
		{#if kind !== 'location' && !(kind === 'filament' ? resultFIds : resultIds) && total > pageSize}
			<Pagination
				page={pageNo}
				{pageSize}
				{total}
				unit={kind === 'filament' ? m['library.catalog.unitFilaments']() : m['library.unitSpools']()}
				onpage={(p) => (pageNo = p)}
				onpagesize={(s) => {
					pageSize = s;
					pageNo = 1;
				}}
			/>
		{/if}
	</div>

	<div class="col layout">
		<div class="col-head"><span>{m['labels.layout']()}</span></div>

		<div class="seg">
			<button class:active={layout.mode === 'sheet'} onclick={() => (layout.mode = 'sheet')}
				>{m['labels.modeSheet']()}</button
			>
			<button class:active={layout.mode === 'label'} onclick={() => (layout.mode = 'label')}
				>{m['labels.modeLabel']()}</button
			>
			<button class:active={layout.mode === 'image'} onclick={() => (layout.mode = 'image')}
				>{m['labels.modeImage']()}</button
			>
		</div>

		<!-- DPI applies to every mode: printing rasterizes the labels too, so a
		     mismatch with the printer's native density blurs small labels either way. -->
		<label class="fld"
			>{m['labels.dpi']()}<NumberInput
				dense
				min={72}
				max={1200}
				unit="dpi"
				value={layout.dpi}
				onchange={(v) => (layout.dpi = v)}
			/></label
		>
		<p class="help">{m['labels.dpiHint']()}</p>
		<label class="check-row">
			<input type="checkbox" bind:checked={layout.monochrome} />
			{m['labels.monochrome']()}
		</label>
		{#if layout.monochrome}
			<p class="help">{m['labels.monochromeHint']()}</p>
		{/if}

		{#if layout.mode === 'sheet'}
			<p class="help">{m['printing.generic.description']()}</p>
			<label class="fld"
				>{m['printing.generic.paperSize']()}
				<select bind:value={layout.paper}>
					{#each PAPER_NAMES as p (p)}<option value={p}
							>{p === 'custom' ? m['printing.generic.customSize']() : p}</option
						>{/each}
				</select>
			</label>
			{#if layout.paper === 'custom'}
				<div class="row2">
					<label class="fld"
						>{m['labels.widthMm']()}<LengthInput
							dense
							value={layout.custom.w}
							onchange={(v) => (layout.custom = { ...layout.custom, w: v })}
						/></label
					>
					<label class="fld"
						>{m['labels.heightMm']()}<LengthInput
							dense
							value={layout.custom.h}
							onchange={(v) => (layout.custom = { ...layout.custom, h: v })}
						/></label
					>
				</div>
			{/if}

			<div class="row2">
				<div class="fld">
					{m['labels.labelSize']()}
					<div class="ro">{formatSize(design.label.w, design.label.h, settings.labelUnits)}</div>
					<button type="button" class="linkbtn" onclick={fitLabelWidth} title={m['labels.fitWidthHint']()}
						>{m['labels.fitWidth']()}</button
					>
				</div>
				<label class="fld"
					>{m['printing.generic.columns']()}<NumberInput
						dense
						min={1}
						value={layout.columns}
						onchange={(v) => (layout.columns = Math.max(1, Math.round(v)))}
					/></label
				>
			</div>
			<div class="row2">
				<label class="fld"
					>{m['printing.generic.horizontalSpacing']()}<LengthInput
						dense
						value={layout.spacing.h}
						onchange={(v) => (layout.spacing = { ...layout.spacing, h: v })}
					/></label
				>
				<label class="fld"
					>{m['printing.generic.verticalSpacing']()}<LengthInput
						dense
						value={layout.spacing.v}
						onchange={(v) => (layout.spacing = { ...layout.spacing, v: v })}
					/></label
				>
			</div>

			<p class="help">{m['printing.generic.helpMargin']()}</p>
			<div class="row4">
				<label class="fld"
					>{m['printing.generic.marginTop']()}<LengthInput
						dense
						min={0}
						value={layout.margin.t}
						onchange={(v) => setMargin('t', v)}
					/></label
				>
				<label class="fld"
					>{m['printing.generic.marginBottom']()}<LengthInput
						dense
						min={0}
						value={layout.margin.b}
						onchange={(v) => setMargin('b', v)}
					/></label
				>
				<label class="fld"
					>{m['printing.generic.marginLeft']()}<LengthInput
						dense
						min={0}
						value={layout.margin.l}
						onchange={(v) => setMargin('l', v)}
					/></label
				>
				<label class="fld"
					>{m['printing.generic.marginRight']()}<LengthInput
						dense
						min={0}
						value={layout.margin.r}
						onchange={(v) => setMargin('r', v)}
					/></label
				>
			</div>

			<p class="help">{m['printing.generic.helpPrinterMargin']()}</p>
			<div class="row4">
				<label class="fld"
					>{m['printing.generic.printerMarginTop']()}<LengthInput
						dense
						min={0}
						value={layout.safe.t}
						onchange={(v) => setSafe('t', v)}
					/></label
				>
				<label class="fld"
					>{m['printing.generic.printerMarginBottom']()}<LengthInput
						dense
						min={0}
						value={layout.safe.b}
						onchange={(v) => setSafe('b', v)}
					/></label
				>
				<label class="fld"
					>{m['printing.generic.printerMarginLeft']()}<LengthInput
						dense
						min={0}
						value={layout.safe.l}
						onchange={(v) => setSafe('l', v)}
					/></label
				>
				<label class="fld"
					>{m['printing.generic.printerMarginRight']()}<LengthInput
						dense
						min={0}
						value={layout.safe.r}
						onchange={(v) => setSafe('r', v)}
					/></label
				>
			</div>
			<div class="row2">
				<label class="fld"
					>{m['printing.generic.skipItems']()}<NumberInput
						dense
						min={0}
						value={layout.skip}
						onchange={(v) => (layout.skip = v)}
					/></label
				>
				<label class="fld"
					>{m['printing.generic.itemCopies']()}<NumberInput
						dense
						min={1}
						value={layout.copies}
						onchange={(v) => (layout.copies = Math.max(1, v))}
					/></label
				>
			</div>
			<p class="help">{m['labels.skipHint']()}</p>
			<label class="chk"
				><input
					type="checkbox"
					checked={layout.border === 'border'}
					onchange={(e) => (layout.border = e.currentTarget.checked ? 'border' : 'none')}
				/>
				{m['labels.cutGuides']()}</label
			>
			<div class="grid-info">
				{m['labels.gridInfo']({ cols: grid.cols, rows: grid.rows, perPage: grid.perPage })}
			</div>
			{#if !grid.fits}
				<div class="warn">{m['printing.generic.gridTooWide']()}</div>
			{/if}
		{:else if layout.mode === 'label'}
			<div class="row2">
				<label class="fld"
					>{m['labels.copies']()}<NumberInput
						dense
						min={1}
						value={layout.copies}
						onchange={(v) => (layout.copies = Math.max(1, v))}
					/></label
				>
			</div>
			<div class="grid-info">
				{m['labels.onePerLabelSize']({
					size: formatSize(design.label.w, design.label.h, settings.labelUnits)
				})}
			</div>
		{:else}
			<!-- File export has no page geometry to configure: the file *is* the label.
			     Copies are omitted too, since the files would be byte-identical. -->
			<label class="fld"
				>{m['labels.exportFormat']()}
				<select bind:value={layout.exportFormat}>
					{#each EXPORT_FORMATS as f (f.id)}
						<option value={f.id}>{f.label()}</option>
					{/each}
				</select></label
			>
			<p class="help">{exportFormat.description({ w: design.label.w, h: design.label.h })}</p>
			<div class="grid-info">{m['labels.imageZipNote']({ threshold: ZIP_THRESHOLD })}</div>
		{/if}
	</div>

	<div class="col preview">
		<div class="col-head"><span>{m['labels.preview']()}</span></div>
		{#if bindings.length > 0}
			<div class="preview-wrap">
				<!-- Full-width measuring box, as in the designer: the preview is capped at
				     PREVIEW_W but shrinks with the column on a narrow screen rather than
				     spilling out of it. -->
				<div class="preview-fit" bind:clientWidth={previewW}>
					<LabelCanvas
						{design}
						binding={bindings[0]}
						baseUrl={settings.baseUrl}
						pxPerMm={Math.min(6, previewFitW / design.label.w)}
					/>
				</div>
			</div>
			<div class="muted small">
				{kind === 'location'
					? m['labels.showingLocation']({ name: bindings[0]?.location?.name ?? '' })
					: kind === 'filament'
						? m['labels.showingFilament']({ id: previewId ?? '' })
						: m['labels.showingSpool']({ id: previewId ?? '' })}
			</div>
		{:else}
			<div class="muted">
				{kind === 'location'
					? m['labels.selectAtLeastOneLocation']()
					: kind === 'filament'
						? m['labels.selectAtLeastOneFilament']()
						: m['labels.selectAtLeastOne']()}
			</div>
		{/if}
		<div class="print-btn">
			{#if layout.mode === 'image'}
				<Button onclick={doExport} disabled={bindings.length === 0 || saving}>
					{saving
						? m['labels.preparing']()
						: m['labels.saveAsFormat']({ format: exportFormat.extension.toUpperCase() })}
				</Button>
			{:else}
				<PrintTargetSelect />
				<Button onclick={printSelected} disabled={bindings.length === 0 || printing || serverPrinter.sending}>
					{serverPrinter.sending
						? m['printing.sending']()
						: printing
							? m['labels.preparing']()
							: m['labels.printN']({ count: bindings.length * Math.max(1, layout.copies) })}
				</Button>
			{/if}
		</div>
	</div>
</div>

<PtouchPrintDialog
	open={ptouchPrinter !== null}
	printer={ptouchPrinter ? serverPrinter.nameOf(ptouchPrinter) : ''}
	tapeMm={ptouchTape}
	labels={bindings.length}
	initial={ptouchInitial}
	onprint={(o) => ptouchPrinter && void doPtouchPrint(ptouchPrinter, o)}
	oncancel={() => (ptouchPrinter = null)}
/>

<ConfirmDialog
	open={printCheck !== null}
	title={m['labels.printedOk.title']()}
	lines={[
		layout.mode === 'sheet'
			? m['labels.printedOk.bodySheet']({ count: printCheck?.count ?? 0 })
			: m['labels.printedOk.body']()
	]}
	confirmLabel={m['labels.printedOk.yes']()}
	cancelLabel={m['labels.printedOk.no']()}
	confirmVariant="primary"
	onconfirm={confirmPrinted}
	onclose={() => (printCheck = null)}
/>

<style>
	.print-panel {
		display: grid;
		grid-template-columns: 1fr 1fr 1fr;
		gap: 20px;
	}
	/* Spool list keeps a full column; layout + preview share the second one… */
	@media (max-width: 860px) {
		.print-panel {
			grid-template-columns: 1fr 1fr;
		}
		.col.preview {
			grid-column: 1 / -1;
		}
	}
	/* …then everything stacks on phones. */
	@media (max-width: 560px) {
		.print-panel {
			grid-template-columns: 1fr;
		}
	}
	.col {
		display: flex;
		flex-direction: column;
		gap: 10px;
		min-width: 0;
	}
	.col-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		font-weight: 600;
		font-size: 12px;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--text-dim);
	}
	.mini-actions {
		display: flex;
		gap: 2px;
	}
	.mini-actions button {
		background: none;
		border: none;
		color: var(--accent-soft);
		font-size: 12px;
		cursor: pointer;
		padding: 2px 4px;
	}
	.mini-actions button:disabled {
		color: var(--text-dim);
		cursor: default;
		opacity: 0.6;
	}
	.search-row {
		display: flex;
		gap: 8px;
	}
	.search-row .search {
		flex: 1;
		min-width: 0;
	}
	.seg.sort {
		flex: none;
	}
	.seg.sort button {
		padding: 6px 9px;
		font-size: 11.5px;
	}
	.search,
	.fld select {
		width: 100%;
		border: 1px solid var(--border-strong);
		background: none;
		border-radius: 6px;
		padding: 7px 9px;
		color: var(--text);
		font-size: 12.5px;
		font-family: inherit;
	}
	input:focus,
	select:focus {
		outline: none;
		border-color: var(--accent);
	}
	.spool-list {
		border: 1px solid var(--border);
		border-radius: 8px;
		max-height: 340px;
		overflow-y: auto;
		padding: 4px;
	}
	/* The shared pager is styled as a list-footer bar; here it sits under a bordered
	   box in a narrow column, so drop the bar chrome. */
	.spools :global(.pager) {
		padding: 0;
		border-top: none;
		background: none;
	}
	.spool-item {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 5px 6px;
		border-radius: 5px;
		font-size: 12px;
		color: var(--text-2);
		cursor: pointer;
	}
	.spool-item:hover {
		background: var(--accent-wash-soft);
	}
	.spool-item .lbl {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.spool-item .marked {
		flex: none;
		font-size: 10.5px;
		font-weight: 600;
		color: var(--accent-soft);
		background: var(--accent-wash);
		border-radius: 4px;
		padding: 1px 6px;
		white-space: nowrap;
	}
	.spool-item .reg {
		flex: none;
		font-size: 11px;
		color: var(--text-dim);
		white-space: nowrap;
	}
	/* Highlight the registration date of spools added in the last 24h so a fresh
	   batch is easy to spot when scanning the list. */
	.spool-item.recent .reg {
		color: var(--accent-soft);
		font-weight: 600;
	}
	.count,
	.grid-info {
		font-size: 11.5px;
		color: var(--text-dim);
	}
	.loc-form {
		display: flex;
		flex-direction: column;
		gap: 10px;
		border: 1px solid var(--border);
		border-radius: 8px;
		padding: 12px;
	}
	.loc-form input[type='checkbox'] {
		align-self: flex-start;
	}
	.loc-warn {
		font-size: 11.5px;
		color: var(--danger, #c0392b);
	}
	.fld {
		display: flex;
		flex-direction: column;
		gap: 4px;
		font-size: 11px;
		color: var(--text-dim);
	}
	/* Read-only display styled like a disabled NumberInput — the label size is
	   owned by the design, not editable here. */
	.ro {
		border: 1px solid var(--border);
		border-radius: 6px;
		padding: 7px 9px;
		color: var(--text-2);
		font-size: 12.5px;
		background: var(--surface-2);
	}
	.linkbtn {
		align-self: flex-start;
		background: none;
		border: none;
		padding: 2px 0;
		color: var(--accent-soft);
		font-size: 11px;
		font-family: inherit;
		cursor: pointer;
	}
	.help {
		margin: 2px 0 0;
		font-size: 11px;
		line-height: 1.35;
		color: var(--text-dim);
	}
	.warn {
		font-size: 11.5px;
		line-height: 1.35;
		color: var(--danger, #e5484d);
	}
	.row2 {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: 8px;
	}
	.row4 {
		display: grid;
		/* 2×2 so each margin field has room for a 3-digit value plus the mm unit
		   and steppers. */
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 6px 8px;
	}
	.seg {
		display: flex;
		border: 1px solid var(--border-strong);
		border-radius: 7px;
		overflow: hidden;
	}
	.seg button {
		flex: 1;
		background: none;
		border: none;
		color: var(--text-dim);
		padding: 7px;
		font-size: 12px;
		cursor: pointer;
	}
	.seg button.active {
		background: var(--accent-wash);
		color: var(--accent-soft);
		font-weight: 600;
	}
	.chk {
		display: flex;
		align-items: center;
		gap: 7px;
		font-size: 12.5px;
		color: var(--text-2);
		cursor: pointer;
	}
	.preview-wrap {
		display: flex;
		justify-content: center;
		padding: 12px;
		background: var(--surface-2);
		border-radius: 8px;
	}
	.preview-fit {
		display: flex;
		justify-content: center;
		width: 100%;
		min-width: 0;
	}
	.muted {
		color: var(--text-dim);
		font-size: 12.5px;
	}
	.small {
		font-size: 11px;
	}
	.print-btn {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: 8px;
		margin-top: auto;
		padding-top: 8px;
	}
	.check-row {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: 12.5px;
		margin-top: 6px;
		cursor: pointer;
	}
</style>
