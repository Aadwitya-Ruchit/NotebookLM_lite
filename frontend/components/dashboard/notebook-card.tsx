"use client";

import Link from "next/link";
import { Pencil, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { NotebookResponse } from "@/types/api";

interface NotebookCardProps {
  notebook: NotebookResponse;
  onEdit: (notebook: NotebookResponse) => void;
  onDelete: (notebook: NotebookResponse) => void;
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function NotebookCard({ notebook, onEdit, onDelete }: NotebookCardProps) {
  const updatedLabel = formatDate(notebook.updated_at || notebook.created_at);

  return (
    <Card className="justify-between transition-shadow hover:shadow-[0_0.5rem_1rem_rgba(0,0,0,0.1)]">
      <div className="space-y-3">
        <CardHeader>
          <CardTitle className="line-clamp-2 break-words">{notebook.title}</CardTitle>
          {updatedLabel && (
            <p className="text-[12px] leading-[1.33] tracking-[0.1px] text-[#45474D]">
              Updated {updatedLabel}
            </p>
          )}
        </CardHeader>

        <CardContent>
          <CardDescription className="line-clamp-3 break-words">
            {notebook.description?.trim() ? notebook.description : "No description"}
          </CardDescription>
        </CardContent>
      </div>

      <CardFooter className="flex-wrap justify-between gap-2 pt-4">
        <Link
          href={`/notebooks/${notebook.id}`}
          className="inline-flex h-11 items-center justify-center rounded-full bg-[#1F1F1F] px-5 text-[14px] font-medium text-white no-underline transition-all hover:bg-[#185AB8] hover:text-white hover:shadow-[0_1px_2px_0_rgba(60,64,67,0.3),0_1px_3px_1px_rgba(60,64,67,0.15)] focus-visible:outline-2 focus-visible:outline-transparent focus-visible:shadow-[0_0_0_2px_rgb(24,90,188)]"
        >
          Open
        </Link>

        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={`Rename ${notebook.title}`}
            onClick={() => onEdit(notebook)}
          >
            <Pencil />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={`Delete ${notebook.title}`}
            onClick={() => onDelete(notebook)}
          >
            <Trash2 />
          </Button>
        </div>
      </CardFooter>
    </Card>
  );
}
