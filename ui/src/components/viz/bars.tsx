/**
 * Bar-shaped charts, drawn as plain HTML so labels wrap and truncate like any
 * other text. Marks follow one spec: thin, rounded at the data end, square at
 * the baseline, a 2px surface gap between touching parts.
 */
import type { CSSProperties, ReactNode } from "react";
import { Tooltip } from "antd";
import { num, pct, pctRange, shareText } from "@/app/format";
import { textWidth } from "./palette";
import { useWidth } from "./Frame";

const tip = (parts: (string | null | undefined | false)[]): string =>
    parts.filter(Boolean).join(" · ");

function AxisRow({ ticks, format }: { ticks: number[]; format: (v: number) => string }) {
    const max = ticks[ticks.length - 1] || 1;
    return (
        <>
            <span />
            <div className="pe-viz-axis-row" aria-hidden>
                {ticks.map((t) => (
                    <span key={t} style={{ left: `${(t / max) * 100}%` }}>
                        {format(t)}
                    </span>
                ))}
            </div>
            <span />
        </>
    );
}

/* ------------------------------------------------------------------ rates */

export interface RateBar {
    name: string;
    value: number | null;
    low?: number | null;
    high?: number | null;
    /** "137 of 300 answers" */
    basis?: string;
    tone?: "solid" | "light";
}

export interface RateRow {
    key: string;
    label: ReactNode;
    labelText: string;
    color: string;
    bars: RateBar[];
    /** A second, quieter figure after a single rate: "3 prompts". */
    aside?: string;
}

/**
 * One or two rates per row, each with its 95% range drawn as a whisker. The
 * range is stored with the rate and never recomputed here (ADR 0020).
 */
export function RateBars({ rows }: { rows: RateRow[] }) {
    return (
        <div className="pe-viz-rows">
            {rows.map((row) => (
                <RateRowView key={row.key} row={row} />
            ))}
            <AxisRow ticks={[0, 0.25, 0.5, 0.75, 1]} format={(v) => pct(v)} />
        </div>
    );
}

function RateRowView({ row }: { row: RateRow }) {
    const single = row.bars.length === 1;
    return (
        <>
            <div className="pe-viz-label">{row.label}</div>
            <div className={single ? undefined : "pe-viz-pair"}>
                {row.bars.map((bar) => {
                    const hasBand =
                        bar.low !== null &&
                        bar.low !== undefined &&
                        bar.high !== null &&
                        bar.high !== undefined;
                    return (
                        <Tooltip
                            key={bar.name}
                            title={tip([
                                `${row.labelText}, ${bar.name.toLowerCase()}: ${pct(bar.value)}`,
                                hasBand && `likely ${pctRange(bar.low, bar.high)}`,
                                bar.basis,
                            ])}
                        >
                            <div className="pe-viz-track pe-viz-track-bg">
                                {bar.value !== null && (
                                    <div
                                        className="pe-viz-bar"
                                        style={{
                                            width: `${Math.min(1, Math.max(0, bar.value)) * 100}%`,
                                            background: row.color,
                                            opacity: bar.tone === "light" ? 0.4 : 1,
                                        }}
                                    />
                                )}
                                {hasBand && (
                                    <div
                                        className="pe-viz-whisker"
                                        style={{
                                            left: `${bar.low! * 100}%`,
                                            width: `${Math.max(0, bar.high! - bar.low!) * 100}%`,
                                        }}
                                    />
                                )}
                                <span
                                    className="pe-viz-hit"
                                    tabIndex={0}
                                    role="img"
                                    aria-label={tip([
                                        `${row.labelText}, ${bar.name.toLowerCase()} ${pct(bar.value)}`,
                                        hasBand && `likely ${pctRange(bar.low, bar.high)}`,
                                    ])}
                                />
                            </div>
                        </Tooltip>
                    );
                })}
            </div>
            <div className={single ? "pe-viz-value" : "pe-viz-pair pe-viz-value"}>
                {row.bars.map((bar) => (
                    <span key={bar.name} style={{ lineHeight: single ? undefined : "10px" }}>
                        {pct(bar.value)}
                    </span>
                ))}
                {single && row.aside && <small>{row.aside}</small>}
            </div>
        </>
    );
}

/* ----------------------------------------------------------------- ranked */

export interface RankedRow {
    key: string;
    label: ReactNode;
    labelText: string;
    value: number;
    color?: string;
    /** Extra words for the tooltip: "12 prompts · rival". */
    detail?: string;
    /** A second, quieter figure after the value. */
    aside?: string;
}

/** Ranked horizontal bars on one baseline: the exact way to compare parts. */
export function RankedBars({
    rows,
    format = num,
    max,
    wide = false,
    onSelect,
}: {
    rows: RankedRow[];
    format?: (v: number) => string;
    max?: number;
    wide?: boolean;
    onSelect?: (key: string) => void;
}) {
    const top = max ?? Math.max(...rows.map((r) => r.value), 0);
    return (
        <div className={`pe-viz-rows${wide ? " pe-viz-rows-wide" : ""}`}>
            {rows.map((row) => (
                <RankedRowView
                    key={row.key}
                    row={row}
                    top={top}
                    format={format}
                    onSelect={onSelect}
                />
            ))}
        </div>
    );
}

function RankedRowView({
    row,
    top,
    format,
    onSelect,
}: {
    row: RankedRow;
    top: number;
    format: (v: number) => string;
    onSelect?: (key: string) => void;
}) {
    const share = top > 0 ? Math.max(0, row.value) / top : 0;
    const label = tip([`${row.labelText}: ${format(row.value)}`, row.detail]);
    return (
        <>
            <div className="pe-viz-label">{row.label}</div>
            <Tooltip title={label}>
                <div className="pe-viz-track">
                    <div
                        className="pe-viz-bar"
                        style={{
                            width: `max(2px, ${share * 100}%)`,
                            background: row.color ?? "var(--viz-s1)",
                        }}
                    />
                    <span
                        className="pe-viz-hit"
                        tabIndex={0}
                        role={onSelect ? "button" : "img"}
                        aria-label={label}
                        style={onSelect ? { cursor: "pointer" } : undefined}
                        onClick={onSelect ? () => onSelect(row.key) : undefined}
                        onKeyDown={
                            onSelect
                                ? (e) => {
                                      if (e.key === "Enter" || e.key === " ") {
                                          e.preventDefault();
                                          onSelect(row.key);
                                      }
                                  }
                                : undefined
                        }
                    />
                </div>
            </Tooltip>
            <div className="pe-viz-value">
                {format(row.value)}
                {row.aside && <small>{row.aside}</small>}
            </div>
        </>
    );
}

/* ---------------------------------------------------------------- stacked */

export interface StackSeries {
    key: string;
    label: string;
    color: string;
}

export interface StackRow {
    key: string;
    label: ReactNode;
    labelText: string;
    values: Record<string, number>;
}

/** Several wholes on one shared 0 to 100% axis, each split into the same parts. */
export function StackedBars({
    rows,
    series,
    unit,
}: {
    rows: StackRow[];
    series: StackSeries[];
    unit: string;
}) {
    return (
        <div className="pe-viz-rows">
            {rows.map((row) => {
                const total = series.reduce((sum, s) => sum + (row.values[s.key] ?? 0), 0);
                return (
                    <StackRowView
                        key={row.key}
                        row={row}
                        series={series}
                        total={total}
                        unit={unit}
                    />
                );
            })}
            <AxisRow ticks={[0, 0.25, 0.5, 0.75, 1]} format={(v) => pct(v)} />
        </div>
    );
}

function StackRowView({
    row,
    series,
    total,
    unit,
}: {
    row: StackRow;
    series: StackSeries[];
    total: number;
    unit: string;
}) {
    return (
        <>
            <div className="pe-viz-label">{row.label}</div>
            <div className="pe-viz-stack">
                {total > 0 ? (
                    series.map((s) => {
                        const v = row.values[s.key] ?? 0;
                        if (v <= 0) return null;
                        const label = `${row.labelText}, ${s.label.toLowerCase()}: ${num(v)} of ${num(total)} ${unit} (${pct(v / total)})`;
                        return (
                            <Tooltip key={s.key} title={label}>
                                <div
                                    className="pe-viz-seg pe-viz-focus"
                                    tabIndex={0}
                                    role="img"
                                    aria-label={label}
                                    style={{ flex: `${v} 1 0`, background: s.color }}
                                />
                            </Tooltip>
                        );
                    })
                ) : (
                    <div
                        className="pe-viz-seg"
                        style={{ flex: 1, background: "var(--viz-track)" }}
                    />
                )}
            </div>
            <div className="pe-viz-value">
                {num(total)}
                <small>{unit}</small>
            </div>
        </>
    );
}

export interface Segment {
    key: string;
    label: string;
    value: number;
    color: string;
}

/**
 * One whole split into at most six parts, read at a glance. Each block prints
 * its share where the text fits; the legend names the parts.
 */
export function SegBar({ segments, unit }: { segments: Segment[]; unit: string }) {
    const [ref, width] = useWidth<HTMLDivElement>();
    const total = segments.reduce((sum, s) => sum + Math.max(0, s.value), 0);
    if (total <= 0) return null;
    return (
        <div ref={ref} className="pe-viz-stack pe-viz-stack-tall">
            {segments
                .filter((s) => s.value > 0)
                .map((s) => {
                    const share = s.value / total;
                    const text = pct(share);
                    const fits = share * width >= textWidth(text) + 24;
                    const label = `${s.label}: ${num(s.value)} of ${num(total)} ${unit} (${text})`;
                    return (
                        <Tooltip key={s.key} title={label}>
                            <div
                                className="pe-viz-seg pe-viz-focus"
                                tabIndex={0}
                                role="img"
                                aria-label={label}
                                style={{
                                    flex: `${s.value} 1 0`,
                                    background: s.color,
                                }}
                            >
                                {fits ? <span className="pe-viz-seg-text">{text}</span> : null}
                            </div>
                        </Tooltip>
                    );
                })}
        </div>
    );
}

/* -------------------------------------------------------------- diverging */

export interface DivergeRow {
    key: string;
    label: ReactNode;
    labelText: string;
    negative: number;
    neutral: number;
    positive: number;
    /**
     * The shares to print, as the server worked them out. The bar is drawn
     * from the counts either way; without these it prints the counts' shares.
     */
    shares?: { negative: number; neutral: number; positive: number } | undefined;
}

/**
 * An ordered scale (negative, neutral, positive) as a bar centred on the
 * neutral part, so the two ends can be compared across rows.
 */
export function DivergingBars({
    rows,
    unit,
    colors,
}: {
    rows: DivergeRow[];
    unit: string;
    colors: { negative: string; neutral: string; positive: string };
}) {
    const shares = rows.map((r) => {
        const total = r.negative + r.neutral + r.positive;
        return total > 0
            ? {
                  total,
                  neg: r.negative / total,
                  neu: r.neutral / total,
                  pos: r.positive / total,
              }
            : { total: 0, neg: 0, neu: 0, pos: 0 };
    });
    const half = Math.max(...shares.map((s) => Math.max(s.neg, s.pos) + s.neu / 2), 0.0001);
    const k = 50 / half;
    return (
        <div className="pe-viz-rows">
            {rows.map((row, i) => {
                const s = shares[i]!;
                const said = row.shares ?? { negative: s.neg, neutral: s.neu, positive: s.pos };
                const part = (
                    key: string,
                    name: string,
                    count: number,
                    share: number,
                    printed: number,
                    left: number,
                    color: string,
                ) =>
                    share > 0 ? (
                        <Tooltip
                            key={key}
                            title={`${row.labelText}, ${name}: ${num(count)} of ${num(s.total)} ${unit} (${shareText(printed)})`}
                        >
                            <i
                                className="pe-viz-focus"
                                tabIndex={0}
                                role="img"
                                aria-label={`${row.labelText}, ${name} ${shareText(printed)}`}
                                style={{
                                    left: `calc(${left}% + 1px)`,
                                    width: `max(2px, calc(${share * k}% - 2px))`,
                                    background: color,
                                }}
                            />
                        </Tooltip>
                    ) : null;
                return (
                    <Row key={row.key} label={row.label}>
                        <div className="pe-viz-diverge">
                            {part(
                                "neg",
                                "negative",
                                row.negative,
                                s.neg,
                                said.negative,
                                50 - (s.neu / 2 + s.neg) * k,
                                colors.negative,
                            )}
                            {part(
                                "neu",
                                "neutral",
                                row.neutral,
                                s.neu,
                                said.neutral,
                                50 - (s.neu / 2) * k,
                                colors.neutral,
                            )}
                            {part(
                                "pos",
                                "positive",
                                row.positive,
                                s.pos,
                                said.positive,
                                50 + (s.neu / 2) * k,
                                colors.positive,
                            )}
                            <span className="pe-viz-centre" aria-hidden />
                        </div>
                        <div className="pe-viz-value">
                            {s.total > 0 ? shareText(said.negative) : "—"}
                            <small>negative</small>
                        </div>
                    </Row>
                );
            })}
        </div>
    );
}

function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
    return (
        <>
            <div className="pe-viz-label">{label}</div>
            {children}
        </>
    );
}

/* ------------------------------------------------------------------ range */

export interface RangeRow {
    key: string;
    label: ReactNode;
    labelText: string;
    low: number;
    high: number;
    mid: number;
    color: string;
    detail?: string;
}

/**
 * Each row's 95% range against a reference line. A range that crosses the line
 * has not settled on either side of it.
 */
export function RangePlot({
    rows,
    reference,
    referenceLabel,
}: {
    rows: RangeRow[];
    reference: number;
    referenceLabel: string;
}) {
    return (
        <div className="pe-viz-rows pe-viz-rows-wide">
            {rows.map((row) => {
                const label = tip([
                    `${row.labelText}: ${pct(row.mid)}`,
                    `likely ${pctRange(row.low, row.high)}`,
                    row.detail,
                ]);
                return (
                    <Row key={row.key} label={row.label}>
                        <Tooltip title={label}>
                            <div
                                className="pe-viz-range pe-viz-focus"
                                tabIndex={0}
                                role="img"
                                aria-label={label}
                            >
                                <span
                                    className="pe-viz-refline"
                                    style={{ left: `${reference * 100}%` }}
                                    aria-hidden
                                />
                                <i
                                    style={{
                                        left: `${row.low * 100}%`,
                                        width: `max(2px, ${(row.high - row.low) * 100}%)`,
                                        background: row.color,
                                        opacity: 0.45,
                                    }}
                                />
                                <b style={{ left: `${row.mid * 100}%`, background: row.color }} />
                            </div>
                        </Tooltip>
                        <div className="pe-viz-value">
                            {pct(row.mid)}
                            <small>{pctRange(row.low, row.high)}</small>
                        </div>
                    </Row>
                );
            })}
            <AxisRow ticks={[0, 0.25, 0.5, 0.75, 1]} format={(v) => pct(v)} />
            <span />
            <div className="pe-viz-note" style={{ marginTop: 0 }}>
                Dashed line: {referenceLabel}
            </div>
            <span />
        </div>
    );
}

/* ----------------------------------------------------------------- funnel */

export interface FunnelStage {
    key: string;
    label: string;
    value: number;
    /** Why a stage cannot be read as a drop: "only ChatGPT reports this". */
    note?: string;
}

/** Ordered stages on one baseline, each with its share of the stage before. */
export function Funnel({ stages, unit }: { stages: FunnelStage[]; unit: string }) {
    const top = Math.max(...stages.map((s) => s.value), 0);
    return (
        <div className="pe-viz-rows">
            {stages.map((stage, i) => {
                const prev = i > 0 ? stages[i - 1]!.value : null;
                const kept = prev && prev > 0 ? stage.value / prev : null;
                const label = tip([
                    `${stage.label}: ${num(stage.value)} ${unit}`,
                    kept !== null && `${pct(kept)} of the stage before`,
                    stage.note,
                ]);
                return (
                    <Row key={stage.key} label={<span className="pe-viz-text">{stage.label}</span>}>
                        <Tooltip title={label}>
                            <div className="pe-viz-track">
                                <div
                                    className="pe-viz-bar"
                                    style={{
                                        width: `max(2px, ${top > 0 ? (stage.value / top) * 100 : 0}%)`,
                                        background: "var(--viz-s1)",
                                    }}
                                />
                                <span
                                    className="pe-viz-hit"
                                    tabIndex={0}
                                    role="img"
                                    aria-label={label}
                                />
                            </div>
                        </Tooltip>
                        <div className="pe-viz-value">
                            {num(stage.value)}
                            {kept !== null && <small>{pct(kept)} of previous</small>}
                        </div>
                    </Row>
                );
            })}
        </div>
    );
}

/* ----------------------------------------------------------------- bullet */

export interface BulletRow {
    key: string;
    label: ReactNode;
    labelText: string;
    /** The measured figure: the bar. */
    measured: number;
    /** The figure in force today: the solid tick. */
    current: number;
    /** The proposed figure: the open tick. */
    target: number;
}

const tick = (left: number, style: CSSProperties) => (
    <span
        aria-hidden
        style={{
            position: "absolute",
            top: -3,
            bottom: -3,
            left: `${left}%`,
            width: 0,
            marginLeft: -1,
            ...style,
        }}
    />
);

/** A measured value against the figure in force and the proposed one, per row. */
export function BulletBars({ rows, format }: { rows: BulletRow[]; format: (v: number) => string }) {
    return (
        <div className="pe-viz-rows">
            {rows.map((row) => {
                const top = Math.max(row.measured, row.current, row.target) * 1.12 || 1;
                const at = (v: number) => (Math.max(0, v) / top) * 100;
                const label = tip([
                    `${row.labelText}: measured ${format(row.measured)}`,
                    `in force ${format(row.current)}`,
                    `suggested ${format(row.target)}`,
                ]);
                return (
                    <Row key={row.key} label={row.label}>
                        <Tooltip title={label}>
                            <div className="pe-viz-track pe-viz-track-bg">
                                <div
                                    className="pe-viz-bar"
                                    style={{
                                        width: `${at(row.measured)}%`,
                                        background: "var(--viz-s1)",
                                    }}
                                />
                                {tick(at(row.current), { borderLeft: "2px solid var(--viz-ink)" })}
                                {tick(at(row.target), {
                                    borderLeft: "2px dashed var(--viz-ink-2)",
                                })}
                                <span
                                    className="pe-viz-hit"
                                    tabIndex={0}
                                    role="img"
                                    aria-label={label}
                                />
                            </div>
                        </Tooltip>
                        <div className="pe-viz-value">{format(row.measured)}</div>
                    </Row>
                );
            })}
        </div>
    );
}

/* ------------------------------------------------------------------- mini */

/**
 * A few tiny columns for a card: one rate per platform, platform colour. Each
 * column stands in a faint full-height track, so the eye has the 100% to
 * measure against and a rate of zero reads as an empty track, not a short bar.
 */
export function MiniBars({
    items,
}: {
    items: { key: string; label: string; value: number | null; color: string }[];
}) {
    return (
        <span className="pe-viz" style={{ display: "inline-flex", gap: 3, height: 28 }}>
            {items.map((it) => (
                <Tooltip key={it.key} title={`${it.label}: cited ${pct(it.value)}`}>
                    <span
                        role="img"
                        aria-label={`${it.label}: cited ${pct(it.value)}`}
                        style={{
                            width: 9,
                            height: "100%",
                            display: "flex",
                            alignItems: "flex-end",
                            background: "var(--viz-track)",
                            borderRadius: 3,
                            overflow: "hidden",
                        }}
                    >
                        {it.value !== null && it.value > 0 && (
                            <span
                                style={{
                                    width: "100%",
                                    height: `${Math.max(7, Math.min(1, it.value) * 100)}%`,
                                    background: it.color,
                                    borderRadius: "3px 3px 0 0",
                                }}
                            />
                        )}
                    </span>
                </Tooltip>
            ))}
        </span>
    );
}
