import * as React from "react"
import { Input as InputPrimitive } from "@base-ui/react/input"
import { cn } from "cn"

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <InputPrimitive
      type={type}
      data-slot="input"
      className={cn(
        "h-11 w-full min-w-0 rounded-[24px] border border-input bg-[var(--input-bg)] px-4 py-2 text-[15px] text-ink transition-shadow outline-2 outline-transparent placeholder:text-faint focus-visible:border-hairline focus-visible:shadow-[0_0_0_2px_var(--ring)] disabled:pointer-events-none disabled:cursor-not-allowed disabled:bg-surface-raised disabled:text-faint",
        className
      )}
      {...props}
    />
  )
}

export { Input }
