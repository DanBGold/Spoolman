import { getSettings, setSetting, parseSetting } from '$lib/api/settings';
import { postJson } from '$lib/api/http';
import { parseDecimal } from '$lib/utils/numeric';

// Server-backed user settings (currency, round_prices, base_url) plus one
// client-only preference (low-stock threshold, persisted to localStorage — the
// backend has no such setting).

/** What a server printer is for; a printer with no role takes labels and reports alike. */
export type PrinterRole = 'label' | 'report';

const LOW_THRESHOLD_KEY = 'spoolman-v2-low-threshold';

/** Keep only valid roles, so a hand-edited or newer setting can't break printing. */
function parsePrinterRoles(v: unknown): Record<string, PrinterRole> {
	const out: Record<string, PrinterRole> = {};
	if (v && typeof v === 'object' && !Array.isArray(v)) {
		for (const [k, r] of Object.entries(v)) if (r === 'label' || r === 'report') out[k] = r;
	}
	return out;
}

class Settings {
	currency = $state('EUR');
	roundPrices = $state(false);
	baseUrl = $state('');
	/** Spool locations are built from the spool extra fields flagged "Location". */
	locationFromExtraFields = $state(false);
	locationSeparator = $state(' - ');
	/** Label designer units: lengths are stored in mm, shown in mm or inches. */
	labelUnits = $state<'metric' | 'imperial'>('metric');
	/** Server-side printing: CUPS queue on the Spoolman host ('' = the host's default). */
	printPrinter = $state('');
	/** Server printers marked as label or report printers, by CUPS queue name. */
	printerRoles = $state<Record<string, PrinterRole>>({});
	lowThreshold = $state(150);
	loaded = $state(false);

	async load() {
		if (typeof localStorage !== 'undefined') {
			// 0 g is a real threshold, so `||` can't stand in for "nothing stored".
			const stored = parseDecimal(localStorage.getItem(LOW_THRESHOLD_KEY));
			if (stored !== null && stored >= 0) this.lowThreshold = stored;
		}
		try {
			const s = await getSettings();
			this.currency = parseSetting(s.currency, 'EUR');
			this.roundPrices = parseSetting(s.round_prices, false);
			this.baseUrl = parseSetting(s.base_url, '');
			this.locationFromExtraFields = parseSetting(s.location_from_extra_fields, false);
			this.locationSeparator = parseSetting(s.location_separator, ' - ');
			this.labelUnits = parseSetting<string>(s.label_units, 'metric') === 'imperial' ? 'imperial' : 'metric';
			this.printPrinter = parseSetting(s.print_printer, '');
			this.printerRoles = parsePrinterRoles(parseSetting<unknown>(s.print_printer_roles, {}));
		} catch (e) {
			console.error('Failed to load settings', e);
		} finally {
			this.loaded = true;
		}
	}

	async setCurrency(code: string) {
		this.currency = code;
		await setSetting('currency', code);
	}
	async setRoundPrices(v: boolean) {
		this.roundPrices = v;
		await setSetting('round_prices', v);
	}
	async setBaseUrl(v: string) {
		this.baseUrl = v;
		await setSetting('base_url', v);
	}
	async setLocationFromExtraFields(v: boolean) {
		this.locationFromExtraFields = v;
		await setSetting('location_from_extra_fields', v);
	}
	async setLocationSeparator(v: string) {
		this.locationSeparator = v;
		await setSetting('location_separator', v);
	}
	async setPrintPrinter(v: string) {
		this.printPrinter = v;
		await setSetting('print_printer', v);
	}
	/** Mark a printer as a label or report printer; null clears it (labels and reports). */
	async setPrinterRole(printer: string, role: PrinterRole | null) {
		const next = { ...this.printerRoles };
		if (role) next[printer] = role;
		else delete next[printer];
		this.printerRoles = next;
		await setSetting('print_printer_roles', next);
	}
	async setLabelUnits(v: 'metric' | 'imperial') {
		this.labelUnits = v;
		await setSetting('label_units', v);
	}
	/** Rebuild every spool's location from its extra fields now; returns how many changed. */
	async applyLocationsFromExtraFields(): Promise<number> {
		const r = await postJson<{ spools_updated: number }>('/location/apply-extra-fields', {});
		return r.spools_updated;
	}
	setLowThreshold(v: number) {
		this.lowThreshold = v;
		if (typeof localStorage !== 'undefined') localStorage.setItem(LOW_THRESHOLD_KEY, String(v));
	}

	/** A spool is "low" when in use and at/under the threshold. */
	isLow(remaining: number, unused: boolean): boolean {
		return !unused && remaining <= this.lowThreshold;
	}

	/** Format a price using the configured ISO currency, honoring round_prices. */
	formatPrice(value: number): string {
		const digits = this.roundPrices ? 0 : 2;
		try {
			return new Intl.NumberFormat(undefined, {
				style: 'currency',
				currency: this.currency,
				minimumFractionDigits: digits,
				maximumFractionDigits: digits
			}).format(value);
		} catch {
			return `${value.toFixed(digits)} ${this.currency}`;
		}
	}

	/** Format a price's numeric part only (no currency symbol), honoring round_prices. */
	formatPriceValue(value: number): string {
		const digits = this.roundPrices ? 0 : 2;
		return value.toFixed(digits);
	}

	/** The configured currency's symbol, e.g. "€" or "$", for use as an input addon. */
	get currencySymbol(): string {
		try {
			const parts = new Intl.NumberFormat(undefined, {
				style: 'currency',
				currency: this.currency,
				currencyDisplay: 'narrowSymbol'
			}).formatToParts(0);
			return parts.find((p) => p.type === 'currency')?.value ?? this.currency;
		} catch {
			return this.currency;
		}
	}
}

export const settings = new Settings();
