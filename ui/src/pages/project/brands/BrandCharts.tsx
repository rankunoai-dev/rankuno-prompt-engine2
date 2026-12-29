/**
 * The Brand performance charts (ADR 0039). One axis per chart: how often, how
 * early and how warmly a brand is named are three figures and stay three. A
 * brand nobody has scored is named in words, never drawn as an empty bar.
 */
import { useMemo } from "react";
import { Col, Row } from "antd";
import type { BrandPerformance, BrandRow, BrandTopic, SourceRow } from "@/api/endpoints";
import { num, pct, pctRange } from "@/app/format";
import {
    Bubble,
    ChartCard,
    DivergingBars,
    HeatGrid,
    Legend,
    ROLE,
    RankedBars,
    RateBars,
    STATUS,
    engineName,
    engineShort,
    orderEngines,
    seriesColor,
} from "@/components/viz";
import { rate } from "@/lib/exports/doc";
import {
    THIN_SENTENCES,
    counted,
    intentsOf,
    orderText,
    ownerWord,
    scoredBrands,
} from "@/lib/brandView";

/** Bars drawn; every brand is in the table view. */
const BRANDS_DRAWN = 12;
const SITES_DRAWN = 10;

const SENTIMENT = {
    negative: STATUS.critical,
    neutral: STATUS.neutral,
    positive: STATUS.good,
};

const OWNER_COLOR: Record<SourceRow["owner"], string> = {
    client: ROLE.client,
    competitor: ROLE.competitor,
    other: seriesColor(2),
    platform: ROLE.other,
};

const roleOf = (b: { owner: string }) => (b.owner === "client" ? ROLE.client : ROLE.competitor);
const namedText = (b: BrandRow) =>
    `${pct(b.named.rate)} (${num(b.named.hits)} of ${num(b.named.total)})`;

const ROLE_LEGEND = [
    { key: "client", label: "You", color: ROLE.client },
    { key: "rival", label: "Tracked rivals", color: ROLE.competitor },
];

export function BrandCharts({ view }: { view: BrandPerformance }) {
    return (
        <section aria-label="Brand comparison charts" data-testid="brand-charts">
            <Row gutter={[12, 12]}>
                <Col xs={24} xl={12}>
                    <NamedBars view={view} />
                </Col>
                <Col xs={24} xl={12}>
                    <OftenAndEarly view={view} />
                </Col>
                <Col xs={24} xl={12}>
                    <PlatformGrid view={view} />
                </Col>
                <Col xs={24} xl={12}>
                    <Described view={view} />
                </Col>
            </Row>
        </section>
    );
}

function NamedBars({ view }: { view: BrandPerformance }) {
    const drawn = view.brands.slice(0, BRANDS_DRAWN);
    const cut = view.brands.length - drawn.length;
    return (
        <ChartCard<BrandRow>
            title="How often each brand is named"
            basis={`Share of ${counted(view.scope.answers, "answer")} naming each tracked brand. The whisker is the 95% range.`}
            exportText={{
                basis: `Share of ${counted(view.scope.answers, "answer")} naming each tracked brand, with its 95% range.`,
            }}
            exportAs={{ shape: "bars", series: ["n"], rowColour: roleOf, limit: BRANDS_DRAWN }}
            label="Share of answers that name each tracked brand, with its 95% range."
            empty="No tracked brand is named in this scope."
            note={
                cut > 0
                    ? `${num(cut)} less named ${cut === 1 ? "brand is" : "brands are"} in the table only.`
                    : undefined
            }
            table={{
                rowKey: (b) => b.brand,
                rows: view.brands,
                columns: [
                    { title: "Brand", key: "b", render: (b) => b.brand },
                    {
                        title: "Named in",
                        key: "n",
                        align: "right",
                        kind: "rate",
                        value: (b) => rate(b.named.rate, b.named, b.named),
                        render: namedText,
                    },
                    {
                        title: "Likely",
                        key: "r",
                        align: "right",
                        render: (b) => pctRange(b.named.low, b.named.high),
                    },
                    {
                        title: "Share of mentions",
                        key: "s",
                        align: "right",
                        kind: "percent",
                        decimals: 1,
                        value: (b) => b.share ?? undefined,
                        render: (b) => pct(b.share, 1),
                    },
                ],
            }}
        >
            <Legend items={ROLE_LEGEND} />
            <RateBars
                rows={drawn.map((b) => ({
                    key: b.brand,
                    label: (
                        <span className="pe-viz-text" title={b.brand}>
                            {b.brand}
                        </span>
                    ),
                    labelText: b.brand,
                    color: roleOf(b),
                    bars: [
                        {
                            name: "Named",
                            value: b.named.rate ?? null,
                            low: b.named.low,
                            high: b.named.high,
                            basis: `${num(b.named.hits)} of ${num(b.named.total)} answers`,
                        },
                    ],
                }))}
            />
        </ChartCard>
    );
}

function OftenAndEarly({ view }: { view: BrandPerformance }) {
    const placed = useMemo(
        () => view.brands.filter((b) => b.order.mean !== null && b.named.hits > 0),
        [view.brands],
    );
    const deepest = Math.max(...placed.map((b) => b.order.mean ?? 1), 2);
    return (
        <ChartCard<BrandRow>
            title="Named often, and named early"
            basis="Each tracked brand by the share of answers naming it and its average place among the tracked brands in those answers. Bubble size is the answers naming it first."
            exportAs={{ shape: "bars", series: ["o"], rowColour: roleOf }}
            exportText={{
                basis: "Average place among the tracked brands of the answers naming each brand; 1 is named first.",
                note: "A place is counted only in answers that name the brand, so read it beside how often that is.",
            }}
            label="Tracked brands placed by how often they are named and how early; bubble size is the number of answers naming the brand first."
            empty="No tracked brand is named in this scope."
            note="Further right is named more often; higher is named earlier. A brand named rarely can still be named first when it is: read both."
            table={{
                rowKey: (b) => b.brand,
                rows: placed,
                columns: [
                    { title: "Brand", key: "b", render: (b) => b.brand },
                    { title: "Named in", key: "n", align: "right", render: namedText },
                    {
                        title: "Average place",
                        key: "o",
                        align: "right",
                        kind: "number",
                        decimals: 1,
                        value: (b) => b.order.mean ?? undefined,
                        render: (b) => orderText(b.order.mean),
                    },
                    {
                        title: "Named first",
                        key: "f",
                        align: "right",
                        render: (b) => `${num(b.order.first)} of ${num(b.order.placed)}`,
                    },
                ],
            }}
        >
            <Legend items={ROLE_LEGEND} />
            <Bubble
                invertY
                xLabel="Share of answers naming the brand"
                yLabel="Average place when named"
                xFormat={(v) => pct(v)}
                yFormat={(v) => (v === 0 ? "" : v.toFixed(v % 1 ? 1 : 0))}
                yMax={Math.ceil(deepest)}
                named={8}
                points={placed.map((b) => ({
                    key: b.brand,
                    label: b.brand,
                    x: b.named.rate ?? 0,
                    y: b.order.mean ?? 0,
                    size: Math.max(1, b.order.first),
                    color: roleOf(b),
                    title: `${b.brand}: named in ${namedText(b)} · average place ${orderText(b.order.mean)} · first in ${num(b.order.first)} of ${num(b.order.placed)} answers`,
                }))}
            />
        </ChartCard>
    );
}

interface GridCell {
    brand: string;
    engine: string;
    cell: BrandRow["engines"][number];
}

function PlatformGrid({ view }: { view: BrandPerformance }) {
    const engines = orderEngines(view.scope.engines).map((key) => ({
        key,
        label: engineShort(key),
    }));
    const drawn = view.brands.slice(0, BRANDS_DRAWN).map((b) => ({ key: b.brand, label: b.brand }));
    const cells = useMemo(() => {
        const out = new Map<string, GridCell>();
        for (const b of view.brands) {
            for (const cell of b.engines) {
                out.set(`${b.brand}|${cell.engine}`, { brand: b.brand, engine: cell.engine, cell });
            }
        }
        return out;
    }, [view.brands]);
    // With nobody named anywhere the scale is the whole range, not "0% to 0%".
    const top = Math.max(...[...cells.values()].map((c) => c.cell.named.rate ?? 0), 0) || 1;
    return (
        <ChartCard<GridCell>
            title="Named, by platform"
            basis="Share of each platform's answers naming the brand. Platforms answer a different number of times, so read each column on its own."
            exportAs="none"
            label="Share of each platform's answers that name each tracked brand."
            empty="No tracked brand is named in this scope."
            table={{
                rowKey: (c) => `${c.brand}|${c.engine}`,
                rows: [...cells.values()],
                columns: [
                    { title: "Brand", key: "b", render: (c) => c.brand },
                    { title: "Platform", key: "p", render: (c) => engineName(c.engine) },
                    {
                        title: "Named in",
                        key: "n",
                        align: "right",
                        kind: "rate",
                        value: (c) => rate(c.cell.named.rate, c.cell.named, c.cell.named),
                        render: (c) =>
                            `${pct(c.cell.named.rate)} (${num(c.cell.named.hits)} of ${num(c.cell.named.total)})`,
                    },
                    {
                        title: "Average place",
                        key: "o",
                        align: "right",
                        kind: "number",
                        decimals: 1,
                        value: (c) => c.cell.order.mean ?? undefined,
                        render: (c) => orderText(c.cell.order.mean),
                    },
                ],
            }}
        >
            <HeatGrid
                rows={drawn}
                cols={engines}
                corner="Brand"
                labelWidth={170}
                scale={["0%", pct(top)]}
                cell={(brand, engine) => {
                    const found = cells.get(`${brand.key}|${engine.key}`)?.cell;
                    if (!found || !found.named.total) {
                        return {
                            t: null,
                            text: "",
                            title: `${brand.label} on ${engineName(engine.key)}: no answer in scope`,
                        };
                    }
                    return {
                        t: Math.min(1, (found.named.rate ?? 0) / top),
                        text: pct(found.named.rate),
                        title: `${brand.label} on ${engineName(engine.key)}: named in ${num(found.named.hits)} of ${num(found.named.total)} answers · average place ${orderText(found.order.mean)}`,
                    };
                }}
            />
        </ChartCard>
    );
}

function Described({ view }: { view: BrandPerformance }) {
    const { shown, notScored, hidden } = useMemo(() => scoredBrands(view.brands), [view.brands]);
    const notes = ["Sentences where the name meant something else are left out."];
    if (notScored.length > 0) {
        const names = notScored.slice(0, 4).join(", ");
        const more = notScored.length > 4 ? ` and ${notScored.length - 4} more` : "";
        notes.push(
            `Not scored, so not drawn: ${names}${more}. Their sentences have not been read; that is not a bad score.`,
        );
    }
    if (shown.some((b) => b.sentiment.favourable.total < THIN_SENTENCES)) {
        notes.push(
            `A brand with fewer than ${THIN_SENTENCES} sentences can swing on one of them: read its counts.`,
        );
    }
    if (hidden > 0) notes.push(`${num(hidden)} more scored rivals are in the table only.`);
    return (
        <ChartCard<BrandRow>
            title="How each brand is described"
            basis={
                shown.length
                    ? "Scored sentences about each brand. The number beside a name is its sentences."
                    : undefined
            }
            exportAs={{
                shape: "stacked",
                series: ["n", "u", "o"],
                colours: { n: SENTIMENT.negative, u: SENTIMENT.neutral, o: SENTIMENT.positive },
            }}
            label="Scored sentences about each tracked brand, split into negative, neutral and positive."
            empty={
                notScored.length
                    ? "No sentence about a tracked brand has been scored in this scope. Scoring is a paid pass an owner starts."
                    : "No tracked brand is named in this scope."
            }
            note={notes.join(" ")}
            table={{
                rowKey: (b) => b.brand,
                rows: view.brands.filter((b) => b.sentiment.favourable.total > 0),
                columns: [
                    { title: "Brand", key: "b", render: (b) => b.brand },
                    {
                        title: "Negative",
                        key: "n",
                        align: "right",
                        render: (b) => num(b.sentiment.negative),
                    },
                    {
                        title: "Neutral",
                        key: "u",
                        align: "right",
                        render: (b) => num(b.sentiment.neutral),
                    },
                    {
                        title: "Positive",
                        key: "o",
                        align: "right",
                        render: (b) => num(b.sentiment.positive),
                    },
                    {
                        title: "Favourable",
                        key: "f",
                        align: "right",
                        kind: "rate",
                        value: (b) =>
                            rate(
                                b.sentiment.favourable.rate,
                                b.sentiment.favourable,
                                b.sentiment.favourable,
                            ),
                        render: (b) => pct(b.sentiment.favourable.rate),
                    },
                    {
                        title: "Answers",
                        key: "a",
                        align: "right",
                        render: (b) => num(b.sentiment.answers),
                    },
                ],
            }}
        >
            <Legend
                items={[
                    { key: "n", label: "Negative", color: SENTIMENT.negative },
                    { key: "u", label: "Neutral", color: SENTIMENT.neutral },
                    { key: "p", label: "Positive", color: SENTIMENT.positive },
                ]}
            />
            <DivergingBars
                unit="sentences"
                colors={SENTIMENT}
                rows={shown.map((b) => ({
                    key: b.brand,
                    label: (
                        <>
                            <span className="pe-viz-text" title={b.brand}>
                                {b.brand}
                            </span>
                            <small className="pe-viz-num pe-viz-count">
                                {num(b.sentiment.favourable.total)}
                            </small>
                        </>
                    ),
                    labelText: b.brand,
                    negative: b.sentiment.negative,
                    neutral: b.sentiment.neutral,
                    positive: b.sentiment.positive,
                }))}
            />
        </ChartCard>
    );
}

interface TopicCell {
    topic: BrandTopic;
    intent: string;
    label: string;
    prompts: number;
}

/** Topics against intent: how the question set is made up. */
export function TopicGrid({ view }: { view: BrandPerformance }) {
    const intents = useMemo(() => intentsOf(view.topics), [view.topics]);
    const rows = view.topics.map((t) => ({ key: t.topic, label: t.topic, topic: t }));
    const top = Math.max(...view.topics.flatMap((t) => Object.values(t.intents)), 1);
    const cells: TopicCell[] = view.topics.flatMap((topic) =>
        intents
            .filter((i) => topic.intents[i.key])
            .map((i) => ({ topic, intent: i.key, label: i.label, prompts: topic.intents[i.key]! })),
    );
    return (
        <ChartCard<TopicCell>
            title="What the questions are about"
            basis={`${counted(view.scope.prompts, "question")} by topic and by what the asker wants. A cell is a number of questions.`}
            exportAs="none"
            label="Number of tracked questions in each topic, split by intent."
            empty="No question in this scope."
            table={{
                rowKey: (c) => `${c.topic.topic}|${c.intent}`,
                rows: cells,
                columns: [
                    { title: "Topic", key: "t", render: (c) => c.topic.topic },
                    { title: "Intent", key: "i", render: (c) => c.label },
                    { title: "Questions", key: "q", align: "right", render: (c) => num(c.prompts) },
                    {
                        title: "Topic's share of questions",
                        key: "s",
                        align: "right",
                        render: (c) => pct(c.topic.share),
                    },
                ],
            }}
        >
            <HeatGrid
                rows={rows}
                cols={intents}
                corner="Topic"
                labelWidth={200}
                wrapHeads
                scale={["0", num(top)]}
                cell={(row, intent) => {
                    const count = row.topic.intents[intent.key] ?? 0;
                    return {
                        t: count / top,
                        text: count ? num(count) : "",
                        title: `${row.label}, ${intent.label.toLowerCase()}: ${num(count)} of its ${num(row.topic.prompts)} questions`,
                    };
                }}
            />
        </ChartCard>
    );
}

/** The most cited sites, coloured by whose they are. */
export function SourceBars({ view }: { view: BrandPerformance }) {
    const rows = view.domains.slice(0, SITES_DRAWN);
    const owners = (["client", "competitor", "other"] as const).filter((o) =>
        rows.some((r) => r.owner === o),
    );
    const words = { client: "Your site", competitor: "A rival's site", other: "Third-party site" };
    return (
        <ChartCard<SourceRow>
            title="Most cited sites"
            basis={
                rows.length
                    ? `The ${num(rows.length)} most cited of ${counted(view.total_domains, "site")}, by citations. ${counted(view.scope.citations, "citation")} in all.`
                    : undefined
            }
            exportAs={{
                shape: "bars",
                series: ["c"],
                rowColour: (r) => OWNER_COLOR[r.owner],
                limit: SITES_DRAWN,
            }}
            label="The most cited sites by number of citations, coloured by whose site each is."
            empty="No answer in this scope links a source."
            table={{
                rowKey: (r) => r.key,
                rows,
                columns: [
                    { title: "Site", key: "d", render: (r) => r.key },
                    { title: "Whose", key: "w", render: ownerWord },
                    {
                        title: "Citations",
                        key: "c",
                        align: "right",
                        render: (r) => num(r.citations),
                    },
                    {
                        title: "Share",
                        key: "s",
                        align: "right",
                        kind: "percent",
                        decimals: 1,
                        value: (r) => r.share ?? undefined,
                        render: (r) => pct(r.share, 1),
                    },
                ],
            }}
        >
            <Legend
                items={owners.map((o) => ({ key: o, label: words[o], color: OWNER_COLOR[o] }))}
            />
            <RankedBars
                wide
                rows={rows.map((r) => ({
                    key: r.key,
                    label: (
                        <span className="pe-viz-text" title={r.key}>
                            {r.key}
                        </span>
                    ),
                    labelText: r.key,
                    value: r.citations,
                    color: OWNER_COLOR[r.owner],
                    aside: pct(r.share, 1),
                    detail: `${ownerWord(r)} · ${counted(r.answers, "answer")} · ${counted(r.prompts, "question")}`,
                }))}
            />
        </ChartCard>
    );
}
