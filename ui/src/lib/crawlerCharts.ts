/**
 * Figures behind the Crawler logs dashboard. Pure, and built only from the
 * per-day and per-page aggregates the page already holds: no address and no
 * log line ever reaches the browser (ADR 0022), so none can reach a chart.
 */
import type { BotSummary, CrawlerLogView, FunnelPage } from "@/api/endpoints";
import type { Overlap } from "@/components/viz/sets";

export const PURPOSE_ORDER = ["index", "live_fetch", "training"] as const;
export const UNKNOWN_PURPOSE = "unknown";
export const OTHER_BOTS = "__other__";

type Day = NonNullable<CrawlerLogView["daily"]>[number];

export interface DailySplit {
    /** Series keys in display order. */
    keys: string[];
    points: { day: string; covered: boolean; values: Record<string, number> }[];
}

/** Fetches per day split by what the crawler is for. */
export function dailyByPurpose(daily: Day[], bots: BotSummary[]): DailySplit {
    const purpose = new Map(bots.map((b) => [b.bot, b.purpose]));
    const seen = new Set<string>();
    const points = daily.map((d) => {
        const values: Record<string, number> = {};
        for (const [bot, hits] of Object.entries(d.by_bot ?? {})) {
            const key = purpose.get(bot) ?? UNKNOWN_PURPOSE;
            values[key] = (values[key] ?? 0) + hits;
            if (hits > 0) seen.add(key);
        }
        return { day: d.day, covered: d.covered, values };
    });
    const known = PURPOSE_ORDER.filter((p) => seen.has(p));
    const extra = [...seen].filter((p) => !(PURPOSE_ORDER as readonly string[]).includes(p)).sort();
    return { keys: [...known, ...extra], points };
}

/**
 * Fetches per day split by crawler. The busiest `keep` crawlers of the window
 * keep their own series; the rest are one "other crawlers" series, so a quiet
 * crawler never borrows the colour of a busy one.
 */
export function dailyByBot(daily: Day[], bots: BotSummary[], keep = 6): DailySplit {
    const ranked = [...bots].sort((a, b) => b.hits - a.hits || a.bot.localeCompare(b.bot));
    const named = ranked.slice(0, keep).map((b) => b.bot);
    let other = false;
    const points = daily.map((d) => {
        const values: Record<string, number> = {};
        for (const [bot, hits] of Object.entries(d.by_bot ?? {})) {
            const key = named.includes(bot) ? bot : OTHER_BOTS;
            values[key] = (values[key] ?? 0) + hits;
            if (key === OTHER_BOTS && hits > 0) other = true;
        }
        return { day: d.day, covered: d.covered, values };
    });
    return { keys: other ? [...named, OTHER_BOTS] : named, points };
}

export interface PurposeTotal {
    purpose: string;
    hits: number;
    bots: number;
}

/** Fetches per purpose. A crawler has one purpose, so the parts add up. */
export function purposeTotals(bots: BotSummary[]): PurposeTotal[] {
    const totals = new Map<string, PurposeTotal>();
    for (const b of bots) {
        const row = totals.get(b.purpose) ?? { purpose: b.purpose, hits: 0, bots: 0 };
        row.hits += b.hits;
        row.bots += 1;
        totals.set(b.purpose, row);
    }
    const rank = (p: string) => {
        const i = (PURPOSE_ORDER as readonly string[]).indexOf(p);
        return i < 0 ? PURPOSE_ORDER.length : i;
    };
    return [...totals.values()]
        .filter((t) => t.hits > 0)
        .sort((a, b) => rank(a.purpose) - rank(b.purpose) || a.purpose.localeCompare(b.purpose));
}

const isCited = (page: FunnelPage) => page.match === "exact" || page.match === "near";

export interface PageFunnelCounts {
    /** Pages (not assets) a crawler requested in the window. */
    fetched: number;
    /** Of those, pages at least one fetch of which succeeded. */
    served: number;
    /** Of those, pages a platform then cited, exactly or as a variant. */
    cited: number;
    assets: number;
}

/** Three stages, each a subset of the one before, so the drops can be read. */
export function pageFunnel(pages: FunnelPage[]): PageFunnelCounts {
    const real = pages.filter((p) => !p.is_asset);
    const served = real.filter((p) => p.ok_fetches > 0);
    return {
        fetched: real.length,
        served: served.length,
        cited: served.filter(isCited).length,
        assets: pages.length - real.length,
    };
}

export const READ = "read";
export const CITED = "cited";

/**
 * Fetched pages by whether a platform read them, cited them, or both. Only
 * some platforms report what they read; `reported` is false when none did,
 * and then "not read" would be a claim nobody measured.
 */
export function readAndCited(pages: FunnelPage[]): { overlap: Overlap; reported: boolean } {
    const real = pages.filter((p) => !p.is_asset);
    let readOnly = 0;
    let both = 0;
    let citedOnly = 0;
    for (const p of real) {
        const read = (p.consulted ?? 0) > 0;
        const cited = isCited(p);
        if (read && cited) both += 1;
        else if (read) readOnly += 1;
        else if (cited) citedOnly += 1;
    }
    const combos = [
        { key: READ, sets: [READ], count: readOnly },
        { key: `${READ}+${CITED}`, sets: [READ, CITED], count: both },
        { key: CITED, sets: [CITED], count: citedOnly },
    ]
        .filter((c) => c.count > 0)
        .sort((a, b) => b.count - a.count);
    return {
        overlap: {
            combos,
            none: real.length - readOnly - both - citedOnly,
            total: real.length,
            perSet: { [READ]: readOnly + both, [CITED]: both + citedOnly },
        },
        reported: real.some((p) => p.consulted !== null && p.consulted !== undefined),
    };
}
