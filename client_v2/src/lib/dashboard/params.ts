import { goto } from '$app/navigation';
import { browser } from '$app/environment';
import { parseShowMode, type ShowMode } from './show';

// The dashboard's view mode — which field its cards group by, and which spools it shows
// (all, stored, on printers) — lives in the URL, so a
// particular board can be bookmarked and shared. It is also mirrored to localStorage, so
// arriving at a bare /dashboard brings back the view you last looked at.
//
// The URL always wins when it says something: a bookmark has to mean what it says, even
// when this browser was last left on a different view. The parameter is written even for
// the default field rather than being omitted, so "no parameter" unambiguously means
// "nothing asked for" and the remembered view can take over.

export const FIELD_PARAM = 'by';
export const SHOW_PARAM = 'show';

const LAST_VIEW_KEY = 'spoolman-v2-dashboard-field';
const LAST_SHOW_KEY = 'spoolman-v2-dashboard-show';

/** The field key the URL asks for, or null when it doesn't say. */
export function fieldKeyFromUrl(params: URLSearchParams): string | null {
	return params.get(FIELD_PARAM);
}

/** The spools the URL asks for, or null when it doesn't say. */
export function showFromUrl(params: URLSearchParams): ShowMode | null {
	return parseShowMode(params.get(SHOW_PARAM));
}

function recall(key: string): string | null {
	if (!browser) return null;
	try {
		return localStorage.getItem(key);
	} catch {
		// Private-mode / storage-disabled browsers: the URL and the default still work.
		return null;
	}
}

function remember(key: string, value: string): void {
	if (!browser) return;
	try {
		localStorage.setItem(key, value);
	} catch {
		/* nothing to do — remembering the view is a convenience, not a requirement */
	}
}

/** The view this browser was last left on, if any. */
export const rememberedFieldKey = () => recall(LAST_VIEW_KEY);
export const rememberFieldKey = (key: string) => remember(LAST_VIEW_KEY, key);

/** Which spools this browser was last showing, if any. */
export const rememberedShow = () => parseShowMode(recall(LAST_SHOW_KEY));
export const rememberShow = (show: ShowMode) => remember(LAST_SHOW_KEY, show);

/**
 * Point the address bar at `key`'s board, showing the `show` spools (null when this server
 * has no printers to tell stored spools by, which leaves the choice out of the URL).
 *
 * `replace` swaps the current history entry, used when canonicalising a URL that didn't
 * name a view; picking a view from the menu pushes, so Back returns to the previous board.
 */
export function gotoView(key: string, show: ShowMode | null, replace = false): void {
	const showPart = show ? `&${SHOW_PARAM}=${show}` : '';
	// A bare `?query` resolves against the current URL, so this is base-path-independent.
	// eslint-disable-next-line svelte/no-navigation-without-resolve
	goto(`?${FIELD_PARAM}=${encodeURIComponent(key)}${showPart}`, {
		replaceState: replace,
		keepFocus: true,
		noScroll: true
	});
}
