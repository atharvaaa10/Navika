import * as React from "react";
import type { ReactNode } from "react";
import { AuthGate } from "@/components/auth/auth-gate";

export default function AuthenticatedLayout({ children }: { children: ReactNode }) {
  return <AuthGate>{children}</AuthGate>;
}
