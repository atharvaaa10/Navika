"use client";

import * as React from "react";
import {
  useEffect,
  useRef,
  type FormEvent,
  type ReactNode,
  type RefObject,
} from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronDown, Ellipsis, Search, Sparkles } from "lucide-react";
import { NotificationBell } from "@/components/alerts/notification-bell";
import { NavikaBrand } from "@/components/navika-brand";
import { useAuth } from "@/components/providers/auth-provider";
import { Button, buttonClassName } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

const mutualFunds = [
  { href: "/dashboard", label: "Manager" },
  { href: "/portfolios", label: "Portfolios" },
  { href: "/funds", label: "Explore Funds" },
];
const planning = [
  { href: "/goals", label: "Goals" },
  { href: "/risk", label: "Risk & Allocation" },
];
const tools = [
  { href: "/documents", label: "Documents" },
  { href: "/assistant", label: "AI Assistant" },
  { href: "/alerts", label: "Alerts" },
];
const menuLink =
  "block rounded-md px-3 py-2 text-sm hover:bg-accent aria-[current=page]:bg-secondary aria-[current=page]:font-semibold";

function isCurrent(pathname: string, href: string) {
  return pathname === href || pathname.startsWith(href + "/");
}

function HeaderMenu({
  label,
  children,
  className,
  summaryClassName,
  align = "right",
}: {
  label: ReactNode;
  children: ReactNode;
  className?: string;
  summaryClassName?: string;
  align?: "left" | "right";
}) {
  const menu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const onOutside = (event: PointerEvent) => {
      if (!menu.current?.contains(event.target as Node))
        menu.current?.removeAttribute("open");
    };
    document.addEventListener("pointerdown", onOutside);
    return () => document.removeEventListener("pointerdown", onOutside);
  }, []);

  return (
    <details
      ref={menu}
      className={cn(
        "relative [&>summary::-webkit-details-marker]:hidden",
        className,
      )}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget))
          event.currentTarget.open = false;
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !event.currentTarget.open) return;
        event.stopPropagation();
        event.currentTarget.open = false;
        event.currentTarget.querySelector("summary")?.focus();
      }}
    >
      <summary className={cn("list-none cursor-pointer", summaryClassName)}>
        {label}
      </summary>
      <div
        className={cn(
          "absolute top-full z-50 mt-1 w-48 rounded-lg border bg-card p-1.5 shadow-lg",
          align === "left" ? "left-0" : "right-0",
        )}
        onClick={(event) => {
          if ((event.target as HTMLElement).closest("a, button"))
            menu.current?.removeAttribute("open");
        }}
      >
        {children}
      </div>
    </details>
  );
}

interface NavHeaderProps {
  pathname: string;
  assistantOpen: boolean;
  onAsk: () => void;
  askRef: RefObject<HTMLButtonElement | null>;
}

export function NavHeader({
  pathname,
  assistantOpen,
  onAsk,
  askRef,
}: NavHeaderProps) {
  const { status, user, logout } = useAuth();
  const router = useRouter();
  const signedIn = status === "authenticated" && Boolean(user);
  const selectedGroup = planning.some(({ href }) => isCurrent(pathname, href))
    ? "Planning"
    : tools.some(({ href }) => isCurrent(pathname, href))
      ? "More"
      : "Mutual Funds";
  const selectedLinks =
    selectedGroup === "Planning"
      ? planning
      : selectedGroup === "More"
        ? tools
        : mutualFunds;

  const searchFunds = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const query = String(
      new FormData(event.currentTarget).get("q") ?? "",
    ).trim();
    router.push(
      query ? "/funds?" + new URLSearchParams({ q: query }) : "/funds",
    );
  };

  const logoutUser = async () => {
    await logout();
    router.replace("/login");
  };

  const renderTools = () =>
    tools.map(({ href, label }) => (
      <Link
        key={href}
        href={href}
        aria-current={isCurrent(pathname, href) ? "page" : undefined}
        className={menuLink}
      >
        {label}
      </Link>
    ));

  return (
    <header className="sticky top-0 z-40 border-b bg-card">
      <div className="workspace-width flex min-w-0 items-center gap-2 sm:gap-4">
        <div className="flex h-14 items-center sm:h-[63px]">
          <NavikaBrand href={signedIn ? "/dashboard" : "/"} />
        </div>
        {pathname === "/login" || pathname === "/register" ? (
          <Link
            href="/"
            className="ml-auto text-sm text-muted-foreground hover:text-primary"
          >
            Back to website
          </Link>
        ) : status === "loading" ? (
          <div className="ml-auto flex items-center gap-2" aria-hidden="true">
            <span className="navika-skeleton h-9 w-36 rounded-[10px] sm:w-44" />
          </div>
        ) : signedIn && user ? (
          <>
            <nav
              aria-label="Main navigation"
              className="ml-4 hidden self-stretch items-stretch gap-6 md:flex"
            >
              <Link
                href="/dashboard"
                className="workspace-tab"
                data-active={selectedGroup === "Mutual Funds"}
              >
                Mutual Funds
              </Link>
              <Link
                href="/goals"
                className="workspace-tab"
                data-active={selectedGroup === "Planning"}
              >
                Planning
              </Link>
              <HeaderMenu
                align="left"
                label={
                  <>
                    More <ChevronDown aria-hidden="true" className="size-3.5" />
                  </>
                }
                summaryClassName={cn(
                  "workspace-tab h-full gap-1",
                  selectedGroup === "More" && "border-primary text-primary",
                )}
              >
                {renderTools()}
              </HeaderMenu>
            </nav>
            <div className="ml-auto flex min-w-0 items-center gap-1 sm:gap-2">
              <form
                onSubmit={searchFunds}
                className="relative hidden w-[clamp(11rem,19vw,18rem)] lg:block"
                role="search"
              >
                <Search
                  aria-hidden="true"
                  className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
                />
                <input
                  name="q"
                  type="search"
                  aria-label="Search funds"
                  className="h-9 w-full rounded-[10px] border bg-muted/60 pl-9 pr-3 text-sm placeholder:text-muted-foreground"
                  placeholder="Name, AMFI code or ISIN"
                />
              </form>
              <Dialog>
                <DialogTrigger asChild>
                  <Button
                    type="button"
                    size="icon"
                    variant="ghost"
                    className="lg:hidden"
                    aria-label="Search funds"
                  >
                    <Search className="size-4" />
                  </Button>
                </DialogTrigger>
                <DialogContent>
                  <DialogTitle>Search funds</DialogTitle>
                  <DialogDescription>
                    Search by scheme name, AMFI scheme code, or ISIN.
                  </DialogDescription>
                  <form
                    action="/funds"
                    className="flex flex-wrap gap-2"
                    role="search"
                  >
                    <input
                      name="q"
                      type="search"
                      aria-label="Fund name, code or ISIN"
                      autoFocus
                      className="min-w-0 flex-1 rounded-md border px-3 text-sm"
                    />
                    <Button type="submit">Search</Button>
                  </form>
                </DialogContent>
              </Dialog>
              {pathname !== "/assistant" && (
                <Button
                  type="button"
                  ref={askRef}
                  onClick={onAsk}
                  variant="secondary"
                  className="border px-2 sm:px-3"
                  aria-label="Ask Navika"
                  aria-expanded={assistantOpen}
                >
                  <Sparkles
                    aria-hidden="true"
                    className="size-4 text-primary"
                  />
                  <span className="text-primary sm:hidden">Ask</span>
                  <span className="hidden text-primary sm:inline">
                    Ask Navika
                  </span>
                </Button>
              )}
              <NotificationBell />
              <HeaderMenu
                label={
                  <>
                    <span className="sr-only">Account</span>
                    <span className="hidden size-6 items-center justify-center rounded-full bg-foreground text-xs font-semibold text-card sm:inline-flex">
                      {user.email.slice(0, 2).toUpperCase()}
                    </span>
                    <Ellipsis aria-hidden="true" className="size-4 sm:hidden" />
                    <ChevronDown
                      aria-hidden="true"
                      className="hidden size-3.5 sm:block"
                    />
                  </>
                }
                summaryClassName="flex h-9 items-center gap-2 rounded-[10px] border px-2 hover:bg-accent"
              >
                <p
                  title={user.email}
                  className="truncate px-3 py-2 text-xs text-muted-foreground"
                >
                  {user.email}
                </p>
                <button
                  type="button"
                  onClick={() => void logoutUser()}
                  className={cn(menuLink, "w-full text-left")}
                >
                  Log out
                </button>
              </HeaderMenu>
            </div>
          </>
        ) : (
          <>
            {pathname === "/" && (
              <nav
                aria-label="About Navika"
                className="absolute left-1/2 hidden -translate-x-1/2 gap-6 text-sm text-muted-foreground md:flex"
              >
                <a href="#manager-preview" className="hover:text-primary">
                  Fund Atlas
                </a>
                <a href="#capabilities" className="hover:text-primary">
                  Allocation
                </a>
                <a href="#how-it-works" className="hover:text-primary">
                  Goals &amp; SIPs
                </a>
              </nav>
            )}
            <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
              <Link
                href="/login"
                className={buttonClassName({
                  variant: "outline",
                  className: "px-2 text-xs sm:px-4 sm:text-sm",
                })}
              >
                Sign in
              </Link>
              <Link
                href="/register"
                className={buttonClassName({
                  className: "px-2 text-xs sm:px-4 sm:text-sm",
                })}
              >
                Create account
              </Link>
            </div>
          </>
        )}
      </div>
      {signedIn && pathname !== "/login" && pathname !== "/register" && (
        <div className="border-t">
          <div className="workspace-width flex min-w-0 items-center justify-between gap-2">
            <nav
              aria-label={selectedGroup + " sections"}
              className="flex min-w-0 items-center gap-3 overflow-x-auto sm:gap-6"
            >
              {selectedLinks.map(({ href, label }) => (
                <Link
                  key={href}
                  href={href}
                  aria-current={isCurrent(pathname, href) ? "page" : undefined}
                  className="workspace-tab text-xs sm:text-sm"
                >
                  {label}
                </Link>
              ))}
            </nav>
            <HeaderMenu
              label={
                <>
                  {selectedGroup}{" "}
                  <ChevronDown aria-hidden="true" className="size-3.5" />
                </>
              }
              className="shrink-0 md:hidden"
              summaryClassName="inline-flex min-h-8 items-center gap-1 rounded-md border bg-secondary/50 px-2 text-xs font-medium"
            >
              <Link href="/dashboard" className={menuLink}>
                Mutual Funds
              </Link>
              <Link href="/goals" className={menuLink}>
                Planning
              </Link>
              <div className="mx-2 my-1 border-t" />
              {renderTools()}
            </HeaderMenu>
          </div>
        </div>
      )}
    </header>
  );
}
