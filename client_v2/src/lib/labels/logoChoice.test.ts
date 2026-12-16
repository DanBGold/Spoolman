import { describe, expect, it, vi } from 'vitest';

vi.mock('$app/paths', () => ({ asset: (p: string) => p }));

const {
	BUILTIN_LOGO_ID,
	VENDOR_LOGO,
	fitInSquare,
	hasTransparency,
	logoSrc,
	qrLogoId,
	resolveLogoId,
	elementLogoId,
	fitInBox
} = await import('./logo');

describe('QR logo choice', () => {
	it('reads old designs (logo: true) as the Spoolman logo, and off as none', () => {
		expect(qrLogoId({ logo: true })).toBe(BUILTIN_LOGO_ID);
		expect(qrLogoId({ logo: false, logoId: 'abc' })).toBeNull();
		expect(qrLogoId({ logo: true, logoId: 'abc' })).toBe('abc');
	});
	it('finds uploaded logos and drops removed ones', () => {
		const uploaded = [{ id: 'abc', name: 'Mine', dataUrl: 'data:image/png;base64,x' }];
		expect(logoSrc('abc', uploaded)).toBe('data:image/png;base64,x');
		expect(logoSrc('gone', uploaded)).toBeNull();
		expect(logoSrc(BUILTIN_LOGO_ID, [])).toBe('/spoolman.svg');
	});
	it('fits wide and tall images inside the square, centred', () => {
		expect(fitInSquare(200, 100, 10)).toEqual({ w: 10, h: 5, dx: 0, dy: 2.5 });
		expect(fitInSquare(50, 100, 10)).toEqual({ w: 5, h: 10, dx: 2.5, dy: 0 });
	});
	it("resolves Vendor's logo per label, and leaves other choices alone", () => {
		expect(resolveLogoId(VENDOR_LOGO, 'abc')).toBe('abc');
		expect(resolveLogoId(VENDOR_LOGO, undefined)).toBeNull();
		expect(resolveLogoId(BUILTIN_LOGO_ID, 'abc')).toBe(BUILTIN_LOGO_ID);
		expect(resolveLogoId(null, 'abc')).toBeNull();
	});
	it('keeps PNG only for images with see-through pixels', () => {
		expect(hasTransparency(new Uint8ClampedArray([1, 2, 3, 255, 4, 5, 6, 255]))).toBe(false);
		expect(hasTransparency(new Uint8ClampedArray([1, 2, 3, 255, 4, 5, 6, 0]))).toBe(true);
	});
	it('QR codes use the vendor QR logo, Logo elements the vendor label logo', () => {
		const vendor = { labelLogo: 'qr-one', labelVendorLogo: 'big-one' };
		expect(elementLogoId({ type: 'qr', logo: true, logoId: VENDOR_LOGO }, vendor)).toBe('qr-one');
		expect(elementLogoId({ type: 'logo', logoId: VENDOR_LOGO }, vendor)).toBe('big-one');
		expect(elementLogoId({ type: 'logo', logoId: VENDOR_LOGO }, undefined)).toBeNull();
		expect(elementLogoId({ type: 'logo', logoId: '' }, vendor)).toBeNull();
		expect(elementLogoId({ type: 'logo', logoId: BUILTIN_LOGO_ID }, vendor)).toBe(BUILTIN_LOGO_ID);
		expect(elementLogoId({ type: 'rect' }, vendor)).toBeNull();
	});
	it('fits a logo inside a box without stretching', () => {
		expect(fitInBox(100, 100, 20, 10)).toEqual({ w: 10, h: 10, dx: 5, dy: 0 });
		expect(fitInBox(400, 100, 20, 10)).toEqual({ w: 20, h: 5, dx: 0, dy: 2.5 });
	});
});
