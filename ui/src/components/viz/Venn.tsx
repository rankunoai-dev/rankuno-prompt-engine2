/**
 * Overlap between sets. Two or three sets draw as a Venn diagram with a fixed
 * layout: every region prints its own count, so the reading never depends on
 * judging areas, and a small or empty region still has room for its number.
 * Four or more sets cannot be read as circles and draw as combination rows.
 */
import { Tooltip } from "antd";
import { num, pct } from "@/app/format";
import { comboKey, comboLabel, type Overlap } from "./sets";

export interface VennSet {
    key: string;
    label: string;
    color: string;
}

interface Circle {
    cx: number;
    cy: number;
    name: { x: number; y: number };
}

const R = 70;

const LAYOUT: Record<
    2 | 3,
    { width: number; height: number; circles: Circle[]; regions: Record<string, [number, number]> }
> = {
    2: {
        width: 320,
        height: 180,
        circles: [
            { cx: 122, cy: 100, name: { x: 100, y: 18 } },
            { cx: 198, cy: 100, name: { x: 220, y: 18 } },
        ],
        regions: { "0": [88, 105], "1": [232, 105], "0+1": [160, 105] },
    },
    3: {
        width: 320,
        height: 262,
        circles: [
            { cx: 122, cy: 100, name: { x: 92, y: 18 } },
            { cx: 198, cy: 100, name: { x: 228, y: 18 } },
            { cx: 160, cy: 164, name: { x: 160, y: 254 } },
        ],
        regions: {
            "0": [92, 88],
            "1": [228, 88],
            "2": [160, 204],
            "0+1": [160, 76],
            "0+2": [116, 146],
            "1+2": [204, 146],
            "0+1+2": [160, 124],
        },
    },
};

export function Venn({ sets, overlap, unit }: { sets: VennSet[]; overlap: Overlap; unit: string }) {
    const n = sets.length === 2 ? 2 : 3;
    const layout = LAYOUT[n];
    const order = sets.map((s) => s.key);
    const name = (key: string) => sets.find((s) => s.key === key)?.label ?? key;
    const countOf = (indexes: string) => {
        const members = indexes.split("+").map((i) => order[Number(i)]!);
        return {
            members,
            count: overlap.combos.find((c) => c.key === comboKey(members, order))?.count ?? 0,
        };
    };
    return (
        <svg
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            style={{ width: "100%", maxWidth: 360, margin: "0 auto" }}
        >
            {layout.circles.slice(0, n).map((c, i) => (
                <circle
                    key={order[i]}
                    cx={c.cx}
                    cy={c.cy}
                    r={R}
                    style={{
                        fill: sets[i]!.color,
                        fillOpacity: 0.2,
                        stroke: sets[i]!.color,
                        strokeWidth: 1.5,
                    }}
                />
            ))}
            {layout.circles.slice(0, n).map((c, i) => (
                <text key={order[i]} x={c.name.x} y={c.name.y} textAnchor="middle">
                    <tspan style={{ fill: "var(--viz-ink)" }}>{sets[i]!.label}</tspan>
                    <tspan dx={5}>{num(overlap.perSet[order[i]!] ?? 0)}</tspan>
                </text>
            ))}
            {Object.entries(layout.regions).map(([indexes, [x, y]]) => {
                const { members, count } = countOf(indexes);
                const label = `${comboLabel(members, order, name)}: ${num(count)} ${unit}${
                    overlap.total ? ` (${pct(count / overlap.total)})` : ""
                }`;
                return (
                    <Tooltip key={indexes} title={label}>
                        <g tabIndex={0} role="img" aria-label={label}>
                            <circle cx={x} cy={y - 4} r={15} fill="transparent" />
                            <text
                                x={x}
                                y={y}
                                textAnchor="middle"
                                className="pe-viz-strong"
                                style={count === 0 ? { fill: "var(--viz-ink-3)" } : undefined}
                            >
                                {num(count)}
                            </text>
                        </g>
                    </Tooltip>
                );
            })}
        </svg>
    );
}

/** Combination rows for four or more sets: which sets, then how many items. */
export function ComboBars({
    sets,
    overlap,
    unit,
    limit = 10,
}: {
    sets: VennSet[];
    overlap: Overlap;
    unit: string;
    limit?: number;
}) {
    const order = sets.map((s) => s.key);
    const name = (key: string) => sets.find((s) => s.key === key)?.label ?? key;
    const rows = overlap.combos.slice(0, limit);
    const top = Math.max(...rows.map((r) => r.count), 0);
    return (
        <div
            className="pe-viz-combo"
            style={{
                gridTemplateColumns: `repeat(${sets.length}, 18px) minmax(0, 1fr) max-content`,
            }}
        >
            {rows.map((row) => {
                const label = `${comboLabel(row.sets, order, name)}: ${num(row.count)} ${unit}`;
                return (
                    <ComboRow
                        key={row.key}
                        sets={sets}
                        members={row.sets}
                        label={label}
                        share={top ? row.count / top : 0}
                        count={row.count}
                    />
                );
            })}
        </div>
    );
}

function ComboRow({
    sets,
    members,
    label,
    share,
    count,
}: {
    sets: VennSet[];
    members: string[];
    label: string;
    share: number;
    count: number;
}) {
    return (
        <>
            {sets.map((s) => (
                <span
                    key={s.key}
                    aria-hidden
                    className={`pe-viz-dot${members.includes(s.key) ? "" : " pe-viz-dot-off"}`}
                    style={members.includes(s.key) ? { background: s.color } : undefined}
                />
            ))}
            <Tooltip title={label}>
                <div className="pe-viz-track">
                    <div
                        className="pe-viz-bar"
                        style={{
                            width: `max(2px, ${share * 100}%)`,
                            background: "var(--viz-competitor)",
                        }}
                    />
                    <span className="pe-viz-hit" tabIndex={0} role="img" aria-label={label} />
                </div>
            </Tooltip>
            <div className="pe-viz-value">{num(count)}</div>
        </>
    );
}

/** A Venn for two or three sets, combination rows beyond that. */
export function OverlapChart(props: { sets: VennSet[]; overlap: Overlap; unit: string }) {
    if (props.sets.length < 2) return null;
    return props.sets.length <= 3 ? <Venn {...props} /> : <ComboBars {...props} />;
}

export interface OverlapRow {
    key: string;
    label: string;
    count: number;
    share: number | null;
}

/** The same counts as rows, for the table view. */
export function overlapRows(sets: VennSet[], overlap: Overlap, noneLabel: string): OverlapRow[] {
    const order = sets.map((s) => s.key);
    const name = (key: string) => sets.find((s) => s.key === key)?.label ?? key;
    const share = (count: number) => (overlap.total ? count / overlap.total : null);
    const rows = overlap.combos.map((c) => ({
        key: c.key,
        label: comboLabel(c.sets, order, name),
        count: c.count,
        share: share(c.count),
    }));
    return overlap.total
        ? [
              ...rows,
              { key: "none", label: noneLabel, count: overlap.none, share: share(overlap.none) },
          ]
        : rows;
}
