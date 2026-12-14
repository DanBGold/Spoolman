<script lang="ts">
	// A length field for the label designer: the value is always millimetres, but it
	// is shown and typed in the designer's current units (mm or inches).
	import NumberInput from '$components/NumberInput.svelte';
	import { settings } from '$lib/stores/settings.svelte';
	import { displayStep, fromDisplay, toDisplay, unitSuffix } from '$lib/labels/units';

	interface Props {
		/** Length in mm. */
		value: number;
		/** Bounds and step in mm, as for a plain mm field. */
		min?: number;
		max?: number;
		step?: number;
		dense?: boolean;
		width?: string;
		disabled?: boolean;
		ariaLabel?: string;
		/** Called with the new length in mm. */
		onchange: (mm: number) => void;
	}

	let { value, min, max, step, dense, width, disabled, ariaLabel, onchange }: Props = $props();

	const units = $derived(settings.labelUnits);
</script>

<NumberInput
	{dense}
	{width}
	{disabled}
	{ariaLabel}
	unit={unitSuffix(units)}
	min={min === undefined ? undefined : toDisplay(min, units)}
	max={max === undefined ? undefined : toDisplay(max, units)}
	step={displayStep(step, units)}
	value={toDisplay(value, units)}
	onchange={(v) => onchange(fromDisplay(v, units))}
/>
