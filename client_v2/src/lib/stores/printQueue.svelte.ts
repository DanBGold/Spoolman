import { getJson } from '$lib/api/http';
import { parseSetting, setSetting, type SettingResponse } from '$lib/api/settings';

// Spools marked "needs a new label", kept on the server (the `label_print_queue`
// setting) so a spool marked on a phone shows up when printing from a PC. The label
// designer's Print tab pre-selects them and drops them from the list once printed
// or unticked.

const KEY = 'label_print_queue';

function parseIds(v: unknown): number[] {
	return Array.isArray(v) ? [...new Set(v.filter((n): n is number => Number.isInteger(n) && n > 0))] : [];
}

class PrintQueue {
	ids = $state<number[]>([]);

	/** Read the list from the server (it may have changed on another device). */
	async refresh(): Promise<number[]> {
		const s = await getJson<SettingResponse>(`/setting/${KEY}`);
		this.ids = parseIds(parseSetting<unknown>(s, []));
		return this.ids;
	}

	has(id: number): boolean {
		return this.ids.includes(id);
	}

	/** Mark a spool as needing a new label. */
	async add(id: number): Promise<void> {
		const current = await this.refresh();
		if (current.includes(id)) return;
		this.ids = [...current, id];
		await setSetting(KEY, this.ids);
	}

	/** Take spools off the list (printed, or unticked on the Print tab). */
	async remove(ids: Iterable<number>): Promise<void> {
		const drop = new Set(ids);
		const current = await this.refresh();
		if (!current.some((id) => drop.has(id))) return;
		this.ids = current.filter((id) => !drop.has(id));
		await setSetting(KEY, this.ids);
	}
}

export const printQueue = new PrintQueue();
