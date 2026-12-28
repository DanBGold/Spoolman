<script lang="ts">
	import { untrack } from 'svelte';
	import { beforeNavigate } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/stores';
	import Button from '$components/Button.svelte';
	import LabelDesigner from '$components/labels/LabelDesigner.svelte';
	import PrintLayoutPanel from '$components/labels/PrintLayoutPanel.svelte';
	import { labelDesigns } from '$lib/stores/labelDesigns.svelte';
	import { labelKind, type LabelDesign, type LabelKind } from '$lib/labels/types';
	import * as m from '$lib/paraglide/messages';
	import { settings } from '$lib/stores/settings.svelte';
	import Plus from '@lucide/svelte/icons/plus';

	interface Props {
		/** What the labels are for: the tab of the Labels page this is. */
		kind: LabelKind;
	}
	let { kind }: Props = $props();

	// Each tab is a page of its own, so leaving one asks about unsaved changes.
	const kindTabs = [
		{ kind: 'spool', href: '/labels', label: m['labels.typeSpool'] },
		{ kind: 'filament', href: '/labels/filament', label: m['labels.typeFilament'] },
		{ kind: 'location', href: '/labels/location', label: m['labels.typeLocation'] }
	] as const;

	const location = $derived(kind === 'location');
	const designs = $derived(labelDesigns.designs.filter((d) => labelKind(d) === kind));

	// Spool ids to pre-select in the print tab (deep-link, e.g. /labels?spools=1,2).
	const preselected = $derived(
		(kind === 'spool' ? ($page.url.searchParams.get('spools') ?? '') : '')
			.split(',')
			.map((s) => parseInt(s, 10))
			.filter((n) => Number.isFinite(n))
	);

	let selectedId = $state<string | null>(null);
	let working = $state<LabelDesign | null>(null);
	// Deep-linking with ?spools=… lands straight on the Print tab.
	let tab = $state<'design' | 'print'>(untrack(() => preselected).length > 0 ? 'print' : 'design');
	let saving = $state(false);
	let savedSnapshot = $state('');

	// Keep-alive: once a tab has been visited, keep it mounted (just hidden) so
	// switching tabs doesn't reset its local state (selected spools, search, etc).
	let visitedDesign = $state(untrack(() => tab) === 'design');
	let visitedPrint = $state(untrack(() => tab) === 'print');
	$effect(() => {
		if (tab === 'design') visitedDesign = true;
		else visitedPrint = true;
	});

	// The spool design last used, so a spool's "Print labels" button reopens it.
	const LAST_SPOOL_DESIGN_KEY = 'spoolman.lastSpoolLabelDesign';
	function readLastSpoolDesign(): string | null {
		try {
			return localStorage.getItem(LAST_SPOOL_DESIGN_KEY);
		} catch {
			return null;
		}
	}

	/** Design to open first. Arriving with spools to print prefers the last one used. */
	function initialDesignId(): string | null {
		const list = designs;
		if (list.length === 0) return null;
		if (untrack(() => preselected).length > 0) {
			const last = readLastSpoolDesign();
			const pick = list.find((d) => d.id === last);
			if (pick) return pick.id;
		}
		return list[0].id;
	}

	$effect(() => {
		void labelDesigns.load().then(() => {
			if (selectedId === null) {
				const id = initialDesignId();
				if (id) selectDesign(id);
			}
		});
	});

	$effect(() => {
		if (working && kind === 'spool' && selectedId) {
			const id = selectedId;
			try {
				localStorage.setItem(LAST_SPOOL_DESIGN_KEY, id);
			} catch {
				// storage unavailable: just don't remember
			}
		}
	});

	function clone(d: LabelDesign): LabelDesign {
		return structuredClone($state.snapshot(d)) as LabelDesign;
	}

	function selectDesign(id: string) {
		const d = labelDesigns.designs.find((x) => x.id === id);
		if (!d) return;
		selectedId = id;
		working = clone(d);
		savedSnapshot = JSON.stringify(working);
	}

	const dirty = $derived(working !== null && JSON.stringify(working) !== savedSnapshot);

	/** A design's JSON without Skip Items, which describes the sheet in the printer right now. */
	function withoutSkip(json: string): string {
		return JSON.stringify(JSON.parse(json), (key, value) => (key === 'skip' ? undefined : value));
	}
	// Whether to warn before discarding: a changed Skip Items can be saved, but isn't worth a warning.
	const warnUnsaved = $derived(dirty && withoutSkip(JSON.stringify(working)) !== withoutSkip(savedSnapshot));

	/** Ask before throwing away unsaved edits; true when it's fine to proceed. */
	function okToDiscard(): boolean {
		return !warnUnsaved || confirm(m['labels.unsavedConfirm']());
	}

	// Leaving the page (another tab, a link, closing or reloading the browser tab).
	beforeNavigate((nav) => {
		if (!warnUnsaved) return;
		if (nav.type === 'leave') {
			nav.cancel(); // shows the browser's own "leave site?" dialog
			return;
		}
		if (!confirm(m['labels.unsavedConfirm']())) nav.cancel();
	});

	// Picking another design from the list; on "keep editing" the list snaps back.
	function chooseDesign(select: HTMLSelectElement) {
		if (!okToDiscard()) {
			select.value = selectedId ?? '';
			return;
		}
		selectDesign(select.value);
	}

	async function newDesign() {
		if (!okToDiscard()) return;
		const d = await labelDesigns.create(kind);
		selectDesign(d.id);
		tab = 'design';
	}
	async function duplicate() {
		if (!selectedId || !okToDiscard()) return;
		const d = await labelDesigns.duplicate(selectedId);
		if (d) selectDesign(d.id);
	}
	async function remove() {
		if (!selectedId) return;
		if (!confirm(m['labels.deleteConfirm']())) return;
		await labelDesigns.remove(selectedId);
		selectedId = null;
		working = null;
		if (designs.length > 0) selectDesign(designs[0].id);
	}
	async function save() {
		if (!working) return;
		saving = true;
		try {
			await labelDesigns.save(clone(working));
			savedSnapshot = JSON.stringify(working);
		} catch (e) {
			console.error('Failed to save design', e);
		} finally {
			saving = false;
		}
	}
</script>

<svelte:window
	onbeforeunload={(e) => {
		if (warnUnsaved) e.preventDefault();
	}}
/>

<div class="page scroll-y">
	<div class="wrap">
		<div class="title">{m['labels.designerTitle']()}</div>
		<nav class="tabs kinds" aria-label={m['labels.labelType']()}>
			{#each kindTabs as t (t.kind)}
				<a
					href={resolve(t.href)}
					class:active={t.kind === kind}
					aria-current={t.kind === kind ? 'page' : undefined}>{t.label()}</a
				>
			{/each}
		</nav>
		<div class="subtitle">
			{location
				? m['utilities.locationLabels.desc']()
				: kind === 'filament'
					? m['labels.filamentDesc']()
					: m['labels.designerDesc']()}
		</div>

		<div class="toolbar">
			<select
				aria-label={m['labels.selectDesign']()}
				value={selectedId ?? ''}
				onchange={(e) => chooseDesign(e.currentTarget)}
				disabled={designs.length === 0}
			>
				{#if designs.length === 0}
					<option value="">{m['labels.noDesignsOption']()}</option>
				{/if}
				{#each designs as d (d.id)}
					<option value={d.id}>{d.name}</option>
				{/each}
			</select>

			{#if working}
				<input class="name" bind:value={working.name} placeholder={m['labels.designName']()} />
			{/if}

			<div class="spacer"></div>

			<Button variant="outline" onclick={newDesign}><Plus size={15} /> {m['labels.new']()}</Button>
			{#if working}
				<Button variant="outline" onclick={duplicate}>{m['labels.duplicate']()}</Button>
				<Button variant="outline" onclick={remove}>{m['buttons.delete']()}</Button>
				<Button onclick={save} disabled={saving || !dirty}
					>{saving ? m['labels.saving']() : dirty ? m['buttons.save']() : m['labels.saved']()}</Button
				>
			{/if}
		</div>

		{#if working}
			<div class="type-row">
				{#if location}
					<span class="type-hint">{m['utilities.locationLabels.hint']()}</span>
				{/if}
				<span class="type-label">{m['labels.units']()}</span>
				<div class="seg" role="group" aria-label={m['labels.units']()}>
					<button
						class:active={settings.labelUnits === 'metric'}
						aria-pressed={settings.labelUnits === 'metric'}
						onclick={() => void settings.setLabelUnits('metric')}>{m['labels.unitsMetric']()}</button
					>
					<button
						class:active={settings.labelUnits === 'imperial'}
						aria-pressed={settings.labelUnits === 'imperial'}
						onclick={() => void settings.setLabelUnits('imperial')}>{m['labels.unitsImperial']()}</button
					>
				</div>
			</div>

			<div class="tabs">
				<button class:active={tab === 'design'} onclick={() => (tab = 'design')}
					>{m['labels.tabDesign']()}</button
				>
				<button class:active={tab === 'print'} onclick={() => (tab = 'print')}
					>{m['labels.tabPrint']()}</button
				>
			</div>

			{#if visitedDesign}
				<div class:hidden={tab !== 'design'}>
					<LabelDesigner bind:design={working} />
				</div>
			{/if}
			{#if visitedPrint}
				<div class:hidden={tab !== 'print'}>
					<PrintLayoutPanel design={working} {preselected} />
				</div>
			{/if}
		{:else}
			<div class="blank">
				<p>{location ? m['utilities.locationLabels.blank']() : m['labels.blank']()}</p>
				<Button onclick={newDesign}><Plus size={15} /> {m['labels.createFirst']()}</Button>
			</div>
		{/if}
	</div>
</div>

<style>
	.page {
		flex: 1;
		min-height: 0;
	}
	.wrap {
		max-width: 1040px;
		margin: 0 auto;
		padding: 28px 24px 60px;
	}
	.title {
		font-size: 20px;
		font-weight: 600;
	}
	.subtitle {
		color: var(--text-dim);
		font-size: 13px;
		margin: 14px 0 20px;
		max-width: 640px;
		line-height: 1.5;
	}
	.toolbar {
		display: flex;
		align-items: center;
		gap: 10px;
		margin-bottom: 18px;
		flex-wrap: wrap;
	}
	.toolbar select,
	.name {
		border: 1px solid var(--border-strong);
		background: none;
		border-radius: 7px;
		padding: 8px 10px;
		color: var(--text);
		font-size: 13px;
		font-family: inherit;
	}
	.name {
		flex: 1;
		min-width: 160px;
		max-width: 280px;
	}
	.toolbar select:focus,
	.name:focus {
		outline: none;
		border-color: var(--accent);
	}
	.spacer {
		flex: 1;
	}
	.type-row {
		display: flex;
		align-items: center;
		gap: 12px;
		flex-wrap: wrap;
		margin-bottom: 16px;
	}
	.type-label {
		font-size: 12px;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--text-dim);
	}
	.type-row .seg {
		display: flex;
		border: 1px solid var(--border-strong);
		border-radius: 7px;
		overflow: hidden;
	}
	.type-row .seg button {
		background: none;
		border: none;
		color: var(--text-dim);
		padding: 6px 14px;
		font-size: 12.5px;
		cursor: pointer;
	}
	.type-row .seg button.active {
		background: var(--accent-wash);
		color: var(--accent-soft);
		font-weight: 600;
	}
	.type-hint {
		font-size: 11.5px;
		color: var(--text-dim);
		flex: 1;
		min-width: 180px;
	}
	.tabs {
		display: flex;
		gap: 4px;
		margin-bottom: 20px;
		border-bottom: 1px solid var(--border);
	}
	.tabs.kinds {
		margin: 14px 0 0;
	}
	.tabs a,
	.tabs button {
		background: none;
		border: none;
		border-bottom: 2px solid transparent;
		color: var(--text-dim);
		padding: 8px 14px;
		font-size: 13px;
		cursor: pointer;
		margin-bottom: -1px;
		text-decoration: none;
	}
	.tabs.kinds a {
		font-size: 14px;
		padding: 9px 18px;
	}
	.tabs a:hover,
	.tabs button:hover {
		color: var(--text);
	}
	.tabs a.active,
	.tabs button.active {
		color: var(--accent-soft);
		border-bottom-color: var(--accent);
		font-weight: 600;
	}
	.hidden {
		display: none;
	}
	.blank {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 16px;
		padding: 80px 0;
		color: var(--text-dim);
	}
</style>
