import { FieldType, type FieldDef } from '$lib/api/fields';

// Locations as label subjects, and turning a scanned location back into spool data.
//
// A location is just the spool's `location` text. When locations are built from
// extra fields (Settings → General → Use extra fields for location), that text is
// the location fields joined by the separator, e.g. Room `A`, Rack `1`, Shelf `2`
// with `:` → `A:1:2`. Splitting it on the separator gives the parts back in field
// order, which is how a location label prints `{location.rack}` and how scanning a
// location label fills in a spool's Room, Rack and Shelf.

/** What a location label is bound to: the location and, per location field, its part. */
export interface LocationInfo {
	name: string;
	/** Location field key → its part of the name (only when built from extra fields). */
	parts: Record<string, string>;
}

/** How locations are put together on this server. */
export interface LocationConfig {
	/** Locations are built from the extra fields flagged "Location". */
	fromExtraFields: boolean;
	separator: string;
	/** All spool extra field definitions (the location ones are picked out). */
	spoolFields: FieldDef[];
}

/** The spool extra fields that make up a location, in the server's order (order, then key). */
export function locationFields(spoolFields: FieldDef[]): FieldDef[] {
	return spoolFields
		.filter((f) => f.location)
		.sort((a, b) => a.order - b.order || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
}

/** Split a location name into its parts, one per location field in order. */
function splitName(name: string, config: LocationConfig): string[] {
	if (!config.fromExtraFields || !config.separator) return [name];
	return name.split(config.separator).map((p) => p.trim());
}

/** The label binding for a location name. */
export function locationInfo(name: string, config: LocationConfig): LocationInfo {
	const parts: Record<string, string> = {};
	if (config.fromExtraFields) {
		const values = splitName(name, config);
		locationFields(config.spoolFields).forEach((f, i) => {
			if (values[i]) parts[f.key] = values[i];
		});
	}
	return { name, parts };
}

/**
 * The label binding for a location filled in field by field (Utilities → Location
 * labels). The name is the filled-in values joined by the separator, in field order,
 * the way the server builds a spool's location.
 */
export function locationFromParts(values: Record<string, string>, config: LocationConfig): LocationInfo {
	const parts: Record<string, string> = {};
	for (const f of locationFields(config.spoolFields)) {
		const v = (values[f.key] ?? '').trim();
		if (v) parts[f.key] = v;
	}
	return { name: Object.values(parts).join(config.separator), parts };
}

/**
 * Why a location filled in field by field can't be scanned back into the same fields,
 * or null when it can: a field left empty before a filled one (scanning splits the
 * location by position), or a value that doesn't fit its field.
 */
export function locationProblem(
	values: Record<string, string>,
	config: LocationConfig
): { gap: string } | { field: string; value: string } | null {
	const fieldsInOrder = locationFields(config.spoolFields);
	let empty: FieldDef | undefined;
	for (const f of fieldsInOrder) {
		const v = (values[f.key] ?? '').trim();
		if (!v) empty ??= f;
		else if (empty) return { gap: empty.name };
	}
	try {
		locationPatch(locationFromParts(values, config).name, config);
	} catch (e) {
		if (e instanceof LocationPartError) return { field: e.field, value: e.value };
		throw e;
	}
	return null;
}

/** A part that doesn't fit its field, e.g. a letter for an integer field. */
export class LocationPartError extends Error {
	constructor(
		readonly field: string,
		readonly value: string
	) {
		super(`"${value}" is not a valid ${field}`);
	}
}

/** The JSON-encoded extra value for one location part, or throws LocationPartError. */
function encodePart(field: FieldDef, value: string): string {
	const fail = () => {
		throw new LocationPartError(field.name, value);
	};
	switch (field.field_type) {
		case FieldType.integer:
		case FieldType.float: {
			const n = Number(value);
			if (
				value === '' ||
				!Number.isFinite(n) ||
				(field.field_type === FieldType.integer && !Number.isInteger(n))
			)
				fail();
			return JSON.stringify(n);
		}
		case FieldType.integer_range:
		case FieldType.float_range: {
			const bounds = value.split('-').map((v) => Number(v.trim()));
			if (bounds.length !== 2 || bounds.some((n) => !Number.isFinite(n))) fail();
			return JSON.stringify(bounds);
		}
		case FieldType.character:
			if ([...value].length !== 1) fail();
			return JSON.stringify(value);
		case FieldType.boolean:
			// A ticked checkbox contributes its own name to the location.
			if (value !== field.name) fail();
			return 'true';
		case FieldType.choice: {
			const picked = field.multi_choice ? value.split(',').map((v) => v.trim()) : [value];
			if (field.choices && picked.some((v) => !field.choices!.includes(v))) fail();
			return JSON.stringify(field.multi_choice ? picked : picked[0]);
		}
		default:
			return JSON.stringify(value);
	}
}

/**
 * What to send to put a spool at `name`: the location fields' values when locations
 * are built from extra fields (parts past the last field are ignored, missing ones
 * clear the field), otherwise the location text itself.
 */
export function locationPatch(
	name: string,
	config: LocationConfig
): { location: string } | { extra: Record<string, string | null> } {
	const fieldsInOrder = locationFields(config.spoolFields);
	if (!config.fromExtraFields || fieldsInOrder.length === 0) return { location: name };
	const values = splitName(name, config);
	const extra: Record<string, string | null> = {};
	fieldsInOrder.forEach((f, i) => {
		const v = values[i];
		extra[f.key] = v ? encodePart(f, v) : null;
	});
	return { extra };
}

// --- QR codes --------------------------------------------------------------
// A location label's QR holds only the location text, e.g. `A:2:1`. Codes that
// point somewhere else (Spoolman spool/filament codes, web links) aren't locations.
// The WEB+SPOOLMAN:L- form printed by the first version is still read.

const SCHEME_RE = /^web\+spoolman:l-(?<name>.+)$/i;
// A spool or filament label's code without a host, e.g. `/spool/show/12`.
const SHOW_PATH_RE = /^\/(?:spool|filament)\/show\/[0-9]+\/?$/i;

/** The location a scanned code names, or null if it isn't a location label. */
export function parseLocationCode(raw: string): string | null {
	const text = raw.trim();
	if (!text) return null;
	const scheme = SCHEME_RE.exec(text);
	if (scheme?.groups) {
		try {
			return decodeURIComponent(scheme.groups.name) || null;
		} catch {
			return null; // malformed percent-encoding
		}
	}
	if (/^web\+spoolman:/i.test(text) || /^[a-z][a-z0-9+.-]*:\/\//i.test(text)) return null;
	if (SHOW_PATH_RE.test(text)) return null;
	return text;
}
