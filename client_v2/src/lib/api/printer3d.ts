import { getJson, postJson } from './http';
import type { Extra } from '$lib/types';

// The connected 3D printers (/api/v1/printer3d): what the server last saw of each, the
// filament it sent or counted, and sending a printer's spools on request.

export interface Printer3dState {
	online: boolean;
	/** Klipper's print state: standby, printing, paused, complete, ... */
	state: string;
	/** The slot feeding the nozzle, e.g. "CFS 2 slot B". */
	active: string;
	/** When the server last looked (Unix seconds), 0 if never. */
	checked: number;
	/** Slot writes waiting for the print to finish. */
	pending: number;
}

export interface Printer3dEvent {
	time: number;
	printer_id: string;
	printer: string;
	message: string;
	error: boolean;
}

export interface Printer3dStatus {
	printers: Record<string, Printer3dState>;
	events: Printer3dEvent[];
}

/** A spool already in a printer slot. */
export interface Occupant {
	id: number;
	/** Manufacturer and filament name. */
	name: string;
	location: string;
}

export interface Occupants {
	/** The printer the slot belongs to; empty when it isn't a printer slot. */
	printer: string;
	/** Keys of the extra fields that make up a location. */
	location_fields: string[];
	spools: Occupant[];
}

/** The other spools in the printer slot that `extra` would put a spool in (null: a new one). */
export function findOccupants(
	spoolId: number | null,
	extra: Record<string, string | null>
): Promise<Occupants> {
	return postJson<Occupants>('/printer3d/occupants', { spool_id: spoolId, extra });
}

/**
 * `extra` for a new spool, without its location if that is a printer slot, since a slot
 * holds one spool. Kept whole when that can't be checked: adding the spool asks.
 */
export async function withoutPrinterSlot(extra: Extra): Promise<{ extra: Extra; slotLeftOut: boolean }> {
	try {
		const found = await findOccupants(null, extra);
		if (!found.printer) return { extra, slotLeftOut: false };
		const rest = Object.entries(extra).filter(([key]) => !found.location_fields.includes(key));
		return { extra: Object.fromEntries(rest), slotLeftOut: true };
	} catch (e) {
		console.error('Failed to check the printer slot', e);
		return { extra, slotLeftOut: false };
	}
}

export function getPrinter3dStatus(signal?: AbortSignal): Promise<Printer3dStatus> {
	return getJson<Printer3dStatus>('/printer3d/status', {}, signal);
}

/** Send the spools at the printer's slots to it now; resolves to how many were sent. */
export async function syncPrinter3d(id: string): Promise<number> {
	const r = await postJson<{ sent: number }>(`/printer3d/${encodeURIComponent(id)}/sync`, {});
	return r.sent;
}
