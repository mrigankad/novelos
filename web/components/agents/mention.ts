/**
 * The @-mention being typed right before the caret, without the "@", or null when the caret
 * is not inside one. A mention starts at the beginning of the text or after whitespace, so an
 * email address such as name@example.com does not open the picker.
 */
export function activeMention(text: string, caret: number): string | null {
  const m = text.slice(0, caret).match(/(?:^|\s)@([^\s@]*)$/);
  return m ? m[1] : null;
}

/** Replace the mention being typed before the caret with "@name ", and return the new text and caret. */
export function completeMention(text: string, caret: number, name: string): { text: string; caret: number } {
  const before = text.slice(0, caret).replace(/@([^\s@]*)$/, () => `@${name} `);
  return { text: before + text.slice(caret), caret: before.length };
}
