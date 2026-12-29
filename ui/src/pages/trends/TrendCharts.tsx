/**
 * The Trends dashboard (ADR 0036), on the x axis of the two rate charts above
 * it. The rate charts answer "how often"; these answer "on how many prompts",
 * "how high up", and, for one prompt, "how sure".
 */
import { Col, Row } from "antd";
import type { Engine } from "@/api/endpoints";
import { num, pct, pctRange } from "@/app/format";
import {
    ChartCard,
    Legend,
    LineChart,
    engineColor,
    engineName,
    engineShort,
    type LegendItem,
    type LineMarker,
    type VizColumn,
} from "@/components/viz";
import {
    breadthShare,
    type ModelChange,
    type PromptBand,
    type TrendFrame,
} from "@/lib/trendCharts";
import type { TrendMetric } from "@/lib/trends";

type Basis = "run" | "consolidated";

const place = (v: number) => `#${Math.round(v * 10) / 10}`;

function changeText(changes: ModelChange[], index: number): string | null {
    const here = changes.filter((c) => c.index === index);
    if (!here.length) return null;
    return here
        .map((c) => `${engineShort(c.engine)} model changed from ${c.from} to ${c.to}`)
        .join("; ");
}

const markersOf = (changes: ModelChange[]): LineMarker[] =>
    [...new Set(changes.map((c) => c.index))].map((index) => ({ index, label: "Model changed" }));

function legendOf(engines: Engine[], changes: ModelChange[]): LegendItem[] {
    const items: LegendItem[] = engines.map((e) => ({
        key: e,
        label: engineShort(e),
        color: engineColor(e),
        shape: "line",
    }));
    if (changes.length)
        items.push({
            key: "model",
            label: "A platform's model changed",
            color: "var(--viz-ink-2)",
            shape: "dash",
        });
    return items;
}

const MODEL_NOTE =
    "A dashed line marks a run where a platform answered with a different model; the points either side of it are not like for like.";

/** Which run each model changed on: a file has no dashed line to hover. */
const modelNotes = (frame: TrendFrame) =>
    frame.changes.length
        ? `Points either side of a model change are not like for like. ${frame.changes
              .map(
                  (c) =>
                      `${frame.labels[c.index]}: ${engineShort(c.engine)} changed from ${c.from} to ${c.to}.`,
              )
              .join(" ")}`
        : "";

const lines = (engines: Engine[]) => ({
    shape: "line" as const,
    series: engines as string[],
    colours: Object.fromEntries(engines.map((e) => [e, engineColor(e)])),
    limit: 60,
});

interface XRow {
    index: number;
    label: string;
}

const xRows = (labels: string[]): XRow[] => labels.map((label, index) => ({ index, label }));

export function TrendCharts({
    basis,
    engines,
    frame,
    band,
    single,
    metric,
}: {
    basis: Basis;
    engines: Engine[];
    frame: TrendFrame;
    /** One prompt across the consolidated windows; null unless one prompt is chosen there. */
    band: PromptBand | null;
    /** One prompt is chosen, so "share of prompts" has nothing to count. */
    single: boolean;
    metric: TrendMetric;
}) {
    return (
        <section aria-label="Dashboard" data-testid="trend-charts">
            <Row gutter={[16, 16]}>
                <Col xs={24} xl={12}>
                    {single ? (
                        <LikelyRange basis={basis} engines={engines} band={band} metric={metric} />
                    ) : (
                        <Breadth basis={basis} engines={engines} frame={frame} />
                    )}
                </Col>
                <Col xs={24} xl={12}>
                    <BestPosition basis={basis} engines={engines} frame={frame} single={single} />
                </Col>
            </Row>
        </section>
    );
}

function Breadth({
    basis,
    engines,
    frame,
}: {
    basis: Basis;
    engines: Engine[];
    frame: TrendFrame;
}) {
    const unit = basis === "run" ? "run" : "window";
    return (
        <ChartCard<XRow>
            title="Share of prompts cited"
            basis={`Per ${unit} and platform: the prompts it cited, out of the prompts it answered. A count of prompts, not a mean of rates.`}
            label={`Share of answered prompts each platform cited, per ${unit}.`}
            empty={`No ${unit} has an answer for these prompts yet.`}
            note={frame.changes.length ? MODEL_NOTE : undefined}
            exportText={{ note: modelNotes(frame) }}
            exportAs={lines(engines)}
            table={{
                rowKey: (r) => String(r.index),
                rows: xRows(frame.labels),
                columns: [
                    { title: basis === "run" ? "Run" : "Window", key: "x", render: (r) => r.label },
                    ...engines.map((e): VizColumn<XRow> => ({
                        title: engineShort(e),
                        key: e,
                        align: "right",
                        render: (r) => {
                            const c = frame.counts[e]?.[r.index];
                            return c
                                ? `${num(c.cited)} of ${num(c.answered)} (${pct(breadthShare(c))})`
                                : "—";
                        },
                    })),
                ],
            }}
        >
            {(engines.length > 1 || frame.changes.length > 0) && (
                <Legend items={legendOf(engines, frame.changes)} />
            )}
            <LineChart
                labels={frame.labels}
                max={1}
                format={(v) => pct(v)}
                markers={markersOf(frame.changes)}
                basis={(i) =>
                    [
                        engines
                            .map((e) => {
                                const c = frame.counts[e]?.[i];
                                return c
                                    ? `${engineShort(e)} ${num(c.cited)} of ${num(c.answered)} prompts`
                                    : null;
                            })
                            .filter(Boolean)
                            .join(", "),
                        changeText(frame.changes, i),
                    ]
                        .filter(Boolean)
                        .join(" · ") || null
                }
                series={engines.map((e) => ({
                    key: e,
                    label: engineName(e),
                    color: engineColor(e),
                    values: (frame.counts[e] ?? []).map((c) => breadthShare(c)),
                }))}
            />
        </ChartCard>
    );
}

function BestPosition({
    basis,
    engines,
    frame,
    single,
}: {
    basis: Basis;
    engines: Engine[];
    frame: TrendFrame;
    single: boolean;
}) {
    const unit = basis === "run" ? "run" : "window";
    const any = engines.some((e) => (frame.rank[e] ?? []).some((v) => v !== null));
    return (
        <ChartCard<XRow>
            title={single ? "Best position when cited" : "Median best position when cited"}
            basis={
                any
                    ? single
                        ? `The highest place among this prompt's citation links, per ${unit}. 1 is the first link; higher on the chart is better.`
                        : `Per ${unit} and platform: the middle value of each cited prompt's highest link. 1 is the first link; higher on the chart is better.`
                    : undefined
            }
            label={`Best position of the brand's link among the citations, per ${unit} and platform; 1 is first.`}
            empty={
                frame.labels.length
                    ? "The brand has not been cited with a link for these prompts yet, so there is no position to draw."
                    : `No ${unit} has an answer for these prompts yet.`
            }
            note={[
                "A gap means the platform did not cite the brand there.",
                frame.changes.length ? MODEL_NOTE : "",
            ]
                .filter(Boolean)
                .join(" ")}
            exportText={{
                // The screen turns this axis over; a file's axis starts at zero.
                basis: `The highest link of each cited prompt, per ${unit} and platform; the middle value where there are several. 1 is the first link, so lower is better.`,
                note: `A dash means the platform did not cite the brand there. ${modelNotes(frame)}`.trim(),
            }}
            exportAs={lines(engines)}
            table={{
                rowKey: (r) => String(r.index),
                rows: any ? xRows(frame.labels) : [],
                columns: [
                    { title: basis === "run" ? "Run" : "Window", key: "x", render: (r) => r.label },
                    ...engines.map((e): VizColumn<XRow> => ({
                        title: engineShort(e),
                        key: e,
                        align: "right",
                        render: (r) => {
                            const v = frame.rank[e]?.[r.index];
                            return v == null ? "—" : place(v);
                        },
                    })),
                ],
            }}
        >
            {(engines.length > 1 || frame.changes.length > 0) && (
                <Legend items={legendOf(engines, frame.changes)} />
            )}
            <LineChart
                invert
                labels={frame.labels}
                format={place}
                markers={markersOf(frame.changes)}
                basis={(i) => changeText(frame.changes, i)}
                series={engines.map((e) => ({
                    key: e,
                    label: engineName(e),
                    color: engineColor(e),
                    values: frame.rank[e] ?? [],
                }))}
            />
        </ChartCard>
    );
}

function LikelyRange({
    basis,
    engines,
    band,
    metric,
}: {
    basis: Basis;
    engines: Engine[];
    band: PromptBand | null;
    metric: TrendMetric;
}) {
    const what = metric === "citation" ? "cited" : "named";
    const labels = band?.labels ?? [];
    // Several bands laid over each other hide one another: draw one or two.
    const banded = engines.length <= 2;
    // Windows consolidated before the range was kept carry a rate and no range.
    const ranged = engines.some((e) =>
        (band?.series[e] ?? []).some((p) => p && p.low != null && p.high != null),
    );
    return (
        <ChartCard<XRow>
            title={`How often this prompt is ${what}, and how sure that is`}
            basis={
                labels.length
                    ? `Per window: the share of this prompt's answers where the brand is ${what}, and the 95% range stored with it.`
                    : undefined
            }
            label={`Share of this prompt's answers where the brand is ${what}, per consolidated window and platform, with the 95% range.`}
            empty={
                basis === "run"
                    ? "A single run holds too few answers to carry a range. Choose Consolidated above to see this prompt's rate with its 95% range."
                    : "No consolidated window holds this prompt yet."
            }
            note={
                !ranged
                    ? "These windows were consolidated before the 95% range was kept, so only the rate is drawn. The next consolidation stores one."
                    : banded
                      ? "The shaded band is the 95% range: with few answers it is wide, and a change inside it is not yet a change."
                      : "Choose one platform above to see its 95% range as a band; the table view lists every range."
            }
            exportText={{
                note: ranged
                    ? "With few answers the 95% range is wide, and a change inside it is not yet a change."
                    : "These windows were consolidated before the 95% range was kept.",
            }}
            exportAs={lines(engines)}
            table={{
                rowKey: (r) => String(r.index),
                rows: xRows(labels),
                columns: [
                    { title: "Window", key: "x", render: (r) => r.label },
                    ...engines.map((e): VizColumn<XRow> => ({
                        title: engineShort(e),
                        key: e,
                        align: "right",
                        render: (r) => {
                            const p = band?.series[e]?.[r.index];
                            if (!p) return "—";
                            const range =
                                p.low != null && p.high != null
                                    ? `, likely ${pctRange(p.low, p.high)}`
                                    : "";
                            return `${pct(p.rate)}${range} · ${num(p.answers)} answers`;
                        },
                    })),
                ],
            }}
        >
            {engines.length > 1 && <Legend items={legendOf(engines, [])} />}
            <LineChart
                labels={labels}
                max={1}
                format={(v) => pct(v)}
                basis={(i) =>
                    engines
                        .map((e) => {
                            const p = band?.series[e]?.[i];
                            return p ? `${engineShort(e)} ${num(p.answers)} answers` : null;
                        })
                        .filter(Boolean)
                        .join(", ") || null
                }
                series={engines.map((e) => {
                    const points = band?.series[e] ?? [];
                    return {
                        key: e,
                        label: engineName(e),
                        color: engineColor(e),
                        values: points.map((p) => p?.rate ?? null),
                        ...(banded
                            ? {
                                  low: points.map((p) => p?.low ?? null),
                                  high: points.map((p) => p?.high ?? null),
                              }
                            : {}),
                    };
                })}
            />
        </ChartCard>
    );
}
