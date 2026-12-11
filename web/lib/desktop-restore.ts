/** Backup files: the extensions the shell offers and the file format check. */
export const BACKUP_FILTERS = [
  { name: "Novel OS backup", extensions: ["novelos", "zip"] },
];

export function isBackupName(name: string): boolean {
  const lower = name.toLowerCase();
  return lower.endsWith(".novelos") || lower.endsWith(".zip");
}
