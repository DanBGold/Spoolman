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
//   scheme → WEB+SPOOLMAN:L-<location, percent-encoded>
//   url    → <base_url>/?f=location:<location>  (the Library, filtered to that location)

const SCHEME_RE = /^web\+spoolman:l-(?<name>.+)$/i;

/** The `{id}` value a location QR template gets, encoded for the given form. */
export function locationQrId(name: string, encoding: 'scheme' | 'url' | 'custom'): string {
	if (encoding === 'scheme') return encodeURIComponent(name);
	// The Library's filter param encodes prop and value itself, inside the query string.
	if (encoding === 'url') return encodeURIComponent(encodeURIComponent(name));
	return name;
}

/** The Library link for a location (what a `url` location QR opens). */
export function locationLibraryPath(name: string): string {
	return `?f=location%3A${locationQrId(name, 'url')}`;
}

/** The location a scanned code names, or null if it isn't a Spoolman location code. */
export function parseLocationCode(raw: string): string | null {
	const text = raw.trim();
	try {
		const scheme = SCHEME_RE.exec(text);
		if (scheme?.groups) return decodeURIComponent(scheme.groups.name) || null;
		if (!/^https?:\/\//i.test(text)) return null;
		const url = new URL(text);
		const filter = url.searchParams.getAll('f').find((f) => f.startsWith('location:'));
		if (!filter) return null;
		return decodeURIComponent(filter.slice('location:'.length)) || null;
	} catch {
		return null; // malformed percent-encoding or URL
	}
}
