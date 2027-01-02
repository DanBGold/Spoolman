<script lang="ts">
	import { beforeNavigate } from '$app/navigation';
	import { SvelteSet } from 'svelte/reactivity';
	import Card from '$components/Card.svelte';
	import Button from '$components/Button.svelte';
	import ConfirmDialog from '$components/ConfirmDialog.svelte';
	import QrScannerModal from '$components/QrScannerModal.svelte';
	import Swatch from '$components/Swatch.svelte';
	import ScanQrCode from '@lucide/svelte/icons/scan-qr-code';
	import X from '@lucide/svelte/icons/x';
	import { findOccupants } from '$lib/api/printer3d';
	import { spoolSource } from '$lib/api/spoolSource';
	import { LocationPartError, locationPatch } from '$lib/labels/location';
	import { fields } from '$lib/stores/fields.svelte';
	import { inventory } from '$lib/stores/inventory.svelte';
	import { settings } from '$lib/stores/settings.svelte';
	import { slotGuard } from '$lib/stores/slotGuard.svelte';
	import { toasts } from '$lib/stores/toasts.svelte';
	import { readBulkScan, repeatFilter, type BulkScan } from '$lib/utils/bulkScan';
	import * as m from '$lib/paraglide/messages';

	// Move many spools to one location: scan or type the location, then the spools.
	// Nothing is stored until Save.

	/** Where the spools go. */
	let location = $state('');
	/** What the location box holds; it becomes `location` on Enter or on leaving the box. */
	let locationText = $state('');
	let spoolText = $state('');
	/** The spools to move, the last one scanned first. */
	let ids = $state<number[]>([]);
	const loading = new SvelteSet<number>();

	let scanning = $state(false);
	let saving = $state(false);
	/** What the last scan did. */
	let message = $state<{ text: string; error: boolean } | null>(null);
	let question = $state<{ kind: 'save' } | { kind: 'cancel' } | { kind: 'next'; name: string } | null>(null);

	let spoolInput = $state<HTMLInputElement | null>(null);

	$effect(() => void fields.ensure('spool'));
	let ready = $derived(settings.loaded && (!settings.locationFromExtraFields || fields.isLoaded('spool')));
	let empty = $derived(!location && !locationText.trim() && !spoolText.trim() && ids.length === 0);

	let knownLocations = $state<string[]>([]);
	$effect(() => {
		spoolSource
			.locationChoices()
			.then((l) => (knownLocations = l))
			.catch((e) => console.error('Failed to load the locations', e));
	});

	beforeNavigate((nav) => {
		if (ids.length === 0) return;
		if (nav.type === 'leave')
			nav.cancel(); // shows the browser's own "leave site?" dialog
		else if (!confirm(m['utilities.bulkLocation.leave']({ count: ids.length }))) nav.cancel();
	});

	function spoolTitle(id: number): string {
		const f = inventory.filamentById(inventory.spoolById(id)?.filamentId ?? '');
		const vendor = f && inventory.vendorById(f.vendorId)?.name;
		return [`#${id}`, vendor, f?.name].filter(Boolean).join(' ');
	}

	function say(text: string) {
		message = { text, error: false };
	}
	function complain(text: string) {
		message = { text, error: true };
	}

	/** What to store to put a spool at `name`, or null (and a message) when it isn't a valid location. */
	function patchFor(name: string) {
		try {
			return locationPatch(name, {
				fromExtraFields: settings.locationFromExtraFields,
				separator: settings.locationSeparator,
				spoolFields: fields.get('spool')
			});
		} catch (e) {
			if (!(e instanceof LocationPartError)) throw e;
			complain(m['utilities.bulkLocation.badPart']({ location: name, value: e.value, field: e.field }));
			return null;
		}
	}

	function setLocation(name: string) {
		location = locationText = name;
		if (name) say(m['utilities.bulkLocation.locationSet']({ location: name }));
		else message = null;
	}

	/** Take over a scanned or typed location. With spools listed for another one, ask first. */
	function takeLocation(name: string) {
		if (name && !patchFor(name)) return;
		if (name && location && name !== location && ids.length) {
			locationText = name;
			message = null;
			question = { kind: 'next', name };
		} else setLocation(name);
	}

	async function addSpool(id: number) {
		if (ids.includes(id)) {
			say(m['utilities.bulkLocation.alreadyListed']({ id: String(id) }));
			return;
		}
		if (loading.has(id)) return;
		loading.add(id);
		try {
			const spool = await spoolSource.fetchSpool(id);
			if (!spool) {
				complain(m['utilities.bulkLocation.noSpool']({ id: String(id) }));
				return;
			}
			ids = [id, ...ids];
			say(m['utilities.bulkLocation.added']({ id: String(id) }));
			navigator.vibrate?.(60); // felt when scanning with a phone
		} catch (e) {
			console.error('Failed to load the spool', e);
			complain(m['utilities.bulkLocation.loadFailed']({ id: String(id) }));
		} finally {
			loading.delete(id);
		}
	}

	function take(scan: BulkScan) {
		if (scan.kind === 'spool') void addSpool(scan.id);
		else if (scan.kind === 'location') takeLocation(scan.name);
		else if (scan.kind === 'filament') complain(m['utilities.bulkLocation.filamentLabel']());
		else complain(m['utilities.bulkLocation.unknownCode']());
	}

	// The camera stays on between scans; while a question is open it is ignored.
	const isFresh = repeatFilter();
	function onDecode(text: string): boolean {
		if (!question && !saving && ready && isFresh(text, Date.now())) take(readBulkScan(text));
		return false;
	}

	// A handheld scanner types the code into the box that has the focus and presses
	// Enter, so either box takes either kind of code.
	function commitLocation() {
		const text = locationText.trim();
		if (question || saving || text === location) return;
		const scan = readBulkScan(text);
		if (!text) setLocation('');
		else if (scan.kind === 'location') takeLocation(scan.name);
		else {
			locationText = location;
			take(scan);
		}
	}
	function onLocationKey(e: KeyboardEvent) {
		if (e.key !== 'Enter') return;
		e.preventDefault();
		commitLocation();
		if (!question && location && locationText === location) spoolInput?.focus();
	}
	function commitSpool() {
		const text = spoolText.trim();
		if (!text || question || saving) return;
		spoolText = '';
		take(readBulkScan(text, true));
	}
	function onSpoolKey(e: KeyboardEvent) {
		if (e.key !== 'Enter') return;
		e.preventDefault();
		commitSpool();
	}

	/** Move the listed spools. Those that couldn't be moved stay listed; true when none are left. */
	async function moveAll(): Promise<boolean> {
		const target = location;
		const patch = patchFor(target);
		if (!patch) return false;
		saving = true;
		const failed: number[] = [];
		let moved = 0;
		try {
			let isSlot = false;
			if ('extra' in patch) {
				try {
					isSlot = (await findOccupants(null, patch.extra)).printer !== '';
				} catch (e) {
					// Not knowing is no reason to stop the move (as in slotGuard).
					console.error('Failed to check for a printer slot', e);
				}
			}
			if (isSlot && ids.length > 1) {
				complain(m['utilities.bulkLocation.oneSlot']({ location: target }));
				return false;
			}
			for (const id of [...ids].reverse()) {
				try {
					if (inventory.spoolById(id)?.location !== target) {
						if (isSlot && 'extra' in patch && !(await slotGuard.allow(id, patch.extra))) continue;
						await spoolSource.saveSpool(id, patch);
					}
					moved++;
					ids = ids.filter((i) => i !== id);
				} catch (e) {
					console.error('Failed to move spool', id, e);
					failed.push(id);
				}
			}
		} finally {
			saving = false;
		}
		message = null;
		if (moved) toasts.success(m['utilities.bulkLocation.moved']({ count: moved, location: target }));
		if (failed.length)
			complain(m['utilities.bulkLocation.failed']({ ids: failed.map((id) => `#${id}`).join(', ') }));
		return ids.length === 0;
	}

	function askSave() {
		commitLocation(); // typed, but the box not left yet
		commitSpool();
		if (question || !location || locationText.trim() !== location || ids.length === 0) return;
		question = { kind: 'save' };
	}

	async function confirmed() {
		const q = question;
		question = null;
		if (q?.kind === 'save') await moveAll();
		else if (q?.kind === 'next') {
			if (await moveAll()) setLocation(q.name);
			else locationText = location;
		} else if (q?.kind === 'cancel') {
			ids = [];
			spoolText = '';
			setLocation('');
		}
	}
	function declined() {
		if (question?.kind === 'next') locationText = location;
		question = null;
	}
	/** Only the location was wrong: the spools already listed go to the new one. */
	function changeTarget() {
		if (question?.kind !== 'next') return;
		const { name } = question;
		question = null;
		setLocation(name);
	}

	let dialog = $derived.by(() => {
		const count = ids.length;
		if (question?.kind === 'next')
			return {
				title: m['utilities.bulkLocation.nextTitle']({ count, location }),
				lines: [m['utilities.bulkLocation.nextBody']({ location: question.name })],
				confirm: m['utilities.bulkLocation.nextConfirm'](),
				cancel: m['utilities.bulkLocation.nextCancel']({ location })
			};
		if (question?.kind === 'cancel')
			return {
				title: m['utilities.bulkLocation.clearTitle'](),
				lines: [m['utilities.bulkLocation.clearBody']()],
				confirm: m['utilities.bulkLocation.clearConfirm'](),
				cancel: m['utilities.bulkLocation.clearCancel']()
			};
		return {
			title: m['utilities.bulkLocation.saveTitle']({ count, location }),
			lines: [ids.map((id) => `#${id}`).join(', ')],
			confirm: m['buttons.save'](),
			cancel: m['buttons.cancel']()
		};
	});

	let scanStatus = $derived(
		[
			location
				? m['utilities.bulkLocation.scanLocation']({ location })
				: m['utilities.bulkLocation.scanNoLocation'](),
			m['utilities.bulkLocation.count']({ count: ids.length })
		].join(' · ')
	);
</script>

<svelte:head>
	<title>{m['documentTitle.utilities.bulkLocation']()}</title>
</svelte:head>

<div class="page scroll-y">
	<div class="wrap">
		<div class="title">{m['utilities.bulkLocation.title']()}</div>
		<div class="subtitle">{m['utilities.bulkLocation.desc']()}</div>

		<div class="scan">
			<Button disabled={!ready || saving} onclick={() => (scanning = true)}>
				<ScanQrCode size={15} />
				{m['utilities.bulkLocation.scan']()}
			</Button>
		</div>

		<label class="fld">
			<span>{m['spool.fields.location']()}</span>
			<input
				class="in"
				type="text"
				list="bulk-locations"
				autocomplete="off"
				autocapitalize="off"
				spellcheck="false"
				placeholder={m['utilities.bulkLocation.locationPlaceholder']()}
				bind:value={locationText}
				disabled={!ready || saving}
				onchange={commitLocation}
				onkeydown={onLocationKey}
			/>
		</label>
		<datalist id="bulk-locations">
			{#each knownLocations as l (l)}<option value={l}></option>{/each}
		</datalist>

		<label class="fld">
			<span>{m['utilities.bulkLocation.addSpool']()}</span>
			<span class="with-btn">
				<input
					class="in"
					type="text"
					autocomplete="off"
					placeholder={m['utilities.bulkLocation.spoolPlaceholder']()}
					bind:this={spoolInput}
					bind:value={spoolText}
					disabled={!ready || saving}
					onkeydown={onSpoolKey}
				/>
				<Button variant="outline" disabled={!spoolText.trim() || saving} onclick={commitSpool}
					>{m['utilities.bulkLocation.add']()}</Button
				>
			</span>
		</label>

		<div class="message" class:error={message?.error} role="status">{message?.text ?? ''}</div>

		<div class="sec-label">{m['utilities.bulkLocation.count']({ count: ids.length })}</div>
		<Card>
			{#if ids.length === 0}
				<div class="empty">{m['utilities.bulkLocation.none']()}</div>
			{:else}
				<ul class="list">
					{#each ids as id (id)}
						{@const s = inventory.spoolById(id)}
						{@const f = s && inventory.filamentById(s.filamentId)}
						<li>
							{#if f}<Swatch colors={f.colors} direction={f.multiColorDirection} size={22} radius={5} />{/if}
							<span class="what">
								<span class="name">{spoolTitle(id)}</span>
								<span class="where"
									>{s?.location || m['library.noLocation']()}{#if s?.archived}
										· {m['utilities.bulkLocation.archived']()}{/if}</span
								>
							</span>
							<button
								class="x"
								disabled={saving}
								aria-label={m['utilities.bulkLocation.remove']({ id: String(id) })}
								title={m['utilities.bulkLocation.remove']({ id: String(id) })}
								onclick={() => (ids = ids.filter((i) => i !== id))}><X size={16} /></button
							>
						</li>
					{/each}
				</ul>
			{/if}
		</Card>

		<div class="buttons">
			<Button variant="outline" disabled={empty || saving} onclick={() => (question = { kind: 'cancel' })}
				>{m['buttons.cancel']()}</Button
			>
			<Button disabled={!ready || saving || ids.length === 0 || !locationText.trim()} onclick={askSave}
				>{m['buttons.save']()}</Button
			>
		</div>
	</div>
</div>

<QrScannerModal
	open={scanning}
	title={m['utilities.bulkLocation.title']()}
	hint={m['utilities.bulkLocation.scanHint']()}
	status={scanStatus}
	notice={message}
	ondecode={onDecode}
	onclose={() => (scanning = false)}
/>

<ConfirmDialog
	open={question !== null}
	title={dialog.title}
	lines={dialog.lines}
	confirmLabel={dialog.confirm}
	cancelLabel={dialog.cancel}
	confirmVariant={question?.kind === 'cancel' ? 'danger' : 'primary'}
	onconfirm={confirmed}
	altLabel={m['utilities.bulkLocation.nextChange']()}
	onalt={question?.kind === 'next' ? changeTarget : undefined}
	onclose={declined}
/>

<style>
	.page {
		flex: 1;
		min-height: 0;
		padding: 22px 24px 48px;
	}
	.wrap {
		max-width: 560px;
		margin: 0 auto;
	}
	.title {
		font-weight: 700;
		font-size: 16px;
	}
	.subtitle {
		font-size: 12px;
		color: var(--text-dim);
		margin: 3px 0 16px;
		line-height: 1.5;
	}
	.scan {
		display: flex;
		margin-bottom: 14px;
	}
	.fld {
		display: flex;
		flex-direction: column;
		gap: 5px;
		margin-bottom: 12px;
		font-size: 11.5px;
		color: var(--text-dim);
	}
	.with-btn {
		display: flex;
		gap: 8px;
	}
	.in {
		flex: 1;
		min-width: 0;
		background: var(--input-bg);
		border: 1px solid var(--border-input);
		border-radius: var(--radius);
		color: var(--text);
		padding: 8px 10px;
		font-size: 14px;
	}
	.message {
		min-height: 18px;
		font-size: 12.5px;
		color: var(--text-2);
	}
	.message.error {
		color: var(--danger-soft);
	}
	.sec-label {
		font-size: 11px;
		text-transform: uppercase;
		letter-spacing: 0.07em;
		color: var(--text-dim);
		padding: 12px 0 8px;
	}
	.empty {
		padding: 16px 14px;
		font-size: 12.5px;
		color: var(--text-dim);
	}
	.list {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.list li {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 9px 8px 9px 14px;
	}
	.list li:not(:first-child) {
		border-top: 1px solid var(--border-soft);
	}
	.what {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	.name {
		font-size: 13px;
		overflow-wrap: anywhere;
	}
	.where {
		font-size: 11.5px;
		color: var(--text-dim);
	}
	.x {
		display: flex;
		padding: 8px;
		background: none;
		border: none;
		color: var(--text-dim);
		cursor: pointer;
	}
	.x:hover {
		color: var(--text);
	}
	.buttons {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
		margin-top: 14px;
	}
</style>
