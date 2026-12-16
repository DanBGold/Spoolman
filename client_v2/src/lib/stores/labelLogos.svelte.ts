import { deleteJson, getJson, patchJson, postJson } from '$lib/api/http';
import { fileToLogoDataUrl, type LabelLogo } from '$lib/labels/logo';

// The user's uploaded QR logos, stored on the server (/label-logo, one row each) so every
// device shares them. The built-in Spoolman logo isn't stored there.

interface ApiLogo {
	id: string;
	name: string;
	data_url: string;
}
const fromApi = (l: ApiLogo): LabelLogo => ({ id: l.id, name: l.name, dataUrl: l.data_url });

class LabelLogos {
	logos = $state<LabelLogo[]>([]);
	loaded = $state(false);
	#loading: Promise<void> | null = null;

	/** Fetch the list. `force` re-reads it (pickers do, so logos added elsewhere show up). */
	load(force = false): Promise<void> {
		if (!this.#loading || force) {
			this.#loading = getJson<ApiLogo[]>('/label-logo')
				.then((list) => {
					this.logos = Array.isArray(list) ? list.map(fromApi) : [];
				})
				.catch((e) => {
					console.error('Failed to load label logos', e);
					this.#loading = null;
				})
				.finally(() => (this.loaded = true));
		}
		return this.#loading;
	}

	/** Upload an image file as a logo (named after the file); returns it once saved. */
	async add(file: File): Promise<LabelLogo> {
		const name = file.name.replace(/\.[^.]+$/, '').slice(0, 128) || 'Logo';
		const dataUrl = await fileToLogoDataUrl(file);
		// Only listed once the server has stored it, so a refused upload never lingers.
		const saved = fromApi(await postJson<ApiLogo>('/label-logo', { name, data_url: dataUrl }));
		this.logos = [...this.logos.filter((l) => l.id !== saved.id), saved];
		return saved;
	}

	async rename(id: string, name: string): Promise<void> {
		const saved = fromApi(await patchJson<ApiLogo>(`/label-logo/${encodeURIComponent(id)}`, { name }));
		this.logos = this.logos.map((l) => (l.id === id ? saved : l));
	}

	async remove(id: string): Promise<void> {
		await deleteJson(`/label-logo/${encodeURIComponent(id)}`);
		this.logos = this.logos.filter((l) => l.id !== id);
	}
}

export const labelLogos = new LabelLogos();
