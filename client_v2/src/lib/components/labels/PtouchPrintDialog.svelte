<script lang="ts">
	// The print options for a Brother P-touch, asked each time Print goes to one, like the
	// P-touch Editor's print dialog. It opens with the choices made last time.
	import Button from '../Button.svelte';
	import { untrack } from 'svelte';
	import X from '@lucide/svelte/icons/x';
	import * as m from '$lib/paraglide/messages';
	import type { PtouchOptions } from '$lib/labels/ptouch';

	interface Props {
		open: boolean;
		/** The printer's display name. */
		printer: string;
		/** Tape the labels are made for, in mm. */
		tapeMm: number;
		/** How many different labels are selected. */
		labels: number;
		/** Where the dialog starts: the options used last time. */
		initial: PtouchOptions;
		onprint: (options: PtouchOptions) => void;
		oncancel: () => void;
	}

	let { open, printer, tapeMm, labels, initial, onprint, oncancel }: Props = $props();

	// Reset from `initial` each time the dialog opens (below).
	let opts = $state<PtouchOptions>({ ...untrack(() => initial) });
	let dialog = $state<HTMLDivElement | null>(null);
	$effect(() => {
		if (open) {
			opts = { ...initial };
			dialog?.focus();
		}
	});

	const total = $derived(labels * Math.max(1, opts.copies || 1));

	function print() {
		onprint({ ...opts, copies: Math.min(99, Math.max(1, Math.round(opts.copies || 1))) });
	}
</script>

<svelte:window
	onkeydown={(e) => {
		if (open && e.key === 'Escape') oncancel();
	}}
/>

{#if open}
	<div class="overlay">
		<button class="backdrop" tabindex="-1" aria-hidden="true" onclick={oncancel}></button>
		<div
			class="dialog"
			role="dialog"
			aria-modal="true"
			aria-labelledby="ptouch-title"
			tabindex="-1"
			bind:this={dialog}
		>
			<div class="head">
				<span class="title" id="ptouch-title">{m['printing.ptouch.title']({ printer })}</span>
				<button class="x" onclick={oncancel} aria-label={m['buttons.close']()}><X size={16} /></button>
			</div>
			<form
				class="body"
				onsubmit={(e) => {
					e.preventDefault();
					print();
				}}
			>
				<p class="info">{m['printing.ptouch.info']({ tape: String(tapeMm), count: total })}</p>

				<label class="row">
					<span>{m['printing.ptouch.copies']()}</span>
					<input type="number" min="1" max="99" step="1" bind:value={opts.copies} />
				</label>

				<fieldset>
					<legend>{m['printing.ptouch.quality']()}</legend>
					<label class="check">
						<input
							type="radio"
							name="ptouch-quality"
							checked={!opts.highRes}
							onchange={() => (opts.highRes = false)}
						/>
						{m['printing.ptouch.standard']()}
					</label>
					<label class="check">
						<input
							type="radio"
							name="ptouch-quality"
							checked={opts.highRes}
							onchange={() => (opts.highRes = true)}
						/>
						{m['printing.ptouch.highRes']()}
					</label>
				</fieldset>

				<fieldset>
					<legend>{m['printing.ptouch.options']()}</legend>
					<label class="check" class:off={opts.specialTape}>
						<input type="checkbox" bind:checked={opts.autoCut} disabled={opts.specialTape} />
						{m['printing.ptouch.autoCut']()}
					</label>
					<label class="check" class:off={opts.specialTape}>
						<input type="checkbox" bind:checked={opts.chainPrint} disabled={opts.specialTape} />
						{m['printing.ptouch.chainPrint']()}
					</label>
					<label class="check">
						<input type="checkbox" bind:checked={opts.specialTape} />
						{m['printing.ptouch.specialTape']()}
					</label>
					<label class="check">
						<input type="checkbox" bind:checked={opts.mirror} />
						{m['printing.ptouch.mirror']()}
					</label>
				</fieldset>

				<div class="foot">
					<Button variant="outline" type="button" onclick={oncancel}>{m['buttons.cancel']()}</Button>
					<Button type="submit">{m['printing.ptouch.print']()}</Button>
				</div>
			</form>
		</div>
	</div>
{/if}

<style>
	.overlay {
		position: fixed;
		inset: 0;
		background: rgba(0, 0, 0, 0.6);
		z-index: 60;
		display: flex;
		align-items: flex-start;
		justify-content: center;
		padding: 12vh 16px 16px;
	}
	.backdrop {
		position: fixed;
		inset: 0;
		border: none;
		margin: 0;
		padding: 0;
		background: transparent;
		cursor: default;
	}
	.dialog {
		position: relative;
		z-index: 1;
		width: 380px;
		max-width: 100%;
		background: var(--bg);
		border: 1px solid var(--border-strong);
		border-radius: var(--radius-xl);
		box-shadow: 0 20px 60px rgba(0, 0, 0, 0.6);
		overflow: hidden;
	}
	.head {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 16px 20px 0;
	}
	.title {
		font-weight: 700;
		font-size: 15px;
	}
	.x {
		margin-left: auto;
		color: var(--text-dim);
		cursor: pointer;
		padding: 4px 8px;
		background: none;
		border: none;
		display: inline-flex;
	}
	.x:hover {
		color: var(--text);
	}
	.body {
		display: flex;
		flex-direction: column;
		gap: 14px;
		padding: 12px 20px 0;
		font-size: 13px;
		color: var(--text-2);
	}
	.info {
		margin: 0;
		font-size: 12px;
		color: var(--text-dim);
	}
	.row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
	}
	.row input {
		width: 80px;
		border: 1px solid var(--border-strong);
		background: none;
		border-radius: 6px;
		padding: 6px 8px;
		color: var(--text);
		font: inherit;
	}
	.row input:focus {
		outline: none;
		border-color: var(--accent);
	}
	fieldset {
		border: 1px solid var(--border);
		border-radius: 8px;
		margin: 0;
		padding: 8px 12px 10px;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	legend {
		padding: 0 4px;
		font-size: 11.5px;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--text-dim);
	}
	.check {
		display: flex;
		align-items: center;
		gap: 8px;
		cursor: pointer;
	}
	.check.off {
		opacity: 0.5;
		cursor: default;
	}
	.foot {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
		padding: 4px 0 18px;
	}
</style>
