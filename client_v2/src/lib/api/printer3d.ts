import { getJson, postJson } from './http';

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

export function getPrinter3dStatus(signal?: AbortSignal): Promise<Printer3dStatus> {
	return getJson<Printer3dStatus>('/printer3d/status', {}, signal);
}

/** Send the spools at the printer's slots to it now; resolves to how many were sent. */
export async function syncPrinter3d(id: string): Promise<number> {
	const r = await postJson<{ sent: number }>(`/printer3d/${encodeURIComponent(id)}/sync`, {});
	return r.sent;
}
