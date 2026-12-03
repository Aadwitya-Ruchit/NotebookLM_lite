import * as React from "react"
import { cn } from "cn"

function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "flex min-h-24 w-full rounded-[24px] border border-[#3186FF]/40 bg-white px-4 py-3 text-[15px] leading-[1.47] text-black transition-shadow outline-2 outline-transparent placeholder:text-[#45474D] focus-visible:border-[#3186FF] focus-visible:shadow-[0_0_0_2px_rgb(26,115,232)] disabled:cursor-not-allowed disabled:bg-[#E9EDF1] disabled:text-[#45474D]",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
