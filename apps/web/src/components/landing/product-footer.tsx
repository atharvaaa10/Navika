"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { NavikaBrand } from "@/components/navika-brand";
import { useAuth } from "@/components/providers/auth-provider";

const sections = [
  {
    label: "Mutual funds",
    links: [
      { href: "/dashboard", label: "Mutual Fund Manager" },
      { href: "/portfolios", label: "Portfolios & transactions" },
      { href: "/dashboard?action=sips", label: "SIP schedules" },
      { href: "/funds", label: "Fund explorer" },
    ],
  },
  {
    label: "Planning",
    links: [
      { href: "/goals", label: "Financial goals" },
      { href: "/risk", label: "Risk & allocation" },
      { href: "/alerts", label: "Alerts" },
    ],
  },
  {
    label: "Resources",
    links: [
      { href: "/documents", label: "Fund factsheets" },
      { href: "/assistant", label: "Ask Navika" },
      {
        href: "https://www.amfiindia.com/net-asset-value/nav-download",
        label: "AMFI NAV reports",
      },
    ],
  },
];

const footerLink = "underline-offset-4 hover:text-white hover:underline";

export function ProductFooter() {
  const { status } = useAuth();
  const signedIn = status === "authenticated";

  return (
    <footer role="contentinfo" className="navika-ink">
      <div className="workspace-width">
        <div className="grid grid-cols-2 gap-x-6 gap-y-8 py-10 sm:grid-cols-3 sm:py-14 lg:grid-cols-[minmax(15rem,1.5fr)_repeat(3,minmax(0,1fr))] lg:gap-x-10">
          <div className="col-span-full lg:col-span-1">
            <NavikaBrand />
            <p className="mt-4 max-w-[33ch] text-sm leading-6 text-[#c9dcf0]">
              Manage mutual fund portfolios, track SIP installments, and plan
              for the goals you’re working toward.
            </p>
            <div className="mt-4 min-h-7 text-sm font-semibold text-white">
              {status === "loading" ? (
                <span
                  aria-hidden="true"
                  className="navika-skeleton block h-5 w-28 rounded-md"
                />
              ) : signedIn ? (
                <Link href="/dashboard" className={footerLink}>
                  Go to your workspace
                </Link>
              ) : (
                <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                  <Link href="/login" className={footerLink}>
                    Sign in
                  </Link>
                  <Link href="/register" className={footerLink}>
                    Create account
                  </Link>
                </div>
              )}
            </div>
          </div>
          {sections.map(({ label, links }) => (
            <nav key={label} aria-label={"Footer " + label}>
              <h2 className="text-sm font-semibold text-white">{label}</h2>
              <ul className="mt-3 space-y-2.5 text-sm text-[#c9dcf0]">
                {links.map((link) => (
                  <li key={link.href}>
                    {link.href.startsWith("https://") ? (
                      <a href={link.href} className={footerLink}>
                        {link.label}{" "}
                        <ArrowUpRight
                          aria-hidden="true"
                          className="inline size-3.5"
                        />
                      </a>
                    ) : (
                      <Link href={link.href} className={footerLink}>
                        {link.label}
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </nav>
          ))}
        </div>
        <div className="flex flex-wrap items-baseline justify-between gap-y-2 border-t border-white/20 py-5 text-xs leading-5 text-[#bad2ea]">
          <p>© Navika</p>
          <p>
            NAVs come from AMFI. Use your fund provider to buy or redeem units.
          </p>
        </div>
      </div>
    </footer>
  );
}
