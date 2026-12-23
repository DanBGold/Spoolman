<script lang="ts">
	// Asks what to do with the spool already in a 3D printer slot (see slotGuard).
	import ConfirmDialog from './ConfirmDialog.svelte';
	import { slotGuard } from '$lib/stores/slotGuard.svelte';
	import * as m from '$lib/paraglide/messages';

	let prompt = $derived(slotGuard.prompt);
	let ids = $derived(prompt?.spools.map((s) => `#${s.id}`).join(', ') ?? '');
</script>

<ConfirmDialog
	open={prompt !== null}
	busy={slotGuard.busy}
	title={m['spool.slotTaken.title']()}
	lines={prompt
		? [
				...prompt.spools.map((s) =>
					m['spool.slotTaken.holds']({
						location: s.location,
						printer: prompt.printer,
						id: String(s.id),
						name: s.name
					})
				),
				prompt.spoolId === null
					? m['spool.slotTaken.askNew']({ ids })
					: m['spool.slotTaken.ask']({ ids, id: String(prompt.spoolId) })
			]
		: []}
	confirmLabel={m['spool.slotTaken.archive']()}
	confirmVariant="primary"
	onconfirm={() => slotGuard.choose('archive')}
	altLabel={m['spool.slotTaken.clear']()}
	onalt={() => slotGuard.choose('clear')}
	onclose={() => slotGuard.choose('cancel')}
/>
