import * as React from "react";
import Link from "next/link";
import type { ReactNode } from "react";
import { NavikaArtwork } from "@/components/navika-artwork";
import { cn } from "@/lib/utils";

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="navika-auth-layout workspace-width grid min-h-[calc(100dvh-4rem)] items-stretch gap-6 py-6 md:grid-cols-[minmax(0,1.03fr)_minmax(0,1fr)] lg:gap-10 lg:py-10">
      <aside className="navika-ink relative isolate hidden flex-col justify-end self-start overflow-hidden rounded-lg p-7 md:flex md:h-[max(28rem,calc(100svh-7rem))] lg:h-[max(28rem,calc(100svh-9rem))] lg:p-10">
        <NavikaArtwork
          scene="harbor"
          className="absolute inset-0 -z-20"
          imageClassName="object-[67%_center]"
        />
        <div
          aria-hidden="true"
          className="absolute inset-0 -z-10 bg-gradient-to-t from-[#142e25] from-6% via-[#173b32]/45 to-transparent"
        />
        <p className="font-display text-[clamp(2rem,4.5vw,4.3rem)] font-medium leading-[1.04] tracking-tight">
          A place to plan ahead.
        </p>
        <p className="mt-3 max-w-[35ch] text-base leading-relaxed text-[#e2e9d9]">
          Keep your portfolios, mutual funds, and financial goals together.
        </p>
      </aside>
      <div className="flex min-w-0 flex-col items-center justify-center py-7 lg:py-12">
        {children}
        <p className="mt-5 text-center text-xs text-muted-foreground">
          Navika · Mutual fund tracking and goal planning
        </p>
      </div>
    </div>
  );
}

export function AuthTabs({ active }: { active: "login" | "register" }) {
  return (
    <nav
      aria-label="Account access"
      className="grid grid-cols-2 rounded-[10px] border bg-muted/60 p-1 text-center text-sm"
    >
      {(
        [
          { page: "login", label: "Sign in" },
          { page: "register", label: "Create account" },
        ] as const
      ).map(({ page, label }) => (
        <Link
          key={page}
          href={"/" + page}
          aria-current={active === page ? "page" : undefined}
          className={cn(
            "rounded-[8px] px-2 py-1.5 text-muted-foreground hover:text-primary",
            active === page && "bg-card font-medium text-foreground",
          )}
        >
          {label}
        </Link>
      ))}
    </nav>
  );
}
