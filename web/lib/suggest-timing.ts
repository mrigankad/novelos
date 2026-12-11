/**
 * Idle timing for inline Editor suggestions.
 * Quiet mode (per project, on by default): suggestions run only after 8 s without typing,
 * or when the author asks. Quiet off: they run after a shorter 2 s pause.
 * Mirrors QUIET_IDLE_SECONDS in server/agents/suggest.py.
 */
export const QUIET_IDLE_MS = 8_000;
export const LIVE_IDLE_MS = 2_000;

export function idleDelayMs(quiet: boolean): number {
  return quiet ? QUIET_IDLE_MS : LIVE_IDLE_MS;
}
