/**
 * Figures behind the Costs dashboard. Pure: each function re-arranges the
 * cost report the page already loads, and every total stays the ledger's own.
 */
import type { DayCost, VendorCost } from "@/api/endpoints";

/** A fixed slot per vendor, so a vendor keeps its colour whatever the filter. */
export const VENDOR_ORDER: readonly string[] = [
    "openai",
    "perplexity",
    "gemini",
    "serpapi",
    "semrush",
    "anthropic",
    "openrouter",
    "apish",
];

export const OTHER_VENDORS = "__other__";

/** Vendors in their fixed order; one the table does not know sorts last by name. */
export function orderVendors(vendors: readonly string[]): string[] {
    const rank = (v: string) => {
        const i = VENDOR_ORDER.indexOf(v);
        return i < 0 ? VENDOR_ORDER.length : i;
    };
    return [...vendors].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

/**
 * The vendors that get a series of their own: the `keep` with the largest
 * actual spend. The rest are drawn together as "other vendors", which keeps a
 * donut readable and never hides money: the parts still add to the total.
 */
export function namedVendors(vendors: VendorCost[], keep = 5): string[] {
    const spent = vendors.filter((v) => v.actual_usd > 0);
    const top = [...spent]
        .sort((a, b) => b.actual_usd - a.actual_usd || a.vendor.localeCompare(b.vendor))
        .slice(0, keep)
        .map((v) => v.vendor);
    return orderVendors(top);
}

export interface VendorShare {
    key: string;
    actual: number;
    calls: number;
}

/** Actual spend per named vendor, the remainder folded into one last part. */
export function vendorShares(vendors: VendorCost[], keep = 5): VendorShare[] {
    const named = namedVendors(vendors, keep);
    const rows: VendorShare[] = named.map((key) => {
        const v = vendors.find((x) => x.vendor === key)!;
        return { key, actual: v.actual_usd, calls: v.calls };
    });
    const rest = vendors.filter((v) => !named.includes(v.vendor) && v.actual_usd > 0);
    if (rest.length) {
        rows.push({
            key: OTHER_VENDORS,
            actual: rest.reduce((sum, v) => sum + v.actual_usd, 0),
            calls: rest.reduce((sum, v) => sum + v.calls, 0),
        });
    }
    return rows;
}

export interface SpendDay {
    day: string;
    calls: number;
    failed: number;
    actual: number;
    values: Record<string, number>;
}

const DAY_MS = 86_400_000;

/**
 * Spend per UTC day from the first day with a call to the last. A day between
 * them with no call is a true zero (the ledger records every call), so it is
 * drawn as an empty column and not skipped.
 */
export function dailySpend(daily: DayCost[], named: readonly string[]): SpendDay[] {
    if (!daily.length) return [];
    const byDay = new Map(daily.map((d) => [d.day, d]));
    const days = [...byDay.keys()].sort();
    const first = Date.parse(`${days[0]}T00:00:00Z`);
    const last = Date.parse(`${days[days.length - 1]}T00:00:00Z`);
    const out: SpendDay[] = [];
    for (let t = first; t <= last; t += DAY_MS) {
        const day = new Date(t).toISOString().slice(0, 10);
        const row = byDay.get(day);
        const values: Record<string, number> = {};
        for (const [vendor, usd] of Object.entries(row?.by_vendor ?? {})) {
            const key = named.includes(vendor) ? vendor : OTHER_VENDORS;
            values[key] = (values[key] ?? 0) + usd;
        }
        out.push({
            day,
            calls: row?.calls ?? 0,
            failed: row?.failed ?? 0,
            actual: row?.actual_usd ?? 0,
            values,
        });
    }
    return out;
}

/** Vendors that were called at all, with what became of their calls. */
export function callOutcomes(vendors: VendorCost[]): VendorCost[] {
    const called = vendors.filter((v) => v.calls > 0);
    const order = orderVendors(called.map((v) => v.vendor));
    return order.map((key) => called.find((v) => v.vendor === key)!);
}
