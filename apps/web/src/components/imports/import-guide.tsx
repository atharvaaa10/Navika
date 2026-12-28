import * as React from "react";
import { ChevronDown, FileSpreadsheet } from "lucide-react";

import { buttonClassName } from "@/components/ui/button";

const columns = [
  { name: "txn_date", requirement: "Required", example: "2025-01-10", guidance: "Use the transaction date from your fund statement. Use an Excel date or YYYY-MM-DD. The date must be from 1990-01-01 through today in India." },
  { name: "scheme_code", requirement: "Code or ISIN", example: "118955", guidance: "Enter the positive AMFI scheme code for the exact plan and option on your statement. If you also enter an ISIN, both must identify the same scheme." },
  { name: "isin", requirement: "Code or ISIN", example: "INF789F01XA0", guidance: "Enter the 12-character Indian ISIN beginning with IN. Letter case is ignored. Leave this blank when you provide the scheme code alone." },
  { name: "txn_type", requirement: "Required", example: "buy", guidance: "Use buy, sell, or dividend_reinvest. BUY and Buy are accepted. Purchase and redemption are also recognized." },
  { name: "units", requirement: "Any two of three", example: "2.5000", guidance: "Enter the number of units as a positive value with up to four decimal places." },
  { name: "nav", requirement: "Any two of three", example: "2040.00", guidance: "Enter the per-unit NAV from the transaction statement in INR, with up to eight decimal places." },
  { name: "amount", requirement: "Any two of three", example: "5100.00", guidance: "Enter the transaction amount in INR, with up to two decimal places. Use a positive amount for a sale and set the type to sell." },
  { name: "notes", requirement: "Optional", example: "Demo partial redemption", guidance: "Add a plain-text note of up to 200 characters." },
  { name: "fund_name", requirement: "Optional", example: "HDFC Flexi Cap Fund", guidance: "Use this as a reference. Navika matches funds by scheme code or ISIN. Check the matched fund in the preview even if the name you entered looks correct." },
] as const;

// Representative rows from the downloadable workbook, in the same column order.
const sampleRows = [
  ["2025-01-10", "118955", "", "buy", "", "2000.00", "10000.00", "Demo purchase. Derive units.", "HDFC Flexi Cap Fund"],
  ["2025-01-24", "119091", "", "buy", "4.0000", "", "16000.00", "Demo purchase. Derive NAV.", "HDFC Liquid Fund"],
  ["2025-02-17", "", "INF789F01XA0", "buy", "20.0000", "130.00", "", "Demo purchase. Match fund by ISIN.", "UTI Nifty 50 Index Fund"],
  ["2025-03-10", "118955", "", "sell", "1.5000", "2100.00", "", "Demo partial redemption.", "HDFC Flexi Cap Fund"],
] as const;

export function ImportGuide() {
  return (
    <section aria-labelledby="excel-guide-title" className="min-w-0 overflow-hidden rounded-xl border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-3 bg-primary/5 px-4 py-3">
        <div>
          <h3 id="excel-guide-title" className="text-sm font-semibold text-foreground">How to fill your Excel file</h3>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Put the column names in row 1 of the <strong>Transactions</strong> sheet. Enter one transaction per row.
          </p>
        </div>
        <a
          className={buttonClassName({ variant: "outline", size: "sm" })}
          href="/imports/navika-import-sample.xlsx"
          download="Navika-Import-Sample.xlsx"
        >
          <FileSpreadsheet aria-hidden="true" className="h-4 w-4" />
          Download filled sample (.xlsx)
        </a>
      </div>

      <div className="space-y-2 px-4 py-3">
        <p id="excel-guide-sample-note" className="text-xs text-muted-foreground">
          Try these fictional trades in an empty test portfolio. A dash means leave the Excel cell empty. Fill any two of <strong>units</strong>, <strong>nav</strong>, and <strong>amount</strong> and Navika calculates the third.
        </p>
        <p className="text-xs text-muted-foreground sm:hidden">Scroll the example sideways to see every column.</p>
        <div
          role="region"
          aria-label="Excel sample rows"
          tabIndex={0}
          className="overflow-x-auto rounded-lg border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <table aria-describedby="excel-guide-sample-note" className="w-full text-left text-xs">
            <caption className="sr-only">Sample Transactions worksheet</caption>
            <thead className="border-b bg-primary/10 text-foreground">
              <tr>
                {columns.map(({ name }) => (
                  <th key={name} scope="col" className="whitespace-nowrap px-2.5 py-2 font-mono font-semibold">{name}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {sampleRows.map((row) => (
                <tr key={row[0]} className="even:bg-muted/30">
                  {row.map((value, index) => (
                    <td
                      key={columns[index]?.name}
                      className={`px-2.5 py-2 ${index < 7 ? "whitespace-nowrap font-mono tabular-nums" : "min-w-32"} ${index >= 4 && index <= 6 ? "text-right" : ""}`}
                    >
                      {value || <><span aria-hidden="true" className="text-muted-foreground">—</span><span className="sr-only">Leave blank</span></>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <details className="group border-t">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-b-xl px-4 py-3 text-sm font-medium hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
          Column guide and common mistakes
          <ChevronDown aria-hidden="true" className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180 motion-reduce:transition-none" />
        </summary>
        <div className="space-y-3 px-4 pb-4">
          <dl className="grid gap-x-5 gap-y-2.5 sm:grid-cols-2">
            {columns.map((column) => (
              <div key={column.name} className="space-y-1 border-b pb-2.5">
                <dt className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <code className="text-xs font-semibold text-foreground">{column.name}</code>
                  <span className="text-xs text-muted-foreground">{column.requirement}</span>
                </dt>
                <dd className="text-xs leading-relaxed text-muted-foreground">
                  {column.guidance} Example <code className="break-words text-foreground">{column.example}</code>.
                </dd>
              </div>
            ))}
          </dl>
          <ul className="list-disc space-y-1 rounded-lg bg-muted/40 py-3 pl-8 pr-3 text-xs leading-relaxed text-muted-foreground">
            <li>Copy the headers from the template. <code>TXN DATE</code> is accepted as <code>txn_date</code>. A different label such as <code>transaction_date</code> is not recognized.</li>
            <li>Use values from your statement and paste formula results as values. If you fill all three numeric cells, the amount needs to agree with units × NAV within the import tolerance.</li>
            <li>Select <strong>Analyze &amp; Preview</strong> to see matched schemes, row errors, and duplicates before anything is recorded in your ledger.</li>
          </ul>
        </div>
      </details>
    </section>
  );
}
