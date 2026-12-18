export const ENROLLMENT_FORM_URL = "https://forms.gle/nKXHiEnnZHZeegig7";
export const PRACTICE_LOCK_MESSAGE = "You can continue practicing after 12 hours, or join IIE for unlimited access.";

export function practiceIsLocked(state: { locked?: boolean; unlock_at?: string | null } | null, now: number) {
  return !!(state?.locked && state.unlock_at && new Date(state.unlock_at).getTime() > now);
}

export function practiceTimeLeft(unlockAt: string, now: number) {
  const seconds = Math.max(0, Math.ceil((new Date(unlockAt).getTime() - now) / 1000));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${hours}h ${String(minutes).padStart(2, "0")}m ${String(seconds % 60).padStart(2, "0")}s`;
}

export function practiceEnergyPercent(unlockAt: string, now: number) {
  const duration = 12 * 60 * 60 * 1000;
  const remaining = new Date(unlockAt).getTime() - now;
  if (!Number.isFinite(remaining)) return 0;
  return Math.max(0, Math.min(100, (1 - remaining / duration) * 100));
}
