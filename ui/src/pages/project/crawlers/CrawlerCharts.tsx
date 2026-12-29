/**
 * The Crawler logs dashboard (ADR 0036). Everything here is drawn from the
 * per-day and per-page aggregates; a day no log covers is a hatched gap, never
 * a zero, and nothing that could identify a visitor is on the page (ADR 0022).
 */
import { useMemo, useState } from "react";
import { Col, Row, Segmented } from "antd";
import type { BotSummary, CrawlerLogView } from "@/api/endpoints";
import { fmtDate, num, pct } from "@/app/format";
import {
    ChartCard,
    Donut,
    Funnel,
    Legend,
    ROLE,
    RankedBars,
    TimeColumns,
    Venn,
    overlapRows,
    seriesColor,
    type OverlapRow,
} from "@/components/viz";
import {
    CITED,
    OTHER_BOTS,
    READ,
    UNKNOWN_PURPOSE,
    dailyByBot,
    dailyByPurpose,
    pageFunnel,
    purposeTotals,
    readAndCited,
    type DailySplit,
    type PurposeTotal,
} from "@/lib/crawlerCharts";
import { chart, table, type Field } from "@/lib/exports/doc";
import { PURPOSE } from "@/lib/crawlerLog";

/** One colour per purpose, the same in every chart of this page. */
const PURPOSE_COLOR: Record<string, string> = {
    index: seriesColor(0),
    live_fetch: seriesColor(1),
    training: seriesColor(2),
};

const purposeLabel = (purpose: string) =>
    purpose === UNKNOWN_PURPOSE ? "Unclassified" : (PURPOSE[purpose]?.label ?? purpose);
const purposeColor = (purpose: string) => PURPOSE_COLOR[purpose] ?? ROLE.other;

export function CrawlerCharts({ view }: { view: CrawlerLogView }) {
    const bots = view.by_bot ?? [];
    return (
        <section aria-label="Dashboard" data-testid="crawler-charts">
            <Row gutter={[16, 16]}>
                <Col span={24}>
                    <DailyFetches view={view} bots={bots} />
                </Col>
                <Col xs={24} xl={10}>
                    <PurposeShare bots={bots} />
                </Col>
                <Col xs={24} xl={14}>
                    <CrawlerRank bots={bots} />
                </Col>
                <Col xs={24} xl={14}>
                    <PageFunnel view={view} />
                </Col>
                <Col xs={24} xl={10}>
                    <ReadOrCited view={view} />
                </Col>
            </Row>
        </section>
    );
}

function DailyFetches({ view, bots }: { view: CrawlerLogView; bots: BotSummary[] }) {
    const [split, setSplit] = useState<"purpose" | "crawler">("purpose");
    const daily = useMemo(() => view.daily ?? [], [view.daily]);
    const data = useMemo(
        () => (split === "purpose" ? dailyByPurpose(daily, bots) : dailyByBot(daily, bots)),
        [split, daily, bots],
    );
    const series = data.keys.map((key, i) =>
        split === "purpose"
            ? { key, label: purposeLabel(key), color: purposeColor(key) }
            : {
                  key,
                  label: key === OTHER_BOTS ? "Other crawlers" : key,
                  color: key === OTHER_BOTS ? ROLE.other : seriesColor(i),
              },
    );
    const gaps = daily.filter((d) => !d.covered).length;
    const covered = daily.length - gaps;
    const total = daily.reduce((sum, d) => sum + (d.covered ? d.hits : 0), 0);
    return (
        <ChartCard
            title="Fetches per day"
            basis={
                covered
                    ? `${num(total)} fetches on the ${num(covered)} day${covered === 1 ? "" : "s"} a log covers.`
                    : undefined
            }
            empty="No uploaded log covers a day in this window. Choose a longer window."
            label={`Crawler fetches per day, stacked by ${split}. Days no log covers are drawn as gaps.`}
            note={
                gaps > 0
                    ? "Hatched columns are days no uploaded log covers — not days without crawlers."
                    : undefined
            }
            exportText={{
                note: gaps
                    ? `"no log" marks the ${num(gaps)} days no uploaded log covers. They are not days without crawlers.`
                    : "",
            }}
            exportAs={{
                shape: "stacked",
                series: data.keys,
                colours: Object.fromEntries(series.map((s) => [s.key, s.color])),
                limit: 60,
            }}
            exportMore={() => [
                dailyBlock(
                    split === "purpose"
                        ? "Fetches per day, by crawler"
                        : "Fetches per day, by purpose",
                    split === "purpose" ? dailyByBot(daily, bots) : dailyByPurpose(daily, bots),
                    (key) => (key === OTHER_BOTS ? "Other crawlers" : purposeLabel(key)),
                ),
            ]}
            extra={
                <Segmented
                    size="small"
                    value={split}
                    onChange={(v) => setSplit(v as "purpose" | "crawler")}
                    options={[
                        { value: "purpose", label: "By purpose" },
                        { value: "crawler", label: "By crawler" },
                    ]}
                />
            }
            table={{
                rowKey: (p) => p.day,
                rows: covered ? data.points : [],
                columns: [
                    {
                        title: "Day",
                        key: "d",
                        render: (p) => fmtDate(p.day),
                        value: (p) => p.day,
                        kind: "date",
                    },
                    ...series.map((s) => ({
                        title: s.label,
                        key: s.key,
                        align: "right" as const,
                        render: (p: (typeof data.points)[number]) =>
                            p.covered ? num(p.values[s.key] ?? 0) : "no log",
                    })),
                ],
            }}
        >
            <Legend items={series} />
            <div data-testid="daily-strip">
                <TimeColumns
                    unit="fetches"
                    height={200}
                    missingLabel="no log covers this day"
                    series={series}
                    points={data.points.map((p) => ({
                        key: p.day,
                        label: fmtDate(p.day),
                        values: p.values,
                        missing: !p.covered,
                    }))}
                />
            </div>
        </ChartCard>
    );
}

/** The split the card is not showing, for a download that holds both. */
function dailyBlock(title: string, data: DailySplit, name: (key: string) => string) {
    const source = table(
        title,
        data.points,
        [
            { title: "Day", kind: "date", value: (p) => p.day },
            ...data.keys.map((key): Field<DailySplit["points"][number]> => ({
                title: name(key),
                kind: "number",
                blank: "no log",
                value: (p) => (p.covered ? (p.values[key] ?? 0) : null),
            })),
        ],
        { note: "The same fetches as the table before, split another way." },
    );
    return chart(source, {
        shape: "stacked",
        series: data.keys.map((_, i) => ({ column: i + 1 })),
        limit: 60,
    });
}

function PurposeShare({ bots }: { bots: BotSummary[] }) {
    const rows = useMemo(() => purposeTotals(bots), [bots]);
    return (
        <ChartCard<PurposeTotal>
            title="What the crawlers came for"
            basis={
                rows.length
                    ? "Fetches by the purpose each crawler declares; a crawler has one purpose."
                    : undefined
            }
            label="Crawler fetches split by purpose: building a search index, fetching a page live for an answer, or collecting training data."
            empty="No crawler fetch falls in this window."
            note="A live fetch means a person's question sent the crawler to the page just then."
            exportAs={{ shape: "donut", series: ["h"], rowColour: (r) => purposeColor(r.purpose) }}
            table={{
                rowKey: (r) => r.purpose,
                rows,
                columns: [
                    { title: "Purpose", key: "p", render: (r) => purposeLabel(r.purpose) },
                    { title: "Fetches", key: "h", align: "right", render: (r) => num(r.hits) },
                    { title: "Crawlers", key: "b", align: "right", render: (r) => num(r.bots) },
                ],
            }}
        >
            <Donut
                unit="fetches"
                slices={rows.map((r) => ({
                    key: r.purpose,
                    label: purposeLabel(r.purpose),
                    value: r.hits,
                    color: purposeColor(r.purpose),
                }))}
            />
        </ChartCard>
    );
}

function CrawlerRank({ bots }: { bots: BotSummary[] }) {
    const rows = useMemo(
        () => [...bots].filter((b) => b.hits > 0).sort((a, b) => b.hits - a.hits),
        [bots],
    );
    const purposes = purposeTotals(rows).map((t) => t.purpose);
    return (
        <ChartCard<BotSummary>
            title="Crawlers by fetches"
            basis={
                rows.length ? "Every named crawler seen in the window, busiest first." : undefined
            }
            label="Named crawlers ranked by the number of fetches, coloured by purpose, with blocked fetches noted."
            empty="No named crawler fetched a page in this window."
            exportAs={{ shape: "bars", series: ["h"], rowColour: (r) => purposeColor(r.purpose) }}
            table={{
                rowKey: (r) => r.bot,
                rows,
                columns: [
                    { title: "Crawler", key: "b", render: (r) => r.bot },
                    { title: "Vendor", key: "v", render: (r) => r.vendor },
                    { title: "Purpose", key: "p", render: (r) => purposeLabel(r.purpose) },
                    { title: "Fetches", key: "h", align: "right", render: (r) => num(r.hits) },
                    { title: "Blocked", key: "x", align: "right", render: (r) => num(r.blocked) },
                    { title: "Pages", key: "g", align: "right", render: (r) => num(r.pages) },
                ],
            }}
        >
            <Legend
                items={purposes.map((p) => ({
                    key: p,
                    label: purposeLabel(p),
                    color: purposeColor(p),
                }))}
            />
            <RankedBars
                wide
                rows={rows.map((r) => ({
                    key: r.bot,
                    label: <span className="pe-viz-text">{r.bot}</span>,
                    labelText: r.bot,
                    value: r.hits,
                    color: purposeColor(r.purpose),
                    aside: r.blocked > 0 ? `${num(r.blocked)} blocked` : undefined,
                    detail: `${r.vendor} · ${purposeLabel(r.purpose)} · ${num(r.pages)} pages${
                        r.blocked > 0 ? ` · ${num(r.blocked)} blocked` : ""
                    }`,
                }))}
            />
        </ChartCard>
    );
}

function PageFunnel({ view }: { view: CrawlerLogView }) {
    const counts = useMemo(() => pageFunnel(view.pages ?? []), [view.pages]);
    const stages = [
        { key: "fetched", label: "Pages a crawler requested", value: counts.fetched },
        {
            key: "served",
            label: "Served successfully",
            value: counts.served,
            note: "the rest were only ever blocked, redirected or in error",
        },
        {
            key: "cited",
            label: "Then cited by a platform",
            value: counts.cited,
            note: "cited at the same address or as a close variant",
        },
    ];
    return (
        <ChartCard
            title="From fetch to citation"
            basis={
                counts.fetched
                    ? `${num(counts.fetched)} pages${
                          counts.assets > 0
                              ? `; ${num(counts.assets)} asset files are left out`
                              : ""
                      }. Each stage is counted inside the one before.`
                    : undefined
            }
            label="Pages crawlers requested, the ones served successfully, and of those the ones a platform then cited."
            empty="No page was fetched in this window."
            exportAs={{ shape: "bars", series: ["v"] }}
            table={{
                rowKey: (s) => s.key,
                rows: counts.fetched ? stages : [],
                columns: [
                    { title: "Stage", key: "l", render: (s) => s.label },
                    { title: "Pages", key: "v", align: "right", render: (s) => num(s.value) },
                    {
                        title: "Of all requested",
                        key: "s",
                        align: "right",
                        render: (s) => pct(counts.fetched ? s.value / counts.fetched : null),
                    },
                ],
            }}
        >
            <Funnel unit="pages" stages={stages} />
        </ChartCard>
    );
}

function ReadOrCited({ view }: { view: CrawlerLogView }) {
    const { overlap, reported } = useMemo(() => readAndCited(view.pages ?? []), [view.pages]);
    const sets = [
        { key: READ, label: "Read for an answer", color: seriesColor(1) },
        { key: CITED, label: "Cited", color: ROLE.client },
    ];
    return (
        <ChartCard<OverlapRow>
            title="Read, cited, or both"
            basis={
                overlap.total && reported
                    ? `${num(overlap.total)} fetched pages. ${num(overlap.none)} were neither read nor cited.`
                    : undefined
            }
            label="Fetched pages grouped by whether a platform read them while answering, cited them, or both."
            empty={
                overlap.total === 0
                    ? "No page was fetched in this window."
                    : "No platform in this window reports which pages it read."
            }
            note="Only ChatGPT reports the pages it read, so a page read by another platform shows as cited only. Circle sizes are not to scale; read the numbers."
            exportText={{
                note: "Only ChatGPT reports the pages it read, so a page read by another platform shows as cited only.",
            }}
            exportAs={{ shape: "bars", series: ["c"] }}
            table={{
                rowKey: (r) => r.key,
                rows:
                    overlap.total && reported
                        ? overlapRows(sets, overlap, "Neither read nor cited")
                        : [],
                columns: [
                    { title: "Pages that were", key: "l", render: (r) => r.label },
                    { title: "Pages", key: "c", align: "right", render: (r) => num(r.count) },
                    { title: "Share", key: "s", align: "right", render: (r) => pct(r.share) },
                ],
            }}
        >
            <Venn sets={sets} overlap={overlap} unit="pages" />
        </ChartCard>
    );
}
