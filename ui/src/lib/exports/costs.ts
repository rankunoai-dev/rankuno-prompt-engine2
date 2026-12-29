/** The cost ledger as a file. Always internal, never in a client's colours. */
import type { CostReport } from "@/api/endpoints";
import { figures, table, type ExportBlock } from "./doc";

export function costFigures(report: CostReport): ExportBlock[] {
    return [
        ...figures("Totals", [
            { label: "Vendor calls", value: report.calls },
            {
                label: "Estimated",
                value: report.total_estimated_usd,
                kind: "usd",
                decimals: 4,
                note: "What was set aside before the calls",
            },
            {
                label: "Actual",
                value: report.total_actual_usd,
                kind: "usd",
                decimals: 4,
                note: "The vendor's own figure where it gives one, else list prices, else the estimate",
            },
        ]),
        table("Calls by source", Object.entries(report.by_source), [
            { title: "Source", value: ([name]) => name },
            { title: "Calls", kind: "number", value: ([, calls]) => calls },
        ]),
    ];
}

export const vendorBlocks = (report: CostReport): ExportBlock[] => [
    table("Per vendor", report.vendors, [
        { title: "Vendor", value: (v) => v.vendor },
        { title: "Calls", kind: "number", value: (v) => v.calls },
        { title: "Answered", kind: "number", value: (v) => v.ok },
        { title: "Errors", kind: "number", value: (v) => v.errors },
        {
            title: "Refused",
            kind: "number",
            note: "Stopped here before sending; cost nothing",
            value: (v) => v.refused,
        },
        { title: "Estimated", kind: "usd", decimals: 4, value: (v) => v.estimated_usd },
        { title: "Actual", kind: "usd", decimals: 4, value: (v) => v.actual_usd },
        {
            title: "Mean per answered call",
            kind: "usd",
            decimals: 5,
            value: (v) => (v.ok ? v.mean_actual_per_ok_call : null),
        },
        { title: "Tokens in", kind: "number", value: (v) => v.input_tokens, dataOnly: true },
        { title: "Tokens out", kind: "number", value: (v) => v.output_tokens, dataOnly: true },
        { title: "Searches", kind: "number", value: (v) => v.search_calls, dataOnly: true },
        { title: "Units", kind: "number", value: (v) => v.units, dataOnly: true },
        {
            title: "Calls priced by the vendor",
            kind: "number",
            value: (v) => v.calls_with_vendor_cost,
            dataOnly: true,
        },
        {
            title: "Calls priced from a list",
            kind: "number",
            value: (v) => v.calls_with_modelled_cost,
            dataOnly: true,
        },
        {
            title: "Median wait, ms",
            kind: "number",
            value: (v) => v.latency_p50_ms,
            dataOnly: true,
        },
        {
            title: "95th percentile wait, ms",
            kind: "number",
            value: (v) => v.latency_p95_ms,
            dataOnly: true,
        },
    ]),
];

export const priceBlocks = (report: CostReport): ExportBlock[] => [
    table(
        "Proposed cost settings",
        report.recommendations,
        [
            { title: "Setting", value: (c) => c.setting.toUpperCase() },
            { title: "Vendor", value: (c) => c.vendor },
            { title: "Unit", value: (c) => c.unit },
            { title: "Current", kind: "usd", decimals: 7, value: (c) => c.current },
            { title: "Observed mean", kind: "usd", decimals: 7, value: (c) => c.observed_mean },
            { title: "Suggested", kind: "usd", decimals: 7, value: (c) => c.suggested },
            { title: "Answered calls behind it", kind: "number", value: (c) => c.basis_calls },
            { title: "Priced from", value: (c) => c.basis },
        ],
        { basis: "The suggested price is the observed mean plus 15%." },
    ),
];

export function runCostBlocks(report: CostReport): ExportBlock[] {
    const vendors = [...new Set(report.runs.flatMap((r) => Object.keys(r.by_vendor)))].sort();
    return [
        table("Spend per run", report.runs, [
            { title: "Run", value: (r) => r.run_id },
            { title: "Calls", kind: "number", value: (r) => r.calls },
            { title: "Estimated", kind: "usd", decimals: 4, value: (r) => r.estimated_usd },
            { title: "Actual", kind: "usd", decimals: 4, value: (r) => r.actual_usd },
            // Up to 80 columns fit; there are fewer vendors than that by far.
            ...vendors.slice(0, 40).map((name) => ({
                title: `${name}, actual`,
                kind: "usd" as const,
                decimals: 4,
                dataOnly: true,
                value: (r: CostReport["runs"][number]) => r.by_vendor[name] ?? null,
            })),
        ]),
    ];
}
