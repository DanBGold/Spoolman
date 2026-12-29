<script lang="ts" generics="F extends object">
	// Around the editable fields of a panel: notices typing, and starts them over on Cancel.
	import type { Snippet } from 'svelte';
	import type { PanelEdits } from '$lib/library/panelEdits.svelte';

	let { edits, children }: { edits: PanelEdits<F>; children: Snippet } = $props();
</script>

{#key edits.revision}
	<div
		class="edits"
		oninput={() => (edits.typing = true)}
		onchange={() => (edits.typing = false)}
		onfocusout={() => (edits.typing = false)}
	>
		{@render children()}
	</div>
{/key}

<style>
	/* Only there to notice typing; the fields lay out as if it weren't. */
	.edits {
		display: contents;
	}
</style>
