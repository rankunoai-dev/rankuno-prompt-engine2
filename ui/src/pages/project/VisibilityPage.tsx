/**
 * The visibility overview: how often the brand appears across everything
 * tracked, on which platform, beside which sources, and where it is absent
 * while a rival is present (ADR 0034).
 *
 * Every rate is a pooled count with its 95% band, so a figure here can be
 * checked against the answers behind it. Figures that need a paid lookup
 * (brands nobody configured, search volume, organic traffic) show as "not
 * looked up" until that lookup has run; they are never drawn as zero.
 */
import { useState, type ReactNode } from "react";
import {
    Alert,
    Card,
    Col,
    Empty,
    Row,
    Segmented,
    Select,
    Skeleton,
    Space,
    Table,
    Tag,
    Tooltip,
    Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useOutletContext } from "react-router-dom";
import type {
    Project,
    VisibilityBrand,
    VisibilityOverview,
    VisibilityPage as PageRow,
    VisibilityPlatform,
    VisibilityPrompt,
    VisibilityRate,
    VisibilitySource,
    VisibilityTopic,
} from "@/api/endpoints";
import { useVisibility } from "@/api/queries";
import { ENGINE_COLOR, ENGINE_LABEL } from "@/app/theme";
import { fmtDate, num, pct, pctRange } from "@/app/format";
import { EngineDot, EngineTag } from "@/components/EngineTag";
import { UNCLASSIFIED, kindLabels } from "@/lib/visibilityCharts";
import { ExportButton, ExportPage } from "@/components/export";
import * as file from "@/lib/exports/visibility";
import { VisibilityCharts } from "./visibility/VisibilityCharts";

const PAGE_SIZE = 10;
const ALL = "all";
const LATEST = "latest";

const INTENT_COLOR: Record<string, string> = {
    INFORMATIONAL: "blue",
    COMMERCIAL: "gold",
    TRANSACTIONAL: "green",
    NAVIGATIONAL: "purple",
    TASK: "cyan",
};

const KIND_TAG: Record<string, { label: string; color: string }> = {
    client: { label: "yours", color: "green" },
    competitor: { label: "rival", color: "red" },
    search_engine: { label: "search engine", color: "default" },
};

/**
 * A table narrower than this scrolls sideways; wider, it takes the card's width
 * and wraps its text. "max-content" would instead push the last columns, the
 * demand figures, out of view on a laptop screen.
 */
const TOPIC_TABLE_FLOOR = 640;
const PROMPT_TABLE_FLOOR = 900;
/** Counts read as one token: "4 of 4" never breaks across lines. */
const NOWRAP = { whiteSpace: "nowrap" } as const;

const NOT_LOOKED_UP = "Not looked up yet";
const NO_DATA = "The vendor has no figure for this";

function monthLabel(period: string): string {
    if (period === ALL) return "All runs";
    const [year, month] = period.split("-").map(Number);
    if (!year || !month) return period;
    return new Date(Date.UTC(year, month - 1, 1)).toLocaleDateString("en-US", {
        month: "long",
        year: "numeric",
        timeZone: "UTC",
    });
}

/** "46% · 137 of 300" with the band underneath; a dash when nothing was asked. */
function RateCell({ rate }: { rate: VisibilityRate }) {
    if (!rate.total) return <Typography.Text type="secondary">—</Typography.Text>;
    return (
        <Space direction="vertical" size={0}>
            <span className="pe-num" style={NOWRAP}>
                <b>{pct(rate.rate)}</b> · {num(rate.hits)} of {num(rate.total)}
            </span>
            {rate.low !== null && (
                <Typography.Text type="secondary" style={{ fontSize: 12, ...NOWRAP }}>
                    95% band {pctRange(rate.low, rate.high)}
                </Typography.Text>
            )}
        </Space>
    );
}

/** A vendor figure, or why there is none. */
function Lookup({ value, status }: { value: number | null; status?: string }) {
    if (value !== null) return <span className="pe-num">{num(value)}</span>;
    return (
        <Tooltip title={status === "no_data" ? NO_DATA : NOT_LOOKED_UP}>
            <Typography.Text type="secondary">
                {status === "no_data" ? "no data" : "—"}
            </Typography.Text>
        </Tooltip>
    );
}

const SOURCE_HINT: Record<string, string> = {
    mapped: "the keyword an analyst assigned to this prompt",
    pipeline: "the keyword this prompt was generated from",
    prompt: "the prompt itself, as a search query",
    seed: "the keyword this prompt was imported under",
};

/** Monthly searches of the keyword behind a prompt, and which keyword that is. */
function SearchVolume({ row }: { row: VisibilityPrompt }) {
    if (row.search_volume === null) {
        return <Lookup value={null} status={row.volume_status} />;
    }
    const shared = row.volume_shared > 1;
    const own = row.volume_source === "prompt" && !shared;
    return (
        <Tooltip
            title={`Monthly searches for "${row.volume_keyword}": ${
                SOURCE_HINT[row.volume_source] ?? "the keyword behind this prompt"
            }.${shared ? ` ${row.volume_shared} prompts share it, and totals count it once.` : ""}`}
        >
            <Space direction="vertical" size={0} style={{ alignItems: "flex-end" }}>
                <span className="pe-num">{num(row.search_volume)}</span>
                {/* One short line: the column has to fit beside six others. */}
                {shared && (
                    <Typography.Text type="secondary" style={{ fontSize: 12, ...NOWRAP }}>
                        shared by {row.volume_shared}
                    </Typography.Text>
                )}
                {!shared && !own && (
                    <Typography.Text
                        type="secondary"
                        ellipsis
                        style={{ fontSize: 12, maxWidth: 150 }}
                    >
                        {row.volume_keyword}
                    </Typography.Text>
                )}
            </Space>
        </Tooltip>
    );
}

/** A section's AI-adjusted volume, with the searches and prompts it rests on. */
function TopicVolume({ row }: { row: VisibilityTopic }) {
    if (row.ai_volume === null) {
        return (
            <Tooltip title="No prompt in this section has a search volume on file.">
                <Typography.Text type="secondary">—</Typography.Text>
            </Tooltip>
        );
    }
    const overlap =
        row.shared_keywords > 0
            ? ` ${row.shared_keywords} of its ${row.volume_keywords} ${
                  row.volume_keywords === 1 ? "keyword is" : "keywords are"
              } also behind other sections, so section figures overlap and do not add up to the headline.`
            : "";
    return (
        <Tooltip
            title={`${num(row.search_volume)} monthly searches behind ${row.volume_prompts} of ${
                row.prompts
            } prompts, each keyword counted once. Estimated audience when named: ${num(
                row.audience,
            )}.${overlap}`}
        >
            <Space direction="vertical" size={0} style={{ alignItems: "flex-end" }}>
                <span className="pe-num">{num(row.ai_volume)}</span>
                {row.shared_keywords > 0 && (
                    <Typography.Text type="secondary" style={{ fontSize: 12, ...NOWRAP }}>
                        shared keyword
                    </Typography.Text>
                )}
            </Space>
        </Tooltip>
    );
}

/**
 * Names as tags. A project with a dozen accepted rivals would otherwise make
 * every row a dozen lines tall, so a cell shows the first few and folds the
 * rest into "+N more", named in its tooltip.
 */
function Names({
    names,
    empty = "—",
    shown = 4,
    maxWidth = 220,
}: {
    names: string[];
    empty?: string;
    shown?: number;
    maxWidth?: number;
}) {
    if (names.length === 0) return <Typography.Text type="secondary">{empty}</Typography.Text>;
    const rest = names.slice(shown);
    return (
        <Space size={[4, 4]} wrap style={{ maxWidth }}>
            {names.slice(0, shown).map((name) => (
                <Tag key={name} bordered={false} style={{ marginInlineEnd: 0 }}>
                    {name}
                </Tag>
            ))}
            {rest.length > 0 && (
                <Tooltip title={rest.join(", ")}>
                    <Tag bordered={false} style={{ marginInlineEnd: 0 }}>
                        +{rest.length} more
                    </Tag>
                </Tooltip>
            )}
        </Space>
    );
}

function IntentTag({ intent, count }: { intent: string; count?: number }) {
    if (!intent) return <Typography.Text type="secondary">—</Typography.Text>;
    return (
        <Tag color={INTENT_COLOR[intent] ?? "default"} bordered={false}>
            {intent.toLowerCase()}
            {count !== undefined ? ` ${count}` : ""}
        </Tag>
    );
}

/** "Showing 200 of 241" when the server cut the table at its row limit. */
function Cut({ shown, total, what }: { shown: number; total: number; what: string }) {
    if (total <= shown) return null;
    return (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Showing the first {num(shown)} of {num(total)} {what}.
        </Typography.Text>
    );
}

function Tile({ label, value, children }: { label: string; value: string; children?: ReactNode }) {
    return (
        <Card size="small" style={{ height: "100%" }} data-testid={`tile-${label}`}>
            <Typography.Text type="secondary">{label}</Typography.Text>
            <div className="pe-num" style={{ fontSize: 28, fontWeight: 600, lineHeight: 1.3 }}>
                {value}
            </div>
            <Space direction="vertical" size={0} style={{ fontSize: 12 }}>
                {children}
            </Space>
        </Card>
    );
}

const Small = ({ children }: { children: ReactNode }) => (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {children}
    </Typography.Text>
);

function Headline({ view }: { view: VisibilityOverview }) {
    const { headline, scope } = view;
    const { visibility, citations } = headline;
    const mean = headline.visibility_mean_of_platforms;
    const differs =
        mean !== null && visibility.rate !== null && Math.abs(mean - visibility.rate) >= 0.01;
    return (
        <Row gutter={[12, 12]}>
            <Col xs={24} sm={12} lg={6}>
                <Tile label="Visibility" value={pct(visibility.rate)}>
                    <Small>
                        Named in {num(visibility.hits)} of {num(visibility.total)} answers
                    </Small>
                    {visibility.low !== null && (
                        <Small>95% band {pctRange(visibility.low, visibility.high)}</Small>
                    )}
                    {differs && (
                        <Tooltip title="The plain mean of the platform rates, the way some trackers total a score. It differs from the pooled rate when platforms answered a different number of times.">
                            <span>
                                <Small>Mean of platforms {pct(mean)}</Small>
                            </span>
                        </Tooltip>
                    )}
                    {headline.non_branded_visibility && (
                        <Small>
                            Without branded prompts {pct(headline.non_branded_visibility.rate)} (
                            {num(headline.non_branded_visibility.hits)} of{" "}
                            {num(headline.non_branded_visibility.total)})
                        </Small>
                    )}
                </Tile>
            </Col>
            <Col xs={24} sm={12} lg={6}>
                <Tile label="Mentions" value={num(visibility.hits)}>
                    <Small>
                        In {num(headline.mention_pairs)} of {num(scope.pairs)} prompt and platform
                        pairs
                    </Small>
                    {scope.recovered_mentions > 0 && (
                        <Small>
                            {num(scope.recovered_mentions)} recovered from the answer text
                        </Small>
                    )}
                </Tile>
            </Col>
            <Col xs={24} sm={12} lg={6}>
                <Tile label="Citations" value={num(citations.hits)}>
                    <Small>
                        {pct(citations.rate)} of answers link a client page, in{" "}
                        {num(headline.citation_pairs)} pairs
                    </Small>
                    <Small>
                        {num(headline.cited_pages)} distinct pages ·{" "}
                        {num(headline.cited_without_mention)} cited without a mention
                    </Small>
                </Tile>
            </Col>
            <Col xs={24} sm={12} lg={6}>
                <Tile
                    label="AI-adjusted volume"
                    value={headline.ai_volume === null ? "—" : num(headline.ai_volume)}
                >
                    {headline.ai_volume === null ? (
                        <Small>
                            No search volume is on file for these prompts
                            {view.enrichment.volume_no_data > 0
                                ? `; the vendor has none for ${num(view.enrichment.volume_no_data)}`
                                : ""}
                            {view.enrichment.volume_pending > 0
                                ? `; ${num(view.enrichment.volume_pending)} not looked up`
                                : ""}
                            .
                        </Small>
                    ) : (
                        <>
                            <Small>
                                Estimate: {num(headline.search_volume)} monthly searches over{" "}
                                {num(headline.volume_keywords)}{" "}
                                {headline.volume_keywords === 1 ? "keyword" : "keywords"}, times a
                                published platform ratio
                            </Small>
                            <Small>Estimated audience when named: {num(headline.audience)}</Small>
                            <Small>
                                Volume on file for {num(view.enrichment.volume_known)} of{" "}
                                {num(scope.prompts)} prompts
                                {view.enrichment.volume_as_of
                                    ? ` · fetched ${fmtDate(view.enrichment.volume_as_of)}`
                                    : ""}
                            </Small>
                        </>
                    )}
                </Tile>
            </Col>
        </Row>
    );
}

/** A share drawn as a thin bar in the platform's own colour, with its figure beside it. */
function ShareBar({ share, engine }: { share: number | null; engine: string }) {
    if (share === null) return <Typography.Text type="secondary">—</Typography.Text>;
    return (
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div
                aria-hidden
                style={{
                    flex: "none",
                    width: 90,
                    height: 6,
                    borderRadius: 3,
                    background: "var(--ant-color-fill-secondary)",
                }}
            >
                <div
                    style={{
                        width: `${Math.round(share * 100)}%`,
                        height: "100%",
                        borderRadius: 3,
                        background: ENGINE_COLOR[engine] ?? "var(--ant-color-primary)",
                    }}
                />
            </div>
            <span className="pe-num">{pct(share)}</span>
        </div>
    );
}

function Platforms({ view }: { view: VisibilityOverview }) {
    const rows = view.platforms;
    const columns: ColumnsType<VisibilityPlatform> = [
        {
            title: "Platform",
            dataIndex: "engine",
            render: (engine: string) => (
                <Space size={8}>
                    <EngineDot engine={engine} />
                    {ENGINE_LABEL[engine] ?? engine}
                </Space>
            ),
        },
        {
            title: "Visibility",
            dataIndex: "visibility",
            render: (rate: VisibilityRate) => <RateCell rate={rate} />,
        },
        {
            title: "Share of mentions",
            dataIndex: "share_of_mentions",
            render: (share: number | null, row) => <ShareBar share={share} engine={row.engine} />,
        },
        {
            title: "Citations",
            dataIndex: "citations",
            render: (rate: VisibilityRate) => <RateCell rate={rate} />,
        },
        {
            title: (
                <Tooltip title="Distinct client pages this platform linked, over all distinct client pages linked. A page linked by two platforms counts for both, so the shares do not add to 100%.">
                    Cited pages
                </Tooltip>
            ),
            dataIndex: "cited_pages",
            render: (pages: number, row) => (
                <span className="pe-num">
                    {num(pages)}
                    {row.cited_pages_share !== null ? ` · ${pct(row.cited_pages_share)}` : ""}
                </span>
            ),
        },
        {
            title: (
                <Tooltip title="Estimate: each keyword's monthly searches times this platform's published ratio. The second figure weights it by how often the brand is named.">
                    AI volume
                </Tooltip>
            ),
            dataIndex: "ai_volume",
            align: "right",
            render: (value: number | null, row) =>
                value === null ? (
                    <Typography.Text type="secondary">—</Typography.Text>
                ) : (
                    <span className="pe-num">
                        {num(value)} · {num(row.audience)} reached
                    </span>
                ),
        },
        {
            title: "Answers",
            dataIndex: "answers",
            align: "right",
            render: (answers: number, row) => (
                <Tooltip
                    title={
                        row.empty_answers
                            ? `${row.empty_answers} came back with no text and stay in the total`
                            : undefined
                    }
                >
                    <span className="pe-num">{num(answers)}</span>
                </Tooltip>
            ),
        },
    ];
    return (
        <Card
            title="By platform"
            size="small"
            extra={<ExportButton title="By platform" blocks={() => file.platformBlocks(view)} />}
        >
            <Table<VisibilityPlatform>
                dataSource={rows}
                rowKey="engine"
                size="small"
                pagination={false}
                columns={columns}
                scroll={{ x: "max-content" }}
            />
        </Card>
    );
}

function Topics({ view }: { view: VisibilityOverview }) {
    const performing: ColumnsType<VisibilityTopic> = [
        { title: "Topic", dataIndex: "topic" },
        {
            title: "Visibility",
            dataIndex: "visibility",
            render: (rate: VisibilityRate) => <RateCell rate={rate} />,
        },
        { title: "Prompts", dataIndex: "prompts", align: "right" },
        {
            title: "Intent",
            dataIndex: "intents",
            render: (intents: Record<string, number>) => (
                <Space size={[0, 4]} wrap style={{ maxWidth: 320 }}>
                    {Object.entries(intents).map(([intent, count]) => (
                        <IntentTag key={intent} intent={intent} count={count} />
                    ))}
                </Space>
            ),
        },
        {
            title: "AI volume",
            dataIndex: "ai_volume",
            align: "right",
            render: (_value: number | null, row) => <TopicVolume row={row} />,
        },
    ];
    const gaps: ColumnsType<VisibilityTopic> = [
        { title: "Topic", dataIndex: "topic" },
        {
            title: (
                <Tooltip title="Prompt and platform pairs where a rival is named or linked and the brand is neither.">
                    Pairs lost
                </Tooltip>
            ),
            dataIndex: "opportunity_pairs",
            align: "right",
            render: (pairs: number, row) => (
                <span className="pe-num" style={NOWRAP}>
                    {num(pairs)} · {num(row.opportunity_prompts)} prompts
                </span>
            ),
        },
        {
            title: "Rivals present",
            dataIndex: "rivals",
            render: (rivals: string[]) => <Names names={rivals} shown={6} maxWidth={480} />,
        },
        {
            title: "AI volume",
            dataIndex: "ai_volume",
            align: "right",
            render: (_value: number | null, row) => <TopicVolume row={row} />,
        },
    ];
    return (
        <Row gutter={[12, 12]}>
            <Col xs={24} xxl={12}>
                <Card
                    title="Your performing topics"
                    style={{ height: "100%" }}
                    size="small"
                    extra={
                        <ExportButton
                            title="Your performing topics"
                            blocks={() => file.performingTopicBlocks(view)}
                        />
                    }
                    data-testid="performing-topics"
                >
                    <Table<VisibilityTopic>
                        dataSource={view.performing_topics}
                        rowKey="topic"
                        size="small"
                        pagination={false}
                        columns={performing}
                        scroll={{ x: TOPIC_TABLE_FLOOR }}
                        locale={{ emptyText: "The brand is named in no topic in this period." }}
                    />
                </Card>
            </Col>
            <Col xs={24} xxl={12}>
                <Card
                    title="Topic opportunities"
                    style={{ height: "100%" }}
                    size="small"
                    extra={
                        <ExportButton
                            title="Topic opportunities"
                            blocks={() => file.topicGapBlocks(view)}
                        />
                    }
                    data-testid="topic-opportunities"
                >
                    <Table<VisibilityTopic>
                        dataSource={view.topic_opportunities}
                        rowKey="topic"
                        size="small"
                        pagination={false}
                        columns={gaps}
                        scroll={{ x: TOPIC_TABLE_FLOOR }}
                        locale={{
                            emptyText: "No topic has a rival present where the brand is absent.",
                        }}
                    />
                </Card>
            </Col>
        </Row>
    );
}

function Prompts({ view }: { view: VisibilityOverview }) {
    const [tab, setTab] = useState<"performing" | "gaps">("gaps");
    const gaps = tab === "gaps";
    const rows = gaps ? view.prompt_opportunities : view.performing_prompts;
    const total = gaps ? view.counters.prompt_opportunities : view.counters.performing_prompts;
    const columns: ColumnsType<VisibilityPrompt> = [
        {
            title: "Prompt",
            dataIndex: "prompt",
            render: (text: string, row) => (
                <Space direction="vertical" size={0} style={{ maxWidth: 320 }}>
                    <span>
                        {text}
                        {row.branded && (
                            <Tag bordered={false} style={{ marginInlineStart: 6 }}>
                                branded
                            </Tag>
                        )}
                    </span>
                    <Small>{row.topic}</Small>
                </Space>
            ),
        },
        {
            title: "Platform",
            dataIndex: "engine",
            render: (engine: string) => <EngineTag engine={engine} short />,
        },
        {
            title: "Intent",
            dataIndex: "intent",
            render: (intent: string) => <IntentTag intent={intent} />,
        },
        ...(gaps
            ? []
            : ([
                  {
                      title: "Named",
                      dataIndex: "mentioned_answers",
                      align: "right",
                      render: (hits: number, row) => (
                          <span className="pe-num" style={NOWRAP}>
                              {hits} of {row.answers}
                          </span>
                      ),
                  },
                  {
                      title: "Cited",
                      dataIndex: "cited_answers",
                      align: "right",
                      render: (hits: number, row) => (
                          <span className="pe-num" style={NOWRAP}>
                              {hits} of {row.answers}
                          </span>
                      ),
                  },
              ] satisfies ColumnsType<VisibilityPrompt>)),
        {
            title: gaps ? "Rivals present" : "Rivals beside it",
            dataIndex: "rivals",
            render: (rivals: string[]) => <Names names={rivals} />,
        },
        {
            title: (
                <Tooltip title="Distinct brands the answers name, where they have been read for brands.">
                    Brands
                </Tooltip>
            ),
            dataIndex: "brands",
            align: "right",
            render: (value: number | null) => <Lookup value={value} />,
        },
        { title: "Sources", dataIndex: "sources", align: "right" },
        {
            title: (
                <Tooltip title="Monthly searches for the keyword behind the prompt (Semrush). A question nobody types word for word takes the volume of its keyword, which other prompts may share.">
                    Searches
                </Tooltip>
            ),
            dataIndex: "search_volume",
            align: "right",
            render: (_value: number | null, row) => <SearchVolume row={row} />,
        },
        {
            title: (
                <Tooltip title="Estimate: those searches times the published ratio for this platform. It orders demand; it does not count prompts typed.">
                    <span style={NOWRAP}>AI volume</span>
                </Tooltip>
            ),
            dataIndex: "ai_volume",
            align: "right",
            render: (value: number | null, row) => (
                <Lookup value={value} status={row.volume_status} />
            ),
        },
    ];
    return (
        <Card
            title="Prompts"
            size="small"
            data-testid="prompts"
            extra={
                <Space>
                    <Segmented
                        size="small"
                        value={tab}
                        onChange={(value) => setTab(value as "performing" | "gaps")}
                        options={[
                            {
                                value: "gaps",
                                label: `Opportunities (${num(view.counters.prompt_opportunities)})`,
                            },
                            {
                                value: "performing",
                                label: `Performing (${num(view.counters.performing_prompts)})`,
                            },
                        ]}
                    />
                    <ExportButton title="Prompts" blocks={() => file.promptBlocks(view)} />
                </Space>
            }
        >
            <Table<VisibilityPrompt>
                dataSource={rows}
                rowKey={(row) => `${row.prompt_id}:${row.engine}`}
                size="small"
                pagination={{ pageSize: PAGE_SIZE, hideOnSinglePage: true, showSizeChanger: false }}
                columns={columns}
                scroll={{ x: PROMPT_TABLE_FLOOR }}
                locale={{
                    emptyText: gaps
                        ? "No pair has a rival present where the brand is absent."
                        : "The brand is in no answer in this period.",
                }}
            />
            <Space direction="vertical" size={0}>
                <Cut shown={rows.length} total={total} what="pairs" />
                {view.counters.open_field_pairs > 0 && (
                    <Small>
                        {num(view.counters.open_field_pairs)} more pairs name neither the brand nor
                        a rival.
                    </Small>
                )}
            </Space>
        </Card>
    );
}

function Sources({ view }: { view: VisibilityOverview }) {
    const [tab, setTab] = useState<"beside" | "gaps">("gaps");
    const gaps = tab === "gaps";
    const rows = gaps ? view.source_opportunities : view.cited_sources;
    const total = gaps ? view.counters.source_opportunities : view.counters.cited_sources;
    const columns: ColumnsType<VisibilitySource> = [
        {
            title: "Domain",
            dataIndex: "domain",
            render: (domain: string, row) => {
                const kind = KIND_TAG[row.kind];
                return (
                    <Space size={6}>
                        <a href={`https://${domain}`} target="_blank" rel="noreferrer">
                            {domain}
                        </a>
                        {kind && (
                            <Tag color={kind.color} bordered={false}>
                                {kind.label}
                            </Tag>
                        )}
                    </Space>
                );
            },
        },
        {
            title: (
                <Tooltip
                    title={
                        gaps
                            ? "Answers citing the domain in which the brand is neither named nor linked."
                            : "Answers citing the domain that also name the brand."
                    }
                >
                    Answers
                </Tooltip>
            ),
            dataIndex: "answers",
            align: "right",
        },
        { title: "Prompts", dataIndex: "prompts", align: "right" },
        { title: "Pages", dataIndex: "urls", align: "right" },
        {
            title: "Rivals named there",
            dataIndex: "rivals",
            render: (rivals: string[]) => <Names names={rivals} />,
        },
        {
            title: (
                <Tooltip title="Estimated monthly organic visits to the whole domain (Semrush). How big the site is, not how often it was cited.">
                    Org. traffic
                </Tooltip>
            ),
            dataIndex: "organic_traffic",
            align: "right",
            render: (value: number | null, row) =>
                value === null ? (
                    <Lookup value={null} status={row.traffic_status} />
                ) : (
                    <Tooltip title={`${num(row.organic_keywords)} organic keywords`}>
                        <span className="pe-num">{num(value)}</span>
                    </Tooltip>
                ),
        },
    ];
    const { enrichment } = view;
    const looked = enrichment.traffic_known + enrichment.traffic_no_data;
    return (
        <Card
            title="Sources"
            size="small"
            data-testid="sources"
            extra={
                <Space>
                    <Segmented
                        size="small"
                        value={tab}
                        onChange={(value) => setTab(value as "beside" | "gaps")}
                        options={[
                            {
                                value: "gaps",
                                label: `Opportunities (${num(view.counters.source_opportunities)})`,
                            },
                            {
                                value: "beside",
                                label: `Cited beside you (${num(view.counters.cited_sources)})`,
                            },
                        ]}
                    />
                    <ExportButton title="Sources" blocks={() => file.sourceBlocks(view)} />
                </Space>
            }
        >
            <Table<VisibilitySource>
                dataSource={rows}
                rowKey="domain"
                size="small"
                pagination={{ pageSize: PAGE_SIZE, hideOnSinglePage: true, showSizeChanger: false }}
                columns={columns}
                scroll={{ x: "max-content" }}
                locale={{
                    emptyText: gaps
                        ? "Every domain cited where the brand is absent is also cited beside it."
                        : "No answer that names the brand cites a source.",
                }}
            />
            <Space direction="vertical" size={0}>
                <Cut shown={rows.length} total={total} what="domains" />
                <Small>
                    {looked === 0
                        ? "Organic traffic has not been looked up for any cited domain."
                        : `Organic traffic looked up for ${num(looked)} of ${num(
                              looked + enrichment.traffic_pending,
                          )} cited domains${
                              enrichment.database
                                  ? ` (Semrush ${enrichment.database.toUpperCase()})`
                                  : ""
                          }${
                              enrichment.traffic_as_of
                                  ? `, fetched ${fmtDate(enrichment.traffic_as_of)}`
                                  : ""
                          }.`}
                </Small>
            </Space>
        </Card>
    );
}

function Pages({ view }: { view: VisibilityOverview }) {
    const labels = kindLabels(view.citation_mix);
    const columns: ColumnsType<PageRow> = [
        {
            title: "Page",
            dataIndex: "url",
            render: (url: string) => (
                <a
                    href={`https://${url}`}
                    target="_blank"
                    rel="noreferrer"
                    style={{ wordBreak: "break-all" }}
                >
                    {url}
                </a>
            ),
        },
        {
            title: "Kind of page",
            dataIndex: "page_type",
            width: 180,
            render: (kind: string) =>
                kind === UNCLASSIFIED ? (
                    <Tooltip title="The address and title do not say what kind of page this is. It is not guessed.">
                        <Typography.Text type="secondary">Not classified</Typography.Text>
                    </Tooltip>
                ) : (
                    (labels[kind] ?? kind)
                ),
        },
        { title: "Prompts", dataIndex: "prompts", align: "right", width: 90 },
        { title: "Answers", dataIndex: "answers", align: "right", width: 90 },
        {
            title: "Platforms",
            dataIndex: "engines",
            width: 260,
            render: (engines: string[]) => (
                <Space size={[0, 4]} wrap>
                    {engines.map((engine) => (
                        <EngineTag key={engine} engine={engine} short />
                    ))}
                </Space>
            ),
        },
    ];
    return (
        <Card
            title="Cited pages"
            size="small"
            extra={<ExportButton title="Cited pages" blocks={() => file.pageBlocks(view)} />}
            data-testid="cited-pages"
        >
            <Table<PageRow>
                dataSource={view.cited_pages}
                scroll={{ x: 900 }}
                rowKey="url"
                size="small"
                pagination={{ pageSize: PAGE_SIZE, hideOnSinglePage: true, showSizeChanger: false }}
                columns={columns}
                locale={{ emptyText: "No client page was linked in this period." }}
            />
            <Cut shown={view.cited_pages.length} total={view.counters.cited_pages} what="pages" />
        </Card>
    );
}

/** The server marks a command with backticks; show it as code, not as punctuation. */
const withCode = (text: string) =>
    text.split("`").map((part, i) =>
        i % 2 ? (
            <Typography.Text key={i} code>
                {part}
            </Typography.Text>
        ) : (
            part
        ),
    );

function Brands({ view }: { view: VisibilityOverview }) {
    const { enrichment } = view;
    const columns: ColumnsType<VisibilityBrand> = [
        {
            title: "Brand",
            dataIndex: "name",
            render: (name: string, row) => (
                <Space size={6}>
                    <Typography.Text strong>{name}</Typography.Text>
                    {row.status === "rival" ? (
                        <Tag color="red" bordered={false}>
                            accepted rival
                        </Tag>
                    ) : (
                        <Tag bordered={false}>{row.status}</Tag>
                    )}
                </Space>
            ),
        },
        { title: "Kind", dataIndex: "kind" },
        {
            title: "Named in",
            dataIndex: "answers",
            render: (rate: VisibilityRate) => <RateCell rate={rate} />,
        },
        { title: "Prompts", dataIndex: "prompts", align: "right" },
        {
            title: (
                <Tooltip title="Answers naming this brand in which your brand is neither named nor linked.">
                    Without you
                </Tooltip>
            ),
            dataIndex: "absent_answers",
            align: "right",
        },
        {
            title: "Platforms",
            dataIndex: "engines",
            render: (engines: string[]) => (
                <Space size={[0, 4]} wrap>
                    {engines.map((engine) => (
                        <EngineTag key={engine} engine={engine} short />
                    ))}
                </Space>
            ),
        },
    ];
    return (
        <Card
            title="Brands nobody configured"
            size="small"
            data-testid="discovered-brands"
            extra={
                <Space>
                    <Small>
                        {num(enrichment.answers_read)} of {num(enrichment.answers_readable)} answers
                        read for brands
                    </Small>
                    <ExportButton
                        title="Brands nobody configured"
                        blocks={() => file.brandBlocks(view)}
                    />
                </Space>
            }
        >
            {enrichment.answers_read === 0 ? (
                <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description="No answer in this period has been read for brands yet. Reading is a paid, capped pass an owner starts."
                />
            ) : (
                <>
                    <Table<VisibilityBrand>
                        dataSource={view.discovered_brands}
                        rowKey="brand_key"
                        size="small"
                        pagination={{
                            pageSize: PAGE_SIZE,
                            hideOnSinglePage: true,
                            showSizeChanger: false,
                        }}
                        columns={columns}
                        scroll={{ x: "max-content" }}
                        locale={{
                            emptyText: "The answers read name no brand beyond those configured.",
                        }}
                    />
                    <Cut
                        shown={view.discovered_brands.length}
                        total={view.counters.discovered_brands}
                        what="brands"
                    />
                </>
            )}
        </Card>
    );
}

export function VisibilityPage() {
    const { project } = useOutletContext<{ project: Project }>();
    const [period, setPeriod] = useState<string>(LATEST);
    const [engines, setEngines] = useState<string[]>([]);
    const { data: view, isLoading, error } = useVisibility(project.id, period, engines);

    if (isLoading) return <Skeleton active paragraph={{ rows: 8 }} />;
    if (error || !view) {
        return (
            <Alert
                type="error"
                showIcon
                message={error instanceof Error ? error.message : "The overview could not be read."}
            />
        );
    }
    const { scope } = view;
    const months = scope.available_periods;
    const empty = scope.answers === 0;
    return (
        <ExportPage
            title="Visibility"
            subtitle={project.name}
            projectId={project.id}
            scope={[
                { label: "Period", value: monthLabel(scope.period) },
                {
                    label: "Platforms",
                    value: engines.length
                        ? engines.map((e) => ENGINE_LABEL[e] ?? e).join(", ")
                        : "All platforms",
                },
                { label: "Prompts", value: num(scope.prompts) },
                { label: "Answers", value: num(scope.answers) },
            ]}
            notes={view.notes}
        >
            <Space direction="vertical" size={12} style={{ width: "100%" }}>
                <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
                    <span data-testid="period-select">
                        <Select
                            aria-label="Period"
                            value={period === LATEST ? scope.period : period}
                            onChange={setPeriod}
                            style={{ minWidth: 170 }}
                            options={[
                                ...months.map((month) => ({
                                    value: month,
                                    label: monthLabel(month),
                                })),
                                { value: ALL, label: monthLabel(ALL) },
                            ]}
                        />
                    </span>
                    <Select
                        aria-label="Platforms"
                        mode="multiple"
                        allowClear
                        placeholder="All platforms"
                        value={engines}
                        onChange={setEngines}
                        style={{ minWidth: 220 }}
                        options={project.engines.map((engine) => ({
                            value: engine,
                            label: ENGINE_LABEL[engine] ?? engine,
                        }))}
                    />
                    <Typography.Text type="secondary" data-testid="scope-line">
                        {num(scope.prompts)} prompts · {num(scope.pairs)} pairs ·{" "}
                        {num(scope.answers)} answers · {num(scope.runs.length)}{" "}
                        {scope.runs.length === 1 ? "run" : "runs"}
                        {scope.runs.length > 0
                            ? ` · ${fmtDate(scope.runs[0]?.started_at)}${
                                  scope.runs.length > 1
                                      ? ` – ${fmtDate(scope.runs[scope.runs.length - 1]?.started_at)}`
                                      : ""
                              }`
                            : ""}
                    </Typography.Text>
                    {!empty && (
                        <ExportButton title="Headline" blocks={() => file.headlineBlocks(view)} />
                    )}
                </div>
                {view.notes.length > 0 && (
                    <Alert
                        type="info"
                        showIcon
                        data-testid="notes"
                        message="Before quoting a figure from this period"
                        description={
                            <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                                {view.notes.map((note) => (
                                    <li key={note}>{withCode(note)}</li>
                                ))}
                            </ul>
                        }
                    />
                )}
                {empty ? (
                    <Empty description="No stored answer in this period for the platforms chosen." />
                ) : (
                    <>
                        <Headline view={view} />
                        <VisibilityCharts view={view} />
                        <Platforms view={view} />
                        <Topics view={view} />
                        <Prompts view={view} />
                        <Sources view={view} />
                        <Pages view={view} />
                        <Brands view={view} />
                    </>
                )}
            </Space>
        </ExportPage>
    );
}
