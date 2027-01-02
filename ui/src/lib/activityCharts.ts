/**
 * Figures behind the Runs and Actions dashboards. Pure: counts and sums of the
 * rows each page already lists, in the order a reader expects.
 */
import type { ActionCard, RunRow } from "@/api/endpoints";

export interface RunPoint {
    runId: string;
    startedAt: string;
    answered: number;
    failed: number;
    /** The estimate reserved for this run (null for client users). */
    cost: number | null;
    /** Estimated spend of this run and every earlier one shown (null when costs are hidden). */
    running: number | null;
}

/**
 * Pipeline runs oldest first, the newest `limit` of them, each with what was
 * answered, what failed, and the estimated spend so far. The running total
 * starts at the first run shown, and the chart says so when runs are cut.
 */
export function runSeries(runs: RunRow[] | undefined, limit = 40): RunPoint[] {
    const ordered = [...(runs ?? [])]
        .sort((a, b) => a.started_at.localeCompare(b.started_at))
        .slice(-limit);
    let running: number | null = 0;
    return ordered.map((r) => {
        const cost = r.estimated_cost_usd ?? null;
        if (cost === null) {
            running = null;
        } else if (running !== null) {
            running += cost;
        }
        return {
            runId: r.run_id,
            startedAt: r.started_at,
            answered: Math.max(0, r.engine_calls - r.failed_engine_calls),
            failed: r.failed_engine_calls,
            cost,
            running: running !== null ? Math.round(running * 1e4) / 1e4 : null,
        };
    });
}

/** The open actions with the largest impact, largest first. */
export function topOpenActions(actions: ActionCard[], limit = 8): ActionCard[] {
    return actions
        .filter((a) => a.status === "open")
        .sort((a, b) => b.impact_score - a.impact_score || a.title.localeCompare(b.title))
        .slice(0, limit);
}

export interface TypeCount {
    type: string;
    total: number;
    open: number;
}

/** Actions per type, with how many of each are still open; most cards first. */
export function actionsByType(actions: ActionCard[]): TypeCount[] {
    const counts = new Map<string, TypeCount>();
    for (const a of actions) {
        const row = counts.get(a.type) ?? { type: a.type, total: 0, open: 0 };
        row.total += 1;
        if (a.status === "open") row.open += 1;
        counts.set(a.type, row);
    }
    return [...counts.values()].sort((a, b) => b.total - a.total || a.type.localeCompare(b.type));
}

export const ACTION_STATES = ["open", "pending", "improved", "unchanged", "regressed"] as const;
export type ActionState = (typeof ACTION_STATES)[number];

/**
 * Every action in exactly one state: still open, or done with the outcome the
 * next consolidation gave it. A done card with an outcome this list does not
 * know counts as pending, so the parts always add up to all actions.
 */
export function actionStates(actions: ActionCard[]): { state: ActionState; count: number }[] {
    const counts: Record<ActionState, number> = {
        open: 0,
        pending: 0,
        improved: 0,
        unchanged: 0,
        regressed: 0,
    };
    for (const a of actions) {
        if (a.status !== "done") counts.open += 1;
        else if (a.outcome === "improved") counts.improved += 1;
        else if (a.outcome === "unchanged") counts.unchanged += 1;
        else if (a.outcome === "regressed") counts.regressed += 1;
        else counts.pending += 1;
    }
    return ACTION_STATES.map((state) => ({ state, count: counts[state] }));
}
