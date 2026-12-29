/** Layout arithmetic for the treemap and the two-column flow. No drawing here. */

export interface Box {
    x: number;
    y: number;
    w: number;
    h: number;
}

/**
 * Squarified treemap (Bruls, Huizing and van Wijk): areas proportional to the
 * values, tiles kept as close to square as the box allows. Returns one box per
 * input value, in input order; a value of zero or less gets an empty box.
 */
export function squarify(values: number[], width: number, height: number): Box[] {
    const boxes: Box[] = values.map(() => ({ x: 0, y: 0, w: 0, h: 0 }));
    const total = values.reduce((sum, v) => sum + Math.max(0, v), 0);
    if (total <= 0 || width <= 0 || height <= 0) return boxes;
    const items = values
        .map((v, i) => ({ area: (Math.max(0, v) / total) * width * height, i }))
        .filter((it) => it.area > 0)
        .sort((a, b) => b.area - a.area);

    let x = 0;
    let y = 0;
    let w = width;
    let h = height;
    const sum = (row: typeof items) => row.reduce((s, it) => s + it.area, 0);
    const worst = (row: typeof items, side: number) => {
        const s = sum(row);
        const max = Math.max(...row.map((it) => it.area));
        const min = Math.min(...row.map((it) => it.area));
        return Math.max((side * side * max) / (s * s), (s * s) / (side * side * min));
    };
    const place = (row: typeof items) => {
        const s = sum(row);
        if (w >= h) {
            const colW = s / h;
            let cy = y;
            for (const it of row) {
                const cellH = it.area / colW;
                boxes[it.i] = { x, y: cy, w: colW, h: cellH };
                cy += cellH;
            }
            x += colW;
            w -= colW;
        } else {
            const rowH = s / w;
            let cx = x;
            for (const it of row) {
                const cellW = it.area / rowH;
                boxes[it.i] = { x: cx, y, w: cellW, h: rowH };
                cx += cellW;
            }
            y += rowH;
            h -= rowH;
        }
    };

    let row: typeof items = [];
    for (const it of items) {
        const side = Math.min(w, h);
        if (!row.length || worst([...row, it], side) <= worst(row, side)) {
            row.push(it);
        } else {
            place(row);
            row = [it];
        }
    }
    if (row.length) place(row);
    return boxes;
}

export interface FlowLink {
    from: string;
    to: string;
    value: number;
}

export interface FlowBar {
    key: string;
    y: number;
    h: number;
    total: number;
}

export interface FlowRibbon extends FlowLink {
    y0: number;
    y1: number;
    h: number;
}

/**
 * Two columns of stacked bars joined by ribbons. Every bar is as tall as the
 * value that passes through it, so both columns have the same total height.
 */
export function flowLayout(
    left: string[],
    right: string[],
    links: FlowLink[],
    height: number,
    gap = 8,
): { left: FlowBar[]; right: FlowBar[]; ribbons: FlowRibbon[] } {
    const used = links.filter((l) => l.value > 0 && left.includes(l.from) && right.includes(l.to));
    const total = used.reduce((s, l) => s + l.value, 0);
    const side = (keys: string[], pick: (l: FlowLink) => string) =>
        keys
            .map((key) => ({
                key,
                total: used.filter((l) => pick(l) === key).reduce((s, l) => s + l.value, 0),
            }))
            .filter((b) => b.total > 0);
    const lefts = side(left, (l) => l.from);
    const rights = side(right, (l) => l.to);
    if (total <= 0) return { left: [], right: [], ribbons: [] };
    const scale = (height - gap * (Math.max(lefts.length, rights.length) - 1)) / total;
    const stack = (bars: { key: string; total: number }[]): FlowBar[] => {
        const span = bars.reduce((s, b) => s + b.total * scale, 0) + gap * (bars.length - 1);
        let y = (height - span) / 2;
        return bars.map((b) => {
            const bar = { key: b.key, y, h: b.total * scale, total: b.total };
            y += bar.h + gap;
            return bar;
        });
    };
    const leftBars = stack(lefts);
    const rightBars = stack(rights);
    const leftAt = new Map(leftBars.map((b) => [b.key, b.y]));
    const rightAt = new Map(rightBars.map((b) => [b.key, b.y]));
    const ribbons: FlowRibbon[] = [];
    for (const lb of leftBars) {
        for (const rb of rightBars) {
            const link = used.find((l) => l.from === lb.key && l.to === rb.key);
            if (!link) continue;
            const h = link.value * scale;
            const y0 = leftAt.get(lb.key)!;
            const y1 = rightAt.get(rb.key)!;
            ribbons.push({ ...link, y0, y1, h });
            leftAt.set(lb.key, y0 + h);
            rightAt.set(rb.key, y1 + h);
        }
    }
    return { left: leftBars, right: rightBars, ribbons };
}
