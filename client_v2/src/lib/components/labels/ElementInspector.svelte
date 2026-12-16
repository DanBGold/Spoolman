<script lang="ts">
	import type { LabelElement, ElementType, LabelKind } from '$lib/labels/types';
	import type { PlaceholderGroup } from '$lib/labels/template';
	import { qrTemplate, defaultUrlTemplate } from '$lib/labels/qr';
	import LengthInput from './LengthInput.svelte';
	import { BUILTIN_LOGO_ID } from '$lib/labels/logo';
	import { labelLogos } from '$lib/stores/labelLogos.svelte';
	import { toasts } from '$lib/stores/toasts.svelte';
	import * as m from '$lib/paraglide/messages';

	interface Props {
		el: LabelElement | null;
		groups: PlaceholderGroup[];
		baseUrl: string;
		/** The design's label kind, so the QR preview shows the right spool/filament target. */
		kind: LabelKind;
		onchange: (el: LabelElement) => void;
		ondelete: () => void;
	}
	let { el, groups, baseUrl, kind, onchange, ondelete }: Props = $props();

	const KIND_LABELS: Record<ElementType, () => string> = {
		qr: m['labels.kind.qr'],
		rect: m['labels.kind.rect'],
		swatch: m['labels.kind.swatch'],
		text: m['labels.kind.text']
	};

	// Emit an updated element with a shallow patch applied.
	function update(patch: Record<string, unknown>) {
		if (el) onchange({ ...el, ...patch } as LabelElement);
	}
	// --- QR centre logo -------------------------------------------------------------
	$effect(() => {
		void labelLogos.load();
	});
	// '' = no logo; otherwise the logo id ('spoolman' or an uploaded logo).
	const logoValue = $derived(el?.type === 'qr' && el.logo ? el.logoId || BUILTIN_LOGO_ID : '');
	const uploadedSelected = $derived(labelLogos.logos.find((l) => l.id === logoValue));
	const logoMissing = $derived(
		logoValue !== '' && logoValue !== BUILTIN_LOGO_ID && labelLogos.loaded && !uploadedSelected
	);
	let logoFile = $state<HTMLInputElement | undefined>();
	let addingLogo = $state(false);

	function setLogo(value: string) {
		if (value === '') update({ logo: false, logoId: undefined });
		else update({ logo: true, logoId: value === BUILTIN_LOGO_ID ? undefined : value });
	}
	async function addLogo(file: File | undefined) {
		if (!file) return;
		addingLogo = true;
		try {
			const logo = await labelLogos.add(file);
			setLogo(logo.id);
		} catch (e) {
			console.error('Adding logo failed', e);
			toasts.error(m['labels.logoAddFailed']({ error: e instanceof Error ? e.message : String(e) }));
		} finally {
			addingLogo = false;
			if (logoFile) logoFile.value = '';
		}
	}
	async function removeLogo() {
		const logo = uploadedSelected;
		if (!logo || !confirm(m['labels.logoRemoveConfirm']({ name: logo.name }))) return;
		await labelLogos.remove(logo.id);
		setLogo('');
	}

	function insertField(token: string) {
		if (el?.type === 'text') update({ template: `${el.template}{${token}}` });
	}
	// Switching a QR element to a custom URL: seed the template from the URL form
	// so the user has a working `{id}` link to edit instead of a blank field.
	function setEncoding(value: string) {
		if (el?.type !== 'qr') return;
		if (value === 'custom') {
			update({ encoding: 'custom', urlTemplate: el.urlTemplate || defaultUrlTemplate({ baseUrl, kind }) });
		} else {
			update({ encoding: value });
		}
	}
</script>

{#if !el}
	<div class="empty">{m['labels.selectElement']()}</div>
{:else}
	<div class="inspector">
		<div class="kind">{KIND_LABELS[el.type]()}</div>

		<div class="row2">
			<label
				>{m['labels.xMm']()}<LengthInput
					dense
					step={0.5}
					value={el.x}
					onchange={(v) => update({ x: v })}
				/></label
			>
			<label
				>{m['labels.yMm']()}<LengthInput
					dense
					step={0.5}
					value={el.y}
					onchange={(v) => update({ y: v })}
				/></label
			>
		</div>

		{#if el.type === 'qr'}
			<label
				>{m['labels.sizeMm']()}<LengthInput
					dense
					step={0.5}
					min={5}
					value={el.size}
					onchange={(v) => update({ size: v })}
				/></label
			>
			<label
				>{m['labels.logo']()}
				<select value={logoValue} onchange={(e) => setLogo(e.currentTarget.value)}>
					<option value="">{m['labels.logoNone']()}</option>
					<option value={BUILTIN_LOGO_ID}>{m['labels.logoSpoolman']()}</option>
					{#each labelLogos.logos as logo (logo.id)}
						<option value={logo.id}>{logo.name}</option>
					{/each}
					{#if logoMissing}
						<option value={logoValue}>{m['labels.logoMissing']()}</option>
					{/if}
				</select>
			</label>
			<div class="logo-actions">
				<button type="button" class="btn-sm" disabled={addingLogo} onclick={() => logoFile?.click()}
					>{m['labels.logoAdd']()}</button
				>
				{#if uploadedSelected}
					<img class="logo-thumb" src={uploadedSelected.dataUrl} alt="" />
					<button type="button" class="btn-sm danger" onclick={removeLogo}>{m['labels.logoRemove']()}</button>
				{/if}
				<input
					bind:this={logoFile}
					type="file"
					accept="image/png,image/jpeg,image/svg+xml,image/webp,image/gif"
					hidden
					onchange={(e) => addLogo(e.currentTarget.files?.[0])}
				/>
			</div>
			<label
				>{m['printing.qrcode.useHTTPUrl.label']()}
				<select value={el.encoding} onchange={(e) => setEncoding(e.currentTarget.value)}>
					<option value="scheme">{m['printing.qrcode.useHTTPUrl.options.default']()}</option>
					<option value="url">{m['printing.qrcode.useHTTPUrl.options.url']()}</option>
					<option value="custom">{m['printing.qrcode.useHTTPUrl.options.custom']()}</option>
				</select>
			</label>
			{#if el.encoding === 'custom'}
				<label
					>{m['printing.qrcode.customUrl.label']()}
					<input
						type="text"
						value={el.urlTemplate ?? ''}
						onchange={(e) => update({ urlTemplate: e.currentTarget.value })}
					/>
				</label>
				<p class="hint">
					{m['printing.qrcode.customUrl.hint']()} <code>{'{id}'}</code>
				</p>
				<p class="hint">
					{m['printing.qrcode.customUrl.fieldsHint']()} <code>{'{filament.id}'}</code>
				</p>
				<p class="hint">{m['printing.qrcode.customUrl.caveat']()}</p>
			{:else}
				<p class="hint">{m['printing.qrcode.useHTTPUrl.tooltip']()}</p>
				<p class="hint">
					{m['printing.qrcode.useHTTPUrl.preview']()}
					<code>{qrTemplate(el, { baseUrl, kind })}</code>
				</p>
			{/if}
		{:else if el.type === 'text'}
			<div class="row2">
				<label
					>{m['labels.widthMm']()}<LengthInput
						dense
						step={0.5}
						min={2}
						value={el.w}
						onchange={(v) => update({ w: v })}
					/></label
				>
				<label
					>{m['labels.fontMm']()}<LengthInput
						dense
						step={0.25}
						min={1}
						value={el.fontSize}
						onchange={(v) => update({ fontSize: v })}
					/></label
				>
			</div>
			<div class="row2">
				<label
					>{m['labels.align']()}
					<select value={el.align} onchange={(e) => update({ align: e.currentTarget.value })}>
						<option value="left">{m['labels.alignLeft']()}</option>
						<option value="center">{m['labels.alignCenter']()}</option>
						<option value="right">{m['labels.alignRight']()}</option>
					</select>
				</label>
				<label class="check"
					><input
						type="checkbox"
						checked={el.bold}
						onchange={(e) => update({ bold: e.currentTarget.checked })}
					/>
					{m['labels.bold']()}</label
				>
			</div>
			<label class="color-row"
				>{m['filament.fields.colorHex']()}
				<input
					type="color"
					value={el.color}
					onchange={(e) => update({ color: e.currentTarget.value })}
				/></label
			>
			<label class="check"
				><input
					type="checkbox"
					checked={el.wrap !== false}
					onchange={(e) => update({ wrap: e.currentTarget.checked })}
				/>
				{m['labels.wrapText']()}</label
			>
			{#if el.wrap === false}
				<p class="hint">{m['labels.hintNowrap']()}</p>
			{/if}
			<label
				>{m['labels.textTemplate']()}
				<textarea rows="3" value={el.template} onchange={(e) => update({ template: e.currentTarget.value })}
				></textarea>
			</label>
			<label
				>{m['labels.insertField']()}
				<select
					value=""
					onchange={(e) => {
						insertField(e.currentTarget.value);
						e.currentTarget.value = '';
					}}
				>
					<option value="" disabled>{m['labels.chooseField']()}</option>
					{#each groups as g (g.entity)}
						<optgroup label={g.labelKey()}>
							{#each g.items as item (item.token)}
								<option value={item.token}>{item.labelKey ? item.labelKey() : item.label}</option>
							{/each}
						</optgroup>
					{/each}
				</select>
			</label>
			<p class="hint">{m['labels.hintWrap']()} <code>{'{Temp: {filament.nozzleTemp}°C}'}</code></p>
		{:else if el.type === 'swatch'}
			<div class="row2">
				<label
					>{m['labels.widthMm']()}<LengthInput
						dense
						step={0.5}
						min={2}
						value={el.w}
						onchange={(v) => update({ w: v })}
					/></label
				>
				<label
					>{m['labels.heightMm']()}<LengthInput
						dense
						step={0.5}
						min={2}
						value={el.h}
						onchange={(v) => update({ h: v })}
					/></label
				>
			</div>
			<label
				>{m['labels.cornerRadiusMm']()}<LengthInput
					dense
					step={0.5}
					min={0}
					value={el.radius}
					onchange={(v) => update({ radius: v })}
				/></label
			>
			<p class="hint">{m['labels.hintSwatch']()}</p>
		{:else if el.type === 'rect'}
			<div class="row2">
				<label
					>{m['labels.widthMm']()}<LengthInput
						dense
						step={0.5}
						min={1}
						value={el.w}
						onchange={(v) => update({ w: v })}
					/></label
				>
				<label
					>{m['labels.heightMm']()}<LengthInput
						dense
						step={0.5}
						min={1}
						value={el.h}
						onchange={(v) => update({ h: v })}
					/></label
				>
			</div>
			<div class="row2">
				<label
					>{m['labels.radiusMm']()}<LengthInput
						dense
						step={0.5}
						min={0}
						value={el.radius}
						onchange={(v) => update({ radius: v })}
					/></label
				>
				<label
					>{m['labels.strokeMm']()}<LengthInput
						dense
						step={0.1}
						min={0}
						value={el.strokeWidth}
						onchange={(v) => update({ strokeWidth: v })}
					/></label
				>
			</div>
			<div class="row2">
				<label class="color-row"
					>{m['labels.fill']()}
					<input
						type="color"
						value={el.fill || '#ffffff'}
						onchange={(e) => update({ fill: e.currentTarget.value })}
					/></label
				>
				<label class="color-row"
					>{m['labels.stroke']()}
					<input
						type="color"
						value={el.stroke || '#000000'}
						onchange={(e) => update({ stroke: e.currentTarget.value })}
					/></label
				>
			</div>
			<button class="clear-fill" onclick={() => update({ fill: '' })}>{m['labels.clearFill']()}</button>
		{/if}

		<button class="delete" onclick={ondelete}>{m['labels.deleteElement']()}</button>
	</div>
{/if}

<style>
	.empty {
		color: var(--text-dim);
		font-size: 12.5px;
		padding: 16px 4px;
		line-height: 1.5;
	}
	.inspector {
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.kind {
		text-transform: capitalize;
		font-weight: 600;
		font-size: 13px;
		color: var(--accent-soft);
	}
	label {
		display: flex;
		flex-direction: column;
		gap: 4px;
		font-size: 11.5px;
		color: var(--text-dim);
	}
	.row2 {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: 8px;
	}
	select,
	textarea,
	input[type='text'] {
		width: 100%;
		border: 1px solid var(--border-strong);
		background: none;
		border-radius: 6px;
		padding: 7px 9px;
		color: var(--text);
		font-size: 12.5px;
		font-family: inherit;
	}
	input:focus,
	select:focus,
	textarea:focus {
		outline: none;
		border-color: var(--accent);
	}
	textarea {
		resize: vertical;
	}
	.check {
		flex-direction: row;
		align-items: center;
		gap: 6px;
		font-size: 12.5px;
		color: var(--text-2);
		align-self: end;
		padding-bottom: 7px;
	}
	.check input {
		width: auto;
	}
	.color-row {
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
		font-size: 12.5px;
		color: var(--text-2);
	}
	.color-row input[type='color'] {
		width: 40px;
		height: 26px;
		padding: 0;
		border: 1px solid var(--border-strong);
		background: none;
		border-radius: 6px;
	}
	.hint {
		font-size: 11px;
		color: var(--text-dim);
		line-height: 1.4;
		margin: 0;
	}
	.hint code {
		font-family: var(--font-mono);
		font-size: 10.5px;
	}
	.clear-fill {
		background: none;
		border: 1px solid var(--border-strong);
		color: var(--text-2);
		border-radius: 6px;
		padding: 6px;
		font-size: 12px;
		cursor: pointer;
	}
	.clear-fill:hover {
		border-color: var(--accent);
	}
	.delete {
		margin-top: 6px;
		background: none;
		border: 1px solid var(--danger);
		color: var(--danger);
		border-radius: 6px;
		padding: 7px;
		font-size: 12.5px;
		cursor: pointer;
	}
	.delete:hover {
		background: color-mix(in srgb, var(--danger) 12%, transparent);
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
