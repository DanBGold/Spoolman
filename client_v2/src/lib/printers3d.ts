// The 3D printers listed under Utilities > 3D printers, kept in the `printers_3d`
// server setting. Each printer stands at a location made of the first two location
// extra fields: the room is the printer's type and the rack its number among the
// printers of that type (1 when it is the only one). Spools moved to that location
// are loaded in that printer, which is how filament details will reach it.

export interface Printer3d {
	id: string;
	name: string;
	brand: string;
	model: string;
	/** Value of the room location field: the printer type. */
	room: string;
	/** Value of the rack location field: the printer number, one character. */
	rack: string;
	/** Host name or IP address on the network; empty when Spoolman doesn't talk to it. */
	address: string;
	/** How Spoolman talks to it: '' (not at all) or a PrinterConnection. */
	connection: string;
}

/**
 * Ways Spoolman can talk to a printer; each gets the material of a spool moved into one of
 * its slots. `creality_k`: a Creality printer with a CFS or filament rack (K2 Plus, K3,
 * SparkX), whose filament use is also taken off the spool in the slot feeding the nozzle.
 * `snapmaker_u1`: a Snapmaker U1, whose slots are its four toolheads.
 */
export const PRINTER_CONNECTIONS = ['creality_k', 'snapmaker_u1'] as const;
export type PrinterConnection = (typeof PRINTER_CONNECTIONS)[number];

export const PRINTERS_3D_SETTING = 'printers_3d';

function text(v: unknown): string {
	return typeof v === 'string' ? v : typeof v === 'number' ? String(v) : '';
}

/** Read the setting's value, dropping entries that aren't printers. */
export function parsePrinters(raw: unknown): Printer3d[] {
	if (!Array.isArray(raw)) return [];
	const out: Printer3d[] = [];
	for (const p of raw) {
		if (!p || typeof p !== 'object') continue;
		const r = p as Record<string, unknown>;
		const id = text(r.id);
		if (!id) continue;
		out.push({
			id,
			name: text(r.name),
			brand: text(r.brand),
			model: text(r.model),
			room: text(r.room),
			rack: text(r.rack),
			address: text(r.address).trim(),
			connection: text(r.connection)
		});
	}
	return out;
}

export function newPrinterId(): string {
	return Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
}

/**
 * The printer number a new (or moved) printer of this type gets: the lowest number
 * from 1 to 9 no other printer of the type uses, so the only printer of a type is 1.
 * Empty when all nine are taken.
 */
export function nextRack(printers: Printer3d[], room: string, exceptId?: string): string {
	const used = new Set(printers.filter((p) => p.id !== exceptId && p.room === room).map((p) => p.rack));
	for (let n = 1; n <= 9; n++) if (!used.has(String(n))) return String(n);
	return '';
}

export type PrinterProblem = 'name' | 'room' | 'rack' | 'taken' | 'address';

/** What stops this printer being saved alongside the others, if anything. */
export function printerProblem(p: Printer3d, printers: Printer3d[]): PrinterProblem | null {
	if (!p.name.trim()) return 'name';
	if (!p.room.trim()) return 'room';
	if ([...p.rack].length !== 1) return 'rack';
	if (printers.some((o) => o.id !== p.id && o.room === p.room && o.rack === p.rack)) return 'taken';
	if (p.connection && !p.address.trim()) return 'address';
	if (p.address && !/^[A-Za-z0-9.-]+$/.test(p.address.trim())) return 'address';
	return null;
}

/** Sorted by type, then number, then name, the way the list shows them. */
export function sortPrinters(printers: Printer3d[]): Printer3d[] {
	return [...printers].sort(
		(a, b) =>
			a.room.localeCompare(b.room, undefined, { numeric: true }) ||
			a.rack.localeCompare(b.rack, undefined, { numeric: true }) ||
			a.name.localeCompare(b.name)
	);
}
