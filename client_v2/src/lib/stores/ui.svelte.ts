// Ephemeral, non-URL UI state for the Library. Everything that should be
// shareable/bookmarkable (search, filters, grouping, sort, pagination,
// selection) lives in the URL instead — see lib/library/params.ts and the
// +page.ts load. What remains here is the transient add-spools modal, which has
// no place in the address bar.

import type { Filament, Spool } from '$lib/types';

class UiState {
	/** "Add spools" modal. `addModalFilamentId` pre-seeds it with a filament. */
	addModalOpen = $state(false);
	addModalFilamentId = $state<string | null>(null);
	/** When set, the modal opens on a new-filament form copied from this filament. */
	addModalDuplicate = $state.raw<Filament | null>(null);

	/** When set, the modal opens on the spool form, filled in like this spool. */
	addModalSpool = $state.raw<Spool | null>(null);
	/** Its location was left out of that copy: it is a printer slot, which holds one spool. */
	addModalSlotLeftOut = $state(false);

	/** QR-code scanner modal (camera). */
	scannerOpen = $state(false);

	/** Open the Add-spools modal, optionally pre-seeded with a filament. */
	openAddModal(filamentId?: string) {
		this.addModalFilamentId = filamentId ?? null;
		this.addModalDuplicate = null;
		this.addModalSpool = null;
		this.addModalOpen = true;
	}
	/**
	 * Open the Add-spools modal on a new filament copied from `filament` — the
	 * "same filament, different colour" case, where everything but the name and
	 * colour carries over.
	 */
	openDuplicateModal(filament: Filament) {
		this.addModalFilamentId = null;
		this.addModalDuplicate = filament;
		this.addModalSpool = null;
		this.addModalOpen = true;
	}
	/** Open the Add-spools modal filled in like `spool`, for another one of the same. */
	openDuplicateSpoolModal(spool: Spool, slotLeftOut: boolean) {
		this.addModalFilamentId = null;
		this.addModalDuplicate = null;
		this.addModalSpool = spool;
		this.addModalSlotLeftOut = slotLeftOut;
		this.addModalOpen = true;
	}
	closeAddModal() {
		this.addModalOpen = false;
		this.addModalSpool = null;
		this.addModalFilamentId = null;
		this.addModalDuplicate = null;
	}

	openScanner() {
		this.scannerOpen = true;
	}
	closeScanner() {
		this.scannerOpen = false;
	}
}

export const ui = new UiState();
