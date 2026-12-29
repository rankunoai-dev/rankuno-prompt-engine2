/**
 * A donut for one whole split into a few exclusive parts. Use it only where
 * the parts add up to the whole and there are at most six of them: for parts
 * that overlap, or for close values that must be ranked, use bars.
 */
import { Tooltip } from "antd";
import { num, pct } from "@/app/format";

export interface DonutSlice {
    key: string;
    label: string;
    value: number;
    color: string;
}

const OUTER = 64;
const INNER = 42;
const C = 70;

function arc(start: number, end: number): string {
    const point = (angle: number, radius: number) => {
        const a = angle * 2 * Math.PI - Math.PI / 2;
        return `${(C + radius * Math.cos(a)).toFixed(2)} ${(C + radius * Math.sin(a)).toFixed(2)}`;
    };
    const large = end - start > 0.5 ? 1 : 0;
    return [
        `M ${point(start, OUTER)}`,
        `A ${OUTER} ${OUTER} 0 ${large} 1 ${point(end, OUTER)}`,
        `L ${point(end, INNER)}`,
        `A ${INNER} ${INNER} 0 ${large} 0 ${point(start, INNER)}`,
        "Z",
    ].join(" ");
}

export function Donut({
    slices,
    unit,
    centre,
    format = num,
}: {
    slices: DonutSlice[];
    unit: string;
    /** How a part's value is written; a count by default. */
    format?: (value: number) => string;
    /** The figure in the middle; the total by default. */
    centre?: { value: string; label: string };
}) {
    const shown = slices.filter((s) => s.value > 0);
    const total = shown.reduce((sum, s) => sum + s.value, 0);
    if (total <= 0) return null;
    let at = 0;
    return (
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "10px 20px" }}>
            <svg viewBox="0 0 140 140" width={140} height={140} style={{ flex: "none" }}>
                {shown.map((s) => {
                    const share = s.value / total;
                    const start = at;
                    at += share;
                    const label = `${s.label}: ${format(s.value)} of ${format(total)} ${unit} (${pct(share)})`;
                    return (
                        <Tooltip key={s.key} title={label}>
                            {shown.length === 1 ? (
                                <circle
                                    cx={C}
                                    cy={C}
                                    r={(OUTER + INNER) / 2}
                                    tabIndex={0}
                                    role="img"
                                    aria-label={label}
                                    style={{
                                        fill: "none",
                                        stroke: s.color,
                                        strokeWidth: OUTER - INNER,
                                    }}
                                />
                            ) : (
                                <path
                                    d={arc(start, Math.min(1, at))}
                                    tabIndex={0}
                                    role="img"
                                    aria-label={label}
                                    style={{
                                        fill: s.color,
                                        stroke: "var(--viz-surface)",
                                        strokeWidth: 2,
                                    }}
                                />
                            )}
                        </Tooltip>
                    );
                })}
                <text
                    x={C}
                    y={C + 2}
                    textAnchor="middle"
                    style={{ fill: "var(--viz-ink)", fontSize: 20, fontWeight: 600 }}
                >
                    {centre?.value ?? format(total)}
                </text>
                <text x={C} y={C + 18} textAnchor="middle">
                    {centre?.label ?? unit}
                </text>
            </svg>
            <div
                style={{
                    display: "grid",
                    gridTemplateColumns: "max-content max-content max-content",
                    gap: "5px 12px",
                    alignItems: "center",
                    minWidth: 0,
                }}
            >
                {shown.map((s) => (
                    <DonutKey key={s.key} slice={s} total={total} format={format} />
                ))}
            </div>
        </div>
    );
}

function DonutKey({
    slice,
    total,
    format,
}: {
    slice: DonutSlice;
    total: number;
    format: (value: number) => string;
}) {
    return (
        <>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <i className="pe-viz-swatch" style={{ background: slice.color }} />
                {slice.label}
            </span>
            <span className="pe-viz-num" style={{ textAlign: "right", fontWeight: 600 }}>
                {pct(slice.value / total)}
            </span>
            <span className="pe-viz-num" style={{ textAlign: "right", color: "var(--viz-ink-2)" }}>
                {format(slice.value)}
            </span>
        </>
    );
}
