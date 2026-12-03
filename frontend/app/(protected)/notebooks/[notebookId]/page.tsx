"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

export default function NotebookWorkspacePlaceholderPage() {
  const params = useParams<{ notebookId: string }>();

  return (
    <section className="space-y-6 rounded-[24px] bg-[#F3F7FB] p-8 sm:p-12">
      <div className="space-y-2">
        <h1 className="font-heading text-[30px] font-normal text-black">
          Notebook Workspace
        </h1>
        <p className="text-[15px] text-[#3C4043]">
          Notebook ID: <code className="font-mono">{params.notebookId}</code>
        </p>
        <p className="text-[16px] text-[#3C4043]">
          Sources, Notes, and AI Chat will be implemented in Phases 3–5.
        </p>
      </div>

      <Link
        href="/dashboard"
        className="inline-flex h-11 items-center rounded-[24px] border border-black bg-white px-5 text-[15px] font-medium text-black no-underline hover:bg-[#E9EDF1]"
      >
        Back to Dashboard
      </Link>
    </section>
  );
}
