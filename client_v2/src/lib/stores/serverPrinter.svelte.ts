// Whether the Spoolman server can print, and on which printer. Loaded on demand by
// the pages that print (labels, reports) and the settings page.
import {
	getPrintStatus,
	printErrorMessage,
	printOnServer,
	printPtouchOnServer,
	type PrintStatus,
	type PtouchPrintRequest
} from '$lib/api/printing';
import { isPtouchPrinter } from '$lib/labels/ptouchPrinter';
import { toasts } from '$lib/stores/toasts.svelte';
import { settings, type PrinterRole } from '$lib/stores/settings.svelte';
import * as m from '$lib/paraglide/messages';

/** Where Print sends a job: this device's own print dialog, or a printer on the server. */
export const SYSTEM_PRINT = 'system';
const TARGET_KEY = 'spoolman.printTarget';

function readTarget(): string {
	try {
		return localStorage.getItem(TARGET_KEY) ?? '';
	} catch {
		return '';
	}
}

class ServerPrinter {
	status = $state<PrintStatus | null>(null);
	sending = $state(false);
	/** This device's last choice: SYSTEM_PRINT, a server printer name, or '' (server default). */
	#chosen = $state(readTarget());
	#loading: Promise<void> | null = null;

	/**
	 * The print target in effect: the device's last choice while it still exists, else the
	 * server's configured printer, else this device's print dialog.
	 */
	get target(): string {
		const s = this.status;
		const names = s?.available ? s.printers.map((p) => p.name) : [];
		if (this.#chosen === SYSTEM_PRINT) return SYSTEM_PRINT;
		if (this.#chosen && names.includes(this.#chosen)) return this.#chosen;
		if (s?.available && s.printer) return s.printer;
		return SYSTEM_PRINT;
	}

	set target(v: string) {
		this.#chosen = v;
		try {
			localStorage.setItem(TARGET_KEY, v);
		} catch {
			// Storage unavailable (private mode): the choice lasts for this visit only.
		}
	}

	/** Server printers to offer (only when printing on the server works). */
	get options() {
		return this.status?.available ? this.status.printers : [];
	}

	/** The printer jobs go to, when printing is available. */
	get printer() {
		const s = this.status;
		if (!s?.available || !s.printer) return null;
		return s.printers.find((p) => p.name === s.printer) ?? null;
	}

	/** Short name for buttons ("HP Color LaserJet Pro MFP M479fdw"). */
	get label() {
		return this.printer?.description || this.printer?.name || '';
	}

	/** Whether a server printer is a Brother P-touch tape printer (printed with its own options). */
	isPtouch(printer: string): boolean {
		if (printer === SYSTEM_PRINT) return false;
		const p = this.status?.printers.find((x) => x.name === printer);
		return isPtouchPrinter(p ?? { name: printer });
	}

	/** The role set for a printer in Settings, if any. */
	roleOf(printer: string): PrinterRole | null {
		return settings.printerRoles[printer] ?? null;
	}

	/**
	 * Before printing `kind` on `printer`: true to go ahead. Asks first when the printer is
	 * set up for the other kind (labels on a report printer, or a report on a label printer).
	 */
	confirmKind(printer: string, kind: PrinterRole): boolean {
		if (printer === SYSTEM_PRINT) return true;
		const role = this.roleOf(printer);
		if (!role || role === kind) return true;
		const p = this.status?.printers.find((x) => x.name === printer);
		const name = p?.description || printer;
		return confirm(
			kind === 'label'
				? m['printing.wrongPrinter.labels']({ printer: name })
				: m['printing.wrongPrinter.report']({ printer: name })
		);
	}

	load(force = false): Promise<void> {
		if (this.#loading && !force) return this.#loading;
		this.#loading = getPrintStatus()
			.then((s) => {
				this.status = s;
			})
			.catch((e) => {
				console.error('Failed to load print status', e);
				this.status = { available: false, reason: printErrorMessage(e), printers: [] };
			});
		return this.#loading;
	}

	/**
	 * Print a self-contained HTML document on the server's printer, with a toast for the
	 * outcome. Returns whether the job was accepted.
	 */
	async print(
		html: string,
		title: string,
		printer?: string,
		opts: { firstPageFirst?: boolean } = {}
	): Promise<boolean> {
		const target = printer ?? this.target;
		if (this.isPtouch(target)) {
			// It takes raster commands only: a page would print as garbage on the tape.
			toasts.error(m['printing.ptouch.labelsOnly']({ printer: this.nameOf(target) }));
			return false;
		}
		this.sending = true;
		try {
			const r = await printOnServer(html, title, 1, printer, opts.firstPageFirst);
			const name = this.status?.printers.find((p) => p.name === r.printer)?.description || r.printer;
			toasts.success(m['printing.sent']({ printer: name, job: String(r.job_id) }));
			return true;
		} catch (e) {
			console.error('Server print failed', e);
			toasts.error(m['printing.failed']({ error: printErrorMessage(e) }));
			return false;
		} finally {
			this.sending = false;
		}
	}

	/** A printer's display name. */
	nameOf(printer: string): string {
		return this.status?.printers.find((p) => p.name === printer)?.description || printer;
	}

	/** Print labels on a P-touch, with a toast for the outcome. Returns whether it was accepted. */
	async printPtouch(req: PtouchPrintRequest): Promise<boolean> {
		this.sending = true;
		try {
			const r = await printPtouchOnServer(req);
			toasts.success(m['printing.sent']({ printer: this.nameOf(r.printer), job: String(r.job_id) }));
			return true;
		} catch (e) {
			console.error('P-touch print failed', e);
			toasts.error(m['printing.failed']({ error: printErrorMessage(e) }));
			return false;
		} finally {
			this.sending = false;
		}
	}
}

export const serverPrinter = new ServerPrinter();
