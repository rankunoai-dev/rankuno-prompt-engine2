/**
 * Figures behind the Visibility dashboard. Pure: each function re-arranges
 * counts the overview payload already carries; none computes a rate or a band.
 */
import type {
    VisibilityBrand,
    VisibilityCitationMix,
    VisibilityOverview,
    VisibilityPageType,
    VisibilitySentiment,
    VisibilitySource,
    VisibilityTopic,
} from "@/api/endpoints";
import type { Overlap } from "@/components/viz/sets";

export const NAMED = "named";
export const LINKED = "linked";

/**
 * Answers by whether they name the brand, link it, both or neither. The
 * payload gives answers naming it, answers linking it, and answers that link
 * it without naming it; the other regions follow by subtraction.
 */
export function namedAndLinked(headline: VisibilityOverview["headline"]): Overlap {
    const total = headline.visibility.total;
    const linkedOnly = Math.min(headline.cited_without_mention, headline.citations.hits);
    const both = Math.max(0, headline.citations.hits - linkedOnly);
    const namedOnly = Math.max(0, headline.visibility.hits - both);
    const combos = [
        { key: NAMED, sets: [NAMED], count: namedOnly },
        { key: `${NAMED}+${LINKED}`, sets: [NAMED, LINKED], count: both },
        { key: LINKED, sets: [LINKED], count: linkedOnly },
    ]
        .filter((c) => c.count > 0)
        .sort((a, b) => b.count - a.count);
    return {
        combos,
        none: Math.max(0, total - namedOnly - both - linkedOnly),
        total,
        perSet: { [NAMED]: namedOnly + both, [LINKED]: both + linkedOnly },
    };
}

export interface PairState {
    key: "present" | "rival" | "open";
    label: string;
    value: number;
}

/**
 * Every prompt and platform pair is in exactly one of three states, so the
 * three add up to the pairs in scope.
 */
export function pairStates(counters: NonNullable<VisibilityOverview["counters"]>): PairState[] {
    return [
        { key: "present", label: "You are present", value: counters.performing_prompts },
        { key: "rival", label: "A rival is, you are not", value: counters.prompt_opportunities },
        { key: "open", label: "Neither appears", value: counters.open_field_pairs },
    ];
}

/**
 * Every topic the payload names, once: the performing list and the
 * opportunity list overlap, and a topic is the same row in both.
 */
export function topicsOnce(view: VisibilityOverview): VisibilityTopic[] {
    const seen = new Map<string, VisibilityTopic>();
    for (const t of [...(view.performing_topics ?? []), ...(view.topic_opportunities ?? [])]) {
        if (!seen.has(t.topic)) seen.set(t.topic, t);
    }
    return [...seen.values()].sort(
        (a, b) => b.prompts - a.prompts || a.topic.localeCompare(b.topic),
    );
}

/** The most cited domains of one table, in the order the server ranked them. */
export function topSources(rows: VisibilitySource[] | undefined, limit = 10): VisibilitySource[] {
    return [...(rows ?? [])].sort((a, b) => b.answers - a.answers).slice(0, limit);
}

/**
 * Brands with a rate to plot, most named first, cut at `limit`: a long tail of
 * brands named in one answer each would bury the ones that matter.
 */
export function plottableBrands(
    rows: VisibilityBrand[] | undefined,
    limit = 25,
): VisibilityBrand[] {
    return (rows ?? [])
        .filter((b) => b.answers.total > 0 && b.answers.rate != null && b.mean_order > 0)
        .sort((a, b) => b.answers.hits - a.answers.hits || b.prompts - a.prompts)
        .slice(0, limit);
}

/** The server's value for a page whose address and title do not say what it is. */
export const UNCLASSIFIED = "unclassified";

export interface MixOwner {
    key: string;
    /** The column heading: the owner's name. */
    label: string;
    owner: VisibilityCitationMix["owner"];
    citations: number;
    pages: number;
}

export interface MixKind {
    key: string;
    label: string;
}

export interface MixGrid {
    /** Columns: all citations, the client, the most cited rivals, third parties. */
    owners: MixOwner[];
    /** Rows: every kind cited, most cited first, the unfiled last. */
    kinds: MixKind[];
    /** One owner's figures for one kind; undefined when it has no such citation. */
    cell: (owner: string, kind: string) => VisibilityPageType | undefined;
    /** The top of the colour scale: the highest share drawn, rounded up to a tenth. */
    top: number;
    /** Rivals left out of the grid; they are still in the table. */
    hiddenRivals: number;
}

const ownerKey = (row: VisibilityCitationMix, index: number) =>
    row.owner === "competitor" ? `competitor:${row.name}` : `${row.owner}:${index}`;

/**
 * The kinds of page cited as a grid of owners against kinds. The server ranks
 * rivals by citations, so cutting the list keeps the ones that matter; its
 * first row holds every citation, so its kinds are every kind there is.
 */
export function citationGrid(
    mix: VisibilityCitationMix[] | undefined,
    maxRivals = 5,
): MixGrid | null {
    const rows = mix ?? [];
    const all = rows.find((r) => r.owner === "all");
    if (!all || all.citations === 0) return null;
    const rivals = rows.filter((r) => r.owner === "competitor");
    const kept = new Set(rivals.slice(0, Math.max(0, maxRivals)));
    const drawn = rows.filter((r) => r.owner !== "competitor" || kept.has(r));
    const cells = new Map<string, VisibilityPageType>();
    const owners = drawn.map((row) => {
        const key = ownerKey(row, rows.indexOf(row));
        for (const type of row.types ?? []) cells.set(`${key}|${type.page_type}`, type);
        return {
            key,
            label: row.name,
            owner: row.owner,
            citations: row.citations,
            pages: row.pages,
        };
    });
    const kinds = (all.types ?? []).map((t) => ({ key: t.page_type, label: t.label }));
    const highest = Math.max(0, ...[...cells.values()].map((t) => t.share));
    return {
        owners,
        kinds,
        cell: (owner, kind) => cells.get(`${owner}|${kind}`),
        top: Math.min(1, Math.max(0.1, Math.ceil(highest * 10 - 1e-9) / 10)),
        hiddenRivals: rivals.length - kept.size,
    };
}

export interface MixRow {
    key: string;
    name: string;
    owner: VisibilityCitationMix["owner"];
    kind: string;
    label: string;
    citations: number;
    /** Of this owner's citations. */
    share: number;
    pages: number;
    examples: string[];
}

/** Every owner and kind, one row each, in the server's order: nothing is cut. */
export function citationRows(mix: VisibilityCitationMix[] | undefined): MixRow[] {
    return (mix ?? []).flatMap((row, index) =>
        (row.types ?? []).map((type) => ({
            key: `${ownerKey(row, index)}|${type.page_type}`,
            name: row.name,
            owner: row.owner,
            kind: type.page_type,
            label: type.label,
            citations: type.citations,
            share: type.share,
            pages: type.pages,
            examples: type.examples ?? [],
        })),
    );
}

/** The reader-facing name of each kind in the payload, by its stored value. */
export function kindLabels(mix: VisibilityCitationMix[] | undefined): Record<string, string> {
    const labels: Record<string, string> = {};
    for (const row of mix ?? []) {
        for (const type of row.types ?? []) labels[type.page_type] = type.label;
    }
    return labels;
}

export interface SentimentView {
    /** The brand first, then its most written-about rivals. Each has a scored sentence. */
    shown: VisibilitySentiment[];
    /** Rivals with scored sentences that are left to the table. */
    hiddenRivals: number;
    /** Scored sentences across every brand, the hidden ones included. */
    sentences: number;
}

/** Fewer scored sentences than this and one sentence moves the split visibly. */
export const THIN_SENTIMENT = 10;

/**
 * The brands whose scored sentences are drawn. The payload is already in the
 * order wanted (the brand, then rivals by sentences), so this only drops the
 * brands with nothing scored and counts the rivals it cuts.
 */
export function sentimentView(
    rows: VisibilitySentiment[] | undefined,
    maxRivals = 8,
): SentimentView {
    const scored = (rows ?? []).filter((r) => r.sentences > 0);
    const own = scored.filter((r) => r.owner === "client");
    const rivals = scored.filter((r) => r.owner !== "client");
    return {
        shown: [...own, ...rivals.slice(0, Math.max(0, maxRivals))],
        hiddenRivals: Math.max(0, rivals.length - Math.max(0, maxRivals)),
        sentences: scored.reduce((sum, r) => sum + r.sentences, 0),
    };
}

/** A share as a reader says it: a real but tiny share is never printed as 0%. */
export function shareText(share: number): string {
    if (share <= 0) return "0%";
    if (share < 0.005) return "<1%";
    return `${Math.round(share * 100)}%`;
}
