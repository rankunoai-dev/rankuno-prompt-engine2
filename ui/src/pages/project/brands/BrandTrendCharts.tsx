/**
 * Each brand over time (ADR 0040): one chart per figure, over the same periods.
 * Brand performance draws four of them, Sentiment the other two (ADR 0044). A week or month nobody ran in breaks the line; it is never
 * drawn as zero. A dashed line marks a period whose questions or platforms
 * differ from the one before, because the points either side of it are not
 * like for like.
 */
import { useState } from "react";
import { Alert, Col, Row, Segmented, Select, Skeleton, Switch, Tooltip, Typography } from "antd";
import type {
    BrandFilters,
    BrandTrend,
    TrendBrand,
    TrendCell,
    TrendGrain,
    TrendPoint,
} from "@/api/endpoints";
import { useBrandTrend } from "@/api/queries";
import { num, pct } from "@/app/format";
import { ExportButton } from "@/components/export";
import {
    ChartCard,
    Legend,
    LineChart,
    ROLE,
    seriesColor,
    type LegendItem,
    type VizColumn,
} from "@/components/viz";
import {
    MAX_RIVALS,
    anyValue,
    cellText,
    changeLabel,
    changeText,
    drawnBrands,
    hasTrend,
    linesOf,
    periodLabel,
    pointBasis,
    pointLabel,
    thinlyScored,
    type BrandMetric,
} from "@/lib/brandTrend";
import { THIN_SENTENCES, counted } from "@/lib/brandView";
import { trendBlocks } from "@/lib/exports/brands";
import { rate, type Cell, type ColumnKind } from "@/lib/exports/doc";

/** Which tab asks: how often a brand is named, or how it is described. */
export type TrendView = "performance" | "sentiment";

interface Metric {
    key: BrandMetric;
    view: TrendView;
    title: string;
    /** What one point counts, given "week" or "month". */
    basis: (unit: TrendGrain) => string;
    label: string;
    empty: string;
    /** Why a drawn brand has no line on this chart. */
    missing: string;
    format: (v: number) => string;
    /** The top of the axis; left out, the axis fits the data. */
    max?: number;
    invert?: boolean;
    kind: ColumnKind;
    decimals?: number;
}

const METRICS: Metric[] = [
    {
        key: "named",
        view: "performance",
        title: "Named in answers over time",
        basis: (unit) =>
            `Per ${unit}: the answers naming the brand, out of every answer of that ${unit}. The band is your 95% range.`,
        label: "Share of answers naming each brand, period by period.",
        empty: "No drawn brand is named in any period.",
        missing: "Never named, so not drawn",
        format: (v) => pct(v),
        max: 1,
        kind: "rate",
    },
    {
        key: "share",
        view: "performance",
        title: "Share of mentions over time",
        basis: (unit) =>
            `Per ${unit}: the brand's answers over the same count for every tracked brand. All tracked brands add to 100%, drawn here or not.`,
        label: "Each brand's share of all tracked mentions, period by period.",
        empty: "No tracked brand is named in any period.",
        missing: "Never named, so not drawn",
        format: (v) => pct(v),
        kind: "percent",
        decimals: 1,
    },
    {
        key: "order",
        view: "performance",
        title: "Average place over time",
        basis: (unit) =>
            `Per ${unit}: where the brand comes among the tracked brands of the answers naming it. 1 is named first, so higher on the chart is better.`,
        label: "Average place of each brand among the tracked brands, period by period.",
        empty: "No drawn brand is named in any period, so none has a place.",
        missing: "Never named, so no place to draw",
        format: (v) => `#${Math.round(v * 10) / 10}`,
        invert: true,
        kind: "number",
        decimals: 1,
    },
    {
        key: "favourable",
        view: "sentiment",
        title: "Positive sentences over time",
        basis: (unit) =>
            `Per ${unit}: positive sentences over all scored sentences about the brand. A ${unit} with no scored sentence is a gap, not a zero. The band is your 95% range.`,
        label: "Share of scored sentences that are positive, for each brand, period by period.",
        empty: "No sentence about the drawn brands has been scored in any period. That is not a bad score.",
        missing: "Not scored in any period, so not drawn",
        format: (v) => pct(v),
        max: 1,
        kind: "rate",
    },
    {
        key: "critical",
        view: "sentiment",
        title: "Negative sentences over time",
        basis: (unit) =>
            `Per ${unit}: negative sentences over all scored sentences about the brand. A ${unit} with no scored sentence is a gap, not a zero. The band is your 95% range.`,
        label: "Share of scored sentences that are negative, for each brand, period by period.",
        empty: "No sentence about the drawn brands has been scored in any period. That is not a bad score.",
        missing: "Not scored in any period, so not drawn",
        format: (v) => pct(v),
        kind: "rate",
    },
    {
        key: "cited",
        view: "performance",
        title: "Links to its site over time",
        basis: (unit) =>
            `Per ${unit}: the answers linking to the brand's own site, out of every answer of that ${unit}. The band is your 95% range.`,
        label: "Share of answers linking to each brand's own site, period by period.",
        empty: "No drawn brand has an answer in any period.",
        missing: "Nothing to draw",
        format: (v) => pct(v),
        max: 1,
        kind: "rate",
    },
];

const UNIT_TITLE: Record<TrendGrain, string> = { week: "Week starting", month: "Month" };
const columnKey = (brand: string) => `brand:${brand}`;

/** The client keeps its own colour; rivals take the palette from its second slot. */
function coloursOf(brands: TrendBrand[]): Map<string, string> {
    const colours = new Map<string, string>();
    let slot = 1;
    for (const b of brands)
        colours.set(b.brand, b.owner === "client" ? ROLE.client : seriesColor(slot++));
    return colours;
}

function cellValue(cell: TrendCell | null | undefined, metric: BrandMetric): Cell {
    if (!cell) return null;
    if (metric === "share") return cell.share;
    if (metric === "order") return cell.order.mean;
    const r = cell[metric];
    return r.total ? rate(r.rate, r, r) : null;
}

interface PeriodRow {
    index: number;
    point: TrendPoint;
}

function TrendCard({
    metric,
    trend,
    brands,
    colours,
}: {
    metric: Metric;
    trend: BrandTrend;
    brands: TrendBrand[];
    colours: Map<string, string>;
}) {
    const { grain, matched } = trend.scope;
    const lines = linesOf(brands, metric.key);
    const drawable = anyValue(lines);
    const absent = lines.filter((l) => l.values.every((v) => v === null)).map((l) => l.label);
    const gaps = trend.points.some((p) => !p.answers);
    const banded = lines.some((l) => l.low);
    const thin = metric.view === "sentiment" ? thinlyScored(brands, THIN_SENTENCES) : [];
    const notes = [
        gaps ? `A break in a line is a ${grain} with no run, not a zero.` : null,
        trend.changes.length
            ? `A dashed line marks a ${grain} whose questions or platforms differ from the one before; the points either side of it are not like for like.`
            : null,
        drawable && absent.length ? `${metric.missing}: ${absent.join(", ")}.` : null,
        thin.length
            ? `Some points rest on fewer than ${THIN_SENTENCES} scored sentences, where one sentence moves the line (${thin.join(", ")}): read their counts in the table view.`
            : null,
    ].filter(Boolean);
    const legend: LegendItem[] = [
        ...brands.map((b): LegendItem => ({
            key: b.brand,
            label: b.owner === "client" ? `${b.brand} (you)` : b.brand,
            color: colours.get(b.brand)!,
            shape: "line",
        })),
        ...(banded
            ? [
                  {
                      key: "band",
                      label: "Your 95% range",
                      color: ROLE.client,
                      shape: "light",
                  } satisfies LegendItem,
              ]
            : []),
        ...(trend.changes.length
            ? [
                  {
                      key: "change",
                      label: "Questions or platforms changed",
                      color: "var(--viz-ink-2)",
                      shape: "dash",
                  } satisfies LegendItem,
              ]
            : []),
    ];
    const rows: PeriodRow[] = trend.points.map((point, index) => ({ index, point }));
    const columns: VizColumn<PeriodRow>[] = [
        {
            title: UNIT_TITLE[grain],
            key: "period",
            render: (r) => pointLabel(r.point, grain, true),
        },
        {
            title: "Answers",
            key: "answers",
            align: "right",
            render: (r) => (r.point.answers ? num(r.point.answers) : "no run"),
            value: (r) => r.point.answers,
            kind: "number",
        },
        ...brands.map((b): VizColumn<PeriodRow> => ({
            title: b.brand,
            key: columnKey(b.brand),
            align: "right",
            render: (r) => cellText(b.points[r.index], metric.key),
            value: (r) => cellValue(b.points[r.index], metric.key),
            kind: metric.kind,
            decimals: metric.decimals,
        })),
    ];
    const basis = `${metric.basis(grain)}${matched ? " Same questions only." : ""}`;
    return (
        <ChartCard<PeriodRow>
            title={metric.title}
            basis={basis}
            label={metric.label}
            empty={metric.empty}
            note={notes.length ? notes.join(" ") : undefined}
            exportAs={{
                shape: "line",
                category: "period",
                series: brands.map((b) => columnKey(b.brand)),
                colours: Object.fromEntries(
                    brands.map((b) => [columnKey(b.brand), colours.get(b.brand)!]),
                ),
            }}
            table={{
                rowKey: (r) => r.point.key,
                rows: drawable ? rows : [],
                columns,
            }}
        >
            <Legend items={legend} />
            <LineChart
                labels={trend.points.map((p) => pointLabel(p, grain))}
                format={metric.format}
                max={metric.max}
                invert={metric.invert}
                markers={trend.changes.map((c) => ({ index: c.index, label: changeLabel(c) }))}
                basis={(i) => {
                    const point = trend.points[i];
                    if (!point) return null;
                    const change = trend.changes.find((c) => c.index === i);
                    return [
                        periodLabel(point.key),
                        pointBasis(point),
                        change ? changeText(change) : null,
                    ]
                        .filter(Boolean)
                        .join(" · ");
                }}
                series={lines.map((l) => ({
                    key: l.key,
                    label: l.label,
                    color: colours.get(l.key)!,
                    values: l.values,
                    low: l.low,
                    high: l.high,
                }))}
            />
        </ChartCard>
    );
}

const GRAINS: { value: TrendGrain; label: string }[] = [
    { value: "week", label: "Weekly" },
    { value: "month", label: "Monthly" },
];

export function BrandTrends({
    projectId,
    filters,
    pageEmpty,
    view = "performance",
}: {
    projectId: string;
    /** The page's own filters. The period is not one of them: a trend reads every period. */
    filters: BrandFilters;
    /** The page above has nothing to compare; with no period to draw either, this says nothing. */
    pageEmpty: boolean;
    view?: TrendView;
}) {
    const [grain, setGrain] = useState<TrendGrain>("week");
    const [matched, setMatched] = useState(false);
    const [picked, setPicked] = useState<string[] | null>(null);
    const {
        data: trend,
        isLoading,
        error,
    } = useBrandTrend(projectId, {
        grain,
        matched,
        from: filters.from,
        to: filters.to,
        engines: filters.engines,
        topic: filters.topic,
        names: filters.names,
    });

    if (pageEmpty && (!trend || !trend.points.length) && !matched) return null;
    const brands = trend ? drawnBrands(trend, picked) : [];
    const rivals = trend ? trend.brands.filter((b) => b.owner !== "client") : [];
    const held = trend ? trend.points.filter((p) => p.answers > 0).length : 0;
    const drawn = trend !== undefined && hasTrend(trend);
    return (
        <section
            aria-label={
                view === "sentiment" ? "Sentiment over time" : "Brand performance over time"
            }
            data-testid="brand-trends"
        >
            <div
                style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    gap: 12,
                    marginBottom: 12,
                }}
            >
                <Typography.Text strong>Over time</Typography.Text>
                <Segmented<TrendGrain>
                    aria-label="Length of a period"
                    size="small"
                    value={grain}
                    onChange={setGrain}
                    options={GRAINS}
                />
                <Tooltip title="Count only the questions asked in every period shown, so a change in the question set cannot move a line.">
                    <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <Switch
                            size="small"
                            checked={matched}
                            onChange={setMatched}
                            aria-label="Same questions only"
                        />
                        <span>Same questions only</span>
                    </label>
                </Tooltip>
                {drawn && rivals.length > 0 && (
                    <span data-testid="trend-rivals">
                        <Select
                            aria-label="Rivals drawn"
                            mode="multiple"
                            size="small"
                            maxCount={MAX_RIVALS}
                            maxTagCount="responsive"
                            placeholder="No rival drawn"
                            value={brands.filter((b) => b.owner !== "client").map((b) => b.brand)}
                            onChange={setPicked}
                            style={{ minWidth: 260, maxWidth: 520 }}
                            options={rivals.map((b) => ({ value: b.brand, label: b.brand }))}
                        />
                    </span>
                )}
                {trend && trend.points.length > 0 && (
                    <>
                        <Typography.Text type="secondary" data-testid="trend-scope">
                            {counted(held, grain)} with a run ·{" "}
                            {counted(trend.scope.answers, "answer")} ·{" "}
                            {counted(trend.scope.prompts, "question")}
                        </Typography.Text>
                        <ExportButton
                            title={
                                view === "sentiment" ? "Sentiment over time" : "Brands over time"
                            }
                            blocks={() => trendBlocks(trend, view)}
                        />
                    </>
                )}
            </div>
            {isLoading ? (
                <Skeleton active paragraph={{ rows: 4 }} />
            ) : error || !trend ? (
                <Alert
                    type="error"
                    showIcon
                    message={
                        error instanceof Error ? error.message : "The trend could not be read."
                    }
                />
            ) : !drawn ? (
                <Alert
                    type="info"
                    showIcon
                    data-testid="no-trend"
                    message={trend.points.length ? "No trend yet" : "Nothing to draw over time"}
                    description={trend.notes[0] ?? "Fewer than two periods hold a run."}
                />
            ) : (
                <>
                    {trend.notes.length > 0 && (
                        <ul
                            data-testid="trend-notes"
                            style={{
                                margin: "0 0 12px",
                                paddingInlineStart: 18,
                                color: "var(--ant-color-text-secondary)",
                                fontSize: 12,
                            }}
                        >
                            {trend.notes.map((note) => (
                                <li key={note}>{note}</li>
                            ))}
                        </ul>
                    )}
                    <Row gutter={[12, 12]}>
                        {METRICS.filter((metric) => metric.view === view).map((metric) => (
                            <Col key={metric.key} xs={24} xl={12}>
                                <TrendCard
                                    metric={metric}
                                    trend={trend}
                                    brands={brands}
                                    colours={coloursOf(brands)}
                                />
                            </Col>
                        ))}
                    </Row>
                </>
            )}
        </section>
    );
}
