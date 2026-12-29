/**
 * Derivations behind the Battleground charts (ADR 0036). They count the very
 * cells the matrix draws, so a bar and the badges under it cannot disagree.
 * A cell that was never sampled is left out of every share: it is unknown,
 * not absent.
 */
import type { CellKind, MatrixGroup } from "./matrix";

export const CELL_STATES = ["linked", "mentioned", "competitor", "absent"] as const;
export type CellState = (typeof CELL_STATES)[number];

const isState = (kind: CellKind): kind is CellState => kind !== "unsampled";

export interface PlatformStates {
    engine: string;
    counts: Record<CellState, number>;
    sampled: number;
    unsampled: number;
}

const zero = (): Record<CellState, number> => ({
    linked: 0,
    mentioned: 0,
    competitor: 0,
    absent: 0,
});

/** Per platform: how many prompts sit in each state. */
export function platformStates(
    groups: MatrixGroup[],
    engines: readonly string[],
): PlatformStates[] {
    return engines.map((engine) => {
        const counts = zero();
        let unsampled = 0;
        for (const g of groups) {
            for (const row of g.rows) {
                const kind = row.cells[engine]?.kind ?? "unsampled";
                if (isState(kind)) counts[kind] += 1;
                else unsampled += 1;
            }
        }
        const sampled = CELL_STATES.reduce((sum, s) => sum + counts[s], 0);
        return { engine, counts, sampled, unsampled };
    });
}

export interface TopicCell {
    linked: number;
    sampled: number;
    prompts: number;
}

/** Per topic and platform: linked cells over sampled cells. */
export function topicCell(group: MatrixGroup, engine: string): TopicCell {
    let linked = 0;
    let sampled = 0;
    for (const row of group.rows) {
        const kind = row.cells[engine]?.kind ?? "unsampled";
        if (kind === "unsampled") continue;
        sampled += 1;
        if (kind === "linked") linked += 1;
    }
    return { linked, sampled, prompts: group.rows.length };
}

/** The state of every cell of the matrix, keyed `prompt_id|platform`. */
export function cellKinds(
    groups: MatrixGroup[],
    engines: readonly string[],
): Map<string, CellKind> {
    const out = new Map<string, CellKind>();
    for (const g of groups)
        for (const row of g.rows)
            for (const e of engines)
                out.set(`${row.result.prompt.prompt_id}|${e}`, row.cells[e]?.kind ?? "unsampled");
    return out;
}

export interface Movement {
    from: CellState;
    to: CellState;
    value: number;
}

export interface MovementSummary {
    links: Movement[];
    /** Cells sampled in both windows. */
    compared: number;
    /** Of those, the ones whose state differs. */
    changed: number;
    /** Cells sampled in only one of the two windows: nothing to compare. */
    skipped: number;
}

/** How the cells moved between two windows, over the cells sampled in both. */
export function cellMovement(
    before: Map<string, CellKind>,
    after: Map<string, CellKind>,
): MovementSummary {
    const tally = new Map<string, Movement>();
    let compared = 0;
    let changed = 0;
    let skipped = 0;
    for (const [key, to] of after) {
        const from = before.get(key) ?? "unsampled";
        if (!isState(from) || !isState(to)) {
            if (isState(from) !== isState(to)) skipped += 1;
            continue;
        }
        compared += 1;
        if (from !== to) changed += 1;
        const k = `${from}>${to}`;
        const m = tally.get(k) ?? { from, to, value: 0 };
        m.value += 1;
        tally.set(k, m);
    }
    const order = (s: CellState) => CELL_STATES.indexOf(s);
    const links = [...tally.values()].sort(
        (a, b) => order(a.from) - order(b.from) || order(a.to) - order(b.to),
    );
    return { links, compared, changed, skipped };
}
