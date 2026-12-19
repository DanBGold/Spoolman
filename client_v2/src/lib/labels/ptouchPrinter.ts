// Spotting a Brother P-touch tape printer among the server's print queues. Kept apart
// from ./ptouch (which renders labels) so the printer store doesn't pull in the renderer.

/** Whether a server print queue is a Brother P-touch (by name, description or model). */
export function isPtouchPrinter(p: { name: string; description?: string; model?: string }): boolean {
	const text = [p.name, p.description ?? '', p.model ?? ''].join(' ').toLowerCase().replace(/_/g, ' ');
	return /p-?touch/.test(text) || text.split(/\s+/).some((w) => /^pt-.*\d/.test(w));
}
