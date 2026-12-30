/**
 * The Overview dashboard (ADR 0036): the same payloads the page already
 * loads, drawn. Every chart counts answers or prompts and says which; every
 * rate carries the 95% range stored with it; every chart has a table view.
 */
import { useMemo, useState } from "react";
import { Col, Row, Segmented } from "antd";
import { useQueries } from "@tanstack/react-query";
import { endpoints, type Insights, type PositionsView, type Project } from "@/api/endpoints";
import { qk, useResults } from "@/api/queries";
import { fmtDate, num, pct, pctRange } from "@/app/format";
import { EngineDot } from "@/components/EngineTag";
import {
    ChartCard,
    DivergingBars,
    Legend,
    LineChart,
    OverlapChart,
    ROLE,
    RankedBars,
    RateBars,
    STATUS,
    StackedBars,
    countOverlap,
    engineColor,
    engineName,
    engineShort,
    orderEngines,
    overlapRows,
    seriesColor,
    type OverlapRow,
} from "@/components/viz";
import {
    SOURCE_CLASS_LABEL,
    changeCounts,
    platformMembership,
    sourceClassesUsed,
    sourceMix,
    windowSeries,
    type ChangeCount,
    type ChangeTone,
    type PresenceMeasure,
} from "@/lib/overviewCharts";

import { overlapBlock } from "@/lib/exports/overlap";

const MAX_WINDOWS = 12;

const SOURCE_COLOR: Record<string, string> = {
    client: ROLE.client,
    competitor: ROLE.competitor,
    publisher: seriesColor(1),
    reference: seriesColor(2),
    forum: seriesColor(3),
    aggregator: seriesColor(4),
    marketplace: seriesColor(5),
    docs: seriesColor(6),
};

const platformLabel = (engine: string) => (
    <>
        <EngineDot engine={engine} />
        <span className="pe-viz-text">{engineShort(engine)}</span>
    </>
);

/** What the answers came from; a stored run is not a crawl of this project. */
function crawlsText({ basis }: Insights): string {
    if (basis.computed_from === "stored_run") return "one stored run";
    return `${basis.crawls} crawl${basis.crawls === 1 ? "" : "s"}`;
}

export function OverviewCharts({
    project,
    insights,
    positions,
}: {
    project: Project;
    insights: Insights;
    positions: PositionsView | undefined;
}) {
    const engines = useMemo(() => orderEngines(project.engines), [project.engines]);
    const health = useMemo(
        () =>
            orderEngines(insights.health.map((h) => h.engine)).map((e) =>
                insights.health.find((h) => h.engine === e)!,
            ),
        [insights.health],
    );
    if (!health.length) return null;
    return (
        <section aria-label="Dashboard" data-testid="overview-charts">
            <Row gutter={[16, 16]}>
                <Col xs={24} xl={14}>
                    <PlatformRates insights={insights} health={health} />
                </Col>
                <Col xs={24} xl={10}>
                    <PlatformOverlap project={project} engines={engines} positions={positions} />
                </Col>
                <Col xs={24} xl={14}>
                    <SourceMix insights={insights} engines={engines} />
                </Col>
                <Col xs={24} xl={10}>
                    <SentimentSplit insights={insights} engines={engines} />
                </Col>
                <Col xs={24} xl={14}>
                    <WindowTrend project={project} engines={engines} positions={positions} />
                </Col>
                <Col xs={24} xl={10}>
                    <Moves insights={insights} />
                </Col>
            </Row>
        </section>
    );
}

function PlatformRates({ insights, health }: { insights: Insights; health: Insights["health"] }) {
    // A platform with no answers has no rate; a 0% bar would read as measured.
    const measured = health.filter((h) => h.samples > 0);
    return (
        <ChartCard
            title="Cited and named, by platform"
            basis={
                measured.length
                    ? `${num(insights.basis.samples)} answers over ${crawlsText(insights)}. The whisker is the 95% range.`
                    : undefined
            }
            label="Share of answers that cite the brand with a link and share that name it, per platform, each with its 95% range."
            empty="Rates appear once the first window of crawls is consolidated."
            exportText={{
                basis: `${num(insights.basis.samples)} answers over ${crawlsText(insights)}, each rate with its 95% range.`,
            }}
            exportAs={{ shape: "bars", series: ["c", "m"] }}
            table={{
                rowKey: (h) => h.engine,
                rows: measured,
                columns: [
                    { title: "Platform", key: "p", render: (h) => engineName(h.engine) },
                    { title: "Cited", key: "c", align: "right", render: (h) => pct(h.cited_rate) },
                    {
                        title: "Likely",
                        key: "cb",
                        align: "right",
                        render: (h) => pctRange(h.cited_rate_low, h.cited_rate_high),
                    },
                    {
                        title: "Named",
                        key: "m",
                        align: "right",
                        render: (h) => pct(h.mention_rate),
                    },
                    {
                        title: "Likely",
                        key: "mb",
                        align: "right",
                        render: (h) => pctRange(h.mention_rate_low, h.mention_rate_high),
                    },
                    { title: "Answers", key: "n", align: "right", render: (h) => num(h.samples) },
                ],
            }}
        >
            <Legend
                items={[
                    { key: "c", label: "Cited with a link", color: "var(--viz-ink-2)" },
                    {
                        key: "m",
                        label: "Named in the answer",
                        color: "var(--viz-ink-2)",
                        shape: "light",
                    },
                ]}
            />
            <RateBars
                rows={measured.map((h) => ({
                    key: h.engine,
                    label: platformLabel(h.engine),
                    labelText: engineName(h.engine),
                    color: engineColor(h.engine),
                    bars: [
                        {
                            name: "Cited",
                            value: h.cited_rate,
                            low: h.cited_rate_low,
                            high: h.cited_rate_high,
                            basis: `${num(h.samples)} answers`,
                        },
                        {
                            name: "Named",
                            value: h.mention_rate,
                            low: h.mention_rate_low,
                            high: h.mention_rate_high,
                            basis: `${num(h.samples)} answers`,
                            tone: "light",
                        },
                    ],
                }))}
            />
        </ChartCard>
    );
}

function PlatformOverlap({
    project,
    engines,
    positions,
}: {
    project: Project;
    engines: string[];
    positions: PositionsView | undefined;
}) {
    const [measure, setMeasure] = useState<PresenceMeasure>("cited");
    const { data: results } = useResults(project.id);
    const membership = useMemo(
        () => platformMembership(positions?.positions, results, engines, measure),
        [positions, results, engines, measure],
    );
    const sets = engines.map((e) => ({ key: e, label: engineShort(e), color: engineColor(e) }));
    const overlap = useMemo(
        () => countOverlap(membership.memberships, engines),
        [membership, engines],
    );
    const verb = measure === "cited" ? "cite" : "name";
    const rows = overlapRows(sets, overlap, `No platform ${verb}s you`);
    // The card shows one measure at a time; a file holds both.
    const otherOverlap = () => {
        const other: PresenceMeasure = measure === "cited" ? "named" : "cited";
        const word = other === "cited" ? "cite" : "name";
        const found = platformMembership(positions?.positions, results, engines, other);
        const counted = countOverlap(found.memberships, engines);
        return overlapBlock(
            `Which platforms ${word} you`,
            counted.total && engines.length >= 2
                ? overlapRows(sets, counted, `No platform ${word}s you`)
                : [],
            {
                first: "Platforms",
                counted: "Prompts",
                note: `A prompt counts when at least half its answers ${word} the brand.`,
            },
        );
    };
    return (
        <ChartCard<OverlapRow>
            title={`Which platforms ${verb} you`}
            basis={
                membership.source === "none"
                    ? undefined
                    : `${num(overlap.total)} prompts, ${
                          membership.source === "consolidation"
                              ? "consolidated verdicts"
                              : "latest stored answers"
                      }. ${num(overlap.none)} on no platform.`
            }
            label={`Tracked prompts grouped by the exact set of platforms that ${verb} the brand.`}
            empty={
                engines.length < 2
                    ? "Overlap needs at least two platforms."
                    : "No prompt has been answered yet."
            }
            extra={
                <Segmented
                    size="small"
                    value={measure}
                    onChange={(v) => setMeasure(v as PresenceMeasure)}
                    options={[
                        { value: "cited", label: "Cited" },
                        { value: "named", label: "Named" },
                    ]}
                />
            }
            note={`A prompt counts when at least half its answers ${verb} the brand.${
                sets.length <= 3 ? " Circle sizes are not to scale; read the numbers." : ""
            }`}
            exportText={{
                note: `A prompt counts when at least half its answers ${verb} the brand.`,
            }}
            exportAs={{ shape: "bars", series: ["c"] }}
            exportMore={() => [otherOverlap()]}
            table={{
                rowKey: (r) => r.key,
                rows: overlap.total && engines.length >= 2 ? rows : [],
                columns: [
                    { title: "Platforms", key: "l", render: (r) => r.label },
                    { title: "Prompts", key: "c", align: "right", render: (r) => num(r.count) },
                    { title: "Share", key: "s", align: "right", render: (r) => pct(r.share) },
                ],
            }}
        >
            {sets.length > 3 && (
                <Legend items={sets.map((s) => ({ key: s.key, label: s.label, color: s.color }))} />
            )}
            <OverlapChart sets={sets} overlap={overlap} unit="prompts" />
        </ChartCard>
    );
}

function SourceMix({ insights, engines }: { insights: Insights; engines: string[] }) {
    const rows = useMemo(
        () => sourceMix(insights.trust_profile, engines),
        [insights.trust_profile, engines],
    );
    const classes = sourceClassesUsed(rows);
    const series = classes.map((c) => ({
        key: c,
        label: SOURCE_CLASS_LABEL[c] ?? c,
        color: SOURCE_COLOR[c] ?? ROLE.other,
    }));
    return (
        <ChartCard
            title="What each platform cites"
            basis="Citations in the answers, split by the kind of site cited."
            exportAs={{
                shape: "stacked",
                series: classes,
                colours: Object.fromEntries(series.map((s) => [s.key, s.color])),
            }}
            label="For each platform, the share of its citations going to the brand's site, rivals and each kind of third-party site."
            table={{
                rowKey: (r) => r.engine,
                rows,
                columns: [
                    { title: "Platform", key: "p", render: (r) => engineName(r.engine) },
                    ...series.map((s) => ({
                        title: s.label,
                        key: s.key,
                        align: "right" as const,
                        render: (r: (typeof rows)[number]) =>
                            r.values[s.key]
                                ? `${num(r.values[s.key])} (${pct((r.values[s.key] ?? 0) / r.total)})`
                                : "—",
                    })),
                ],
            }}
        >
            <Legend items={series.map((s) => ({ key: s.key, label: s.label, color: s.color }))} />
            <StackedBars
                unit="citations"
                series={series}
                rows={rows.map((r) => ({
                    key: r.engine,
                    label: platformLabel(r.engine),
                    labelText: engineName(r.engine),
                    values: r.values,
                }))}
            />
        </ChartCard>
    );
}

function SentimentSplit({ insights, engines }: { insights: Insights; engines: string[] }) {
    const coverage = insights.sentiment_coverage;
    const rows = engines
        .map((e) => insights.sentiment.find((s) => s.engine === e && s.entity === "client"))
        .filter((s): s is NonNullable<typeof s> => !!s && s.positive + s.neutral + s.negative > 0);
    const judged = rows.reduce((sum, r) => sum + r.positive + r.neutral + r.negative, 0);
    return (
        <ChartCard
            title="How the answers describe you"
            basis={
                rows.length
                    ? `${num(judged)} sentences about the brand${coverage?.model ? `, judged by ${coverage.model}` : ""}.`
                    : undefined
            }
            label="Sentences about the brand per platform, split into negative, neutral and positive."
            empty={
                coverage?.configured
                    ? "No sentence about the brand has been judged yet."
                    : "Sentiment is not switched on for this project."
            }
            note="Sentences that turn out not to be about the brand are left out of every share."
            exportAs={{
                shape: "stacked",
                series: ["n", "u", "o"],
                colours: { n: STATUS.critical, u: STATUS.neutral, o: STATUS.good },
            }}
            table={{
                rowKey: (r) => r.engine,
                rows,
                columns: [
                    { title: "Platform", key: "p", render: (r) => engineName(r.engine) },
                    { title: "Negative", key: "n", align: "right", render: (r) => num(r.negative) },
                    { title: "Neutral", key: "u", align: "right", render: (r) => num(r.neutral) },
                    { title: "Positive", key: "o", align: "right", render: (r) => num(r.positive) },
                    {
                        title: "Negative share",
                        key: "s",
                        align: "right",
                        render: (r) =>
                            `${pct(r.negative_share)} (likely ${pctRange(r.negative_share_low, r.negative_share_high)})`,
                    },
                ],
            }}
        >
            <Legend
                items={[
                    { key: "n", label: "Negative", color: STATUS.critical },
                    { key: "u", label: "Neutral", color: STATUS.neutral },
                    { key: "p", label: "Positive", color: STATUS.good },
                ]}
            />
            <DivergingBars
                unit="sentences"
                colors={{
                    negative: STATUS.critical,
                    neutral: STATUS.neutral,
                    positive: STATUS.good,
                }}
                rows={rows.map((r) => ({
                    key: r.engine,
                    label: platformLabel(r.engine),
                    labelText: engineName(r.engine),
                    negative: r.negative,
                    neutral: r.neutral,
                    positive: r.positive,
                }))}
            />
        </ChartCard>
    );
}

const MOVE_TONE: Record<ChangeTone, { label: string; color: string }> = {
    gain: { label: "Gain", color: STATUS.good },
    loss: { label: "Loss", color: STATUS.critical },
    watch: { label: "To watch", color: STATUS.neutral },
};

function Moves({ insights }: { insights: Insights }) {
    const rows = changeCounts(insights.changes);
    const total = rows.reduce((sum, r) => sum + r.count, 0);
    const tones = (["gain", "loss", "watch"] as const).filter((t) =>
        rows.some((r) => r.tone === t),
    );
    return (
        <ChartCard<ChangeCount>
            title="Moves since the last window"
            basis={
                rows.length
                    ? `${num(total)} move${total === 1 ? "" : "s"} between the last two consolidations, one per prompt and platform.`
                    : undefined
            }
            label="How many prompt and platform pairs gained or lost a citation or rank between the last two consolidations."
            empty="Nothing moved, or there is no earlier window to compare with."
            exportAs={{
                shape: "bars",
                series: ["c"],
                rowColour: (r) => MOVE_TONE[r.tone].color,
            }}
            table={{
                rowKey: (r) => r.kind,
                rows,
                columns: [
                    { title: "Move", key: "m", render: (r) => r.label },
                    { title: "Reading", key: "t", render: (r) => MOVE_TONE[r.tone].label },
                    { title: "Count", key: "c", align: "right", render: (r) => num(r.count) },
                ],
            }}
        >
            <Legend
                items={tones.map((t) => ({
                    key: t,
                    label: MOVE_TONE[t].label,
                    color: MOVE_TONE[t].color,
                }))}
            />
            <RankedBars
                rows={rows.map((r) => ({
                    key: r.kind,
                    label: <span className="pe-viz-text">{r.label}</span>,
                    labelText: r.label,
                    value: r.count,
                    color: MOVE_TONE[r.tone].color,
                    detail: MOVE_TONE[r.tone].label,
                }))}
            />
        </ChartCard>
    );
}

function WindowTrend({
    project,
    engines,
    positions,
}: {
    project: Project;
    engines: string[];
    positions: PositionsView | undefined;
}) {
    const history = useMemo(
        () =>
            [...(positions?.history ?? [])]
                .sort((a, b) => b.consolidated_at.localeCompare(a.consolidated_at))
                .slice(0, MAX_WINDOWS),
        [positions?.history],
    );
    const enough = history.length >= 3;
    const queries = useQueries({
        queries: history.map((c) => ({
            queryKey: qk.positions(project.id, c.id),
            queryFn: ({ signal }: { signal: AbortSignal }) =>
                endpoints.positions(project.id, c.id, { signal }),
            enabled: enough,
            staleTime: 5 * 60_000,
        })),
    });
    const views = queries.map((q) => q.data).filter((v): v is PositionsView => !!v);
    const loaded = enough && views.length === history.length;
    const series = loaded ? windowSeries(views, engines, fmtDate) : null;
    const rows = series ? series.labels.map((label, i) => ({ key: series.ids[i]!, label, i })) : [];
    return (
        <ChartCard
            title="Cited rate over time"
            basis={
                series
                    ? `One point per consolidation of ${project.consolidation_runs} crawls; each pools the answers of its window.`
                    : undefined
            }
            label="Share of answers that cite the brand, per platform, across consolidations."
            empty={
                enough
                    ? loaded
                        ? undefined
                        : "Loading the earlier windows…"
                    : `A trend needs three consolidations; this project has ${history.length}. Each takes ${project.consolidation_runs} full crawls.`
            }
            exportAs={{
                shape: "line",
                series: engines,
                colours: Object.fromEntries(engines.map((e) => [e, engineColor(e)])),
            }}
            table={{
                rowKey: (r) => r.key,
                rows,
                columns: [
                    {
                        title: "Window ending",
                        key: "w",
                        render: (r) => r.label,
                        value: (r) => history.find((c) => c.id === r.key)?.consolidated_at,
                        kind: "date",
                    },
                    ...engines.map((e) => ({
                        title: engineShort(e),
                        key: e,
                        align: "right" as const,
                        render: (r: (typeof rows)[number]) => pct(series?.cited[e]?.[r.i]),
                    })),
                    {
                        title: "Answers",
                        key: "n",
                        align: "right" as const,
                        render: (r: (typeof rows)[number]) => num(series?.answers[r.i]),
                    },
                ],
            }}
        >
            {series && (
                <>
                    <Legend
                        items={engines.map((e) => ({
                            key: e,
                            label: engineShort(e),
                            color: engineColor(e),
                        }))}
                    />
                    <LineChart
                        labels={series.labels}
                        format={(v) => pct(v)}
                        max={1}
                        basis={(i) => `${num(series.answers[i])} answers`}
                        series={engines.map((e) => ({
                            key: e,
                            label: engineShort(e),
                            color: engineColor(e),
                            values: series.cited[e] ?? [],
                        }))}
                    />
                </>
            )}
        </ChartCard>
    );
}
