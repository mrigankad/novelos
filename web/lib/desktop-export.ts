/** Export the current book through the compile endpoint and save it with the native dialog. */
import { saveFile, type FileFilter } from "@/lib/desktop";

export type ExportFormat = "epub" | "docx" | "pdf";

const FILTERS: Record<ExportFormat, FileFilter> = {
  epub: { name: "EPUB ebook", extensions: ["epub"] },
  docx: { name: "Word document", extensions: ["docx"] },
  pdf: { name: "PDF", extensions: ["pdf"] },
};

/** The filename the engine suggests in Content-Disposition, or a safe fallback from the title. */
export function exportFileName(disposition: string | null, title: string, format: ExportFormat): string {
  const star = disposition?.match(/filename\*=UTF-8''([^;]+)/i);
  if (star) {
    try { return decodeURIComponent(star[1]); } catch { /* fall through */ }
  }
  const plain = disposition?.match(/filename="?([^";]+)"?/i);
  if (plain) return plain[1];
  const safe = title.replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim() || "Novel OS book";
  return `${safe}.${format}`;
}

/** Fetch one export and hand it to the save dialog. Resolves to the saved path, "download", or null. */
export async function exportBook(projectId: string, title: string, format: ExportFormat): Promise<string | null> {
  const res = await fetch(`/api/projects/${projectId}/compile?format=${format}`);
  if (!res.ok) {
    let detail = "";
    try { detail = String((await res.json())?.detail ?? ""); } catch { /* not json */ }
    throw new Error(detail || `The export failed (HTTP ${res.status}).`);
  }
  const blob = await res.blob();
  const name = exportFileName(res.headers.get("content-disposition"), title, format);
  const saved = await saveFile(name, [FILTERS[format]], blob);
  if (!saved) return null;
  return saved.path ?? "download";
}
