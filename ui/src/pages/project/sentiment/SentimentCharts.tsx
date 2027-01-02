/**
 * The Sentiment charts (ADR 0044). A bar is always the three parts of the
 * scored sentences; the shares are the server's. A brand nobody has scored is
 * named in words, never drawn as an empty bar.
 */
import { useMemo, type ReactNode } from "react";
import { Col, Row } from "antd";
import type { BrandSentimentView, SentimentBrand, SentimentTally } from "@/api/endpoints";
import { num, pct, pctRange } from "@/app/format";
import { EngineDot } from "@/components/EngineTag";
import {
    ChartCard,
    DivergingBars,
    HeatGrid,
    Legend,
    engineName,
    engineShort,
    orderEngines,
} from "@/components/viz";
import { THIN_SENTENCES } from "@/lib/brandView";
import { rate } from "@/lib/exports/doc";
import { SENTIMENT, SENTIMENT_LEGEND } from "@/lib/sentiment";

const RIVALS_DRAWN = 8;
const TOPICS_DRAWN = 12;

const thinNote = (noun: string) =>
    `A ${noun} with fewer than ${THIN_SENTENCES} sentences can swing on one of them: read its counts.`;

interface SplitRow {
    key: string;
    name: string;
    mark?: ReactNode;
    tally: SentimentTally;
}

/** Negative, neutral and positive sentences, one bar a row. */
function Split({
    title,
    basis,
    label,
    noun,
    rows,
    drawn = rows,
    notes = [],
    empty,
}: {
    title: string;
    basis: string;
    label: string;
    noun: string;
    /** Every row, for the table view and the file. */
    rows: SplitRow[];
    drawn?: SplitRow[];
    notes?: string[];
    empty: string;
}) {
    const said = [
        ...notes,
        ...(drawn.some((r) => r.tally.scored < THIN_SENTENCES) ? [thinNote(noun)] : []),
    ];
    const count = (key: "negative" | "neutral" | "positive", id: string) => ({
        title: key.charAt(0).toUpperCase() + key.slice(1),
        key: id,
        align: "right" as const,
        kind: "number" as const,
        value: (r: SplitRow) => r.tally[key],
        render: (r: SplitRow) => num(r.tally[key]),
    });
    const share = (heading: string, key: "favourable" | "critical", id: string) => ({
        title: heading,
        key: id,
        align: "right" as const,
        kind: "rate" as const,
        value: (r: SplitRow) => rate(r.tally[key].rate, r.tally[key], r.tally[key]),
        render: (r: SplitRow) =>
            `${pct(r.tally[key].rate, 1)} (likely ${pctRange(r.tally[key].low, r.tally[key].high)})`,
    });
    return (
        <ChartCard<SplitRow>
            title={title}
            basis={rows.length ? basis : undefined}
            label={label}
            empty={empty}
            note={said.length ? said.join(" ") : undefined}
            exportAs={{
                shape: "stacked",
                series: ["n", "u", "o"],
                colours: { n: SENTIMENT.negative, u: SENTIMENT.neutral, o: SENTIMENT.positive },
            }}
            table={{
                rowKey: (r) => r.key,
                rows,
                columns: [
                    {
                        title: noun.charAt(0).toUpperCase() + noun.slice(1),
                        key: "name",
                        render: (r) => r.name,
                    },
                    count("negative", "n"),
                    count("neutral", "u"),
                    count("positive", "o"),
                    {
                        title: "Sentences",
                        key: "t",
                        align: "right",
                        kind: "number",
                        value: (r) => r.tally.scored,
                        render: (r) => num(r.tally.scored),
                    },
                    share("Positive %", "favourable", "fp"),
                    share("Negative %", "critical", "np"),
                ],
            }}
        >
            <Legend items={SENTIMENT_LEGEND} />
            <DivergingBars
                unit="sentences"
                colors={SENTIMENT}
                rows={drawn.map(({ key, name, mark, tally }) => ({
                    key,
                    label: (
                        <>
                            {mark}
                            <span className="pe-viz-text" title={name}>
                                {name}
                            </span>
                            <small className="pe-viz-num pe-viz-count">{num(tally.scored)}</small>
                        </>
                    ),
                    labelText: name,
                    negative: tally.negative,
                    neutral: tally.neutral,
                    positive: tally.positive,
                    shares: {
                        negative: tally.critical.rate ?? 0,
                        neutral: tally.neutral_share ?? 0,
                        positive: tally.favourable.rate ?? 0,
                    },
                }))}
            />
        </ChartCard>
    );
}

function ByBrand({ view }: { view: BrandSentimentView }) {
    const rows = view.brands.map((b) => ({ key: b.brand, name: b.brand, tally: b.tally }));
    const own = view.brands.filter((b) => b.owner === "client").length;
    const drawn = rows.slice(0, own + RIVALS_DRAWN);
    const notes: string[] = [];
    if (view.not_scored.length > 0) {
        const names = view.not_scored.slice(0, 4).join(", ");
        const more = view.not_scored.length > 4 ? ` and ${view.not_scored.length - 4} more` : "";
        notes.push(
            `Not scored, so not drawn: ${names}${more}. Their sentences have not been read; that is not a bad score.`,
        );
    }
    if (rows.length > drawn.length)
        notes.push(`${num(rows.length - drawn.length)} more scored rivals are in the table only.`);
    return (
        <Split
            title="Sentiment by brand"
            basis="Scored sentences about each tracked brand. The number beside a name is its sentences."
            label="Scored sentences about each tracked brand, split into negative, neutral and positive."
            noun="brand"
            rows={rows}
            drawn={drawn}
            notes={notes}
            empty={
                view.not_scored.length
                    ? "No sentence about a tracked brand has been scored in this scope. Scoring is a paid pass an owner starts."
                    : "No tracked brand is named in this scope."
            }
        />
    );
}

function ByPlatform({ view }: { view: BrandSentimentView }) {
    const found = new Map(view.platforms.map((p) => [p.engine, p.tally]));
    const rows = orderEngines([...found.keys()])
        .map((engine) => ({
            key: engine,
            name: engineName(engine),
            mark: <EngineDot engine={engine} />,
            tally: found.get(engine)!,
        }))
        .filter((r) => r.tally.scored > 0);
    return (
        <Split
            title={`Sentiment about ${view.scope.brand}, by platform`}
            basis="The same sentences, by the platform that wrote them."
            label="Scored sentences about the brand on each platform, split into negative, neutral and positive."
            noun="platform"
            rows={rows}
            empty="No sentence about the brand has been scored in this scope."
        />
    );
}

function ByTopic({ view }: { view: BrandSentimentView }) {
    const rows = view.topics.map((t) => ({ key: t.topic, name: t.topic, tally: t.tally }));
    const drawn = rows.slice(0, TOPICS_DRAWN);
    return (
        <Split
            title={`Sentiment about ${view.scope.brand}, by topic`}
            basis="By the topic of the question asked; the most negative sentences first."
            label="Scored sentences about the brand for each topic, split into negative, neutral and positive."
            noun="topic"
            rows={rows}
            drawn={drawn}
            notes={
                rows.length > drawn.length
                    ? [`${num(rows.length - drawn.length)} more topics are in the table only.`]
                    : []
            }
            empty="No sentence about the brand has been scored in this scope."
        />
    );
}

interface Cell {
    brand: string;
    engine: string;
    tally: SentimentTally;
}

function BrandPlatformGrid({ view }: { view: BrandSentimentView }) {
    const cells = useMemo(
        () =>
            new Map(
                view.brands.flatMap((b: SentimentBrand) =>
                    b.engines.map((e): [string, Cell] => [
                        `${b.brand}|${e.engine}`,
                        { brand: b.brand, ...e },
                    ]),
                ),
            ),
        [view.brands],
    );
    const drawn = view.brands.slice(0, RIVALS_DRAWN + 1);
    return (
        <ChartCard<Cell>
            title="Positive sentences, by brand and platform"
            basis="Positive sentences over all scored ones. Hover a cell for its counts."
            exportAs="none"
            label="Share of scored sentences that are positive, for each brand on each platform."
            empty="No sentence about a tracked brand has been scored in this scope."
            note="A dash is a platform with no scored sentence about the brand, not a zero."
            table={{
                rowKey: (c) => `${c.brand}|${c.engine}`,
                rows: [...cells.values()],
                columns: [
                    { title: "Brand", key: "b", render: (c) => c.brand },
                    { title: "Platform", key: "p", render: (c) => engineName(c.engine) },
                    {
                        title: "Sentences",
                        key: "t",
                        align: "right",
                        kind: "number",
                        value: (c) => c.tally.scored,
                        render: (c) => num(c.tally.scored),
                    },
                    {
                        title: "Positive %",
                        key: "o",
                        align: "right",
                        kind: "rate",
                        value: (c) =>
                            rate(c.tally.favourable.rate, c.tally.favourable, c.tally.favourable),
                        render: (c) => pct(c.tally.favourable.rate),
                    },
                    {
                        title: "Negative %",
                        key: "n",
                        align: "right",
                        kind: "rate",
                        value: (c) =>
                            rate(c.tally.critical.rate, c.tally.critical, c.tally.critical),
                        render: (c) => pct(c.tally.critical.rate),
                    },
                ],
            }}
        >
            <HeatGrid
                rows={drawn.map((b) => ({ key: b.brand, label: b.brand }))}
                cols={orderEngines(view.scope.engines).map((key) => ({
                    key,
                    label: engineShort(key),
                }))}
                corner="Brand"
                labelWidth={170}
                scale={["0%", "100%"]}
                cell={(brand, engine) => {
                    const where = `${brand.label} on ${engineName(engine.key)}`;
                    const tally = cells.get(`${brand.key}|${engine.key}`)?.tally;
                    if (!tally)
                        return { t: null, text: "—", title: `${where}: no scored sentence` };
                    return {
                        t: tally.favourable.rate ?? 0,
                        text: pct(tally.favourable.rate),
                        title: `${where}: ${num(tally.positive)} positive, ${num(tally.neutral)} neutral and ${num(tally.negative)} negative of ${num(tally.scored)} sentences`,
                    };
                }}
            />
        </ChartCard>
    );
}

export function SentimentCharts({ view }: { view: BrandSentimentView }) {
    return (
        <section aria-label="Sentiment charts" data-testid="sentiment-charts">
            <Row gutter={[12, 12]}>
                <Col xs={24} xl={12}>
                    <ByBrand view={view} />
                </Col>
                <Col xs={24} xl={12}>
                    <ByPlatform view={view} />
                </Col>
                <Col xs={24} xl={12}>
                    <BrandPlatformGrid view={view} />
                </Col>
                <Col xs={24} xl={12}>
                    <ByTopic view={view} />
                </Col>
            </Row>
        </section>
    );
}
