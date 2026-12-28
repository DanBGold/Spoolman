import { redirect } from '@sveltejs/kit';
import { resolve } from '$app/paths';
import type { PageLoad } from './$types';

// Location labels moved from the Utilities menu to the Labels page's Location tab;
// keep old bookmarks working.
export const prerender = false;

export const load: PageLoad = () => {
	redirect(307, resolve('/labels/location'));
};
