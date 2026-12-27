"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { useAuth } from "@/components/providers/auth-provider";
import { buttonClassName } from "@/components/ui/button";

export function HomeAction() {
  const { status } = useAuth();
  if (status === "loading") {
    return (
      <span
        role="status"
        className="navika-skeleton inline-block h-11 w-44 rounded-[10px]"
      >
        <span className="sr-only">Checking your session</span>
      </span>
    );
  }

  const signedIn = status === "authenticated";
  const href = signedIn ? "/dashboard" : "/register";
  const label = signedIn ? "Open Mutual Fund Manager" : "Create account";

  return (
    <Link
      href={href}
      className={buttonClassName({ size: "lg", className: "font-semibold" })}
    >
      {label}
      <ArrowRight className="size-4" aria-hidden="true" />
    </Link>
  );
}
