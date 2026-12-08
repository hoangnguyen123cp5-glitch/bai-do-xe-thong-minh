import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center whitespace-nowrap font-medium transition-colors disabled:pointer-events-none disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E11D48] focus-visible:ring-offset-2 focus-visible:ring-offset-[#FAF7F8]",
  {
    variants: {
      variant: {
        outline:
          "border border-[#ECE6E8] bg-[#FFFFFF] text-[#1F1A1C] hover:border-[#1F1A1C] active:border-[#E11D48]",
        outlineAccent:
          "border border-[#E11D48] bg-[#FFFFFF] text-[#E11D48] hover:bg-[#FAF7F8]",
        ghost:
          "bg-transparent text-[#6B6266] hover:text-[#1F1A1C] hover:bg-[#FAF7F8]",
        subtle:
          "border border-[#ECE6E8] bg-[#FAF7F8] text-[#1F1A1C] hover:border-[#6B6266]",
      },
      size: {
        default: "h-9 rounded-[8px] px-4 text-sm",
        sm: "h-8 rounded-[8px] px-3 text-xs",
        iconCircle: "h-10 w-10 rounded-full p-0",
      },
    },
    defaultVariants: {
      variant: "outline",
      size: "default",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, ...props }, ref) => (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
);
Button.displayName = "Button";
