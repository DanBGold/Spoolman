<script lang="ts" generics="F extends object">
	// Cancel, Save and Duplicate for a panel's edits. The last thing in the panel.
	import Copy from '@lucide/svelte/icons/copy';
	import Button from '../Button.svelte';
	import type { PanelEdits } from '$lib/library/panelEdits.svelte';
	import * as m from '$lib/paraglide/messages';

	interface Props {
		edits: PanelEdits<F>;
		onsave: () => void;
		onduplicate: () => void;
		duplicateDisabled?: boolean;
	}
	let { edits, onsave, onduplicate, duplicateDisabled = false }: Props = $props();
	let idle = $derived(!edits.dirty || edits.saving);
</script>

<div class="edit-bar">
	<Button variant="outline" disabled={idle} onclick={edits.cancel}>{m['buttons.cancel']()}</Button>
	<Button disabled={idle} onclick={onsave}
		>{edits.saving ? m['inspector.saving']() : m['buttons.save']()}</Button
	>
	<Button variant="outline" disabled={duplicateDisabled} onclick={onduplicate}
		><Copy size={15} /> {m['inspector.duplicateFilament']()}</Button
	>
	{#if edits.dirty}<span class="unsaved" role="status">{m['inspector.unsaved']()}</span>{/if}
</div>

<style>
	/* Stays in view at the bottom of the panel, however far down the fields go. The buttons
	   are on the left because the "saved" message comes up at the bottom right. */
	.edit-bar {
		position: sticky;
		bottom: 0;
		z-index: 5;
		display: flex;
		align-items: center;
		gap: 8px;
		margin-top: auto;
		padding: 10px 20px;
		background: var(--bg);
		border-top: 1px solid var(--border);
	}
	/* The phone sheet has 16px of padding below its content (see DetailPane); without this
	   the fields would show through there, under the bar. */
	@media (max-width: 860px) {
		.edit-bar {
			bottom: -16px;
		}
	}
	.unsaved {
		margin-left: 4px;
		font-size: 12px;
		color: var(--accent-link);
	}
</style>
