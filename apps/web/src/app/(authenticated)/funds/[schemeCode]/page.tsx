"use client";

import * as React from "react";
import { use } from "react";
import { FundProfile } from "@/components/funds/fund-profile";

export default function FundDetailPage({
  params,
}: {
  params: Promise<{ schemeCode: string }>;
}) {
  const schemeCode = Number(use(params).schemeCode);
  return (
    <div className="workspace-page">
      <FundProfile
        key={schemeCode}
        schemeCode={
          Number.isSafeInteger(schemeCode) && schemeCode > 0 ? schemeCode : NaN
        }
      />
    </div>
  );
}
