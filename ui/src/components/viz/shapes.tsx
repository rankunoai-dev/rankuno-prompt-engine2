/**
 * The charts with their own geometry: treemap, two-column flow, bubble chart
 * and waterfall. Layout arithmetic lives in `layout.ts`.
 */
import type { ReactNode } from "react";
import { Tooltip } from "antd";
import { num } from "@/app/format";
import { useIsDark } from "@/app/ThemeProvider";
import { niceTicks, useWidth } from "./Frame";
import { flowLayout, squarify, type FlowLink } from "./layout";
import { inkOn, seqColor, textWidth } from "./palette";

/* ---------------------------------------------------------------- treemap */

export interface TreeItem {
    key: string;
    label: string;
    /** Sets the tile's area. */
    value: number;
    /** Position on the colour scale, 0 to 1; null paints a neutral tile. */
    t: number | null;
    /** The second line on the tile: "46% named". */
    text: string;
    title: string;
}

export function Treemap({
    items,
    height = 220,
    scale,
}: {
    items: TreeItem[];
    height?: number;
    scale: [string, string];
}) {
    const [ref, width] = useWidth<HTMLDivElement>();
    const dark = useIsDark();
    const boxes = squarify(
        items.map((it) => it.value),
        width,
        height,
    );
    return (
        <div>
            <div ref={ref} className="pe-viz-treemap" style={{ height }}>
                {items.map((it, i) => {
                    const box = boxes[i]!;
                    if (box.w < 1 || box.h < 1) return null;
                    const fill = it.t === null ? "var(--viz-track)" : seqColor(it.t, dark);
                    const ink = it.t === null ? "var(--viz-ink)" : inkOn(fill);
                    const roomy = box.w >= 54 && box.h >= 24;
                    return (
                        <Tooltip key={it.key} title={it.title}>
                            <div
                                className="pe-viz-tile pe-viz-focus"
                                tabIndex={0}
                                role="img"
                                aria-label={it.title}
                                style={{
                                    left: box.x,
                                    top: box.y,
                                    width: box.w,
                                    height: box.h,
                                    background: fill,
                                    color: ink,
                                }}
                            >
                                {roomy && <b>{it.label}</b>}
                                {roomy && box.h >= 40 && it.text}
                            </div>
                        </Tooltip>
                    );
                })}
            </div>
            <div className="pe-viz-scale" aria-hidden>
                {scale[0]}
                <i
                    style={{
                        background: `linear-gradient(90deg, ${seqColor(0, dark)}, ${seqColor(0.5, dark)}, ${seqColor(1, dark)})`,
                    }}
                />
                {scale[1]}
            </div>
        </div>
    );
}

/* ------------------------------------------------------------------- flow */

export interface FlowNode {
    key: string;
    label: string;
    color: string;
}

/**
 * How a total on the left splits into the groups on the right. Ribbon width is
 * the count that moved; the two columns are always the same height.
 */
export function Flow({
    left,
    right,
    links,
    unit,
    height = 260,
    describe,
}: {
    left: FlowNode[];
    right: FlowNode[];
    links: FlowLink[];
    unit: string;
    height?: number;
    /** The sentence for one ribbon: (from, to, count) to text. */
    describe: (from: FlowNode, to: FlowNode, value: number) => string;
}) {
    const [ref, width] = useWidth<HTMLDivElement>();
    const pad = Math.min(170, Math.max(96, width * 0.26));
    const bar = 10;
    const x0 = pad;
    const x1 = width - pad - bar;
    const layout = flowLayout(
        left.map((n) => n.key),
        right.map((n) => n.key),
        links,
        height - 8,
    );
    const node = (list: FlowNode[], key: string) => list.find((n) => n.key === key)!;
    const clip = (text: string) => {
        const room = pad - 14;
        if (textWidth(text) <= room) return text;
        return `${text.slice(0, Math.max(3, Math.floor(room / (11 * 0.58)) - 1))}…`;
    };
    return (
        <div ref={ref}>
            <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
                <g transform="translate(0 4)">
                    {layout.ribbons.map((r) => {
                        const from = node(left, r.from);
                        const to = node(right, r.to);
                        const xa = x0 + bar;
                        const mid = (xa + x1) / 2;
                        const title = describe(from, to, r.value);
                        return (
                            <Tooltip key={`${r.from}>${r.to}`} title={title}>
                                <path
                                    tabIndex={0}
                                    role="img"
                                    aria-label={title}
                                    d={`M ${xa} ${r.y0} C ${mid} ${r.y0}, ${mid} ${r.y1}, ${x1} ${r.y1} L ${x1} ${r.y1 + r.h} C ${mid} ${r.y1 + r.h}, ${mid} ${r.y0 + r.h}, ${xa} ${r.y0 + r.h} Z`}
                                    style={{ fill: from.color, opacity: 0.32 }}
                                />
                            </Tooltip>
                        );
                    })}
                    {layout.left.map((b) => {
                        const n = node(left, b.key);
                        return (
                            <g key={b.key}>
                                <rect
                                    x={x0}
                                    y={b.y}
                                    width={bar}
                                    height={Math.max(1, b.h)}
                                    rx={2}
                                    style={{ fill: n.color }}
                                />
                                <text
                                    x={x0 - 8}
                                    y={b.y + b.h / 2 + 4}
                                    textAnchor="end"
                                    style={{ fill: "var(--viz-ink)" }}
                                >
                                    <title>{`${n.label}: ${num(b.total)} ${unit}`}</title>
                                    {clip(`${n.label} ${num(b.total)}`)}
                                </text>
                            </g>
                        );
                    })}
                    {layout.right.map((b) => {
                        const n = node(right, b.key);
                        return (
                            <g key={b.key}>
                                <rect
                                    x={x1}
                                    y={b.y}
                                    width={bar}
                                    height={Math.max(1, b.h)}
                                    rx={2}
                                    style={{ fill: n.color }}
                                />
                                <text
                                    x={x1 + bar + 8}
                                    y={b.y + b.h / 2 + 4}
                                    style={{ fill: "var(--viz-ink)" }}
                                >
                                    <title>{`${n.label}: ${num(b.total)} ${unit}`}</title>
                                    {clip(`${n.label} ${num(b.total)}`)}
                                </text>
                            </g>
                        );
                    })}
                </g>
            </svg>
        </div>
    );
}

/* ----------------------------------------------------------------- bubble */

export interface BubblePoint {
    key: string;
    label: string;
    x: number;
    y: number;
    size: number;
    color: string;
    title: string;
}

const BM = { top: 12, right: 16, bottom: 38, left: 50 };

/**
 * Two measures and a size per item. At most three colour groups are told
 * apart here; the largest bubbles are named, the rest are in the table view.
 */
export function Bubble({
    points,
    xLabel,
    yLabel,
    xFormat,
    yFormat,
    xMax,
    yMax,
    invertY = false,
    height = 280,
    named = 6,
}: {
    points: BubblePoint[];
    xLabel: string;
    yLabel: string;
    xFormat: (v: number) => string;
    yFormat: (v: number) => string;
    xMax?: number;
    yMax?: number;
    /** Put the smallest y at the top, for a rank where 1 is best. */
    invertY?: boolean;
    height?: number;
    named?: number;
}) {
    const [ref, width] = useWidth<HTMLDivElement>();
    const plotW = Math.max(60, width - BM.left - BM.right);
    const plotH = height - BM.top - BM.bottom;
    const xTicks = niceTicks(xMax ?? Math.max(...points.map((p) => p.x), 0));
    const yTicks = niceTicks(yMax ?? Math.max(...points.map((p) => p.y), 0));
    const xTop = xMax ?? (xTicks[xTicks.length - 1] || 1);
    const yTop = yMax ?? (yTicks[yTicks.length - 1] || 1);
    const x = (v: number) => BM.left + (Math.min(v, xTop) / xTop) * plotW;
    const y = (v: number) => {
        const f = Math.min(v, yTop) / yTop;
        return BM.top + (invertY ? f : 1 - f) * plotH;
    };
    const sizeTop = Math.max(...points.map((p) => p.size), 1);
    const radius = (s: number) => 5 + 13 * Math.sqrt(Math.max(0, s) / sizeTop);
    const order = [...points].sort((a, b) => b.size - a.size);
    const boxes: { x0: number; x1: number; y0: number; y1: number }[] = [];
    const labels: { key: string; x: number; y: number; anchor: "start" | "end"; text: string }[] =
        [];
    for (const p of order.slice(0, named)) {
        const r = radius(p.size);
        const w = textWidth(p.label);
        const right = x(p.x) + r + 5 + w <= width - 4;
        const lx = right ? x(p.x) + r + 5 : x(p.x) - r - 5;
        const box = {
            x0: right ? lx : lx - w,
            x1: right ? lx + w : lx,
            y0: y(p.y) - 8,
            y1: y(p.y) + 6,
        };
        if (boxes.some((b) => box.x0 < b.x1 && box.x1 > b.x0 && box.y0 < b.y1 && box.y1 > b.y0)) {
            continue;
        }
        boxes.push(box);
        labels.push({
            key: p.key,
            x: lx,
            y: y(p.y) + 4,
            anchor: right ? "start" : "end",
            text: p.label,
        });
    }
    return (
        <div ref={ref}>
            <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
                <g aria-hidden>
                    {yTicks
                        .filter((t) => t <= yTop)
                        .map((t) => (
                            <g key={t}>
                                <line
                                    className="pe-viz-gridline"
                                    x1={BM.left}
                                    x2={width - BM.right}
                                    y1={y(t)}
                                    y2={y(t)}
                                />
                                <text x={BM.left - 8} y={y(t) + 4} textAnchor="end">
                                    {yFormat(t)}
                                </text>
                            </g>
                        ))}
                    {xTicks
                        .filter((t) => t <= xTop)
                        .map((t) => (
                            <text key={t} x={x(t)} y={height - BM.bottom + 16} textAnchor="middle">
                                {xFormat(t)}
                            </text>
                        ))}
                    <line
                        className="pe-viz-axisline"
                        x1={BM.left}
                        x2={width - BM.right}
                        y1={BM.top + plotH}
                        y2={BM.top + plotH}
                    />
                    <text x={BM.left + plotW / 2} y={height - 4} textAnchor="middle">
                        {xLabel}
                    </text>
                    <text
                        transform={`translate(12 ${BM.top + plotH / 2}) rotate(-90)`}
                        textAnchor="middle"
                    >
                        {yLabel}
                    </text>
                </g>
                {[...order].map((p) => (
                    <Tooltip key={p.key} title={p.title}>
                        <g tabIndex={0} role="img" aria-label={p.title}>
                            <circle
                                cx={x(p.x)}
                                cy={y(p.y)}
                                r={Math.max(12, radius(p.size))}
                                fill="transparent"
                            />
                            <circle
                                cx={x(p.x)}
                                cy={y(p.y)}
                                r={radius(p.size)}
                                style={{
                                    fill: p.color,
                                    fillOpacity: 0.78,
                                    stroke: "var(--viz-surface)",
                                    strokeWidth: 2,
                                }}
                            />
                        </g>
                    </Tooltip>
                ))}
                {labels.map((l) => (
                    <text
                        key={l.key}
                        x={l.x}
                        y={l.y}
                        textAnchor={l.anchor}
                        style={{ fill: "var(--viz-ink)" }}
                        aria-hidden
                    >
                        {l.text}
                    </text>
                ))}
            </svg>
        </div>
    );
}

/* -------------------------------------------------------------- waterfall */

export interface WaterfallStep {
    key: string;
    label: ReactNode;
    labelText: string;
    /** A total is drawn from zero; a change is drawn from the running figure. */
    kind: "total" | "change";
    value: number;
    color: string;
}

/** A start figure, the changes applied to it in order, and where it ends. */
export function Waterfall({
    steps,
    format = num,
}: {
    steps: WaterfallStep[];
    format?: (v: number) => string;
}) {
    let running = 0;
    const spans = steps.map((s) => {
        const from = s.kind === "total" ? 0 : running;
        const to = s.kind === "total" ? s.value : running + s.value;
        running = to;
        return { from, to };
    });
    const top = Math.max(...spans.flatMap((s) => [s.from, s.to]), 0) || 1;
    return (
        <div className="pe-viz-rows">
            {steps.map((s, i) => {
                const span = spans[i]!;
                const lo = Math.min(span.from, span.to);
                const hi = Math.max(span.from, span.to);
                const signed =
                    s.kind === "total"
                        ? format(s.value)
                        : `${s.value > 0 ? "+" : "−"}${format(Math.abs(s.value))}`;
                const title = `${s.labelText}: ${signed}`;
                return (
                    <WaterfallRow key={s.key} label={s.label}>
                        <Tooltip title={title}>
                            <div className="pe-viz-track">
                                <div
                                    style={{
                                        position: "absolute",
                                        insetBlock: 0,
                                        left: `${(lo / top) * 100}%`,
                                        width: `max(2px, ${((hi - lo) / top) * 100}%)`,
                                        background: s.color,
                                        borderRadius: s.kind === "total" ? "0 4px 4px 0" : 3,
                                    }}
                                />
                                <span
                                    className="pe-viz-hit"
                                    tabIndex={0}
                                    role="img"
                                    aria-label={title}
                                />
                            </div>
                        </Tooltip>
                        <div className="pe-viz-value">{signed}</div>
                    </WaterfallRow>
                );
            })}
        </div>
    );
}

function WaterfallRow({ label, children }: { label: ReactNode; children: ReactNode }) {
    return (
        <>
            <div className="pe-viz-label">{label}</div>
            {children}
        </>
    );
}
