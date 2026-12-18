<script lang="ts">
	// Where Print goes: a printer attached to the Spoolman server, or this device's own
	// print dialog (any printer the computer or phone can reach). Remembered per device.
	import { serverPrinter, SYSTEM_PRINT } from '$lib/stores/serverPrinter.svelte';
	import * as m from '$lib/paraglide/messages';

	// Re-read the Pi's printers whenever the picker appears (and when it's opened),
	// so printers added on the server show up without reloading the app. The last
	// known list stays on screen meanwhile.
	$effect(() => {
		void serverPrinter.load(true);
	});
</script>

{#if serverPrinter.options.length > 0}
	<label class="target">
		<span>{m['printing.printTo']()}</span>
		<select
			aria-label={m['printing.printTo']()}
			value={serverPrinter.target}
			onchange={(e) => (serverPrinter.target = e.currentTarget.value)}
			onfocus={() => void serverPrinter.load(true)}
		>
			<optgroup label={m['printing.serverPrinters']()}>
				{#each serverPrinter.options as p (p.name)}
					{@const role = serverPrinter.roleOf(p.name)}
					<option value={p.name}
						>{p.description || p.name}{role
							? ` · ${role === 'label' ? m['printing.roleTag.label']() : m['printing.roleTag.report']()}`
							: ''}</option
					>
				{/each}
			</optgroup>
			<optgroup label={m['printing.thisDevice']()}>
				<option value={SYSTEM_PRINT}>{m['printing.systemDialog']()}</option>
			</optgroup>
		</select>
	</label>
{/if}

<style>
	.target {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: 12px;
		color: var(--text-dim);
	}
	select {
		border: 1px solid var(--border-strong);
		background: var(--bg, transparent);
		border-radius: 7px;
		padding: 7px 8px;
		color: var(--text);
		font-size: 13px;
		font-family: inherit;
		max-width: 240px;
	}
	select:focus {
		outline: none;
		border-color: var(--accent);
	}
</style>
