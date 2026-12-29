/**
 * Figures behind the Visibility dashboard. Pure: each function re-arranges
 * counts the overview payload already carries; none computes a rate or a band.
 */
import type {
    VisibilityBrand,
    VisibilityOverview,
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
