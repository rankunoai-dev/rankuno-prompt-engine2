/**
 * Brand performance over time, as the charts read it (ADR 0040). Pure: every
 * count comes from the server. A period nobody ran in stays `null` all the way
 * to the drawing, so the line breaks there; it is never turned into a zero.
 */
import type {
    BrandTrend,
    TrendBrand,
    TrendCell,
    TrendChange,
    TrendGrain,
    TrendPoint,
} from "@/api/endpoints";
import { num, pct } from "@/app/format";
import { ENGINE_SHORT } from "@/app/theme";
import { counted } from "./brandView";

export type BrandMetric = "named" | "share" | "order" | "favourable" | "critical" | "cited";

/** Rivals drawn until the reader picks their own. */
export const RIVALS_DRAWN = 4;
/** The palette has eight slots and the client's colour sits too near the first. */
export const MAX_RIVALS = 7;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LONG_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
];
const WEEK = /^(\d{4})-W(\d{2})$/;
const MONTH = /^(\d{4})-(\d{2})$/;
const DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

/** A day as written by the server (2026-12-14), read without a time zone. */
function dayOf(text: string | null | undefined): Date | null {
    const m = DAY.exec(text ?? "");
    if (!m) return null;
    const date = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
    return date.getUTCDate() === Number(m[3]) ? date : null;
}

/** The Monday and Sunday of an ISO week: week 1 is the one holding 4 January. */
export function weekBounds(key: string): [Date, Date] | null {
    const m = WEEK.exec(key);
    if (!m) return null;
    const week = Number(m[2]);
    const fourth = new Date(Date.UTC(Number(m[1]), 0, 4));
    const monday = new Date(fourth);
    monday.setUTCDate(4 - ((fourth.getUTCDay() + 6) % 7) + (week - 1) * 7);
    const sunday = new Date(monday);
    sunday.setUTCDate(monday.getUTCDate() + 6);
    return week >= 1 && week <= 53 ? [monday, sunday] : null;
}

const short = (d: Date) => `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
const full = (d: Date) => `${short(d)} ${d.getUTCFullYear()}`;

/** "14–20 Dec 2026", naming a month or a year twice only where it changes. */
export function spanText(first: Date, last: Date): string {
    if (first.getTime() === last.getTime()) return full(first);
    if (first.getUTCFullYear() !== last.getUTCFullYear()) return `${full(first)} – ${full(last)}`;
    if (first.getUTCMonth() !== last.getUTCMonth()) return `${short(first)} – ${full(last)}`;
    return `${first.getUTCDate()}–${full(last)}`;
}

/** The name of a period as the server names it: all, a month, a week, or two days. */
export function periodLabel(period: string): string {
    if (period === "all") return "All runs";
    const week = WEEK.exec(period);
    const bounds = week && weekBounds(period);
    if (week && bounds) return `Week ${Number(week[2])} · ${spanText(bounds[0], bounds[1])}`;
    const month = MONTH.exec(period);
    if (month && Number(month[2]) >= 1 && Number(month[2]) <= 12)
        return `${LONG_MONTHS[Number(month[2]) - 1]} ${month[1]}`;
    if (period.includes("..")) {
        const [from, to] = period.split("..").map(dayOf);
        if (from && to) return spanText(from, to);
        if (from) return `From ${full(from)}`;
        if (to) return `Up to ${full(to)}`;
    }
    return period;
}

/**
 * A point on the x axis: the Monday of its week, or its month. `year` adds
 * the year to a week, for a table or a file, where no axis carries it.
 */
export function pointLabel(
    point: Pick<TrendPoint, "key" | "start">,
    grain: TrendGrain,
    year = false,
): string {
    const start = dayOf(point.start);
    if (!start) return point.key;
    if (grain === "week") return year ? full(start) : short(start);
    return `${MONTHS[start.getUTCMonth()]} ${start.getUTCFullYear()}`;
}

/** What a point counts: "24 answers · 6 questions · 3 platforms", or that nobody ran. */
export function pointBasis(point: TrendPoint): string {
    if (!point.answers) return "no run";
    return [
        counted(point.answers, "answer"),
        counted(point.prompts, "question"),
        counted(point.engines.length, "platform"),
    ].join(" · ");
}

const platforms = (engines: string[]) => engines.map((e) => ENGINE_SHORT[e] ?? e).join(", ");

/** What differs from the period before: "2 questions added; Perplexity dropped". */
export function changeText(change: TrendChange): string {
    const parts: string[] = [];
    if (change.prompts_added) parts.push(`${counted(change.prompts_added, "question")} added`);
    if (change.prompts_removed)
        parts.push(`${counted(change.prompts_removed, "question")} dropped`);
    if (change.engines_added.length) parts.push(`${platforms(change.engines_added)} added`);
    if (change.engines_removed.length) parts.push(`${platforms(change.engines_removed)} dropped`);
    return parts.join("; ");
}

/** A few words to print beside the dashed line. */
export function changeLabel(change: TrendChange): string {
    const questions = change.prompts_added + change.prompts_removed > 0;
    const engines = change.engines_added.length + change.engines_removed.length > 0;
    if (questions && engines) return "Scope changed";
    return engines ? "Platforms changed" : "Questions changed";
}

/** Fewer than two periods hold an answer, so there is nothing to join with a line. */
export const hasTrend = (trend: BrandTrend): boolean =>
    trend.points.filter((p) => p.answers > 0).length > 1;

/**
 * The client, then the rivals to draw: the picked ones in the server's order
 * (most named first), or the first few when nothing is picked.
 */
export function drawnBrands(trend: BrandTrend, picked: string[] | null): TrendBrand[] {
    const client = trend.brands.filter((b) => b.owner === "client");
    const rivals = trend.brands.filter((b) => b.owner !== "client");
    const chosen =
        picked === null
            ? rivals.slice(0, RIVALS_DRAWN)
            : rivals.filter((b) => picked.includes(b.brand)).slice(0, MAX_RIVALS);
    return [...client, ...chosen];
}

/**
 * One figure of one period. `null` where there is nothing to say: nobody ran,
 * the brand was never placed, or no sentence about it was scored. None of
 * those is a zero.
 */
export function valueOf(cell: TrendCell | null | undefined, metric: BrandMetric): number | null {
    if (!cell) return null;
    switch (metric) {
        case "named":
            return cell.named.total ? cell.named.rate : null;
        case "share":
            return cell.share;
        case "order":
            return cell.order.mean;
        case "favourable":
            return cell.favourable.total ? cell.favourable.rate : null;
        case "critical":
            return cell.critical.total ? cell.critical.rate : null;
        case "cited":
            return cell.cited.total ? cell.cited.rate : null;
    }
}

/**
 * The same figure in words, for the table view. A period nobody ran in and a
 * brand never placed print a dash; unscored sentences say so. Never a zero.
 */
export function cellText(cell: TrendCell | null | undefined, metric: BrandMetric): string {
    if (!cell) return "—";
    if (metric === "share") return cell.share === null ? "—" : pct(cell.share, 1);
    if (metric === "order") return cell.order.mean === null ? "—" : cell.order.mean.toFixed(1);
    const rate = cell[metric];
    if (!rate.total) return metric === "favourable" || metric === "critical" ? "not scored" : "—";
    return `${pct(rate.rate)} (${num(rate.hits)} of ${num(rate.total)})`;
}

/** The 95% range of a rate, where the server sent one; a share and a place have none. */
export function rangeOf(
    cell: TrendCell | null | undefined,
    metric: BrandMetric,
): [number, number] | null {
    if (!cell || metric === "share" || metric === "order") return null;
    const rate = cell[metric];
    return rate.total && rate.low !== null && rate.high !== null ? [rate.low, rate.high] : null;
}

export interface TrendLine {
    key: string;
    label: string;
    owner: TrendBrand["owner"];
    values: (number | null)[];
    /** Set for the client only: one band reads, several hide the lines. */
    low?: (number | null)[];
    high?: (number | null)[];
}

/** One line per drawn brand; the client's rates carry their range. */
export function linesOf(brands: TrendBrand[], metric: BrandMetric): TrendLine[] {
    return brands.map((b) => {
        const line: TrendLine = {
            key: b.brand,
            label: b.brand,
            owner: b.owner,
            values: b.points.map((cell) => valueOf(cell, metric)),
        };
        if (b.owner !== "client") return line;
        const ranges = b.points.map((cell) => rangeOf(cell, metric));
        if (!ranges.some(Boolean)) return line;
        return {
            ...line,
            low: ranges.map((r) => r?.[0] ?? null),
            high: ranges.map((r) => r?.[1] ?? null),
        };
    });
}

/**
 * Brands with a point whose favourable share rests on fewer than `min` scored
 * sentences: one sentence moves such a point by a tenth or more.
 */
export function thinlyScored(brands: TrendBrand[], min: number): string[] {
    return brands
        .filter((b) =>
            b.points.some((c) => !!c && c.favourable.total > 0 && c.favourable.total < min),
        )
        .map((b) => b.brand);
}

/** Whether any drawn brand has a value to draw for this figure. */
export const anyValue = (lines: TrendLine[]): boolean =>
    lines.some((line) => line.values.some((v) => v !== null));
