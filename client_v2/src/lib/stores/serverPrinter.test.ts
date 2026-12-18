import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const saved: Record<string, unknown> = {};
vi.mock('$lib/api/settings', () => ({
	getSettings: async () => ({}),
	setSetting: async (key: string, value: unknown) => {
		saved[key] = value;
	},
	parseSetting: <T>(_: unknown, fallback: T) => fallback
}));

const { settings } = await import('./settings.svelte');
const { serverPrinter, SYSTEM_PRINT } = await import('./serverPrinter.svelte');

describe('printer roles', () => {
	let asked: string[];

	beforeEach(async () => {
		asked = [];
		vi.stubGlobal('confirm', (msg: string) => {
			asked.push(msg);
			return false;
		});
		serverPrinter.status = {
			available: true,
			printers: [
				{
					name: 'Zebra_GK420d',
					description: 'Zebra GK420d',
					location: '',
					model: '',
					state: 'idle',
					accepting: true,
					is_default: false
				}
			]
		};
		await settings.setPrinterRole('Zebra_GK420d', 'label');
		await settings.setPrinterRole('HP_M479', 'report');
	});

	afterEach(() => {
		vi.unstubAllGlobals();
		settings.printerRoles = {};
	});

	it('saves roles by queue name, and clears one with null', async () => {
		expect(saved.print_printer_roles).toEqual({ Zebra_GK420d: 'label', HP_M479: 'report' });
		await settings.setPrinterRole('HP_M479', null);
		expect(saved.print_printer_roles).toEqual({ Zebra_GK420d: 'label' });
		expect(serverPrinter.roleOf('HP_M479')).toBeNull();
	});

	it('prints without asking when the kind matches or the printer has no role', () => {
		expect(serverPrinter.confirmKind('Zebra_GK420d', 'label')).toBe(true);
		expect(serverPrinter.confirmKind('HP_M479', 'report')).toBe(true);
		expect(serverPrinter.confirmKind('Epson_ET-1910', 'label')).toBe(true);
		expect(serverPrinter.confirmKind(SYSTEM_PRINT, 'report')).toBe(true);
		expect(asked).toEqual([]);
	});

	it('asks before a report on a label printer, by its display name', () => {
		expect(serverPrinter.confirmKind('Zebra_GK420d', 'report')).toBe(false);
		expect(asked).toHaveLength(1);
		expect(asked[0]).toContain('Zebra GK420d');
		expect(asked[0]).toContain('label printer');
	});

	it('asks before labels on a report printer, and prints if confirmed', () => {
		vi.stubGlobal('confirm', () => true);
		expect(serverPrinter.confirmKind('HP_M479', 'label')).toBe(true);
	});
});
