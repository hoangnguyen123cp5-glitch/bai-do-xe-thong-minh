import * as React from "react";
import { cn } from "@/lib/utils";

export interface AvatarProps extends React.HTMLAttributes<HTMLDivElement> {
  initials: string;
  label?: string;
}

export function Avatar({ initials, label, className, ...props }: AvatarProps) {
  return (
    <div
      role="img"
      aria-label={label ?? initials}
      className={cn(
        "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[#ECE6E8] bg-[#FAF7F8] text-xs font-semibold text-[#1F1A1C] select-none",
        className
      )}
      {...props}
    >
      {initials}
    </div>
  );
}
