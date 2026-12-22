import type { Spool } from '$lib/types';
import type { GroupField } from '$lib/api/types';
import { FieldType, type FieldDef } from '$lib/api/fields';
import { locationFields } from '$lib/labels/location';
import type { Printer3d } from '$lib/printers3d';

// Which spools the dashboard shows: all of them, only the ones in storage, or only the ones
// on a 3D printer.
//
// A spool is on a printer when the first location field (Room/Printer) holds the type of one
// of the printers under Utilities > 3D printers. Every other spool is stored, including one
// with no location yet, so "stored" and "on printers" always add up to "all".

export const SHOW_MODES = ['all', 'stored', 'printer'] as const;
export type ShowMode = (typeof SHOW_MODES)[number];

export function parseShowMode(raw: string | null): ShowMode | null {
	return SHOW_MODES.find((mode) => mode === raw) ?? null;
}

/** Where a spool sits in its printer; a part it doesn't have is ''. */
export interface PrinterSlot {
	/** The printer's number, only when there are several printers of its type. */
	unit: string;
	/** The CFS box; "0" is the spool holder. */
	cfs: string;
	slot: string;
}

/** An extra field's value as text, '' when unset. */
function extraText(spool: Spool, field: FieldDef | undefined): string {
	const raw = field && spool.extra[field.key];
	if (!raw) return '';
	try {
		const v: unknown = JSON.parse(raw);
		return typeof v === 'string' || typeof v === 'number' ? String(v).trim() : '';
	} catch {
		return '';
	}
}

/** Tells spools on a printer from stored ones, for one set of printers and fields. */
export interface PrinterPlaces {
	/** The board that groups by printer. */
	roomField: GroupField;
	/** The values of the room field that belong to `mode`, '' (no room) included. */
	roomsFor(mode: Exclude<ShowMode, 'all'>): string[];
	/** The query filters that select the spools of `mode`. */
	filtersFor(mode: ShowMode): Record<string, string[]>;
	/** Whether the spool belongs to `mode`. */
	matches(spool: Spool, mode: ShowMode): boolean;
	/** The spool's place in its printer, or null when it isn't on one. */
	slotOf(spool: Spool): PrinterSlot | null;
}

/**
 * Null when the two can't be told apart: no 3D printers are listed, or the first location
 * field isn't a single choice. (The API can't ask for "anything but", so stored spools are
 * found by naming every other choice.)
 */
export function printerPlaces(printers: Printer3d[], spoolFields: FieldDef[]): PrinterPlaces | null {
	const [room, rack, shelf, container] = locationFields(spoolFields);
	if (!room || room.field_type !== FieldType.choice || room.multi_choice) return null;
	const printerRooms = [...new Set(printers.map((p) => p.room).filter(Boolean))];
	if (printerRooms.length === 0) return null;

	const roomField = `extra.${room.key}` as GroupField;
	const onPrinter = (spool: Spool) => printerRooms.includes(extraText(spool, room));
	const roomsFor = (mode: Exclude<ShowMode, 'all'>) =>
		mode === 'printer'
			? printerRooms
			: [...(room.choices ?? []).filter((c) => !printerRooms.includes(c)), ''];

	return {
		roomField,
		roomsFor,
		filtersFor: (mode) => (mode === 'all' ? {} : { [roomField]: roomsFor(mode) }),
		matches: (spool, mode) => mode === 'all' || onPrinter(spool) === (mode === 'printer'),
		slotOf(spool) {
			if (!onPrinter(spool)) return null;
			const type = extraText(spool, room);
			const several = printers.filter((p) => p.room === type).length > 1;
			return {
				unit: several ? extraText(spool, rack) : '',
				cfs: extraText(spool, shelf),
				slot: extraText(spool, container)
			};
		}
	};
}

/**
 * The saved card order after the visible cards were rearranged while others were hidden: the
 * visible ones take the places they held between them, and the hidden ones stay put.
 */
export function mergeOrder(saved: string[], visible: string[]): string[] {
	const shown = new Set(visible);
	const queue = [...visible];
	const merged = saved.map((key) => (shown.has(key) ? queue.shift()! : key));
	return [...merged, ...queue];
}
