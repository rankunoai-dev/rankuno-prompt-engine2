/**
 * Words and small arrangements for the Brand performance tab (ADR 0039). Pure:
 * every count comes from the server, nothing here computes a rate or a range.
 */
import type { BrandRow, BrandTally, BrandTopic, QuestionRow, SourceRow } from "@/api/endpoints";

export type Outcome = QuestionRow["outcome"];
export type OutcomeGroup = "behind" | "level" | "ahead" | "open";

/** How a question's standing is said. Colours are AntD tag presets. */
export const OUTCOME: Record<Outcome, { label: string; color: string; group: OutcomeGroup }> = {
    missing: { label: "Rivals only", color: "red", group: "behind" },
    weak: { label: "Rival ahead", color: "orange", group: "behind" },
    shared: { label: "Level", color: "gold", group: "level" },
    strong: { label: "You are ahead", color: "green", group: "ahead" },
    unique: { label: "Only you", color: "green", group: "ahead" },
    open: { label: "No brand named", color: "default", group: "open" },
};

export const GROUP_LABEL: Record<OutcomeGroup, string> = {
    behind: "A rival is ahead",
    level: "Level",
    ahead: "You are ahead",
    open: "No brand named",
};

/**
 * Questions by standing, from the server's own counts: those cover every
 * question, where the rows on screen may be only the first of them.
 */
export function countGroups(outcomes: Record<string, number>): Record<OutcomeGroup, number> {
    const counts: Record<OutcomeGroup, number> = { behind: 0, level: 0, ahead: 0, open: 0 };
    for (const [outcome, n] of Object.entries(outcomes)) {
        const group = OUTCOME[outcome as Outcome]?.group;
        if (group) counts[group] += n;
    }
    return counts;
}

/** "1 answer", "296 answers": a count with its noun, so one of something reads right. */
export const counted = (n: number, noun: string): string =>
    `${n.toLocaleString("en-US")} ${noun}${n === 1 ? "" : "s"}`;

/** Fewer scored sentences than this and one sentence moves the share visibly. */
export const THIN_SENTENCES = 10;

/** A naming order as a reader says it; a dash when the brand was never placed. */
export const orderText = (mean: number | null | undefined): string =>
    mean === null || mean === undefined ? "—" : mean.toFixed(1);

/** "Coupa · 4 answers · named 1.5" for a tooltip. */
export function tallyTitle(t: BrandTally, of: number): string {
    const mood = t.scored > 0 ? ` · ${t.positive} of ${t.scored} sentences favourable` : "";
    return `${t.brand}: named in ${t.answers} of ${of} answers · average place ${orderText(t.order)}${mood}`;
}

export interface ScoredView {
    /** The client, then the rivals with the most scored sentences. */
    shown: BrandRow[];
    /** Rivals that are named and have no scored sentence. */
    notScored: string[];
    hidden: number;
}

/**
 * Which brands a sentiment chart can draw. A brand nobody has scored is named
 * in words beside the chart; drawing it would show an empty bar that reads as
 * "nothing good said".
 */
export function scoredBrands(brands: BrandRow[], maxRivals = 8): ScoredView {
    const scored = brands.filter((b) => b.sentiment.favourable.total > 0);
    const own = scored.filter((b) => b.owner === "client");
    const rivals = scored
        .filter((b) => b.owner !== "client")
        .sort((a, b) => b.sentiment.favourable.total - a.sentiment.favourable.total);
    return {
        shown: [...own, ...rivals.slice(0, maxRivals)],
        notScored: brands
            .filter((b) => b.sentiment.favourable.total === 0 && b.named.hits > 0)
            .map((b) => b.brand),
        hidden: Math.max(0, rivals.length - maxRivals),
    };
}

/** Every intent the topics hold, the most common first. */
export function intentsOf(topics: BrandTopic[]): { key: string; label: string; prompts: number }[] {
    const counts = new Map<string, number>();
    for (const t of topics) {
        for (const [intent, n] of Object.entries(t.intents)) {
            counts.set(intent, (counts.get(intent) ?? 0) + n);
        }
    }
    return [...counts.entries()]
        .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
        .map(([key, prompts]) => ({ key, label: words(key), prompts }));
}

/** "COMMERCIAL" as "Commercial". */
export function words(value: string): string {
    const text = value.toLowerCase().replace(/_/g, " ");
    return text.charAt(0).toUpperCase() + text.slice(1);
}

const LINK_KIND: Record<string, string> = {
    "google.com/maps": "Google Maps",
    "google.com/search": "Google search results",
    "google.com/searchviewer": "Google's source viewer",
    "google.com/goto": "Google redirects",
    "google.com/url": "Google redirects",
    "bing.com/search": "Bing search results",
    "bing.com/maps": "Bing Maps",
    "bing.com/ck": "Bing redirects",
};

/** "google.com/maps" as "Google Maps". */
export const linkKind = (key: string): string => LINK_KIND[key] ?? key;

/** Whose site a source is, in the page's words. */
export function ownerWord(row: Pick<SourceRow, "owner" | "owner_brand">): string {
    if (row.owner === "client") return "Yours";
    if (row.owner === "competitor") return row.owner_brand || "A rival";
    return row.owner === "platform" ? "Search engine" : "Third party";
}
