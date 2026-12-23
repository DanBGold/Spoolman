// Parse the payload of a scanned Spoolman label back into an entity reference.
// Mirrors the forms produced by the QR generator (lib/labels/qr.ts):
//   scheme → WEB+SPOOLMAN:S-<id> / F-<id>                    (compact custom URI)
//   url    → /spool/show/<id> or /filament/show/<id>          (relative to the base URL)
// Older labels hold a full link (<base_url>/spool/show/<id>), which still works.
// `S`/`spool` codes resolve to a spool, `F`/`filament` codes to a filament.
// Anything that isn't a Spoolman code returns null, so unrelated codes in view
// are simply ignored.

const SCHEME_RE = /^web\+spoolman:(?<kind>[sf])-(?<id>[0-9]+)$/i;
const URL_RE = /^https?:\/\/[^/]+(?:\/[^/]+)*\/(?<kind>spool|filament)\/show\/(?<id>[0-9]+)\/?$/i;

const PATH_RE = /^\/(?<kind>spool|filament)\/show\/(?<id>[0-9]+)\/?$/i;

/** A scanned Spoolman code resolved to the entity it points at. */
export interface ScannedRef {
	kind: 'spool' | 'filament';
	id: number;
}

/** Normalise the `kind` capture (`s`/`f` or `spool`/`filament`) to an entity kind. */
function normaliseKind(raw: string): ScannedRef['kind'] {
	return raw.toLowerCase().startsWith('f') ? 'filament' : 'spool';
}

/** Extract the entity reference from a scanned code, or null if it isn't a Spoolman code. */
export function parseSpoolCode(raw: string): ScannedRef | null {
	const text = raw.trim();
	const match = SCHEME_RE.exec(text) ?? URL_RE.exec(text) ?? PATH_RE.exec(text);
	if (!match?.groups) return null;
	const id = Number(match.groups.id);
	if (!Number.isSafeInteger(id)) return null;
	return { kind: normaliseKind(match.groups.kind), id };
}

/**
 * The full link for a scanned code without a host: the base URL from the settings
 * plus the path. Null when the code can simply be opened in the running app: it isn't
 * a bare path, there's no usable base URL, or the base URL is the site we're on.
 */
export function baseUrlLink(raw: string, baseUrl: string, siteRoot: string): string | null {
	const path = raw.trim();
	if (!PATH_RE.test(path)) return null;
	const root = baseUrl.trim().replace(/\/+$/, '');
	if (!/^https?:\/\//i.test(root) || !URL.canParse(root)) return null;
	if (new URL(root).href.replace(/\/+$/, '') === new URL(siteRoot).href.replace(/\/+$/, '')) return null;
	return root + path;
}
