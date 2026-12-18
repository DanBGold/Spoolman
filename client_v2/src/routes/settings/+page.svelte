<script lang="ts">
	import Toggle from '$components/Toggle.svelte';
	import Card from '$components/Card.svelte';
	import SettingRow from '$components/settings/SettingRow.svelte';
	import ExtraFieldsManager from '$components/settings/ExtraFieldsManager.svelte';
	import ScannerSettings from '$components/settings/ScannerSettings.svelte';
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import { settings, type PrinterRole } from '$lib/stores/settings.svelte';
	import { toasts } from '$lib/stores/toasts.svelte';
	import { serverPrinter } from '$lib/stores/serverPrinter.svelte';
	import { theme, type ThemePref } from '$lib/stores/theme.svelte';
	import { locales, getLocale, setLocale, isLocale } from '$lib/paraglide/runtime.js';
	import * as m from '$lib/paraglide/messages';
	import { languages } from '$lib/i18n/languages';
	import { trackSave } from '$lib/utils/autosave';
	import { numericInput, parseDecimal } from '$lib/utils/numeric';
	import { page } from '$app/state';
	import { entityFromUrl, gotoEntity, EXTRA_FIELDS_ANCHOR } from '$lib/settings/params';

	// Which entity's extra fields to show comes from the URL (`?fields=…`), so the
	// inspectors can link straight at the tab they're about; a URL that says nothing
	// falls back to spools.
	let fieldsEntity = $derived(entityFromUrl(page.url.searchParams) ?? 'spool');

	// Setting a reader up is a hardware topic — which board, which firmware, how it
	// reaches an instance behind a reverse proxy — so it lives in the wiki, where it
	// can be corrected and extended without a release.
	const SCANNER_WIKI_URL = 'https://github.com/Donkie/Spoolman/wiki/Tag-scanners';

	const themeOptions: { value: ThemePref; label: () => string }[] = [
		{ value: 'system', label: m['settings.appearance.theme.system'] },
		{ value: 'light', label: m['settings.appearance.theme.light'] },
		{ value: 'dark', label: m['settings.appearance.theme.dark'] }
	];

	function saveCurrency(v: string) {
		const code = v.trim().toUpperCase();
		if (/^[A-Z]{3}$/.test(code)) trackSave(settings.setCurrency(code));
	}
	// Turning on extra-field locations offers to rebuild every spool's location right away;
	// declining leaves them as they are until each spool is next edited.
	async function toggleLocationFromExtraFields(on: boolean) {
		let saved = true;
		await trackSave(
			settings.setLocationFromExtraFields(on).catch((e) => {
				saved = false;
				throw e;
			})
		);
		if (!saved || !on || !confirm(m['settings.general.locationFromExtraFields.applyNow']())) return;
		try {
			const count = await settings.applyLocationsFromExtraFields();
			toasts.success(m['settings.general.locationFromExtraFields.applied']({ count: String(count) }));
		} catch (e) {
			console.error('Failed to apply locations', e);
			toasts.error(m['settings.general.locationFromExtraFields.applyFailed']());
		}
	}
	$effect(() => {
		void serverPrinter.load();
	});
	async function savePrinter(name: string) {
		await trackSave(settings.setPrintPrinter(name));
		void serverPrinter.load(true);
	}
	const ROLE_OPTIONS: { value: '' | PrinterRole; label: () => string }[] = [
		{ value: '', label: m['settings.general.printerRoles.both'] },
		{ value: 'label', label: m['settings.general.printerRoles.label'] },
		{ value: 'report', label: m['settings.general.printerRoles.report'] }
	];
	function saveRole(printer: string, v: string) {
		void trackSave(settings.setPrinterRole(printer, v === 'label' || v === 'report' ? v : null));
	}
	const hostDefault = $derived(serverPrinter.status?.printers.find((p) => p.is_default));

	// Spaces are part of a separator (" - "), so it is saved exactly as typed.
	function saveLocationSeparator(v: string) {
		trackSave(settings.setLocationSeparator(v));
	}
	function saveBaseUrl(v: string) {
		trackSave(settings.setBaseUrl(v.trim()));
	}

	// The threshold box takes either decimal separator (see $lib/utils/numeric.ts).
	// What was typed stays on screen for as long as the stored number is still the
	// one it produced, so storing the canonical 1.5 doesn't rewrite a typed "1,5"
	// mid-keystroke — and an emptied box doesn't immediately refill itself with the
	// 0 it stores, which would leave the next digits typed after a stray zero.
	let thresholdDraft = $state<string | null>(null);
	let thresholdStored = $state(0);
	let thresholdText = $derived(
		thresholdDraft !== null && thresholdStored === settings.lowThreshold
			? thresholdDraft
			: String(settings.lowThreshold)
	);
	function saveThreshold(v: string) {
		thresholdDraft = v;
		thresholdStored = parseDecimal(v) ?? 0;
		settings.setLowThreshold(thresholdStored);
	}

	let localeData = locales.map((code) => {
		return {
			code,
			langData: languages[code]
		};
	});
</script>

<svelte:head>
	<title>{m['documentTitle.settings.list']()}</title>
</svelte:head>

<div class="page scroll-y">
	<div class="wrap">
		<div class="title">{m['settings.header']()}</div>

		<div class="sec-label">{m['settings.appearance.tab']()}</div>
		<Card divided>
			<SettingRow title={m['settings.appearance.theme.label']()} desc={m['settings.appearance.theme.desc']()}>
				<div class="seg" role="group" aria-label={m['settings.appearance.theme.label']()}>
					{#each themeOptions as opt (opt.value)}
						<button
							type="button"
							class="seg-btn"
							class:active={theme.pref === opt.value}
							aria-pressed={theme.pref === opt.value}
							onclick={() => theme.setPref(opt.value)}
						>
							{opt.label()}
						</button>
					{/each}
				</div>
			</SettingRow>
			<SettingRow title={m['settings.language.label']()} desc={m['settings.language.desc']()}>
				<select
					class="lang"
					aria-label={m['settings.language.label']()}
					value={getLocale()}
					onchange={(e) => {
						if (isLocale(e.currentTarget.value)) setLocale(e.currentTarget.value);
					}}
				>
					{#each localeData as locale (locale.code)}
						<option value={locale.code}>{locale.langData.name}</option>
					{/each}
				</select>
			</SettingRow>
		</Card>

		<div class="sec-label">{m['settings.general.tab']()}</div>
		<Card divided>
			<SettingRow title={m['settings.general.currency.label']()} desc={m['settings.general.currency.desc']()}>
				<input
					class="code mono"
					aria-label={m['settings.general.currency.label']()}
					value={settings.currency}
					maxlength="3"
					onchange={(e) => saveCurrency(e.currentTarget.value)}
				/>
			</SettingRow>
			<SettingRow
				title={m['settings.general.roundPrices.label']()}
				desc={m['settings.general.roundPrices.tooltip']()}
			>
				<Toggle
					checked={settings.roundPrices}
					onchange={(v) => trackSave(settings.setRoundPrices(v))}
					ariaLabel={m['settings.general.roundPrices.label']()}
				/>
			</SettingRow>
			<SettingRow
				title={m['settings.general.locationFromExtraFields.label']()}
				desc={m['settings.general.locationFromExtraFields.tooltip']()}
			>
				<Toggle
					checked={settings.locationFromExtraFields}
					onchange={(v) => void toggleLocationFromExtraFields(v)}
					ariaLabel={m['settings.general.locationFromExtraFields.label']()}
				/>
			</SettingRow>
			<SettingRow
				title={m['settings.general.locationSeparator.label']()}
				desc={m['settings.general.locationSeparator.tooltip']()}
			>
				<input
					class="sep mono"
					aria-label={m['settings.general.locationSeparator.label']()}
					value={settings.locationSeparator}
					maxlength="16"
					onchange={(e) => saveLocationSeparator(e.currentTarget.value)}
				/>
			</SettingRow>
			<SettingRow
				title={m['settings.general.printer.label']()}
				desc={m['settings.general.printer.tooltip']()}
			>
				{#if serverPrinter.status && serverPrinter.status.printers.length > 0}
					<select
						class="lang"
						aria-label={m['settings.general.printer.label']()}
						value={settings.printPrinter}
						onchange={(e) => void savePrinter(e.currentTarget.value)}
					>
						<option value=""
							>{m['settings.general.printer.default']({
								name: hostDefault?.description || hostDefault?.name || '—'
							})}</option
						>
						{#each serverPrinter.status.printers as p (p.name)}
							<option value={p.name}>{p.description || p.name}</option>
						{/each}
					</select>
				{:else if serverPrinter.status}
					<span class="muted-note"
						>{m['settings.general.printer.unavailable']({
							reason: serverPrinter.status.reason || '—'
						})}</span
					>
				{/if}
			</SettingRow>
			{#if serverPrinter.status?.available && serverPrinter.status.printers.length > 0}
				<SettingRow
					title={m['settings.general.printerRoles.title']()}
					desc={m['settings.general.printerRoles.tooltip']()}
				>
					<div class="roles">
						{#each serverPrinter.status.printers as p (p.name)}
							<label class="role"
								><span>{p.description || p.name}</span>
								<select
									class="lang"
									value={settings.printerRoles[p.name] ?? ''}
									onchange={(e) => saveRole(p.name, e.currentTarget.value)}
								>
									{#each ROLE_OPTIONS as o (o.value)}
										<option value={o.value}>{o.label()}</option>
									{/each}
								</select></label
							>
						{/each}
					</div>
				</SettingRow>
			{/if}
			<SettingRow
				title={m['settings.general.baseUrl.label']()}
				desc={m['settings.general.baseUrl.tooltip']()}
			>
				<input
					class="url"
					aria-label={m['settings.general.baseUrl.label']()}
					value={settings.baseUrl}
					placeholder="https://spoolman.example.com"
					onchange={(e) => saveBaseUrl(e.currentTarget.value)}
				/>
			</SettingRow>
		</Card>

		<div class="sec-label">{m['settings.library.tab']()}</div>
		<Card divided>
			<SettingRow
				title={m['settings.library.lowThreshold.label']()}
				desc={m['settings.library.lowThreshold.desc']()}
			>
				<input
					class="num mono"
					type="text"
					inputmode="decimal"
					use:numericInput={{ negative: false }}
					aria-label={m['settings.library.lowThreshold.label']()}
					value={thresholdText}
					oninput={(e) => saveThreshold(e.currentTarget.value)}
				/>
				<span class="unit">g</span>
			</SettingRow>
		</Card>

		<div class="sec-label">{m['settings.scanner.tab']()}</div>
		<div class="subtitle sub2">
			<!-- How a reader reaches Spoolman is a topic, not a caption: it needs
			     wiring diagrams and firmware, which belong in the wiki rather than in
			     a paragraph nobody reads twice. -->
			<a class="doclink" href={SCANNER_WIKI_URL} target="_blank" rel="noopener noreferrer">
				{m['settings.scanner.docs']()}
				<ArrowRight size={13} />
			</a>
		</div>
		<ScannerSettings />

		<div class="sec-label" id={EXTRA_FIELDS_ANCHOR}>{m['settings.extraFields.tab']()}</div>
		<div class="subtitle sub2">
			<p>{m['settings.extraFields.description.intro']()}</p>
			<p>{m['settings.extraFields.description.constraints']()}</p>
			<p>{m['settings.extraFields.description.keyUsage']()}</p>
			<p>{m['settings.extraFields.description.tableViews']()}</p>
		</div>
		<ExtraFieldsManager entity={fieldsEntity} onentity={gotoEntity} />
	</div>
</div>

<style>
	.page {
		flex: 1;
		min-height: 0;
		padding: 22px 24px 48px;
	}
	.wrap {
		max-width: 680px;
		margin: 0 auto;
	}
	.title {
		font-weight: 700;
		font-size: 16px;
	}
	.subtitle {
		font-size: 12px;
		color: var(--text-dim);
		margin-top: 3px;
	}
	.sub2 {
		margin-bottom: 10px;
		line-height: 1.5;
	}
	.doclink {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		color: var(--accent-link);
		text-decoration: none;
	}
	.doclink:hover {
		text-decoration: underline;
	}
	.sec-label {
		font-size: 11px;
		text-transform: uppercase;
		letter-spacing: 0.07em;
		color: var(--text-dim);
		padding: 22px 0 8px;
		/* Deep links (#extra-fields) scroll a section to the top of the page's own
		   scroller; leave it some air rather than jamming it against the edge. */
		scroll-margin-top: 16px;
	}
	.code,
	.url,
	.sep,
	.num,
	.lang {
		background: var(--input-bg);
		border: 1px solid var(--border-input);
		border-radius: var(--radius);
		color: var(--text);
		padding: 6px 10px;
		font-size: 12.5px;
	}
	.lang {
		min-width: 160px;
	}
	.code {
		width: 70px;
		text-align: center;
		text-transform: uppercase;
	}
	.roles {
		display: flex;
		flex-direction: column;
		gap: 6px;
		align-items: flex-end;
	}
	.role {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: 12.5px;
		text-align: right;
	}
	.muted-note {
		font-size: 12px;
		color: var(--text-dim);
		max-width: 320px;
		text-align: right;
	}
	.sep {
		width: 70px;
		text-align: center;
		white-space: pre;
	}
	.url {
		width: 260px;
		max-width: 45vw;
	}
	.num {
		width: 70px;
		text-align: right;
	}
	.unit {
		font-size: 12px;
		color: var(--text-dim);
	}
	.seg {
		display: inline-flex;
		gap: 2px;
		padding: 2px;
		background: var(--input-bg);
		border: 1px solid var(--border-input);
		border-radius: var(--radius);
	}
	.seg-btn {
		background: none;
		border: none;
		color: var(--text-muted);
		padding: 5px 12px;
		font-size: 12.5px;
		font-weight: 500;
		border-radius: var(--radius-sm);
		cursor: pointer;
	}
	.seg-btn:hover {
		color: var(--text-2);
	}
	.seg-btn.active {
		background: var(--accent-fill);
		color: #fff;
	}
</style>
