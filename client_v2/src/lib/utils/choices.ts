/** The choice that means "nothing applies", so it can't stand next to another one. */
const isNone = (choice: string) => choice.trim().toUpperCase() === 'NONE';

/**
 * The checked choices of a multi-choice field after ticking or clearing `choice`.
 * NONE and the other choices exclude each other: ticking either clears the other side.
 */
export function toggledChoices(selected: string[], choice: string, checked: boolean): string[] {
	const others = selected.filter((c) => c !== choice);
	if (!checked) return others;
	return isNone(choice) ? [choice] : [...others.filter((c) => !isNone(c)), choice];
}
