import * as React from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowUpRight,
  ChartNoAxesCombined,
  Compass,
  GraduationCap,
  House,
  Layers3,
  Landmark,
  MountainSnow,
} from "lucide-react";
import { HomeAction } from "@/components/landing/home-actions";
import { ProductFooter } from "@/components/landing/product-footer";
import { NavikaArtwork } from "@/components/navika-artwork";
import { buttonClassName } from "@/components/ui/button";

const currency = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const allocation = [
  {
    name: "Equity",
    value: 642_000,
    examples: "Large cap, mid cap, small cap",
    description: "Funds invested primarily in stocks.",
    color: "#a45423",
    tint: "#f6e7d5",
    icon: ChartNoAxesCombined,
  },
  {
    name: "Debt",
    value: 310_000,
    examples: "Short duration, government bonds, liquid",
    description: "Funds invested in bonds and other debt instruments.",
    color: "#285c8a",
    tint: "#e1eef7",
    icon: Landmark,
  },
  {
    name: "Hybrid",
    value: 155_000,
    examples: "Aggressive hybrid",
    description: "Funds that combine equity and debt.",
    color: "#2b6d70",
    tint: "#e2eeea",
    icon: Layers3,
  },
] as const;

const total = allocation.reduce((value, holding) => value + holding.value, 0);
const percent = (part: number, whole: number) =>
  Math.round((part / whole) * 100);

const goals = [
  {
    name: "Higher education",
    year: "2032",
    target: 1_200_000,
    saved: 450_000,
    sip: 9_000,
    icon: GraduationCap,
  },
  {
    name: "Home down payment",
    year: "2029",
    target: 1_600_000,
    saved: 310_000,
    sip: 12_000,
    icon: House,
  },
  {
    name: "Retirement",
    year: "2045",
    target: 3_000_000,
    saved: 347_000,
    sip: 10_000,
    icon: MountainSnow,
  },
] as const;

function AtlasLabel({
  fund,
  className,
}: {
  fund: (typeof allocation)[number];
  className: string;
}) {
  return (
    <div className={"min-w-0 " + className}>
      <dt
        className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[.1em] lg:text-[.8rem]"
        style={{ color: fund.color }}
      >
        <span
          aria-hidden="true"
          className="size-2 shrink-0 rounded-full"
          style={{ background: fund.color }}
        />
        {fund.name} funds
      </dt>
      <dd className="workspace-number mt-1 font-semibold sm:text-lg">
        {currency.format(fund.value)}
      </dd>
      <dd className="mt-1 hidden text-xs leading-relaxed text-muted-foreground sm:block">
        {fund.examples}
      </dd>
    </div>
  );
}

function FundAtlas() {
  return (
    <figure
      id="manager-preview"
      tabIndex={-1}
      className="scroll-mt-2 border-y border-[#ded9ce] bg-[radial-gradient(ellipse_at_center,#fffcf4_18%,#f2f0e9_100%)] px-4 pb-6 pt-6 sm:px-9 sm:pb-9 lg:px-12"
    >
      <figcaption className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-center">
        <h2 className="text-sm font-semibold uppercase tracking-[.14em]">
          The Navika Fund Atlas
        </h2>
        <span className="rounded-full border border-[#e6ddcd] bg-[#f7eddd] px-2.5 py-0.5 text-xs font-medium text-[#694323]">
          Demo data
        </span>
      </figcaption>

      <div className="relative mx-auto mt-4 max-w-[70rem] lg:mt-3 lg:px-32">
        <div className="relative mx-auto aspect-[3/2] w-full max-w-[47rem]">
          <NavikaArtwork
            scene="fund-atlas"
            priority
            className="absolute inset-0"
          />
          <div className="absolute left-1/2 top-[47%] grid w-[27%] -translate-x-1/2 -translate-y-1/2 justify-items-center text-center">
            <span className="text-[clamp(.6rem,1.27vw,.92rem)] font-semibold leading-tight text-[#554e43]">
              Portfolio value
            </span>
            <strong className="workspace-number mt-0.5 whitespace-nowrap font-display text-[clamp(.85rem,2.55vw,2.3rem)] font-semibold leading-tight">
              {currency.format(total)}
            </strong>
          </div>
        </div>

        <dl className="mt-4 grid grid-cols-3 gap-2 rounded-md border border-[#e4ded3] bg-[#fffcf6]/85 p-2.5 sm:gap-4 sm:p-4 lg:static lg:mt-0 lg:block lg:rounded-none lg:border-0 lg:bg-transparent lg:p-0">
          <AtlasLabel
            fund={allocation[0]}
            className="lg:absolute lg:left-0 lg:top-[33%] lg:w-32 lg:pr-2"
          />
          <AtlasLabel
            fund={allocation[1]}
            className="lg:absolute lg:right-0 lg:top-[20%] lg:w-32 lg:pl-2"
          />
          <AtlasLabel
            fund={allocation[2]}
            className="lg:absolute lg:bottom-[19%] lg:right-0 lg:w-32 lg:pl-2"
          />
        </dl>
      </div>
    </figure>
  );
}

export default function HomePage() {
  return (
    <div className="navika-ink">
      <div className="mx-auto max-w-[90rem] px-0 pt-0 sm:px-5 sm:pt-5 lg:px-9 lg:pt-8">
        <div className="overflow-hidden border border-[#e6e0d4] bg-[#fbfaf5] text-foreground sm:rounded-t-sm">
          <section className="px-5 py-10 sm:px-10 sm:py-12 lg:grid lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] lg:items-center lg:gap-8 lg:px-16 lg:py-14">
            <div className="min-w-0">
              <h1 className="max-w-[17ch] font-display text-[clamp(2.6rem,5.3vw,5.35rem)] font-medium leading-[1.02] tracking-[-.035em]">
                One atlas for all your mutual funds.
              </h1>
              <p className="mt-4 max-w-[56ch] text-base leading-relaxed text-muted-foreground sm:text-lg">
                See how your portfolio is split across equity, debt, and hybrid
                funds. Track your SIPs and link them to the goals you’re working
                toward.
              </p>
              <div className="mt-6 flex flex-wrap items-center gap-3">
                <HomeAction />
                <a
                  href="#manager-preview"
                  className={buttonClassName({
                    variant: "outline",
                    size: "lg",
                    className: "bg-[#fffdf7] text-primary",
                  })}
                >
                  Explore the Fund Atlas{" "}
                  <ArrowDown className="size-4" aria-hidden="true" />
                </a>
              </div>
            </div>
            <NavikaArtwork
              scene="atlas-field-cards"
              className="hidden aspect-[2/1] w-full max-w-[29rem] justify-self-end lg:block"
            />
          </section>

          <FundAtlas />

          <section
            id="capabilities"
            aria-labelledby="allocation-title"
            className="px-5 py-10 sm:px-10 sm:py-14 lg:px-16"
          >
            <div className="navika-scroll-in text-center">
              <h2 id="allocation-title" className="workspace-title">
                See where every rupee sits
              </h2>
              <p className="mt-2 text-sm text-muted-foreground">
                Allocation across the three asset classes in this demo
                portfolio.
              </p>
            </div>
            <div className="mt-6 grid gap-3 md:grid-cols-3 lg:gap-5">
              {allocation.map(
                ({
                  name,
                  value,
                  examples,
                  description,
                  color,
                  tint,
                  icon: Icon,
                }) => {
                  const share = percent(value, total);
                  return (
                    <article
                      key={name}
                      className="navika-scroll-in min-w-0 rounded-lg border border-[#e4ded3] bg-white/80 p-4 sm:p-5"
                    >
                      <div className="flex items-center gap-3">
                        <span
                          className="grid size-9 shrink-0 place-items-center rounded-md"
                          style={{ background: tint, color }}
                        >
                          <Icon className="size-4" aria-hidden="true" />
                        </span>
                        <h3 className="text-sm font-semibold">
                          {name} <span aria-hidden="true">·</span> {share}%
                        </h3>
                      </div>
                      <p className="workspace-number mt-3 text-2xl font-semibold">
                        {currency.format(value)}
                      </p>
                      <div
                        aria-hidden="true"
                        className="mt-3 h-1.5 overflow-hidden rounded-full"
                        style={{ background: tint }}
                      >
                        <div
                          className="h-full rounded-full"
                          style={{ width: share + "%", background: color }}
                        />
                      </div>
                      <p className="mt-3 text-sm text-muted-foreground">
                        {description}
                      </p>
                      <p className="mt-2 text-xs font-medium" style={{ color }}>
                        {examples}
                      </p>
                    </article>
                  );
                },
              )}
            </div>
          </section>

          <section
            id="how-it-works"
            aria-labelledby="goals-title"
            className="border-t border-[#e6e0d4] px-5 py-10 sm:px-10 sm:py-14 lg:px-16"
          >
            <div className="navika-scroll-in text-center">
              <h2 id="goals-title" className="workspace-title">
                Connect your funds to your goals
              </h2>
              <p className="mt-2 text-sm text-muted-foreground">
                See how much you’ve set aside and what you plan to contribute
                each month.
              </p>
            </div>
            <div className="mt-6 grid gap-3 md:grid-cols-3 lg:gap-5">
              {goals.map(({ name, year, target, saved, sip, icon: Icon }) => {
                const progress = percent(saved, target);
                return (
                  <article
                    key={name}
                    className="navika-scroll-in min-w-0 rounded-lg border border-[#e4ded3] bg-white/80 p-4 sm:p-5"
                  >
                    <div className="flex items-center gap-2.5">
                      <Icon
                        className="size-4 shrink-0 text-primary"
                        aria-hidden="true"
                      />
                      <h3 className="text-sm font-semibold">{name}</h3>
                      <span className="ml-auto text-xs text-muted-foreground">
                        {year}
                      </span>
                    </div>
                    <p className="workspace-number mt-3 flex flex-wrap items-baseline justify-between gap-1 text-sm">
                      <strong>{currency.format(saved)}</strong>
                      <span className="text-xs text-muted-foreground">
                        of {currency.format(target)}
                      </span>
                    </p>
                    <div
                      aria-hidden="true"
                      className="mt-2 h-1.5 overflow-hidden rounded-full bg-secondary"
                    >
                      <div
                        className="h-full rounded-full bg-primary"
                        style={{ width: progress + "%" }}
                      />
                    </div>
                    <p className="workspace-number mt-3 flex flex-wrap justify-between gap-x-2 gap-y-1 text-xs text-muted-foreground">
                      <span>Monthly SIP {currency.format(sip)}</span>
                      <span className="font-semibold text-primary">
                        {progress}% funded
                      </span>
                    </p>
                  </article>
                );
              })}
            </div>
            <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
              <Link
                href="/goals"
                className={buttonClassName({
                  variant: "outline",
                  className: "bg-[#fffdf7]",
                })}
              >
                <Compass className="size-4" aria-hidden="true" /> Open goal
                planner
              </Link>
              <Link
                href="/dashboard?action=sips"
                className={buttonClassName({
                  variant: "ghost",
                  className: "text-primary",
                })}
              >
                Manage SIPs{" "}
                <ArrowUpRight className="size-4" aria-hidden="true" />
              </Link>
            </div>
            <p className="mt-4 text-center text-xs text-muted-foreground">
              Goal amounts and monthly contributions are illustrative.
            </p>
          </section>
        </div>
      </div>
      <ProductFooter />
    </div>
  );
}
