import { describe, it, expect } from 'vitest';
import { defaultUrlTemplate, qrContent } from './qr';
import type { QrElement } from './types';
import type { LabelBinding } from './template';

const qr = (urlTemplate: string): QrElement => ({
	id: 'q',
	type: 'qr',
	x: 0,
	y: 0,
	size: 10,
	ec: 'H',
	encoding: 'custom',
	urlTemplate,
	logo: false
});

describe('qrContent custom template', () => {
	const binding = { spool: { id: 7, lot: 'L1' }, filament: { id: 42 } } as unknown as LabelBinding;

	it('resolves label fields so a spool label can link to its filament (#1152)', () => {
		const el = qr('http://host/filament/show/{filament.id}?spool={id}&lot={spool.lot}');
		expect(qrContent(el, 7, { baseUrl: '' }, binding)).toBe('http://host/filament/show/42?spool=7&lot=L1');
	});

	it('still substitutes {id} without a binding', () => {
		expect(qrContent(qr('x/{id}'), 7, { baseUrl: '' })).toBe('x/7');
	});
});

describe('qrContent url encoding', () => {
	const el: QrElement = { ...qr(''), encoding: 'url' };
	it('holds only the path, not the base URL', () => {
		expect(qrContent(el, 95, { baseUrl: 'https://192.168.1.81' })).toBe('/spool/show/95');
		expect(qrContent(el, 12, { baseUrl: 'https://192.168.1.81', kind: 'filament' })).toBe(
			'/filament/show/12'
		);
	});
	it('a custom template still starts from the full link', () => {
		expect(defaultUrlTemplate({ baseUrl: 'https://host/' })).toBe('https://host/spool/show/{id}');
	});
});
