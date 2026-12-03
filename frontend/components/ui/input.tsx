import * as React from "react"
import { Input as InputPrimitive } from "@base-ui/react/input"
import { cn } from "cn"

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <InputPrimitive
      type={type}
      data-slot="input"
      className={cn(
        "h-11 w-full min-w-0 rounded-[24px] border border-[#3186FF]/40 bg-white px-4 py-2 text-[15px] text-black transition-shadow outline-2 outline-transparent placeholder:text-[#45474D] focus-visible:border-[#3186FF] focus-visible:shadow-[0_0_0_2px_rgb(26,115,232)] disabled:pointer-events-none disabled:cursor-not-allowed disabled:bg-[#E9EDF1] disabled:text-[#45474D]",
        className
      )}
      {...props}
    />
  )
}

export { Input }
