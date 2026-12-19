// Server-side printing: labels and reports rendered and printed by the Spoolman host,
// on a printer attached to it, so any device (a phone included) can print.
import { getJson, HttpError, postJson } from '$lib/api/http';

export interface ServerPrinter {
	name: string;
	description: string;
	location: string;
	model: string;
	state: string;
	accepting: boolean;
	is_default: boolean;
}

export interface PrintStatus {
	available: boolean;
	reason?: string | null;
	printers: ServerPrinter[];
	/** The queue Spoolman prints to (the print_printer setting, else the host default). */
	printer?: string | null;
}

export interface PrintResult {
	job_id: number;
	printer: string;
}

export function getPrintStatus(signal?: AbortSignal): Promise<PrintStatus> {
	return getJson<PrintStatus>('/print', undefined, signal);
}

/** Render a self-contained HTML document to PDF on the server and print it there. */
export function printOnServer(
	html: string,
	title: string,
	copies = 1,
	printer?: string,
	firstPageFirst = false
): Promise<PrintResult> {
	return postJson<PrintResult>('/print', {
		html,
		title,
		copies,
		...(printer ? { printer } : {}),
		// Page 1 first even on face-up printers that print in reverse (label sheets).
		...(firstPageFirst ? { first_page_first: true } : {})
	});
}

/** The server's own message for a failed print (e.g. "printer is offline"). */
export function printErrorMessage(e: unknown): string {
	if (e instanceof HttpError) {
		const body = e.body as { message?: unknown } | undefined;
		if (body && typeof body.message === 'string') return body.message;
	}
	return e instanceof Error ? e.message : String(e);
}

export interface PtouchPrintRequest {
	printer: string;
	title: string;
	tape_mm: number;
	labels: { width: number; height: number; data: string }[];
	copies: number;
	high_res: boolean;
	auto_cut: boolean;
	chain_print: boolean;
	special_tape: boolean;
	mirror: boolean;
}

/** Print labels on a Brother P-touch, as the printer's own raster commands built on the server. */
export function printPtouchOnServer(req: PtouchPrintRequest): Promise<PrintResult> {
	return postJson<PrintResult>('/print/ptouch', req);
}
