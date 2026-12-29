<script lang="ts">
	// Adds a manufacturer like another one. It asks for the name first: two manufacturers
	// with the same name can't be told apart, and new filaments find theirs by name.
	import ConfirmDialog from '../ConfirmDialog.svelte';
	import type { Vendor } from '$lib/types';
	import { spoolSource } from '$lib/api/spoolSource';
	import { toasts } from '$lib/stores/toasts.svelte';
	import * as m from '$lib/paraglide/messages';

	interface Props {
		/** The manufacturer to copy; null keeps the dialog closed. */
		source: Vendor | null;
		onclose: () => void;
		oncreated: (vendor: Vendor) => void;
	}
	let { source, onclose, oncreated }: Props = $props();

	let name = $derived(source?.name ?? '');
	let taken = $state('');
	let busy = $state(false);
	let input = $state<HTMLInputElement>();
	// After the dialog has taken the focus for itself.
	$effect(() => {
		if (input) setTimeout(() => input?.select());
	});

	const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();
	let ready = $derived(!!source && !!name.trim() && !same(name, source.name) && !same(name, taken));

	async function create() {
		if (!source || !ready || busy) return;
		busy = true;
		try {
			if (await spoolSource.vendorNameTaken(name)) {
				taken = name;
				return;
			}
			const created = await spoolSource.createVendor({ ...source, name: name.trim() });
			toasts.success(m['inspector.duplicateVendor.done']({ name: created.name }));
			onclose();
			oncreated(created);
		} catch (e) {
			console.error('Failed to duplicate the manufacturer', e);
			toasts.error(m['inspector.duplicateVendor.failed']());
		} finally {
			busy = false;
		}
	}
</script>

<ConfirmDialog
	open={source !== null}
	{busy}
	title={m['inspector.duplicateVendor.title']({ name: source?.name ?? '' })}
	lines={[m['inspector.duplicateVendor.body']()]}
	confirmLabel={m['inspector.duplicateFilament']()}
	confirmVariant="primary"
	confirmDisabled={!ready}
	onconfirm={create}
	{onclose}
>
	<label class="name"
		>{m['vendor.fields.name']()}
		<input
			bind:this={input}
			value={name}
			maxlength="64"
			oninput={(e) => (name = e.currentTarget.value)}
			onkeydown={(e) => e.key === 'Enter' && create()}
		/>
	</label>
	{#if taken && same(name, taken)}
		<p class="taken" role="alert">{m['inspector.duplicateVendor.taken']()}</p>
	{/if}
</ConfirmDialog>

<style>
	.name {
		display: flex;
		flex-direction: column;
		gap: 5px;
		font-size: 12px;
		color: var(--text-muted);
	}
	.name input {
		padding: 9px 11px;
		font-size: 13px;
		color: var(--text);
		background: var(--surface);
		border: 1px solid var(--border-strong);
		border-radius: var(--radius);
	}
	.name input:focus {
		border-color: var(--accent);
	}
	.taken {
		margin: 8px 0 0;
		font-size: 12px;
		color: var(--danger-soft);
	}
</style>
