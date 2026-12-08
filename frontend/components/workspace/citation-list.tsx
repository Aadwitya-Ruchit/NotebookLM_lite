"use client";

import { FileText, StickyNote } from "lucide-react";

import { formatCitationLabel, normalizeCitations } from "@/lib/citations";
import type { SourceReference } from "@/types/api";

interface CitationListProps {
  citations: unknown;
  onSelectCitation?: (citation: SourceReference) => void;
}

export function CitationList({ citations, onSelectCitation }: CitationListProps) {
  const items = normalizeCitations(citations);
  if (items.length === 0) return null;

  return (
    <div className="mt-3 border-t border-border/70 pt-3">
      <p className="mb-2 text-[12px] font-medium tracking-[0.1px] text-faint">
        Sources cited ({items.length})
      </p>
      <ul className="flex flex-wrap gap-2" aria-label="Message citations">
        {items.map((citation, index) => {
          const isNote = citation.type === "note";
          const label = formatCitationLabel(citation);
          const key = isNote
            ? `note-${citation.note_id ?? index}`
            : `source-${citation.source_id ?? index}-${citation.page ?? "na"}`;

          return (
            <li key={key}>
              <button
                type="button"
                onClick={() => onSelectCitation?.(citation)}
                className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-left text-[12px] font-medium text-ink transition-colors hover:border-hairline hover:bg-surface-raised focus-visible:outline-2 focus-visible:outline-transparent focus-visible:shadow-[0_0_0_2px_var(--ring)] sm:min-h-9"
              >
                {isNote ? (
                  <StickyNote aria-hidden="true" className="size-3.5 shrink-0 text-hairline" />
                ) : (
                  <FileText aria-hidden="true" className="size-3.5 shrink-0 text-hairline" />
                )}
                <span className="max-w-[220px] truncate">{label}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
