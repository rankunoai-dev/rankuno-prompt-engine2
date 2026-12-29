/**
 * Figures behind the Prompts dashboard. Pure: the prompt rows the table
 * already shows and the sampling view, counted. No rate or band is computed
 * here; a stability band is the one stored with the pair (ADR 0025).
 */
import type { SamplingDecision, SamplingSummary } from "@/api/endpoints";
import type { PromptRowView, PromptVerdict } from "./promptView";

export const VERDICTS: readonly PromptVerdict[] = ["linked", "mentioned", "absent", "unsampled"];

/** Prompts per verdict, in the fixed reading order. */
export function verdictCounts(rows: PromptRowView[]): { verdict: PromptVerdict; count: number }[] {
    return VERDICTS.map((verdict) => ({
        verdict,
        count: rows.filter((r) => r.verdict === verdict).length,
    }));
}

export const UNCLASSIFIED = "__none__";

export interface GridCell {
    prompts: number;
    /** Prompts with at least one answered platform. */
    sampled: number;
    /** Of those, prompts linked on at least one platform. */
    linked: number;
}

export interface IntentStageGrid {
    intents: string[];
    stages: string[];
    cell: (intent: string, stage: string) => GridCell;
}

const byCount = (counts: Map<string, number>) =>
    [...counts.entries()]
        .sort((a, b) => {
            if (a[0] === UNCLASSIFIED) return 1;
            if (b[0] === UNCLASSIFIED) return -1;
            return b[1] - a[1] || a[0].localeCompare(b[0]);
        })
        .map(([key]) => key);

/** Prompts by search intent and decision stage; unclassified ones keep a row. */
export function intentStageGrid(rows: PromptRowView[]): IntentStageGrid {
    const cells = new Map<string, GridCell>();
    const intents = new Map<string, number>();
    const stages = new Map<string, number>();
    for (const r of rows) {
        const intent = r.intent ?? UNCLASSIFIED;
        const stage = r.stage ?? UNCLASSIFIED;
        intents.set(intent, (intents.get(intent) ?? 0) + 1);
        stages.set(stage, (stages.get(stage) ?? 0) + 1);
        const key = `${intent}|${stage}`;
        const cell = cells.get(key) ?? { prompts: 0, sampled: 0, linked: 0 };
        cell.prompts += 1;
        if (r.verdict !== "unsampled") cell.sampled += 1;
        if (r.verdict === "linked") cell.linked += 1;
        cells.set(key, cell);
    }
    return {
        intents: byCount(intents),
        stages: byCount(stages),
        cell: (intent, stage) =>
            cells.get(`${intent}|${stage}`) ?? { prompts: 0, sampled: 0, linked: 0 },
    };
}

export const STABILITY_STATES = ["stable", "volatile", "failing", "unknown"] as const;
export type StabilityState = (typeof STABILITY_STATES)[number];

/** Prompt and platform pairs per stability state; the four add up to all pairs. */
export function stabilityCounts(
    decisions: SamplingDecision[],
): { state: StabilityState; pairs: number }[] {
    return STABILITY_STATES.map((state) => ({
        state,
        pairs: decisions.filter((d) => d.stability.state === state).length,
    }));
}

/**
 * The pairs whose verdict could still turn: a measured rate whose stored range
 * reaches across 50%, nearest to 50% first. A pair with no range is left out,
 * because nothing says where it stands.
 */
export function unsettledPairs(decisions: SamplingDecision[], limit = 10): SamplingDecision[] {
    return decisions
        .filter((d) => {
            const { rate, rate_low: low, rate_high: high } = d.stability;
            return rate != null && low != null && high != null && low < 0.5 && high > 0.5;
        })
        .sort(
            (a, b) =>
                Math.abs((a.stability.rate ?? 0) - 0.5) - Math.abs((b.stability.rate ?? 0) - 0.5) ||
                a.prompt_text.localeCompare(b.prompt_text) ||
                a.engine.localeCompare(b.engine),
        )
        .slice(0, limit);
}

export interface PlanStep {
    key: "baseline" | "saved" | "boosted" | "planned";
    kind: "total" | "change";
    value: number;
}

/**
 * The next crawl's calls: what a fixed plan would spend, less what stable
 * pairs save, plus what volatile pairs are given, equals what is planned.
 * Empty when the plan changes nothing, since two equal bars say nothing.
 */
export function callPlan(summary: SamplingSummary): PlanStep[] {
    if (!summary.calls_saved && !summary.calls_boosted) return [];
    const steps: PlanStep[] = [
        { key: "baseline", kind: "total", value: summary.calls_baseline },
        { key: "saved", kind: "change", value: -summary.calls_saved },
        { key: "boosted", kind: "change", value: summary.calls_boosted },
        { key: "planned", kind: "total", value: summary.calls_planned },
    ];
    return steps.filter((s) => s.kind === "total" || s.value !== 0);
}
