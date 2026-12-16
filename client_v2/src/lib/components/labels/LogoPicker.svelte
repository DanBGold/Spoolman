<script lang="ts">
	// Pick a QR-code logo — None, the built-in Spoolman logo, optionally "Vendor's logo",
	// or one of the uploaded logos — and add or remove uploaded logos. Used for a QR
	// element in the Label Designer and for a vendor's own label logo.
	import { BUILTIN_LOGO_ID, VENDOR_LOGO } from '$lib/labels/logo';
	import { labelLogos } from '$lib/stores/labelLogos.svelte';
	import { toasts } from '$lib/stores/toasts.svelte';
	import * as m from '$lib/paraglide/messages';

	interface Props {
		/** '' = none; otherwise 'spoolman', 'vendor' or an uploaded logo's id. */
		value: string;
		onchange: (value: string) => void;
		/** Text label above the list; omit when the caller labels it. */
		label?: string;
		/** Offer "Vendor's …logo" (label elements; not for a vendor itself). */
		vendorOption?: boolean;
		/** Text for that option; defaults to "Vendor's QR logo". */
		vendorText?: string;
	}
	let { value, onchange, label, vendorOption = false, vendorText }: Props = $props();

	// Re-read the list whenever a picker appears, so logos added on another page, tab or
	// device show up without reloading the app.
	$effect(() => {
		void labelLogos.load(true);
	});

	const uploadedSelected = $derived(labelLogos.logos.find((l) => l.id === value));
	const missing = $derived(
		value !== '' &&
			value !== BUILTIN_LOGO_ID &&
			!(vendorOption && value === VENDOR_LOGO) &&
			labelLogos.loaded &&
			!uploadedSelected
	);
	// The built-in Spoolman logo and the uploaded ones, sorted A–Z together.
	const sortedLogos = $derived(
		[
			{ id: BUILTIN_LOGO_ID, name: m['labels.logoSpoolman']() },
			...labelLogos.logos.map((l) => ({ id: l.id, name: l.name }))
		].sort((x, y) => x.name.localeCompare(y.name, undefined, { sensitivity: 'base', numeric: true }))
	);
	let fileInput = $state<HTMLInputElement | undefined>();
	let adding = $state(false);

	async function add(file: File | undefined) {
		if (!file) return;
		adding = true;
		try {
			const logo = await labelLogos.add(file);
			onchange(logo.id);
		} catch (e) {
			console.error('Adding logo failed', e);
			toasts.error(m['labels.logoAddFailed']({ error: errorText(e) }));
		} finally {
			adding = false;
			if (fileInput) fileInput.value = '';
		}
	}
	// The server's own message when it refused the upload, else the error text.
	function errorText(e: unknown): string {
		const body = (e as { body?: { message?: unknown } })?.body;
		if (body && typeof body.message === 'string') return body.message;
		return e instanceof Error ? e.message : String(e);
	}
	async function rename() {
		const logo = uploadedSelected;
		if (!logo) return;
		const name = prompt(m['labels.logoRenamePrompt'](), logo.name)?.trim();
		if (!name || name === logo.name) return;
		try {
			await labelLogos.rename(logo.id, name.slice(0, 128));
		} catch (e) {
			console.error('Renaming logo failed', e);
			toasts.error(m['labels.logoRenameFailed']({ error: errorText(e) }));
		}
	}
	async function remove() {
		const logo = uploadedSelected;
		if (!logo || !confirm(m['labels.logoRemoveConfirm']({ name: logo.name }))) return;
		try {
			await labelLogos.remove(logo.id);
			onchange('');
		} catch (e) {
			console.error('Removing logo failed', e);
			toasts.error(m['labels.logoRemoveFailed']({ error: errorText(e) }));
		}
	}
</script>

<div class="logo-picker">
	{#snippet picker()}
		<select
			{value}
			aria-label={label ?? m['labels.logo']()}
			onchange={(e) => onchange(e.currentTarget.value)}
		>
			<option value="">{m['labels.logoNone']()}</option>
			{#if vendorOption}
				<option value={VENDOR_LOGO}>{vendorText ?? m['labels.logoVendor']()}</option>
			{/if}
			{#each sortedLogos as logo (logo.id)}
				<option value={logo.id}>{logo.name}</option>
			{/each}
			{#if missing}
				<option {value}>{m['labels.logoMissing']()}</option>
			{/if}
		</select>
	{/snippet}
	{#if label}
		<label>{label}{@render picker()}</label>
	{:else}
		{@render picker()}
	{/if}
	<div class="logo-actions">
		<button type="button" class="btn-sm" disabled={adding} onclick={() => fileInput?.click()}
			>{m['labels.logoAdd']()}</button
		>
		{#if uploadedSelected}
			<img class="logo-thumb" src={uploadedSelected.dataUrl} alt="" />
			<button type="button" class="btn-sm" onclick={rename}>{m['labels.logoRename']()}</button>
			<button type="button" class="btn-sm danger" onclick={remove}>{m['labels.logoRemove']()}</button>
		{/if}
		<input
			bind:this={fileInput}
			type="file"
			accept="image/png,image/jpeg,image/svg+xml,image/webp,image/gif"
			hidden
			onchange={(e) => add(e.currentTarget.files?.[0])}
		/>
	</div>
</div>

<style>
	.logo-picker {
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	label {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	select {
		border: 1px solid var(--border-strong);
		background: var(--bg, transparent);
		border-radius: 7px;
		padding: 7px 8px;
		color: var(--text);
		font-size: 13px;
		font-family: inherit;
		max-width: 260px;
	}
	.logo-actions {
		display: flex;
		align-items: center;
		gap: 6px;
		flex-wrap: wrap;
	}
	.btn-sm {
		border: 1px solid var(--border-strong);
		background: transparent;
		color: var(--text);
		border-radius: 6px;
		padding: 4px 9px;
		font-size: 12px;
		font-family: inherit;
		cursor: pointer;
	}
	.btn-sm:disabled {
		opacity: 0.5;
		cursor: default;
	}
	.btn-sm.danger {
		color: var(--danger, #c0392b);
	}
	.logo-thumb {
		width: 24px;
		height: 24px;
		object-fit: contain;
		background: #fff;
		border: 1px solid var(--border);
		border-radius: 4px;
	}
</style>
