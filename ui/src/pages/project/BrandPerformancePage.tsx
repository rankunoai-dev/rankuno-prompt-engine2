/**
 * Brand performance: every tracked brand compared over the same stored
 * answers, with the questions and the sources behind the figures (ADR 0039).
 *
 * Three figures are kept apart on purpose: how often a brand is named, how
 * early, and how warmly. A brand nobody has scored says "not scored"; it is
 * never drawn or printed as zero.
 */
import { useState, type ReactNode } from "react";
import {
    Alert,
    Card,
    Col,
    Empty,
    Input,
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
    BrandFilters,
    BrandPerformance,
    BrandRow,
    BrandTally,
    Project,
    QuestionEngine,
    QuestionKind,
    QuestionRow,
    SourceRow,
    VisibilityRate,
} from "@/api/endpoints";
import { useBrandPerformance } from "@/api/queries";
import { ENGINE_LABEL } from "@/app/theme";
import { fmtDate, num, pct, pctRange } from "@/app/format";
import { EngineTag } from "@/components/EngineTag";
import { ExportButton, ExportPage } from "@/components/export";
import * as file from "@/lib/exports/brands";
import {
    GROUP_LABEL,
    OUTCOME,
    countGroups,
    counted,
    linkKind,
    orderText,
    tallyTitle,
    words,
    type OutcomeGroup,
} from "@/lib/brandView";
import { periodLabel } from "@/lib/brandTrend";
import { BrandCharts, SourceBars, TopicGrid } from "./brands/BrandCharts";
import { BrandAdviceSection } from "./brands/BrandAdvice";
import { BrandThemesSection } from "./brands/BrandThemes";
import { BrandTrends } from "./brands/BrandTrendCharts";

const PAGE_SIZE = 10;
const ALL = "all";
const LATEST = "latest";
/** Not a period the server knows: it opens the two day fields. */
const CUSTOM = "custom";
const NOWRAP = { whiteSpace: "nowrap" } as const;

const NAMES: { value: QuestionKind | typeof ALL; label: string }[] = [
    { value: ALL, label: "All questions" },
    { value: "none", label: "Name no brand" },
    { value: "client", label: "Name you" },
    { value: "rival", label: "Name a rival" },
];

const Small = ({ children }: { children: ReactNode }) => (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {children}
    </Typography.Text>
);

/** "46% · 137 of 300" with its range underneath. */
function RateCell({ rate, blank = "—" }: { rate: VisibilityRate; blank?: string }) {
    if (!rate.total) return <Typography.Text type="secondary">{blank}</Typography.Text>;
    return (
        <Space direction="vertical" size={0}>
            <span className="pe-num" style={NOWRAP}>
                <b>{pct(rate.rate)}</b> · {num(rate.hits)} of {num(rate.total)}
            </span>
            {rate.low !== null && <Small>likely {pctRange(rate.low, rate.high)}</Small>}
        </Space>
    );
}

/** Brands as tags: the answers naming each and its average place. */
function Tallies({ rows, of, shown = 3 }: { rows: BrandTally[]; of: number; shown?: number }) {
    if (rows.length === 0) return <Typography.Text type="secondary">—</Typography.Text>;
    const rest = rows.slice(shown);
    return (
        <Space size={[4, 4]} wrap style={{ maxWidth: 380 }}>
            {rows.slice(0, shown).map((t) => (
                <Tooltip key={t.brand} title={tallyTitle(t, of)}>
                    <Tag
                        bordered={false}
                        color={t.owner === "client" ? "blue" : undefined}
                        style={{ marginInlineEnd: 0 }}
                    >
                        {t.brand} <span className="pe-num">{num(t.answers)}</span>
                    </Tag>
                </Tooltip>
            ))}
            {rest.length > 0 && (
                <Tooltip title={rest.map((t) => `${t.brand} ${t.answers}`).join(", ")}>
                    <Tag bordered={false} style={{ marginInlineEnd: 0 }}>
                        +{rest.length} more
                    </Tag>
                </Tooltip>
            )}
        </Space>
    );
}

function Brands({ view }: { view: BrandPerformance }) {
    const columns: ColumnsType<BrandRow> = [
        {
            title: "Brand",
            dataIndex: "brand",
            render: (name: string, row) => (
                <Space size={6}>
                    <Typography.Text strong>{name}</Typography.Text>
                    {row.owner === "client" && (
                        <Tag color="blue" bordered={false}>
                            you
                        </Tag>
                    )}
                </Space>
            ),
        },
        {
            title: "Named in",
            dataIndex: "named",
            render: (rate: VisibilityRate) => <RateCell rate={rate} />,
        },
        {
            title: (
                <Tooltip title="The answers naming this brand, over the same count added up for every tracked brand. An answer names a brand once however often it repeats it. The column adds to 100%.">
                    Share of mentions
                </Tooltip>
            ),
            dataIndex: "share",
            align: "right",
            render: (share: number | null) => <span className="pe-num">{pct(share, 1)}</span>,
        },
        {
            title: (
                <Tooltip title="Where the brand comes among the tracked brands of an answer, averaged over the answers that name it. 1 is named first. It says nothing about answers that leave the brand out.">
                    Average place
                </Tooltip>
            ),
            key: "order",
            align: "right",
            render: (_: unknown, row) =>
                row.order.mean === null ? (
                    <Typography.Text type="secondary">—</Typography.Text>
                ) : (
                    <Space direction="vertical" size={0} style={{ alignItems: "flex-end" }}>
                        <span className="pe-num">{orderText(row.order.mean)}</span>
                        <Small>
                            first in {num(row.order.first)} of {num(row.order.placed)}
                        </Small>
                    </Space>
                ),
        },
        {
            title: (
                <Tooltip title="Answers that link a page on the brand's own site.">
                    Links to its site
                </Tooltip>
            ),
            dataIndex: "cited",
            align: "right",
            render: (rate: VisibilityRate) => (
                <span className="pe-num" style={NOWRAP}>
                    {pct(rate.rate)} · {num(rate.hits)}
                </span>
            ),
        },
        {
            title: (
                <Tooltip title="Positive sentences over all scored sentences about the brand. Sentences are scored by a paid pass an owner starts; a brand it has not reached says not scored.">
                    Favourable
                </Tooltip>
            ),
            key: "favourable",
            render: (_: unknown, row) =>
                row.sentiment.favourable.total ? (
                    <Space direction="vertical" size={0}>
                        <RateCell rate={row.sentiment.favourable} />
                        <Small>
                            {num(row.sentiment.neutral)} neutral · {num(row.sentiment.negative)}{" "}
                            negative
                        </Small>
                    </Space>
                ) : (
                    <Tooltip title="No sentence about this brand has been scored in this scope. That is not a bad score.">
                        <Typography.Text type="secondary">Not scored</Typography.Text>
                    </Tooltip>
                ),
        },
    ];
    const { unreviewed } = view;
    return (
        <Card
            title="Tracked brands"
            size="small"
            data-testid="tracked-brands"
            extra={
                <Space>
                    <ExportButton title="Tracked brands" blocks={() => file.brandBlocks(view)} />
                    <ExportButton
                        title="Brands by platform"
                        blocks={() => file.platformBlocks(view)}
                    />
                </Space>
            }
        >
            <Table<BrandRow>
                dataSource={view.brands}
                rowKey="brand"
                size="small"
                pagination={{ pageSize: 12, hideOnSinglePage: true, showSizeChanger: false }}
                columns={columns}
                scroll={{ x: 860 }}
            />
            {unreviewed.answers_read > 0 && unreviewed.brands > 0 && (
                <div data-testid="unreviewed" style={{ marginTop: 8 }}>
                    <Small>
                        {unreviewed.brands === 1
                            ? "1 more name was found"
                            : `${num(unreviewed.brands)} more names were found`}{" "}
                        in the {counted(unreviewed.answers_read, "answer")} read for brands and
                        nobody has reviewed {unreviewed.brands === 1 ? "it" : "them"} (
                        {unreviewed.names.slice(0, 5).join(", ")}
                        {unreviewed.brands > 5 ? " and others" : ""}). Unreviewed names are in no
                        share above; accept one as a rival to add it.
                    </Small>
                </div>
            )}
        </Card>
    );
}

function Outcome({ row }: { row: Pick<QuestionRow, "outcome"> & { settled?: boolean } }) {
    const outcome = OUTCOME[row.outcome];
    const unsure = row.settled === false && row.outcome !== "open";
    return (
        <Space direction="vertical" size={0}>
            <Tag color={outcome.color} bordered={false} style={{ marginInlineEnd: 0 }}>
                {outcome.label}
            </Tag>
            {unsure && (
                <Tooltip title="The gap is within the 95% ranges of the two rates, so another run could change it.">
                    <span>
                        <Small>not settled</Small>
                    </span>
                </Tooltip>
            )}
        </Space>
    );
}

function PlatformRows({ row }: { row: QuestionRow }) {
    const columns: ColumnsType<QuestionEngine> = [
        {
            title: "Platform",
            dataIndex: "engine",
            width: 170,
            render: (engine: string) => <EngineTag engine={engine} />,
        },
        { title: "Answers", dataIndex: "answers", align: "right", width: 90 },
        {
            title: "Standing",
            key: "outcome",
            width: 150,
            render: (_: unknown, cell) => <Outcome row={cell} />,
        },
        {
            title: "Brands named, in order of how often",
            dataIndex: "brands",
            render: (brands: BrandTally[], cell) => (
                <Space size={[12, 2]} wrap>
                    {brands.length === 0 && <Small>none</Small>}
                    {brands.map((t) => (
                        <span key={t.brand} style={NOWRAP}>
                            {t.owner === "client" ? <b>{t.brand}</b> : t.brand}{" "}
                            <Small>
                                {num(t.answers)} of {num(cell.answers)} · place {orderText(t.order)}
                                {t.scored > 0
                                    ? ` · ${num(t.positive)} of ${num(t.scored)} favourable`
                                    : ""}
                            </Small>
                        </span>
                    ))}
                </Space>
            ),
        },
    ];
    return (
        <Table<QuestionEngine>
            dataSource={row.engines}
            rowKey="engine"
            size="small"
            pagination={false}
            columns={columns}
        />
    );
}

function Questions({ view }: { view: BrandPerformance }) {
    const [group, setGroup] = useState<OutcomeGroup | typeof ALL>(ALL);
    const counts = countGroups(view.question_outcomes);
    const rows =
        group === ALL
            ? view.questions
            : view.questions.filter((q) => OUTCOME[q.outcome].group === group);
    const columns: ColumnsType<QuestionRow> = [
        {
            title: "Question",
            dataIndex: "prompt",
            render: (text: string, row) => (
                <Space direction="vertical" size={0} style={{ maxWidth: 380 }}>
                    <span>
                        {text}
                        {row.names !== "none" && (
                            <Tag bordered={false} style={{ marginInlineStart: 6 }}>
                                {row.names === "client" ? "names you" : "names a rival"}
                            </Tag>
                        )}
                    </span>
                    <Small>
                        {row.topic} · {words(row.intent).toLowerCase()}
                    </Small>
                </Space>
            ),
        },
        {
            title: (
                <Tooltip title="You against the tracked rival named in the most answers to this question.">
                    Standing
                </Tooltip>
            ),
            key: "outcome",
            render: (_: unknown, row) => <Outcome row={row} />,
        },
        {
            title: "You are named in",
            dataIndex: "client",
            render: (rate: VisibilityRate) => <RateCell rate={rate} />,
        },
        {
            title: (
                <Tooltip title="Tracked brands the answers name, with the number of answers naming each. Open a row for each platform, the order and the sentiment.">
                    Brands named
                </Tooltip>
            ),
            dataIndex: "brands",
            render: (brands: BrandTally[], row) => <Tallies rows={brands} of={row.answers} />,
        },
    ];
    return (
        <Card
            title="Questions"
            size="small"
            data-testid="questions"
            extra={
                <Space wrap>
                    <Segmented
                        aria-label="Filter questions by standing"
                        size="small"
                        value={group}
                        onChange={(value) => setGroup(value as OutcomeGroup | typeof ALL)}
                        options={[
                            { value: ALL, label: `All (${num(view.total_questions)})` },
                            ...(Object.keys(GROUP_LABEL) as OutcomeGroup[]).map((key) => ({
                                value: key,
                                label: `${GROUP_LABEL[key]} (${num(counts[key])})`,
                            })),
                        ]}
                    />
                    <ExportButton title="Questions" blocks={() => file.questionBlocks(view)} />
                </Space>
            }
        >
            <Table<QuestionRow>
                dataSource={rows}
                rowKey="prompt_id"
                size="small"
                pagination={{ pageSize: PAGE_SIZE, hideOnSinglePage: true, showSizeChanger: false }}
                columns={columns}
                scroll={{ x: 820 }}
                expandable={{ expandedRowRender: (row) => <PlatformRows row={row} /> }}
                locale={{ emptyText: "No question has this standing." }}
            />
            {view.total_questions > view.questions.length && (
                <Small>
                    Showing the first {num(view.questions.length)} of {num(view.total_questions)}{" "}
                    questions.
                </Small>
            )}
        </Card>
    );
}

const OWNER_TAG: Record<string, { label: string; color: string } | undefined> = {
    client: { label: "yours", color: "blue" },
    competitor: { label: "rival", color: "red" },
};

function Sources({ view }: { view: BrandPerformance }) {
    const [tab, setTab] = useState<"sites" | "pages">("sites");
    const pages = tab === "pages";
    const rows = pages ? view.pages : view.domains;
    const total = pages ? view.total_pages : view.total_domains;
    const columns: ColumnsType<SourceRow> = [
        {
            title: pages ? "Page" : "Site",
            dataIndex: "key",
            render: (key: string, row) => {
                const tag = OWNER_TAG[row.owner];
                return (
                    <Space direction="vertical" size={0} style={{ maxWidth: 420 }}>
                        <Space size={6} wrap>
                            <a
                                href={`https://${key}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                style={{ wordBreak: "break-all" }}
                            >
                                {key}
                            </a>
                            {tag && (
                                <Tooltip title={row.owner_brand}>
                                    <Tag color={tag.color} bordered={false}>
                                        {tag.label}
                                    </Tag>
                                </Tooltip>
                            )}
                        </Space>
                        {pages && row.title && <Small>{row.title}</Small>}
                    </Space>
                );
            },
        },
        {
            title: (
                <Tooltip title="A page counts once for each answer that links it.">
                    Citations
                </Tooltip>
            ),
            dataIndex: "citations",
            align: "right",
            render: (citations: number, row) => (
                <span className="pe-num" style={NOWRAP}>
                    {num(citations)} · {pct(row.share, 1)}
                </span>
            ),
        },
        { title: "Answers", dataIndex: "answers", align: "right" },
        { title: "Questions", dataIndex: "prompts", align: "right" },
        ...(pages
            ? []
            : ([
                  { title: "Pages", dataIndex: "pages", align: "right" },
              ] satisfies ColumnsType<SourceRow>)),
        {
            title: (
                <Tooltip title="Tracked brands named in the answers that cite this source, with the number of those answers. It does not mean the source itself names them.">
                    Brands named beside it
                </Tooltip>
            ),
            dataIndex: "brands",
            render: (brands: BrandTally[], row) => <Tallies rows={brands} of={row.answers} />,
        },
    ];
    return (
        <Card
            title="Sources"
            size="small"
            data-testid="sources"
            extra={
                <Space wrap>
                    <Segmented
                        aria-label="Show sites or pages"
                        size="small"
                        value={tab}
                        onChange={(value) => setTab(value as "sites" | "pages")}
                        options={[
                            { value: "sites", label: `Sites (${num(view.total_domains)})` },
                            { value: "pages", label: `Pages (${num(view.total_pages)})` },
                        ]}
                    />
                    <ExportButton title="Sources" blocks={() => file.sourceBlocks(view)} />
                </Space>
            }
        >
            <Table<SourceRow>
                dataSource={rows}
                rowKey="key"
                size="small"
                pagination={{ pageSize: PAGE_SIZE, hideOnSinglePage: true, showSizeChanger: false }}
                columns={columns}
                scroll={{ x: 860 }}
                locale={{ emptyText: "No answer in this scope links a source." }}
            />
            <Space direction="vertical" size={0}>
                {total > rows.length && (
                    <Small>
                        Showing the first {num(rows.length)} of {num(total)}{" "}
                        {pages ? "pages" : "sites"}.
                    </Small>
                )}
                {view.platform_links.length > 0 && (
                    <span data-testid="platform-links">
                        <Small>
                            Not counted as sources, because they are a search engine&apos;s own
                            links:{" "}
                            {view.platform_links
                                .map((row) => `${linkKind(row.key)} ${num(row.citations)}`)
                                .join(", ")}
                            .
                        </Small>
                    </span>
                )}
            </Space>
        </Card>
    );
}

export function BrandPerformancePage() {
    const { project } = useOutletContext<{ project: Project }>();
    const [filters, setFilters] = useState<BrandFilters>({
        period: LATEST,
        from: null,
        to: null,
        engines: [],
        topic: null,
        names: null,
    });
    // The two day fields as typed. They reach the filters only while they make a span.
    const [days, setDays] = useState<{ from: string; to: string } | null>(null);
    const set = (change: Partial<BrandFilters>) => setFilters((now) => ({ ...now, ...change }));
    const backwards = !!days && !!days.from && !!days.to && days.from > days.to;
    const setDay = (change: { from?: string; to?: string }) => {
        const next = { from: "", to: "", ...days, ...change };
        setDays(next);
        if (!(next.from && next.to && next.from > next.to))
            set({ from: next.from || null, to: next.to || null });
    };
    const setPeriod = (period: string) => {
        if (period === CUSTOM) {
            setDays({ from: "", to: "" });
            return;
        }
        setDays(null);
        set({ period, from: null, to: null });
    };
    const { data: view, isLoading, error } = useBrandPerformance(project.id, filters);

    if (isLoading) return <Skeleton active paragraph={{ rows: 8 }} />;
    if (error || !view) {
        return (
            <Alert
                type="error"
                showIcon
                message={
                    error instanceof Error ? error.message : "The comparison could not be read."
                }
            />
        );
    }
    const { scope } = view;
    const empty = scope.answers === 0;
    const names = NAMES.find((n) => n.value === (filters.names ?? ALL))!.label;
    return (
        <ExportPage
            title="Brand performance"
            subtitle={project.name}
            projectId={project.id}
            scope={[
                { label: "Period", value: periodLabel(scope.period) },
                {
                    label: "Platforms",
                    value: filters.engines.length
                        ? filters.engines.map((e) => ENGINE_LABEL[e] ?? e).join(", ")
                        : "All platforms",
                },
                { label: "Topic", value: filters.topic ?? "All topics" },
                { label: "Questions", value: `${names} (${num(scope.prompts)})` },
                { label: "Answers", value: num(scope.answers) },
            ]}
            notes={view.notes}
        >
            <Space direction="vertical" size={12} style={{ width: "100%" }}>
                <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
                    <span data-testid="period-select">
                        <Select
                            aria-label="Period"
                            value={
                                days
                                    ? CUSTOM
                                    : filters.period === LATEST
                                      ? scope.period
                                      : filters.period
                            }
                            onChange={setPeriod}
                            style={{ minWidth: 230 }}
                            options={[
                                {
                                    label: "Months",
                                    options: scope.available_periods.map((month) => ({
                                        value: month,
                                        label: periodLabel(month),
                                    })),
                                },
                                {
                                    label: "Weeks",
                                    options: scope.available_weeks.map((week) => ({
                                        value: week,
                                        label: periodLabel(week),
                                    })),
                                },
                                {
                                    label: "More",
                                    options: [
                                        { value: ALL, label: periodLabel(ALL) },
                                        { value: CUSTOM, label: "Between two days" },
                                    ],
                                },
                            ]}
                        />
                    </span>
                    {days && (
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                            <Input
                                type="date"
                                aria-label="First day"
                                value={days.from}
                                max={days.to || undefined}
                                status={backwards ? "error" : undefined}
                                onChange={(e) => setDay({ from: e.target.value })}
                                style={{ width: 150 }}
                            />
                            <Typography.Text type="secondary">to</Typography.Text>
                            <Input
                                type="date"
                                aria-label="Last day"
                                value={days.to}
                                min={days.from || undefined}
                                status={backwards ? "error" : undefined}
                                onChange={(e) => setDay({ to: e.target.value })}
                                style={{ width: 150 }}
                            />
                            {backwards && (
                                <Typography.Text type="danger" data-testid="days-error">
                                    The first day is after the last, so the days are not applied
                                    yet.
                                </Typography.Text>
                            )}
                        </span>
                    )}
                    <Select
                        aria-label="Platforms"
                        mode="multiple"
                        allowClear
                        placeholder="All platforms"
                        value={filters.engines}
                        onChange={(engines) => set({ engines })}
                        style={{ minWidth: 200 }}
                        options={project.engines.map((engine) => ({
                            value: engine,
                            label: ENGINE_LABEL[engine] ?? engine,
                        }))}
                    />
                    <span data-testid="topic-select">
                        <Select
                            aria-label="Topic"
                            allowClear
                            showSearch
                            placeholder="All topics"
                            value={filters.topic}
                            onChange={(topic) => set({ topic: topic ?? null })}
                            style={{ minWidth: 190 }}
                            options={scope.topics.map((topic) => ({ value: topic, label: topic }))}
                        />
                    </span>
                    <span data-testid="names-select">
                        <Select
                            aria-label="Questions that name a brand"
                            value={filters.names ?? ALL}
                            onChange={(value) =>
                                set({ names: value === ALL ? null : (value as QuestionKind) })
                            }
                            style={{ minWidth: 160 }}
                            options={NAMES}
                        />
                    </span>
                    <Typography.Text type="secondary" data-testid="scope-line">
                        {counted(scope.prompts, "question")} · {counted(scope.answers, "answer")} ·{" "}
                        {counted(scope.runs.length, "run")}
                        {scope.runs.length > 0
                            ? ` · ${fmtDate(scope.runs[0]?.started_at)}${
                                  scope.runs.length > 1
                                      ? ` – ${fmtDate(scope.runs[scope.runs.length - 1]?.started_at)}`
                                      : ""
                              }`
                            : ""}
                    </Typography.Text>
                </div>
                {view.notes.length > 0 && (
                    <Alert
                        type="info"
                        showIcon
                        data-testid="notes"
                        message={
                            empty ? "Nothing to compare" : "Before quoting a figure from this page"
                        }
                        description={
                            <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                                {view.notes.map((note) => (
                                    <li key={note}>{note}</li>
                                ))}
                            </ul>
                        }
                    />
                )}
                {empty ? (
                    <>
                        <Empty description="No stored answer to compare in this period with these filters." />
                        <BrandTrends projectId={project.id} filters={filters} pageEmpty />
                    </>
                ) : (
                    <>
                        <Typography.Text strong>Brand comparison</Typography.Text>
                        <BrandCharts view={view} />
                        <Brands view={view} />
                        <BrandTrends projectId={project.id} filters={filters} pageEmpty={false} />
                        <BrandThemesSection projectId={project.id} filters={filters} />
                        <BrandAdviceSection projectId={project.id} filters={filters} />
                        <Typography.Text strong>Questions</Typography.Text>
                        <Row gutter={[12, 12]}>
                            <Col span={24}>
                                <TopicGrid view={view} />
                            </Col>
                        </Row>
                        <Questions view={view} />
                        <Typography.Text strong>Sources</Typography.Text>
                        <SourceBars view={view} />
                        <Sources view={view} />
                    </>
                )}
            </Space>
        </ExportPage>
    );
}
