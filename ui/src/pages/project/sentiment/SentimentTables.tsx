/**
 * The words behind the sentiment figures (ADR 0044): what each platform says,
 * the phrases in the praise and the criticism, the sites cited beside them, and
 * every scored sentence. Nothing here is summarised by a model.
 */
import { useMemo, useState, type ReactNode } from "react";
import {
    Card,
    Col,
    Input,
    Row,
    Segmented,
    Select,
    Space,
    Table,
    Tag,
    Tooltip,
    Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import type {
    BrandSentimentView,
    SentimentPhrase,
    SentimentPlatform,
    SentimentSentence,
    SentimentSource,
    SentimentTally,
    VisibilityRate,
} from "@/api/endpoints";
import { fmtDate, hostOf, num, pct, pctRange, shareText } from "@/app/format";
import { ENGINE_LABEL } from "@/app/theme";
import { EngineDot, EngineTag } from "@/components/EngineTag";
import { ExportButton } from "@/components/export";
import { orderEngines } from "@/components/viz";
import { counted, words } from "@/lib/brandView";
import * as file from "@/lib/exports/sentiment";
import { POLARITY_COLOR } from "@/lib/sentiment";

const ALL = "all";
type Tone = SentimentSentence["polarity"];
const TONES: Tone[] = ["negative", "positive", "neutral"];

const Small = ({ children }: { children: ReactNode }) => (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {children}
    </Typography.Text>
);

const Via = ({ url }: { url: string | null }) =>
    url ? (
        <Small>
            linked to{" "}
            <a href={url} target="_blank" rel="noopener noreferrer">
                {hostOf(url)}
            </a>
        </Small>
    ) : null;

function Figure({ label, rate }: { label: string; rate: VisibilityRate }) {
    return (
        <Card size="small" style={{ height: "100%" }}>
            <Small>{label}</Small>
            {rate.total ? (
                <>
                    <div className="pe-num" style={{ fontSize: 24, fontWeight: 600 }}>
                        {pct(rate.rate, 1)}
                    </div>
                    <Small>
                        {num(rate.hits)} of {num(rate.total)} sentences · likely{" "}
                        {pctRange(rate.low, rate.high)}
                    </Small>
                </>
            ) : (
                <div style={{ fontSize: 18 }}>Not scored</div>
            )}
        </Card>
    );
}

/** The client's two rates and what they rest on. */
export function Headline({ view }: { view: BrandSentimentView }) {
    const own: SentimentTally | undefined = view.brands.find((b) => b.owner === "client")?.tally;
    const none: VisibilityRate = { hits: 0, total: 0, rate: null, low: null, high: null };
    const { coverage } = view;
    return (
        <Row gutter={[12, 12]} data-testid="sentiment-headline">
            <Col xs={24} sm={12} xl={8}>
                <Figure
                    label={`Positive about ${view.scope.brand}`}
                    rate={own?.favourable ?? none}
                />
            </Col>
            <Col xs={24} sm={12} xl={8}>
                <Figure label={`Negative about ${view.scope.brand}`} rate={own?.critical ?? none} />
            </Col>
            <Col xs={24} xl={8}>
                <Card size="small" style={{ height: "100%" }}>
                    <Small>Sentences read about {view.scope.brand}</Small>
                    <div className="pe-num" style={{ fontSize: 24, fontWeight: 600 }}>
                        {num(own?.scored ?? 0)}
                    </div>
                    <Small>
                        in {num(coverage.scored_client)} of the{" "}
                        {counted(coverage.naming_client, "answer")} naming it
                        {coverage.not_about > 0
                            ? ` · ${num(coverage.not_about)} left out because the name meant something else`
                            : ""}
                    </Small>
                </Card>
            </Col>
        </Row>
    );
}

function PlatformTile({ row }: { row: SentimentPlatform }) {
    const { tally, worst } = row;
    return (
        <Card size="small" style={{ height: "100%" }} data-testid={`sentiment-${row.engine}`}>
            <Space direction="vertical" size={6} style={{ width: "100%" }}>
                <Space size={6}>
                    <EngineDot engine={row.engine} />
                    <Typography.Text strong>
                        {ENGINE_LABEL[row.engine] ?? row.engine}
                    </Typography.Text>
                </Space>
                {tally.scored === 0 ? (
                    <Small>Not scored</Small>
                ) : (
                    <>
                        <span className="pe-num">
                            <b>{shareText(tally.favourable.rate ?? 0)}</b> positive ·{" "}
                            <b>{shareText(tally.critical.rate ?? 0)}</b> negative{" "}
                            <Small>of {counted(tally.scored, "sentence")}</Small>
                        </span>
                        <div>
                            {row.phrases.map((p) => (
                                <Tooltip key={p.phrase} title={`“${p.example}”`}>
                                    <Tag bordered={false} style={{ marginBottom: 4 }}>
                                        {p.phrase} ×{num(p.positive + p.neutral + p.negative)}
                                    </Tag>
                                </Tooltip>
                            ))}
                        </div>
                        {worst ? (
                            <blockquote className="pe-quote" style={{ margin: 0, fontSize: 12 }}>
                                “{worst.sentence}”
                                <div>
                                    <Via url={worst.url} />
                                </div>
                            </blockquote>
                        ) : (
                            <Small>No negative sentence.</Small>
                        )}
                    </>
                )}
            </Space>
        </Card>
    );
}

export function PlatformTiles({ view }: { view: BrandSentimentView }) {
    const found = new Map(view.platforms.map((p) => [p.engine, p]));
    return (
        <section aria-label="What each platform says" data-testid="sentiment-platforms">
            <Space
                style={{ width: "100%", justifyContent: "space-between", marginBottom: 8 }}
                align="baseline"
            >
                <Typography.Text strong>
                    What each platform says about {view.scope.brand}
                </Typography.Text>
                <ExportButton
                    title="What each platform says"
                    blocks={() => file.platformBlocks(view)}
                />
            </Space>
            <Row gutter={[12, 12]}>
                {orderEngines([...found.keys()]).map((engine) => (
                    <Col key={engine} xs={24} sm={12} xl={found.size > 3 ? 6 : 8}>
                        <PlatformTile row={found.get(engine)!} />
                    </Col>
                ))}
            </Row>
        </section>
    );
}

function PhraseTable({
    title,
    rows,
    count,
    empty,
}: {
    title: string;
    rows: SentimentPhrase[];
    count: "positive" | "negative";
    empty: string;
}) {
    const columns: ColumnsType<SentimentPhrase> = [
        {
            title,
            dataIndex: "phrase",
            render: (phrase: string, row) => (
                <Space direction="vertical" size={0}>
                    <Typography.Text strong>{phrase}</Typography.Text>
                    <Small>“{row.example}”</Small>
                </Space>
            ),
        },
        { title: "Sentences", dataIndex: count, align: "right", width: 100 },
    ];
    return (
        <Table<SentimentPhrase>
            dataSource={rows}
            rowKey="phrase"
            size="small"
            columns={columns}
            pagination={{ pageSize: 6, hideOnSinglePage: true, showSizeChanger: false }}
            locale={{ emptyText: empty }}
        />
    );
}

export function Phrases({ view }: { view: BrandSentimentView }) {
    return (
        <Card
            title={`What is said about ${view.scope.brand}`}
            size="small"
            data-testid="sentiment-phrases"
            extra={<ExportButton title="What is said" blocks={() => file.phraseBlocks(view)} />}
        >
            <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
                Short phrases the scorer noted in the sentences, with one sentence each.
                {view.total_phrases > view.phrases.length &&
                    ` Listing ${num(view.phrases.length)} of ${num(view.total_phrases)}: the most used in each, without those noted only in neutral sentences.`}
            </Typography.Paragraph>
            <Row gutter={[16, 12]}>
                <Col xs={24} xl={12}>
                    <PhraseTable
                        title="In the criticism"
                        rows={file.criticised(view)}
                        count="negative"
                        empty="No negative sentence has been scored."
                    />
                </Col>
                <Col xs={24} xl={12}>
                    <PhraseTable
                        title="In the praise"
                        rows={file.praised(view)}
                        count="positive"
                        empty="No positive sentence has been scored."
                    />
                </Col>
            </Row>
        </Card>
    );
}

export function SentimentSources({ view }: { view: BrandSentimentView }) {
    const { linked } = view.coverage;
    const scored = view.brands.find((b) => b.owner === "client")?.tally.scored ?? 0;
    const columns: ColumnsType<SentimentSource> = [
        {
            title: "Site",
            dataIndex: "domain",
            render: (domain: string, row) => (
                <Space size={6} wrap>
                    <Tooltip title={row.url}>
                        <a href={row.url} target="_blank" rel="noopener noreferrer">
                            {domain}
                        </a>
                    </Tooltip>
                    {row.owner !== "other" && (
                        <Tag bordered={false} color={row.owner === "client" ? "blue" : "red"}>
                            {file.SOURCE_OWNER[row.owner].toLowerCase()}
                        </Tag>
                    )}
                </Space>
            ),
        },
        { title: "Answers citing it", dataIndex: "answers", align: "right" },
        {
            title: (
                <Tooltip title="Answers that cite the site and hold a negative sentence about the brand. A site cited often is in more of them by weight of numbers alone.">
                    With a negative sentence
                </Tooltip>
            ),
            dataIndex: "critical_answers",
            align: "right",
            render: (n: number, row) => `${num(n)} of ${num(row.answers)}`,
        },
        {
            title: (
                <Tooltip title="Sentences the platform itself linked to a page on this site.">
                    Linked sentences
                </Tooltip>
            ),
            key: "linked",
            render: (_: unknown, row) =>
                row.negative + row.neutral + row.positive === 0 ? (
                    <Small>none</Small>
                ) : (
                    `${num(row.negative)} negative · ${num(row.neutral)} neutral · ${num(row.positive)} positive`
                ),
        },
    ];
    return (
        <Card
            title="Sites cited in these answers"
            size="small"
            data-testid="sentiment-sources"
            extra={<ExportButton title="Sites cited" blocks={() => file.sourceBlocks(view)} />}
        >
            <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
                Cited in the same answer does not mean the site caused the sentence. Platforms
                linked a page to {num(linked)} of the {counted(scored, "sentence")} about{" "}
                {view.scope.brand}; only those tie a site to the words.
            </Typography.Paragraph>
            <Table<SentimentSource>
                dataSource={view.sources}
                rowKey={(s) => `${s.domain}|${s.owner}`}
                size="small"
                columns={columns}
                scroll={{ x: 720 }}
                pagination={{ pageSize: 10, hideOnSinglePage: true, showSizeChanger: false }}
                locale={{ emptyText: "No scored answer links a source." }}
            />
            {view.total_sources > view.sources.length && (
                <Small>
                    Showing the first {num(view.sources.length)} of {num(view.total_sources)} sites.
                </Small>
            )}
        </Card>
    );
}

export function Sentences({ view }: { view: BrandSentimentView }) {
    const [brand, setBrand] = useState<string>(ALL);
    const [tone, setTone] = useState<Tone | typeof ALL>(ALL);
    const [text, setText] = useState("");
    // A brand picked before the filters changed may be gone; then every brand is shown.
    const chosen = view.brands.some((b) => b.brand === brand) ? brand : ALL;
    const found = useMemo(() => {
        const sought = text.trim().toLowerCase();
        return view.sentences.filter(
            (s) =>
                (chosen === ALL || s.brand === chosen) &&
                (!sought ||
                    s.sentence.toLowerCase().includes(sought) ||
                    (view.prompts[s.prompt_id] ?? "").toLowerCase().includes(sought)),
        );
    }, [view.sentences, view.prompts, chosen, text]);
    const rows = tone === ALL ? found : found.filter((s) => s.polarity === tone);
    const filtered = rows.length !== view.sentences.length;
    const columns: ColumnsType<SentimentSentence> = [
        {
            title: "Brand",
            dataIndex: "brand",
            width: 150,
            render: (name: string, row) => (row.owner === "client" ? <b>{name}</b> : name),
        },
        {
            title: "Sentiment",
            dataIndex: "polarity",
            width: 100,
            render: (value: Tone) => (
                <Tag bordered={false} color={POLARITY_COLOR[value]}>
                    {words(value)}
                </Tag>
            ),
        },
        {
            title: "Sentence",
            dataIndex: "sentence",
            render: (sentence: string, row) => (
                <Space direction="vertical" size={0}>
                    <span style={{ overflowWrap: "anywhere" }}>{sentence}</span>
                    <Via url={row.url} />
                </Space>
            ),
        },
        {
            title: "Platform",
            dataIndex: "engine",
            width: 170,
            render: (engine: string) => <EngineTag engine={engine} />,
        },
        {
            title: "Question",
            dataIndex: "prompt_id",
            width: 260,
            render: (id: string, row) => (
                <Space direction="vertical" size={0}>
                    <span>{view.prompts[id] ?? id}</span>
                    <Small>{fmtDate(row.captured_at)}</Small>
                </Space>
            ),
        },
    ];
    return (
        <Card
            title="Every scored sentence"
            size="small"
            data-testid="sentiment-sentences"
            extra={
                <ExportButton
                    title="Every scored sentence"
                    blocks={() => file.sentenceBlocks(view, filtered ? rows : undefined)}
                />
            }
        >
            <Space wrap style={{ marginBottom: 12 }}>
                <span data-testid="sentence-brand">
                    <Select
                        aria-label="Brand the sentences are about"
                        size="small"
                        value={chosen}
                        onChange={setBrand}
                        style={{ minWidth: 190 }}
                        options={[
                            { value: ALL, label: "All brands" },
                            ...view.brands.map((b) => ({ value: b.brand, label: b.brand })),
                        ]}
                    />
                </span>
                <div style={{ maxWidth: "calc(100vw - 72px)", overflowX: "auto" }}>
                    <Segmented<Tone | typeof ALL>
                        aria-label="Filter sentences by sentiment"
                        size="small"
                        value={tone}
                        onChange={setTone}
                        options={[
                            { value: ALL, label: `All (${num(found.length)})` },
                            ...TONES.map((t) => ({
                                value: t,
                                label: `${words(t)} (${num(found.filter((s) => s.polarity === t).length)})`,
                            })),
                        ]}
                    />
                </div>
                <Input
                    allowClear
                    size="small"
                    aria-label="Search the sentences and questions"
                    placeholder="Search sentences and questions"
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    style={{ width: 240 }}
                />
            </Space>
            <Table<SentimentSentence>
                dataSource={rows}
                rowKey={(s) =>
                    `${s.prompt_id}|${s.engine}|${s.captured_at}|${s.brand}|${s.sentence}`
                }
                size="small"
                columns={columns}
                scroll={{ x: 980 }}
                pagination={{ pageSize: 15, hideOnSinglePage: true, showSizeChanger: false }}
                locale={{ emptyText: "No scored sentence matches." }}
            />
        </Card>
    );
}
