import * as React from "react"
import { cn } from "cn"

function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "flex min-h-24 w-full rounded-[24px] border border-input bg-[var(--input-bg)] px-4 py-3 text-[15px] leading-[1.47] text-ink transition-shadow outline-2 outline-transparent placeholder:text-faint focus-visible:border-hairline focus-visible:shadow-[0_0_0_2px_var(--ring)] disabled:cursor-not-allowed disabled:bg-surface-raised disabled:text-faint",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
