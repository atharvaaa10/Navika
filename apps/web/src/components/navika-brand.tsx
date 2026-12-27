import * as React from "react";
import Link from "next/link";
import { APP_NAME } from "@/lib/constants";
import { cn } from "@/lib/utils";

export function NavikaMark({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 36 36"
      fill="none"
      className={cn("size-8 shrink-0", className)}
    >
      <rect width="36" height="36" rx="11" fill="#163756" />
      <path d="M9 25V10.5l14 10.8V11h4v14.5L13 14.7V25H9Z" fill="#fff5df" />
      <path
        d="M8.5 28c6 1.9 12.1 1.3 19-1.5"
        stroke="#e09c7c"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function NavikaBrand({ href = "/" }: { href?: string }) {
  return (
    <Link
      href={href}
      className="inline-flex shrink-0 items-center gap-1.5 rounded-sm font-display text-[1.35rem] font-medium leading-none tracking-tight sm:gap-2 sm:text-[1.55rem]"
    >
      <NavikaMark className="size-7 sm:size-8" /> {APP_NAME}
    </Link>
  );
}
