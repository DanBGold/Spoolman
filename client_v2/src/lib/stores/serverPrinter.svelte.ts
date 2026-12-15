// Whether the Spoolman server can print, and on which printer. Loaded on demand by
// the pages that print (labels, reports) and the settings page.
import { getPrintStatus, printErrorMessage, printOnServer, type PrintStatus } from '$lib/api/printing';
import { toasts } from '$lib/stores/toasts.svelte';
import * as m from '$lib/paraglide/messages';

class ServerPrinter {
	status = $state<PrintStatus | null>(null);
	sending = $state(false);
	#loading: Promise<void> | null = null;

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
	async print(html: string, title: string): Promise<boolean> {
		this.sending = true;
		try {
			const r = await printOnServer(html, title);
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
}

export const serverPrinter = new ServerPrinter();
