import type { SourceReference } from "@/types/api";

/** Normalize and deduplicate citations from both ChatResponse.sources and MessageResponse.citations. */
export function normalizeCitations(raw: unknown): SourceReference[] {
  if (!Array.isArray(raw)) return [];

  const normalized: SourceReference[] = [];
  const seen = new Set<string>();

  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const record = item as Record<string, unknown>;
    const rawType = typeof record.type === "string" ? record.type.trim() : "source";

    if (rawType === "note") {
      const noteId = typeof record.note_id === "string" ? record.note_id.trim() : "";
      if (!noteId) continue;

      const key = `note:${noteId}`;
      if (seen.has(key)) continue;
      seen.add(key);

      normalized.push({
        type: "note",
        note_id: noteId,
        title: typeof record.title === "string" && record.title.trim() ? record.title.trim() : null,
        score: typeof record.score === "number" ? record.score : null,
      });
      continue;
    }

    const sourceId = typeof record.source_id === "string" ? record.source_id.trim() : "";
    if (!sourceId) continue;

    const page =
      typeof record.page === "number" || typeof record.page === "string" ? record.page : null;
    const key = `source:${sourceId}:${page === null ? "" : String(page)}`;
    if (seen.has(key)) continue;
    seen.add(key);

    normalized.push({
      type: "source",
      source_id: sourceId,
      filename:
        typeof record.filename === "string" && record.filename.trim()
          ? record.filename.trim()
          : null,
      page,
      score: typeof record.score === "number" ? record.score : null,
    });
  }

  return normalized;
}

export function formatCitationLabel(citation: SourceReference): string {
  if (citation.type === "note") {
    return citation.title?.trim() || "Untitled note";
  }

  const name = citation.filename?.trim() || "PDF Source";
  if (citation.page !== null && citation.page !== undefined && String(citation.page).trim() !== "") {
    return `${name} · p. ${citation.page}`;
  }
  return name;
}
