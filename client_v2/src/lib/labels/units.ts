// Label designer units. Designs, layouts and printing always work in millimetres;
// with imperial units the designer just shows and accepts inches instead.

export type LabelUnits = 'metric' | 'imperial';

export const MM_PER_INCH = 25.4;

/** Decimal places shown: tenths/hundredths of a mm, thousandths of an inch. */
const DECIMALS: Record<LabelUnits, number> = { metric: 2, imperial: 3 };

function round(v: number, decimals: number): number {
	const f = 10 ** decimals;
	return Math.round(v * f) / f;
}

/** A length in mm, in the display unit (rounded for display). */
export function toDisplay(mm: number, units: LabelUnits): number {
	return units === 'imperial' ? round(mm / MM_PER_INCH, DECIMALS.imperial) : round(mm, DECIMALS.metric);
}

/** A value typed in the display unit, back to mm (kept to 0.001 mm). */
export function fromDisplay(v: number, units: LabelUnits): number {
	return units === 'imperial' ? round(v * MM_PER_INCH, 3) : v;
}

/** Unit suffix shown in the inputs. */
export function unitSuffix(units: LabelUnits): string {
	return units === 'imperial' ? 'in' : 'mm';
}

/** Arrow-key / stepper increment in the display unit for a step given in mm. */
export function displayStep(stepMm: number | undefined, units: LabelUnits): number | undefined {
	if (units === 'metric') return stepMm;
	// 0.5 mm steps become 0.01" (≈0.25 mm); coarser steps (1 mm+) become 0.05".
	return stepMm !== undefined && stepMm < 1 ? 0.01 : 0.05;
}

/** "50.8 × 25.4 mm" / "2 × 1 in". */
export function formatSize(wMm: number, hMm: number, units: LabelUnits): string {
	return `${toDisplay(wMm, units)} × ${toDisplay(hMm, units)} ${unitSuffix(units)}`;
}
