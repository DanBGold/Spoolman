<script lang="ts">
	import LabelWorkspace from '$components/labels/LabelWorkspace.svelte';
	import * as m from '$lib/paraglide/messages';
</script>

<svelte:head>
	<title>{m['documentTitle.labels.list']()}</title>
</svelte:head>

<LabelWorkspace kind="spool" />
