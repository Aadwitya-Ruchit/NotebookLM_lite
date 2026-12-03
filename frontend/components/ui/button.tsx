import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

const buttonVariants = cva(
  "group/button inline-flex shrink-0 items-center justify-center border border-transparent bg-clip-padding font-medium whitespace-nowrap transition-all outline-2 outline-transparent select-none focus-visible:shadow-[0_0_0_2px_rgb(26,115,232)] disabled:pointer-events-none disabled:bg-[#B1B0B0] disabled:text-white disabled:border-transparent [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default:
          "rounded-full bg-[#1F1F1F] text-white hover:bg-[#185AB8] hover:shadow-[0_1px_2px_0_rgba(60,64,67,0.3),0_1px_3px_1px_rgba(60,64,67,0.15)] focus-visible:shadow-[0_0_0_2px_rgb(24,90,188)] active:shadow-[0_1px_2px_0_rgba(60,64,67,0.3),0_2px_6px_2px_rgba(60,64,67,0.15)]",
        outline:
          "rounded-[24px] border border-black bg-white text-black hover:bg-[#F3F7FB]",
        secondary:
          "rounded-[24px] border border-black bg-[#1F1F1F] text-white hover:bg-[#185AB8]",
        ghost:
          "rounded-[24px] text-[#3C4043] hover:bg-[#F3F7FB] hover:text-[rgb(23,78,166)]",
        destructive:
          "rounded-[24px] border border-black bg-[#1F1F1F] text-white hover:bg-black",
        link: "rounded-none text-[#0000EE] underline-offset-4 hover:text-[rgb(23,78,166)] hover:underline",
      },
      size: {
        default: "h-[46px] gap-2 px-6 text-[15px] leading-[22px]",
        xs: "h-9 gap-1.5 px-3 text-[14px]",
        sm: "h-11 gap-2 px-4 text-[14px]",
        lg: "h-[50px] gap-2 px-6 text-[15px] leading-[22px]",
        icon: "size-11",
        "icon-xs": "size-9",
        "icon-sm": "size-11",
        "icon-lg": "size-12",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  ...props
}: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return (
    <ButtonPrimitive
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
