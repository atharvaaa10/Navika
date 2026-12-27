import * as React from "react";
import Image from "next/image";
import { cn } from "@/lib/utils";

const artwork = {
  harbor: "/navika/harbor.webp",
  "fund-atlas": "/navika/fund-atlas.webp",
  "atlas-field-cards": "/navika/atlas-field-cards.webp",
  beacon: "/navika/beacon.webp",
  logbook: "/navika/logbook.webp",
  "sip-calendar": "/navika/sip-calendar.webp",
  "portfolio-allocation": "/navika/portfolio-allocation.webp",
  gauge: "/navika/tide-gauge.svg",
  chart: "/navika/chart-table.svg",
  signal: "/navika/signal-station.svg",
  archive: "/navika/archive.webp",
  breakwater: "/navika/breakwater.webp",
} as const;

export function NavikaArtwork({
  scene,
  className,
  imageClassName,
  priority = false,
}: {
  scene: keyof typeof artwork;
  className?: string;
  imageClassName?: string;
  priority?: boolean;
}) {
  return (
    <span
      aria-hidden="true"
      className={cn("pointer-events-none relative block", className)}
    >
      <Image
        src={artwork[scene]}
        alt=""
        fill
        sizes={
          scene === "fund-atlas"
            ? "(min-width: 1024px) 752px, 100vw"
            : scene === "harbor"
              ? "(min-width: 1024px) 60vw, 100vw"
              : "(min-width: 640px) 240px, 160px"
        }
        className={cn(
          scene === "harbor" ? "object-cover" : "object-contain",
          imageClassName,
        )}
        priority={priority}
        unoptimized
      />
    </span>
  );
}
