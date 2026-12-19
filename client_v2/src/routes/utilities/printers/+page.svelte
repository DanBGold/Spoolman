<script lang="ts">
	import Card from '$components/Card.svelte';
	import Button from '$components/Button.svelte';
	import ConfirmDialog from '$components/ConfirmDialog.svelte';
	import { getSettings, parseSetting, setSetting } from '$lib/api/settings';
	import { FieldType, type FieldDef, type FieldParams } from '$lib/api/fields';
	import { fields } from '$lib/stores/fields.svelte';
	import { toasts } from '$lib/stores/toasts.svelte';
	import {
		PRINTERS_3D_SETTING,
		newPrinterId,
		nextRack,
		parsePrinters,
		printerProblem,
		sortPrinters,
		type Printer3d,
		type PrinterProblem
	} from '$lib/printers3d';
	import * as m from '$lib/paraglide/messages';

	// Choosing this in the type list switches it to a text box for a type that isn't a
	// choice yet; saving the printer adds the new type to the room field's choices.
	const NEW_TYPE = '\u0000new';

	let printers = $state<Printer3d[]>([]);
	let loaded = $state(false);
	let loadFailed = $state(false);

	$effect(() => {
		fields.ensure('spool');
		void load();
	});

	async function load() {
		try {
			const s = await getSettings();
			printers = parsePrinters(parseSetting<unknown>(s[PRINTERS_3D_SETTING], []));
		} catch (e) {
			console.error('Failed to load 3D printers', e);
			loadFailed = true;
		} finally {
			loaded = true;
		}
	}

	// The printer's location is made of the first two location fields: the room (the
	// printer type) and the rack (the printer number).
	let locFields = $derived(fields.get('spool').filter((f) => f.location));
	let roomField = $derived<FieldDef | undefined>(locFields[0]);
	let rackField = $derived<FieldDef | undefined>(locFields[1]);
	let roomChoices = $derived(roomField?.field_type === FieldType.choice ? (roomField.choices ?? []) : null);
	let ready = $derived(loaded && fields.isLoaded('spool'));

	let sorted = $derived(sortPrinters(printers));

	// The add/edit form.
	let editing = $state<Printer3d | null>(null);
	let isNew = $state(false);
	let typingType = $state(false);
	let rackTouched = $state(false);
	let problem = $state<PrinterProblem | null>(null);
	let saving = $state(false);
	let editorEl = $state<HTMLDivElement | null>(null);

	function open(p: Printer3d | null) {
		isNew = !p;
		const room = p?.room ?? roomChoices?.[0] ?? '';
		editing = p
			? { ...p }
			: { id: newPrinterId(), name: '', brand: '', model: '', room, rack: nextRack(printers, room) };
		typingType = !!p && roomChoices !== null && !roomChoices.includes(p.room);
		rackTouched = false;
		problem = null;
		requestAnimationFrame(() => editorEl?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }));
	}

	function setRoom(room: string) {
		if (!editing) return;
		editing.room = room;
		// Until the number is typed by hand it follows the type: the next free number.
		if (!rackTouched) editing.rack = nextRack(printers, room, editing.id);
	}

	function onTypeSelect(value: string) {
		if (value === NEW_TYPE) {
			typingType = true;
			setRoom('');
		} else setRoom(value);
	}

	async function addRoomChoice(room: string) {
		if (!roomField || roomChoices === null || roomChoices.includes(room)) return;
		// eslint-disable-next-line @typescript-eslint/no-unused-vars
		const { key, entity_type, ...params } = roomField;
		await fields.save('spool', roomField.key, {
			...(params as FieldParams),
			choices: [...roomChoices, room]
		});
	}

	async function save() {
		if (!editing) return;
		const p: Printer3d = {
			...editing,
			name: editing.name.trim(),
			brand: editing.brand.trim(),
			model: editing.model.trim(),
			room: editing.room.trim(),
			rack: editing.rack.trim()
		};
		problem = printerProblem(p, printers);
		if (problem) return;
		const next = isNew ? [...printers, p] : printers.map((o) => (o.id === p.id ? p : o));
		saving = true;
		try {
			await addRoomChoice(p.room);
			await setSetting(PRINTERS_3D_SETTING, next);
			printers = next;
			editing = null;
			toasts.success(m['notifications.saveSuccessful']());
		} catch (e) {
			console.error('Failed to save 3D printer', e);
			toasts.error(m['utilities.printers3d.saveFailed']());
		} finally {
			saving = false;
		}
	}

	let deleting = $state<Printer3d | null>(null);
	let busy = $state(false);
	async function confirmDelete() {
		if (!deleting) return;
		const gone = deleting;
		const next = printers.filter((p) => p.id !== gone.id);
		busy = true;
		try {
			await setSetting(PRINTERS_3D_SETTING, next);
			printers = next;
			if (editing?.id === gone.id) editing = null;
			deleting = null;
		} catch (e) {
			console.error('Failed to delete 3D printer', e);
			toasts.error(m['utilities.printers3d.saveFailed']());
		} finally {
			busy = false;
		}
	}

	function problemText(p: PrinterProblem): string {
		switch (p) {
			case 'name':
				return m['utilities.printers3d.errors.name']();
			case 'room':
				return m['utilities.printers3d.errors.type']({ field: roomField?.name ?? '' });
			case 'rack':
				return m['utilities.printers3d.errors.number']({ field: rackField?.name ?? '' });
			case 'taken':
				return m['utilities.printers3d.errors.taken']();
		}
	}
</script>

<svelte:head>
	<title>{m['documentTitle.utilities.printers3d']()}</title>
</svelte:head>

<div class="page scroll-y">
	<div class="wrap">
		<div class="title">{m['utilities.printers3d.title']()}</div>
		<div class="subtitle">{m['utilities.printers3d.desc']()}</div>

		{#if !ready}
			<div class="note">{m['utilities.printers3d.loading']()}</div>
		{:else if loadFailed}
			<div class="note">{m['utilities.printers3d.loadFailed']()}</div>
		{:else if !roomField || !rackField}
			<div class="note">{m['utilities.printers3d.needsLocationFields']()}</div>
		{:else}
			<Card>
				{#if sorted.length === 0}
					<div class="empty">{m['utilities.printers3d.none']()}</div>
				{:else}
					<div class="table">
						<div class="row head-row">
							<span>{m['utilities.printers3d.name']()}</span>
							<span>{m['utilities.printers3d.brand']()}</span>
							<span>{m['utilities.printers3d.model']()}</span>
							<span>{roomField.name}</span>
							<span>{rackField.name}</span>
							<span></span>
						</div>
						{#each sorted as p (p.id)}
							<div class="row" class:current={editing?.id === p.id}>
								<span class="strong">{p.name}</span>
								<span>{p.brand || '—'}</span>
								<span>{p.model || '—'}</span>
								<span>{p.room}</span>
								<span class="mono">{p.rack}</span>
								<span class="act">
									<button class="mini" onclick={() => open(p)}>{m['buttons.edit']()}</button>
									<button class="mini danger" onclick={() => (deleting = p)}>{m['buttons.delete']()}</button>
								</span>
							</div>
						{/each}
					</div>
				{/if}
			</Card>

			{#if !editing}
				<button class="add-btn" onclick={() => open(null)}>+ {m['utilities.printers3d.add']()}</button>
			{:else}
				<div class="editor" bind:this={editorEl}>
					<div class="editor-title">
						{isNew ? m['utilities.printers3d.add']() : m['utilities.printers3d.edit']({ name: editing.name })}
					</div>
					<div class="form">
						<label class="fld wide">
							<span>{m['utilities.printers3d.name']()} <span class="req" aria-hidden="true">*</span></span>
							<input
								class="in"
								class:invalid={problem === 'name'}
								bind:value={editing.name}
								placeholder={m['utilities.printers3d.namePlaceholder']()}
								aria-required="true"
							/>
						</label>
						<label class="fld">
							<span>{m['utilities.printers3d.brand']()}</span>
							<input class="in" bind:value={editing.brand} placeholder="Creality" />
						</label>
						<label class="fld">
							<span>{m['utilities.printers3d.model']()}</span>
							<input class="in" bind:value={editing.model} placeholder="K2 Plus" />
						</label>
						<label class="fld">
							<span>{roomField.name} <span class="req" aria-hidden="true">*</span></span>
							{#if roomChoices !== null && !typingType}
								<select
									class="in"
									class:invalid={problem === 'room' || problem === 'taken'}
									value={editing.room}
									onchange={(e) => onTypeSelect(e.currentTarget.value)}
								>
									{#each roomChoices as c (c)}
										<option value={c}>{c}</option>
									{/each}
									<option value={NEW_TYPE}>{m['utilities.printers3d.newType']()}</option>
								</select>
							{:else}
								<input
									class="in"
									class:invalid={problem === 'room' || problem === 'taken'}
									value={editing.room}
									oninput={(e) => setRoom(e.currentTarget.value)}
									placeholder={m['utilities.printers3d.typePlaceholder']()}
									aria-required="true"
								/>
							{/if}
						</label>
						<label class="fld">
							<span>{rackField.name} <span class="req" aria-hidden="true">*</span></span>
							<input
								class="in mono char"
								class:invalid={problem === 'rack' || problem === 'taken'}
								value={editing.rack}
								maxlength="1"
								oninput={(e) => {
									rackTouched = true;
									if (editing) editing.rack = e.currentTarget.value;
								}}
								aria-required="true"
							/>
						</label>
					</div>
					<div class="hint">
						{m['utilities.printers3d.locationHint']({ room: roomField.name, rack: rackField.name })}
						{#if typingType && roomChoices !== null}
							{m['utilities.printers3d.newTypeHint']({ field: roomField.name })}
						{/if}
					</div>
					{#if problem}
						<div class="error" role="alert">{problemText(problem)}</div>
					{/if}
					<div class="buttons">
						<Button variant="outline" onclick={() => (editing = null)} disabled={saving}>
							{m['buttons.cancel']()}
						</Button>
						<Button onclick={save} disabled={saving}>{m['buttons.save']()}</Button>
					</div>
				</div>
			{/if}
		{/if}
	</div>
</div>

<ConfirmDialog
	open={deleting !== null}
	title={m['utilities.printers3d.deleteTitle']({ name: deleting?.name ?? '' })}
	lines={[m['utilities.printers3d.deleteBody']()]}
	confirmLabel={m['buttons.delete']()}
	onconfirm={confirmDelete}
	onclose={() => (deleting = null)}
	{busy}
/>

<style>
	.page {
		flex: 1;
		min-height: 0;
		padding: 22px 24px 48px;
	}
	.wrap {
		max-width: 820px;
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
	.note,
	.empty {
		padding: 16px 14px;
		font-size: 12.5px;
		color: var(--text-dim);
	}
	.table {
		display: grid;
		grid-template-columns: 1.4fr 1fr 1fr 1fr auto auto;
	}
	.row {
		display: grid;
		grid-column: 1 / -1;
		grid-template-columns: subgrid;
		gap: 12px;
		align-items: center;
		padding: 10px 14px;
		font-size: 12.5px;
	}
	.row:not(:first-child) {
		border-top: 1px solid var(--border-soft);
	}
	.row.current {
		background: var(--accent-wash);
	}
	.head-row {
		color: var(--text-dim);
		font-size: 11px;
		text-transform: uppercase;
		letter-spacing: 0.06em;
	}
	.strong {
		font-weight: 600;
	}
	.mono {
		font-family: var(--font-mono, monospace);
	}
	.act {
		display: flex;
		gap: 6px;
		justify-content: flex-end;
	}
	.mini {
		padding: 3px 9px;
		border-radius: var(--radius-sm);
		border: 1px solid var(--border-strong);
		background: none;
		color: var(--text-2);
		font-size: 11.5px;
		cursor: pointer;
		font-family: inherit;
	}
	.mini:hover {
		border-color: var(--accent);
	}
	.mini.danger:hover {
		border-color: var(--danger);
		color: var(--danger-soft);
	}
	.add-btn {
		margin-top: 12px;
		border: 1px dashed var(--accent-border);
		color: var(--accent-link);
		border-radius: var(--radius);
		padding: 8px 14px;
		font-size: 12.5px;
		cursor: pointer;
		background: none;
		font-family: inherit;
	}
	.add-btn:hover {
		border-color: var(--accent);
	}
	.editor {
		margin-top: 12px;
		background: var(--surface);
		border: 1px solid var(--accent-border);
		border-radius: var(--radius-lg);
		padding: 14px;
	}
	.editor-title {
		font-weight: 600;
		font-size: 13px;
		margin-bottom: 12px;
	}
	.form {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
		gap: 12px;
	}
	.fld {
		display: flex;
		flex-direction: column;
		gap: 5px;
		font-size: 11.5px;
		color: var(--text-dim);
	}
	.fld.wide {
		grid-column: 1 / -1;
	}
	.req {
		color: var(--danger);
	}
	.in {
		background: var(--input-bg);
		border: 1px solid var(--border-input);
		border-radius: var(--radius);
		color: var(--text);
		padding: 7px 10px;
		font-size: 13px;
	}
	.in.char {
		width: 4ch;
		text-align: center;
	}
	.in.invalid {
		border-color: var(--danger);
	}
	.hint {
		margin-top: 10px;
		font-size: 11.5px;
		color: var(--text-dim);
		line-height: 1.5;
	}
	.error {
		margin-top: 8px;
		font-size: 12px;
		color: var(--danger-soft);
	}
	.buttons {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
		margin-top: 14px;
	}
</style>
