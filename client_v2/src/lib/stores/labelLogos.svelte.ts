import { getJson } from '$lib/api/http';
import { parseSetting, setSetting, type SettingResponse } from '$lib/api/settings';
import { fileToLogoDataUrl, type LabelLogo } from '$lib/labels/logo';

// The user's uploaded QR logos, kept in the `label_logos` server setting so every
// device sees the same list. The built-in Spoolman logo isn't stored here.

function uid(): string {
	return typeof crypto !== 'undefined' && crypto.randomUUID
		? crypto.randomUUID()
		: `l-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

class LabelLogos {
	logos = $state<LabelLogo[]>([]);
	loaded = $state(false);
	#loading: Promise<void> | null = null;

	load(): Promise<void> {
		if (!this.#loading) {
			this.#loading = getJson<SettingResponse>('/setting/label_logos')
				.then((s) => {
					const v = parseSetting<unknown>(s, []);
					this.logos = Array.isArray(v)
						? (v as LabelLogo[]).filter((l) => l && typeof l.id === 'string' && typeof l.dataUrl === 'string')
						: [];
				})
				.catch((e) => {
					console.error('Failed to load label logos', e);
					this.#loading = null;
				})
				.finally(() => (this.loaded = true));
		}
		return this.#loading;
	}

	private async persist(): Promise<void> {
		await setSetting('label_logos', $state.snapshot(this.logos));
	}

	/** Add an image file as a logo (named after the file); returns it. */
	async add(file: File): Promise<LabelLogo> {
		await this.load();
		const logo: LabelLogo = {
			id: uid(),
			name: file.name.replace(/\.[^.]+$/, '') || 'Logo',
			dataUrl: await fileToLogoDataUrl(file)
		};
		this.logos = [...this.logos, logo];
		await this.persist();
		return logo;
	}

	async remove(id: string): Promise<void> {
		this.logos = this.logos.filter((l) => l.id !== id);
		await this.persist();
	}
}

export const labelLogos = new LabelLogos();
