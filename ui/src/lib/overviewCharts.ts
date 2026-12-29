/**
 * Figures behind the Overview dashboard. Pure: every function turns a payload
 * the page already holds into rows for a chart, and counts, never averages.
 */
import type { ConsolidatedPosition, Insights, PositionsView, PromptResult } from "@/api/endpoints";

export type PresenceMeasure = "cited" | "named";

export interface Membership {
    /** One entry per prompt: the platforms where the brand is present. */
    memberships: string[][];
    /** Where the verdicts came from. */
    source: "consolidation" | "latest_crawl" | "none";
    prompts: number;
}

/**
 * For each prompt, the platforms that cite (or name) the brand. A consolidated
 * verdict is used when one exists; before the first consolidation the latest
 * crawl stands in. Both read "present" as at least half the answers, the same
 * majority rule the Battleground uses.
 */
export function platformMembership(
    positions: ConsolidatedPosition[] | undefined,
    results: PromptResult[] | undefined,
    engines: readonly string[],
    measure: PresenceMeasure,
): Membership {
    const byPrompt = new Map<string, string[]>();
    const answered = (p: ConsolidatedPosition) => p.samples - p.failed_samples > 0;
    const usable = (positions ?? []).filter((p) => engines.includes(p.engine) && answered(p));
    if (usable.length) {
        for (const p of usable) {
            const list = byPrompt.get(p.prompt_id) ?? [];
            if (measure === "cited" ? p.cited : p.mentioned) list.push(p.engine);
            byPrompt.set(p.prompt_id, list);
        }
        return {
            memberships: [...byPrompt.values()],
            source: "consolidation",
            prompts: byPrompt.size,
        };
    }
    for (const r of results ?? []) {
        const present: string[] = [];
        let sampled = false;
        for (const engine of engines) {
            const snap = r.snapshots[engine as keyof typeof r.snapshots];
            if (!snap || snap.samples - snap.failed_samples <= 0) continue;
            sampled = true;
            const hit = measure === "cited" ? snap.client_cited : (snap.mention_rate ?? 0) >= 0.5;
            if (hit) present.push(engine);
        }
        if (sampled) byPrompt.set(r.prompt.prompt_id, present);
    }
    return {
        memberships: [...byPrompt.values()],
        source: byPrompt.size ? "latest_crawl" : "none",
        prompts: byPrompt.size,
    };
}

export const SOURCE_CLASSES = [
    "client",
    "competitor",
    "publisher",
    "reference",
    "forum",
    "aggregator",
    "marketplace",
    "docs",
] as const;

export const SOURCE_CLASS_LABEL: Record<string, string> = {
    client: "Your site",
    competitor: "Rivals",
    publisher: "Publishers",
    reference: "Reference",
    forum: "Forums",
    aggregator: "Aggregators",
    marketplace: "Marketplaces",
    docs: "Documentation",
};

/** Citations per platform, split by the kind of site that was cited. */
export function sourceMix(
    trust: Insights["trust_profile"],
    engines: readonly string[],
): { engine: string; values: Record<string, number>; total: number }[] {
    return engines
        .map((engine) => {
            const values: Record<string, number> = {};
            for (const t of trust) {
                if (t.engine !== engine) continue;
                values[t.domain_class] = (values[t.domain_class] ?? 0) + t.citations;
            }
            const total = Object.values(values).reduce((a, b) => a + b, 0);
            return { engine, values, total };
        })
        .filter((row) => row.total > 0);
}

/** Source classes that appear at least once, in the fixed display order. */
export function sourceClassesUsed(rows: { values: Record<string, number> }[]): string[] {
    const known = SOURCE_CLASSES.filter((c) => rows.some((r) => (r.values[c] ?? 0) > 0));
    const extra = [
        ...new Set(
            rows.flatMap((r) => Object.keys(r.values).filter((k) => (r.values[k] ?? 0) > 0)),
        ),
    ].filter((c) => !(SOURCE_CLASSES as readonly string[]).includes(c));
    return [...known, ...extra.sort()];
}

export type ChangeTone = "gain" | "loss" | "watch";

/** The same reading of each move as the "What changed" list on the page. */
export const CHANGE_KINDS: readonly { kind: string; label: string; tone: ChangeTone }[] = [
    { kind: "flip_up", label: "Now cited", tone: "gain" },
    { kind: "rank_up", label: "Rank up", tone: "gain" },
    { kind: "flip_down", label: "No longer cited", tone: "loss" },
    { kind: "rank_down", label: "Rank down", tone: "loss" },
    { kind: "lost_platform", label: "Lost platform", tone: "loss" },
    { kind: "new_competitor", label: "New competitor", tone: "watch" },
];

export interface ChangeCount {
    kind: string;
    label: string;
    tone: ChangeTone;
    count: number;
}

/** How many moves of each kind happened between the last two windows. */
export function changeCounts(changes: Insights["changes"]): ChangeCount[] {
    return CHANGE_KINDS.map((k) => ({
        ...k,
        count: changes.filter((c) => c.kind === k.kind).length,
    })).filter((k) => k.count > 0);
}

export interface WindowSeries {
    /** One label per consolidation, oldest first. */
    labels: string[];
    ids: string[];
    /** Per platform, the pooled cited rate of each window; null when unanswered. */
    cited: Record<string, (number | null)[]>;
    /** Answered samples behind each window, all platforms together. */
    answers: number[];
}

/**
 * The cited rate per platform across consolidations. Each point pools the
 * answers of its window (cited answers over answered ones); it is not a mean
 * of per-prompt rates, so a prompt with more answers weighs more.
 */
export function windowSeries(
    views: PositionsView[],
    engines: readonly string[],
    label: (iso: string) => string,
): WindowSeries {
    const sorted = views
        .filter((v) => v.consolidation)
        .sort((a, b) =>
            a.consolidation!.consolidated_at.localeCompare(b.consolidation!.consolidated_at),
        );
    const out: WindowSeries = {
        labels: [],
        ids: [],
        cited: Object.fromEntries(engines.map((e) => [e, []])),
        answers: [],
    };
    for (const v of sorted) {
        out.labels.push(label(v.consolidation!.consolidated_at));
        out.ids.push(v.consolidation!.id);
        let answers = 0;
        for (const e of engines) {
            const mine = v.positions.filter((p) => p.engine === e);
            const ok = mine.reduce((s, p) => s + Math.max(0, p.samples - p.failed_samples), 0);
            const cited = mine.reduce((s, p) => s + p.cited_samples, 0);
            answers += ok;
            out.cited[e]!.push(ok > 0 ? cited / ok : null);
        }
        out.answers.push(answers);
    }
    return out;
}
