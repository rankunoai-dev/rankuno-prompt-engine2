/**
 * Charts with an ordered horizontal axis: stacked columns and lines. Both are
 * SVG laid out in real pixels, with one y axis and hairline gridlines.
 */
import { useId, useState } from "react";
import { Tooltip } from "antd";
import { num } from "@/app/format";
import { niceTicks, useWidth } from "./Frame";
import type { StackSeries } from "./bars";
import { textWidth } from "./palette";

const M = { top: 10, right: 10, bottom: 24, left: 44 };

/** Where a centred x label sits so that it stays inside the drawing. */
function labelX(centre: number, label: string, width: number): number {
    const half = textWidth(label) / 2 + 2;
    return Math.min(Math.max(centre, half), Math.max(half, width - half));
}

/** The room one x label needs: the widest of them, and never less than a short date. */
const labelRoom = (labels: string[]): number =>
    Math.max(56, ...labels.map((l) => textWidth(l) + 16));

/** Indexes of the x labels to print so that they never collide. */
export function labelIndexes(count: number, plotWidth: number, labelWidth = 56): number[] {
    if (count <= 0) return [];
    const room = Math.max(2, Math.floor(plotWidth / labelWidth));
    if (count <= room) return [...Array(count).keys()];
    const step = Math.ceil((count - 1) / (room - 1));
    const picks: number[] = [];
    for (let i = 0; i < count; i += step) picks.push(i);
    if (picks[picks.length - 1] !== count - 1) {
        // The last label always prints, so the one before it gives way when close.
        const gap = ((count - 1 - picks[picks.length - 1]!) * plotWidth) / (count - 1);
        if (gap < labelWidth) picks.pop();
        picks.push(count - 1);
    }
    return picks;
}

function YAxis({
    ticks,
    y,
    width,
    format,
}: {
    ticks: number[];
    y: (v: number) => number;
    width: number;
    format: (v: number) => string;
}) {
    return (
        <g aria-hidden>
            {ticks.map((t) => (
                <g key={t}>
                    <line
                        className={t === 0 ? "pe-viz-axisline" : "pe-viz-gridline"}
                        x1={M.left}
                        x2={width - M.right}
                        y1={y(t)}
                        y2={y(t)}
                    />
                    <text x={M.left - 8} y={y(t) + 4} textAnchor="end">
                        {format(t)}
                    </text>
                </g>
            ))}
        </g>
    );
}

/* ---------------------------------------------------------------- columns */

export interface ColumnPoint {
    key: string;
    /** The x label: a date or a run. */
    label: string;
    values: Record<string, number>;
    /** No measurement exists for this position; it is a gap, not a zero. */
    missing?: boolean;
}

export function TimeColumns({
    points,
    series,
    unit,
    format = num,
    height = 220,
    missingLabel = "no data",
}: {
    points: ColumnPoint[];
    series: StackSeries[];
    unit: string;
    format?: (v: number) => string;
    height?: number;
    missingLabel?: string;
}) {
    const [ref, width] = useWidth<HTMLDivElement>();
    const hatch = useId();
    const totals = points.map((p) => series.reduce((s, k) => s + (p.values[k.key] ?? 0), 0));
    const ticks = niceTicks(Math.max(...totals, 0));
    const top = ticks[ticks.length - 1] || 1;
    const plotW = Math.max(40, width - M.left - M.right);
    const plotH = height - M.top - M.bottom;
    const band = plotW / Math.max(1, points.length);
    const barW = Math.max(2, Math.min(24, band - 2));
    const y = (v: number) => M.top + plotH - (v / top) * plotH;
    const shown = new Set(
        labelIndexes(points.length, plotW, labelRoom(points.map((p) => p.label))),
    );
    return (
        <div ref={ref}>
            <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
                <defs>
                    <pattern
                        id={hatch}
                        width={6}
                        height={6}
                        patternUnits="userSpaceOnUse"
                        patternTransform="rotate(45)"
                    >
                        <line
                            x1={0}
                            y1={0}
                            x2={0}
                            y2={6}
                            style={{ stroke: "var(--viz-axis)", strokeWidth: 2 }}
                        />
                    </pattern>
                </defs>
                <YAxis ticks={ticks} y={y} width={width} format={format} />
                {points.map((p, i) => {
                    const x = M.left + band * i + (band - barW) / 2;
                    const total = totals[i]!;
                    let acc = 0;
                    const title = p.missing
                        ? `${p.label}: ${missingLabel}`
                        : [
                              `${p.label}: ${format(total)} ${unit}`,
                              ...series
                                  .filter((s) => (p.values[s.key] ?? 0) > 0)
                                  .map((s) => `${s.label} ${format(p.values[s.key] ?? 0)}`),
                          ].join(" · ");
                    return (
                        <Tooltip key={p.key} title={title}>
                            <g
                                tabIndex={0}
                                role="img"
                                aria-label={title}
                                data-missing={p.missing ? "yes" : "no"}
                            >
                                <rect
                                    x={M.left + band * i}
                                    y={M.top}
                                    width={band}
                                    height={plotH}
                                    fill="transparent"
                                />
                                {p.missing ? (
                                    <rect
                                        x={x}
                                        y={M.top}
                                        width={barW}
                                        height={plotH}
                                        rx={3}
                                        fill={`url(#${hatch})`}
                                        opacity={0.6}
                                    />
                                ) : (
                                    series.map((s, k) => {
                                        const v = p.values[s.key] ?? 0;
                                        if (v <= 0) return null;
                                        const y1 = y(acc + v);
                                        const h = y(acc) - y1;
                                        acc += v;
                                        const last = series
                                            .slice(k + 1)
                                            .every((n) => (p.values[n.key] ?? 0) <= 0);
                                        const gap = last || h < 4 ? 0 : 2;
                                        const r = last ? Math.min(4, barW / 2, h) : 0;
                                        return (
                                            <path
                                                key={s.key}
                                                d={`M ${x} ${y1 + h} V ${y1 + gap + r} Q ${x} ${y1 + gap} ${x + r} ${y1 + gap} H ${x + barW - r} Q ${x + barW} ${y1 + gap} ${x + barW} ${y1 + gap + r} V ${y1 + h} Z`}
                                                style={{ fill: s.color }}
                                            />
                                        );
                                    })
                                )}
                            </g>
                        </Tooltip>
                    );
                })}
                {points.map((p, i) =>
                    shown.has(i) ? (
                        <text
                            key={p.key}
                            x={labelX(M.left + band * i + band / 2, p.label, width)}
                            y={height - 6}
                            textAnchor="middle"
                        >
                            {p.label}
                        </text>
                    ) : null,
                )}
            </svg>
        </div>
    );
}

/* ------------------------------------------------------------------ lines */

export interface LineSeries {
    key: string;
    label: string;
    color: string;
    values: (number | null)[];
    /** The 95% range around each value, drawn as a faint band. */
    low?: (number | null)[];
    high?: (number | null)[];
}

export interface LineMarker {
    index: number;
    label: string;
}

function segments(values: (number | null)[]): number[][] {
    const runs: number[][] = [];
    let run: number[] = [];
    values.forEach((v, i) => {
        if (v === null) {
            if (run.length) runs.push(run);
            run = [];
        } else run.push(i);
    });
    if (run.length) runs.push(run);
    return runs;
}

export function LineChart({
    labels,
    series,
    format,
    max,
    height = 240,
    markers = [],
    basis,
    invert = false,
}: {
    labels: string[];
    series: LineSeries[];
    format: (v: number) => string;
    /** Fix the top of the axis (1 for a rate). Otherwise it fits the data. */
    max?: number;
    height?: number;
    /** For positions, where 1 is best: the axis starts at 1 at the top and grows downwards. */
    invert?: boolean;
    /** Positions where something changed that breaks comparison, each named. */
    markers?: LineMarker[];
    /** Words for the tooltip about each position: "24 checks". */
    basis?: (index: number) => string | null;
}) {
    const [ref, width] = useWidth<HTMLDivElement>();
    const [hover, setHover] = useState<number | null>(null);
    const all = series
        .flatMap((s) => [...s.values, ...(s.high ?? [])])
        .filter((v): v is number => v !== null);
    const fitted = max !== undefined ? niceTicks(max) : niceTicks(Math.max(...all, 0));
    // A position axis has no zero: it runs from 1 to at least 2.
    const ticks = invert
        ? [...new Set(fitted.map((t) => Math.max(1, Math.round(t))).concat(2))].sort(
              (a, b) => a - b,
          )
        : fitted;
    const top = invert ? ticks[ticks.length - 1]! : (max ?? (ticks[ticks.length - 1] || 1));
    const plotW = Math.max(40, width - M.left - M.right);
    const plotH = height - M.top - M.bottom;
    const n = labels.length;
    const x = (i: number) => M.left + (n <= 1 ? plotW / 2 : (plotW * i) / (n - 1));
    const y = (v: number) =>
        invert
            ? M.top + ((Math.min(Math.max(v, 1), top) - 1) / (top - 1)) * plotH
            : M.top + plotH - (Math.min(v, top) / top) * plotH;
    // Marker names are printed only where they do not run into the one before.
    let lastName = -Infinity;
    const named = new Set(
        [...markers]
            .sort((a, b) => a.index - b.index)
            .filter((m) => {
                const at = x(m.index);
                if (at - lastName < textWidth(m.label) + 16) return false;
                lastName = at;
                return true;
            })
            .map((m) => `${m.index}-${m.label}`),
    );
    const shown = new Set(labelIndexes(n, plotW, labelRoom(labels)));
    const band = n <= 1 ? plotW : plotW / (n - 1);
    return (
        <div ref={ref}>
            <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
                <YAxis ticks={ticks.filter((t) => t <= top)} y={y} width={width} format={format} />
                {markers.map((m) => (
                    <g key={`${m.index}-${m.label}`} aria-hidden>
                        <line
                            x1={x(m.index)}
                            x2={x(m.index)}
                            y1={M.top}
                            y2={M.top + plotH}
                            style={{
                                stroke: "var(--viz-ink-2)",
                                strokeWidth: 1.5,
                                strokeDasharray: "6 4",
                            }}
                        />
                        {named.has(`${m.index}-${m.label}`) && (
                            <text
                                x={x(m.index) + 4}
                                y={invert ? M.top + plotH - 4 : M.top + 10}
                                textAnchor={m.index > n / 2 ? "end" : "start"}
                                dx={m.index > n / 2 ? -8 : 0}
                            >
                                {m.label}
                            </text>
                        )}
                    </g>
                ))}
                {hover !== null && (
                    <line
                        aria-hidden
                        className="pe-viz-axisline"
                        x1={x(hover)}
                        x2={x(hover)}
                        y1={M.top}
                        y2={M.top + plotH}
                    />
                )}
                {series.map((s) =>
                    s.low && s.high
                        ? segments(
                              s.values.map((v, i) =>
                                  s.low![i] == null || s.high![i] == null ? null : v,
                              ),
                          ).map((run) =>
                              run.length > 1 ? (
                                  <path
                                      key={`${s.key}-band-${run[0]}`}
                                      aria-hidden
                                      d={`M ${run.map((i) => `${x(i)} ${y(s.high![i]!)}`).join(" L ")} L ${[
                                          ...run,
                                      ]
                                          .reverse()
                                          .map((i) => `${x(i)} ${y(s.low![i]!)}`)
                                          .join(" L ")} Z`}
                                      style={{ fill: s.color, opacity: 0.12 }}
                                  />
                              ) : (
                                  // One ranged point on its own has no ribbon to
                                  // join: its range is a whisker.
                                  <line
                                      key={`${s.key}-band-${run[0]}`}
                                      aria-hidden
                                      x1={x(run[0]!)}
                                      x2={x(run[0]!)}
                                      y1={y(s.high![run[0]!]!)}
                                      y2={y(s.low![run[0]!]!)}
                                      style={{
                                          stroke: s.color,
                                          strokeWidth: 8,
                                          strokeLinecap: "round",
                                          opacity: 0.22,
                                      }}
                                  />
                              ),
                          )
                        : null,
                )}
                {series.map((s) => (
                    <g key={s.key} aria-hidden>
                        {segments(s.values).map((run) => (
                            <path
                                key={run[0]}
                                d={`M ${run.map((i) => `${x(i)} ${y(s.values[i]!)}`).join(" L ")}`}
                                style={{
                                    fill: "none",
                                    stroke: s.color,
                                    strokeWidth: 2,
                                    strokeLinejoin: "round",
                                    strokeLinecap: "round",
                                }}
                            />
                        ))}
                        {s.values.map((v, i) =>
                            v === null ? null : (
                                <circle
                                    key={i}
                                    cx={x(i)}
                                    cy={y(v)}
                                    r={n > 24 ? 2.5 : 4}
                                    style={{
                                        fill: s.color,
                                        stroke: "var(--viz-surface)",
                                        strokeWidth: n > 24 ? 1 : 2,
                                    }}
                                />
                            ),
                        )}
                    </g>
                ))}
                {labels.map((label, i) => {
                    const lines = series
                        .filter((s) => s.values[i] !== null && s.values[i] !== undefined)
                        .map((s) => {
                            const lo = s.low?.[i];
                            const hi = s.high?.[i];
                            const range =
                                lo != null && hi != null
                                    ? ` (likely ${format(lo)}–${format(hi)})`
                                    : "";
                            return `${s.label} ${format(s.values[i]!)}${range}`;
                        });
                    const note = basis?.(i);
                    const title = [label, ...lines, note].filter(Boolean).join(" · ");
                    return (
                        <Tooltip key={i} title={title} open={hover === i}>
                            <rect
                                x={x(i) - band / 2}
                                y={M.top}
                                width={band}
                                height={plotH}
                                fill="transparent"
                                tabIndex={0}
                                role="img"
                                aria-label={title}
                                onMouseEnter={() => setHover(i)}
                                onMouseLeave={() => setHover(null)}
                                onFocus={() => setHover(i)}
                                onBlur={() => setHover(null)}
                            />
                        </Tooltip>
                    );
                })}
                {labels.map((label, i) =>
                    shown.has(i) ? (
                        <text
                            key={i}
                            x={labelX(x(i), label, width)}
                            y={height - 6}
                            textAnchor="middle"
                        >
                            {label}
                        </text>
                    ) : null,
                )}
            </svg>
        </div>
    );
}

/** A plain line for a card or a table row; the last point is marked. */
export function Spark({
    values,
    color,
    width = 96,
    height = 26,
    label,
}: {
    values: (number | null)[];
    color: string;
    width?: number;
    height?: number;
    label: string;
}) {
    const points = values
        .map((v, i) => ({ v, i }))
        .filter((p): p is { v: number; i: number } => p.v !== null);
    if (points.length < 2) return null;
    const x = (i: number) => 3 + ((width - 6) * i) / (values.length - 1);
    const y = (v: number) => 3 + (height - 6) * (1 - Math.min(1, Math.max(0, v)));
    const last = points[points.length - 1]!;
    return (
        <svg width={width} height={height} role="img" aria-label={label}>
            <path
                d={`M ${points.map((p) => `${x(p.i)} ${y(p.v)}`).join(" L ")}`}
                style={{ fill: "none", stroke: color, strokeWidth: 2, strokeLinejoin: "round" }}
            />
            <circle cx={x(last.i)} cy={y(last.v)} r={3} style={{ fill: color }} />
        </svg>
    );
}
