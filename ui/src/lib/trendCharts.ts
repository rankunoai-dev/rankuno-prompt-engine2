/**
 * Series for the Trends dashboard (ADR 0036), on the same x axis as the two
 * rate charts above it (`runPoints`, `windowPoints`). Counts and medians of
 * stored values only: the 95% range is the one stored with a consolidated
 * position, never one worked out here from a single run's few answers.
 */
import type { Engine, PositionsView } from "@/api/endpoints";
import { median, type AtlasIndex } from "./atlas";
import { runPoints, windowPoints, type TrendMetric } from "./trends";

/** A model name the pipeline records when the vendor did not report one. */
const NO_MODEL = "unavailable";

export interface BreadthCount {
    cited: number;
    answered: number;
}

export interface ModelChange {
    /** Position on the x axis where the new model first answered. */
    index: number;
    engine: Engine;
    from: string;
    to: string;
}

export interface TrendFrame {
    labels: string[];
    /** What each x position rests on: checks for a run, answers for a window. */
    basis: number[];
    /** Per platform and x: how many of the prompts it answered it cited. Null: no answer. */
    counts: Record<string, (BreadthCount | null)[]>;
    /** Per platform and x: the median best position among the prompts it cited. */
    rank: Record<string, (number | null)[]>;
    /** Runs where a platform answered with a different model than the run before. */
    changes: ModelChange[];
}

const emptyFrame = (engines: Engine[]): TrendFrame => ({
    labels: [],
    basis: [],
    counts: Object.fromEntries(engines.map((e) => [e, []])),
    rank: Object.fromEntries(engines.map((e) => [e, []])),
    changes: [],
});

const ranks = (values: (number | null)[]): number | null =>
    median(values.filter((v): v is number => v !== null));

/** The model most of a platform's answers in one run came from, if any was reported. */
function dominantModel(models: string[]): string | null {
    const tally = new Map<string, number>();
    for (const m of models) if (m && m !== NO_MODEL) tally.set(m, (tally.get(m) ?? 0) + 1);
    let best: string | null = null;
    for (const [m, n] of tally) if (best === null || n > tally.get(best)!) best = m;
    return best;
}

/** One x position per pipeline run. */
export function runFrame(
    index: AtlasIndex,
    promptIds: Set<string> | null,
    engines: Engine[],
): TrendFrame {
    const out = emptyFrame(engines);
    const lastModel = new Map<Engine, string>();
    runPoints(index, promptIds).forEach(({ label, snaps }, i) => {
        out.labels.push(label);
        out.basis.push(snaps.length);
        for (const e of engines) {
            const mine = snaps.filter((s) => s.engine === e);
            out.counts[e]!.push(
                mine.length
                    ? { cited: mine.filter((s) => s.client_cited).length, answered: mine.length }
                    : null,
            );
            out.rank[e]!.push(ranks(mine.map((s) => s.client_best_rank)));
            const model = dominantModel(mine.map((s) => s.model));
            if (!model) continue;
            const before = lastModel.get(e);
            if (before && before !== model)
                out.changes.push({ index: i, engine: e, from: before, to: model });
            lastModel.set(e, model);
        }
    });
    return out;
}

/** One x position per consolidated window. Positions carry no model, so no changes. */
export function windowFrame(
    views: PositionsView[],
    promptIds: Set<string> | null,
    engines: Engine[],
): TrendFrame {
    const out = emptyFrame(engines);
    for (const { label, positions } of windowPoints(views, promptIds)) {
        out.labels.push(label);
        out.basis.push(positions.reduce((sum, p) => sum + p.samples, 0));
        for (const e of engines) {
            const mine = positions.filter((p) => p.engine === e);
            out.counts[e]!.push(
                mine.length
                    ? { cited: mine.filter((p) => p.cited).length, answered: mine.length }
                    : null,
            );
            out.rank[e]!.push(ranks(mine.map((p) => p.best_rank)));
        }
    }
    return out;
}

export const breadthShare = (c: BreadthCount | null | undefined): number | null =>
    c && c.answered ? c.cited / c.answered : null;

export interface BandPoint {
    rate: number;
    low: number | null;
    high: number | null;
    /** Answers the rate is a share of. */
    answers: number;
}

export interface PromptBand {
    labels: string[];
    series: Record<string, (BandPoint | null)[]>;
}

/** One prompt across the consolidated windows: its rate and the 95% range stored with it. */
export function promptBand(
    views: PositionsView[],
    promptId: string,
    engines: Engine[],
    metric: TrendMetric,
): PromptBand {
    const out: PromptBand = {
        labels: [],
        series: Object.fromEntries(engines.map((e) => [e, []])),
    };
    for (const { label, positions } of windowPoints(views, new Set([promptId]))) {
        out.labels.push(label);
        for (const e of engines) {
            const p = positions.find((x) => x.engine === e);
            out.series[e]!.push(
                p
                    ? metric === "citation"
                        ? {
                              rate: p.citation_rate,
                              low: p.citation_rate_low,
                              high: p.citation_rate_high,
                              answers: p.samples - p.failed_samples,
                          }
                        : {
                              rate: p.mention_rate,
                              low: p.mention_rate_low,
                              high: p.mention_rate_high,
                              answers: p.samples - p.failed_samples,
                          }
                    : null,
            );
        }
    }
    return out;
}
