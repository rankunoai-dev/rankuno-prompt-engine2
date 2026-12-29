/** Set arithmetic behind the overlap charts: who belongs to exactly which sets. */

export interface Combo {
    /** The member sets in display order, joined by "+". */
    key: string;
    sets: string[];
    count: number;
}

export interface Overlap {
    /** Every non-empty exact combination, largest first. */
    combos: Combo[];
    /** Items that belong to none of the sets. */
    none: number;
    /** Items counted, `none` included. */
    total: number;
    /** Items per set, overlaps included. */
    perSet: Record<string, number>;
}

export const comboKey = (sets: readonly string[], order: readonly string[]): string =>
    order.filter((s) => sets.includes(s)).join("+");

/**
 * Count items by the exact combination of sets each belongs to. `memberships`
 * holds one entry per item: the sets it is in. Sets outside `order` are ignored.
 */
export function countOverlap(
    memberships: Iterable<readonly string[]>,
    order: readonly string[],
): Overlap {
    const counts = new Map<string, number>();
    const perSet: Record<string, number> = Object.fromEntries(order.map((s) => [s, 0]));
    let none = 0;
    let total = 0;
    for (const member of memberships) {
        total += 1;
        const key = comboKey(member, order);
        if (!key) {
            none += 1;
            continue;
        }
        counts.set(key, (counts.get(key) ?? 0) + 1);
        for (const s of key.split("+")) perSet[s] = (perSet[s] ?? 0) + 1;
    }
    const combos = [...counts.entries()]
        .map(([key, count]) => ({ key, sets: key.split("+"), count }))
        .sort((a, b) => b.count - a.count || a.sets.length - b.sets.length);
    return { combos, none, total, perSet };
}

/** "ChatGPT only", "ChatGPT and Google AIO", "All three". */
export function comboLabel(
    sets: readonly string[],
    order: readonly string[],
    name: (set: string) => string,
): string {
    const names = sets.map(name);
    if (names.length === 1) return `${names[0]} only`;
    if (names.length === order.length && order.length > 2) {
        return order.length === 3 ? "All three" : `All ${order.length}`;
    }
    return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}
