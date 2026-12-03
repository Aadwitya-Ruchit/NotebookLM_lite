import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

const buttonVariants = cva(
  "group/button inline-flex shrink-0 items-center justify-center border border-transparent bg-clip-padding font-medium whitespace-nowrap transition-all outline-2 outline-transparent select-none focus-visible:shadow-[0_0_0_2px_var(--ring)] disabled:pointer-events-none disabled:bg-[var(--disabled-bg)] disabled:text-[var(--disabled-fg)] disabled:border-transparent [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default:
          "rounded-full bg-primary text-primary-foreground hover:bg-[var(--primary-hover)] hover:text-[var(--primary-hover-foreground)] hover:shadow-[0_1px_2px_0_rgba(60,64,67,0.3),0_1px_3px_1px_rgba(60,64,67,0.15)] focus-visible:shadow-[0_0_0_2px_var(--ring)] active:shadow-[0_1px_2px_0_rgba(60,64,67,0.3),0_2px_6px_2px_rgba(60,64,67,0.15)]",
        outline:
          "rounded-[24px] border border-[var(--border-strong)] bg-card text-ink hover:bg-surface-raised",
        secondary:
          "rounded-[24px] border border-[var(--border-strong)] bg-primary text-primary-foreground hover:bg-[var(--primary-hover)] hover:text-[var(--primary-hover-foreground)]",
        ghost:
          "rounded-[24px] text-muted-foreground hover:bg-surface-raised hover:text-[var(--link-hover)]",
        destructive:
          "rounded-[24px] border border-[var(--border-strong)] bg-primary text-primary-foreground hover:bg-[var(--destructive-hover)]",
        link: "rounded-none text-link underline-offset-4 hover:text-[var(--link-hover)] hover:underline",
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
