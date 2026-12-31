/**
 * What the answers say, by theme (ADR 0041). Every number is a count of stored
 * sentences, and every quote is one of them word for word. A model only named
 * the themes and filed the phrases, so a theme nobody reviewed is marked, and
 * an owner approves, renames, merges or dismisses it here.
 */
import { useState } from "react";
import {
    Alert,
    App,
    Button,
    Card,
    Col,
    Dropdown,
    Row,
    Select,
    Skeleton,
    Space,
    Table,
    Tag,
    Typography,
} from "antd";
import type {
    BrandFilters,
    BrandThemes,
    ThemeQuote,
    ThemeRow,
    ThemeRuling,
    ThemeStatus,
} from "@/api/endpoints";
import { useBrandThemes, useRuleTheme } from "@/api/queries";
import { num } from "@/app/format";
import { ENGINE_LABEL } from "@/app/theme";
import { ExportButton } from "@/components/export";
import { ChartCard, DivergingBars, HeatGrid, Legend, STATUS } from "@/components/viz";
import {
    LISTED,
    QUOTES_SHOWN,
    STATUS_LABEL,
    coverageText,
    gridBrands,
    hasThemes,
    praisedRivals,
    rivalOnly,
    sentencesOf,
    shownThemes,
    strengths,
    tallyOf,
    tallyText,
    toImprove,
} from "@/lib/brandThemes";
import { counted } from "@/lib/brandView";
import { themeBlocks } from "@/lib/exports/brands";

const SENTIMENT = {
    negative: STATUS.critical,
    neutral: STATUS.neutral,
    positive: STATUS.good,
};
/** Who a ruling made on this page is recorded as: the page knows no person. */
const DECIDED_BY = "owner, in the app";
const STATUS_COLOUR: Record<ThemeStatus, string> = {
    approved: "green",
    pending: "gold",
    dismissed: "default",
};

function StatusTag({ status }: { status: ThemeStatus }) {
    return (
        <Tag color={STATUS_COLOUR[status]} style={{ marginInlineEnd: 0 }}>
            {STATUS_LABEL[status]}
        </Tag>
    );
}

function Quote({ quote }: { quote: ThemeQuote }) {
    const platform = ENGINE_LABEL[quote.engine] ?? quote.engine;
    return (
        <blockquote
            style={{
                margin: "6px 0 0",
                paddingInlineStart: 10,
                borderInlineStart: `3px solid ${SENTIMENT[quote.polarity]}`,
            }}
        >
            <Typography.Text>{quote.sentence}</Typography.Text>
            <br />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {platform}
                {quote.answers > 1 ? ` · in ${counted(quote.answers, "answer")}` : ""} ·{" "}
                {quote.prompt}
            </Typography.Text>
        </blockquote>
    );
}

/** One heading and the themes under it, each with its counts and its sentences. */
function ThemeList({
    title,
    hint,
    empty,
    themes,
    detail,
    quotes,
    testId,
}: {
    title: string;
    hint: string;
    empty: string;
    themes: ThemeRow[];
    detail: (theme: ThemeRow) => string;
    quotes: (theme: ThemeRow) => ThemeQuote[];
    testId: string;
}) {
    const listed = themes.slice(0, LISTED);
    return (
        <Card size="small" title={title} data-testid={testId} style={{ height: "100%" }}>
            <Typography.Paragraph type="secondary" style={{ fontSize: 12, marginBottom: 8 }}>
                {hint}
            </Typography.Paragraph>
            {listed.length === 0 ? (
                <Typography.Text type="secondary">{empty}</Typography.Text>
            ) : (
                <ul style={{ margin: 0, paddingInlineStart: 0, listStyle: "none" }}>
                    {listed.map((theme) => (
                        <li key={theme.theme_key} style={{ marginBottom: 12 }}>
                            <Space size={6} wrap>
                                <Typography.Text strong>{theme.label}</Typography.Text>
                                {theme.status === "pending" && <StatusTag status="pending" />}
                                <Typography.Text type="secondary">{detail(theme)}</Typography.Text>
                            </Space>
                            {quotes(theme)
                                .slice(0, QUOTES_SHOWN)
                                .map((quote) => (
                                    <Quote
                                        key={`${quote.polarity}:${quote.sentence}`}
                                        quote={quote}
                                    />
                                ))}
                        </li>
                    ))}
                </ul>
            )}
            {themes.length > listed.length && (
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {counted(themes.length - listed.length, "more theme")} in the table below.
                </Typography.Text>
            )}
        </Card>
    );
}

function AboutBrand({ view, brand }: { view: BrandThemes; brand: string }) {
    const client = view.brands[0] ?? "";
    const rows = shownThemes(view)
        .map((theme) => ({ theme, tally: tallyOf(theme, brand, client) }))
        .filter((r) => sentencesOf(r.tally) > 0);
    return (
        <ChartCard<(typeof rows)[number]>
            title={`What is said about ${brand}, by theme`}
            basis="Scored sentences per theme. The number beside a theme is its sentences."
            label={`Scored sentences about ${brand} in each theme, split into negative, neutral and positive.`}
            empty={`No scored sentence about ${brand} falls under a theme in this scope.`}
            exportAs={{
                shape: "stacked",
                series: ["n", "u", "o"],
                colours: { n: SENTIMENT.negative, u: SENTIMENT.neutral, o: SENTIMENT.positive },
            }}
            table={{
                rowKey: (r) => r.theme.theme_key,
                rows,
                columns: [
                    { title: "Theme", key: "t", render: (r) => r.theme.label },
                    { title: "Review", key: "s", render: (r) => STATUS_LABEL[r.theme.status] },
                    {
                        title: "Negative",
                        key: "n",
                        align: "right",
                        kind: "number",
                        value: (r) => r.tally.negative,
                        render: (r) => num(r.tally.negative),
                    },
                    {
                        title: "Neutral",
                        key: "u",
                        align: "right",
                        kind: "number",
                        value: (r) => r.tally.neutral,
                        render: (r) => num(r.tally.neutral),
                    },
                    {
                        title: "Positive",
                        key: "o",
                        align: "right",
                        kind: "number",
                        value: (r) => r.tally.positive,
                        render: (r) => num(r.tally.positive),
                    },
                    {
                        title: "Answers",
                        key: "a",
                        align: "right",
                        kind: "number",
                        value: (r) => r.tally.answers,
                        render: (r) => num(r.tally.answers),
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
                rows={rows.map(({ theme, tally }) => ({
                    key: theme.theme_key,
                    label: (
                        <>
                            <span className="pe-viz-text" title={theme.label}>
                                {theme.label}
                            </span>
                            <small className="pe-viz-num pe-viz-count">
                                {num(sentencesOf(tally))}
                            </small>
                        </>
                    ),
                    labelText: theme.label,
                    negative: tally.negative,
                    neutral: tally.neutral,
                    positive: tally.positive,
                }))}
            />
        </ChartCard>
    );
}

interface GridLine {
    theme: ThemeRow;
    brand: string;
}

function ThemesByBrand({ view }: { view: BrandThemes }) {
    const client = view.brands[0] ?? "";
    const themes = shownThemes(view).filter(
        (t) => sentencesOf(t.client) > 0 || t.rivals.length > 0,
    );
    const lines: GridLine[] = themes.flatMap((theme) =>
        view.brands
            .filter((brand) => sentencesOf(tallyOf(theme, brand, client)) > 0)
            .map((brand) => ({ theme, brand })),
    );
    const most = Math.max(1, ...lines.map((l) => sentencesOf(tallyOf(l.theme, l.brand, client))));
    const of = (l: GridLine) => tallyOf(l.theme, l.brand, client);
    const { drawn, hidden } = gridBrands(view);
    return (
        <ChartCard<GridLine>
            title="How much each brand is talked about, by theme"
            basis="Scored sentences per brand and theme. A darker cell holds more sentences; it does not say they are kind."
            label="Number of scored sentences about each tracked brand in each theme."
            empty="No scored sentence falls under a theme in this scope."
            note={
                hidden > 0
                    ? `${counted(hidden, "more rival")} with a sentence in a theme ${hidden === 1 ? "is" : "are"} in the table view and the file.`
                    : undefined
            }
            exportAs="none"
            table={{
                rowKey: (l) => `${l.theme.theme_key}:${l.brand}`,
                rows: lines,
                columns: [
                    { title: "Theme", key: "t", render: (l) => l.theme.label },
                    { title: "Brand", key: "b", render: (l) => l.brand },
                    {
                        title: "Positive",
                        key: "o",
                        align: "right",
                        kind: "number",
                        value: (l) => of(l).positive,
                        render: (l) => num(of(l).positive),
                    },
                    {
                        title: "Neutral",
                        key: "u",
                        align: "right",
                        kind: "number",
                        value: (l) => of(l).neutral,
                        render: (l) => num(of(l).neutral),
                    },
                    {
                        title: "Negative",
                        key: "n",
                        align: "right",
                        kind: "number",
                        value: (l) => of(l).negative,
                        render: (l) => num(of(l).negative),
                    },
                ],
            }}
        >
            <HeatGrid
                rows={drawn.map((brand) => ({ key: brand, label: brand }))}
                cols={themes.map((t) => ({ key: t.theme_key, label: t.label, theme: t }))}
                corner="Brand"
                scale={["0", counted(most, "sentence")]}
                labelWidth={170}
                wrapHeads
                cell={(row, col) => {
                    const tally = tallyOf(col.theme, row.key, client);
                    const total = sentencesOf(tally);
                    return {
                        t: total ? total / most : null,
                        text: total ? num(total) : "",
                        title: `${row.label} · ${col.label}: ${tallyText(tally)}`,
                    };
                }}
            />
        </ChartCard>
    );
}

/** Every theme with what an owner can do to it. The server refuses anyone else. */
function Review({ view, projectId }: { view: BrandThemes; projectId: string }) {
    const { message, modal } = App.useApp();
    const rule = useRuleTheme(projectId);
    const send = (theme: ThemeRow, body: Omit<ThemeRuling, "decided_by">, done: string) =>
        rule.mutate(
            { themeKey: theme.theme_key, body: { ...body, decided_by: DECIDED_BY } },
            {
                onSuccess: () => void message.success(done),
                onError: (err) =>
                    void message.error(
                        err instanceof Error ? err.message : "The theme could not be changed.",
                    ),
            },
        );
    const merge = (theme: ThemeRow, into: ThemeRow) =>
        modal.confirm({
            title: `Merge "${theme.label}" into "${into.label}"?`,
            content: `Its phrases move under "${into.label}" and "${theme.label}" is removed. This cannot be undone from this page.`,
            okText: "Merge",
            onOk: () => send(theme, { merge_into: into.theme_key }, `Merged into ${into.label}.`),
        });
    return (
        <Card
            size="small"
            title="Review the themes"
            data-testid="theme-review"
            style={{ marginTop: 12 }}
        >
            <Typography.Paragraph type="secondary" style={{ fontSize: 12, marginBottom: 8 }}>
                A model named these themes and filed the phrases under them. Approve the ones that
                read true, rename or merge the rest, and dismiss what a client should not see.
                Changing a theme needs the project owner&apos;s password and calls no model.
            </Typography.Paragraph>
            <Table<ThemeRow>
                size="small"
                pagination={false}
                rowKey={(t) => t.theme_key}
                dataSource={view.themes}
                scroll={{ x: "max-content" }}
                columns={[
                    {
                        title: "Theme",
                        key: "label",
                        render: (_, theme) => (
                            <>
                                <Typography.Text
                                    strong
                                    editable={{
                                        tooltip: `Rename ${theme.label}`,
                                        maxLength: 40,
                                        onChange: (label) => {
                                            const next = label.trim();
                                            if (next && next !== theme.label)
                                                send(theme, { label: next }, "Renamed.");
                                        },
                                    }}
                                >
                                    {theme.label}
                                </Typography.Text>
                                <Typography.Text
                                    type="secondary"
                                    style={{
                                        display: "block",
                                        maxWidth: 440,
                                        whiteSpace: "normal",
                                        fontSize: 12,
                                    }}
                                >
                                    {theme.top_phrases.join(" · ") || "no phrase in this scope"}
                                </Typography.Text>
                            </>
                        ),
                    },
                    {
                        title: "Review",
                        key: "status",
                        render: (_, theme) => <StatusTag status={theme.status} />,
                    },
                    {
                        title: `About ${view.brands[0] ?? "the brand"}`,
                        key: "client",
                        render: (_, theme) => tallyText(theme.client),
                    },
                    {
                        title: "Phrases",
                        key: "phrases",
                        align: "right",
                        render: (_, theme) => num(theme.phrases),
                    },
                    {
                        title: "Ruling",
                        key: "rule",
                        render: (_, theme) => {
                            const others = view.themes.filter(
                                (t) => t.theme_key !== theme.theme_key,
                            );
                            return (
                                <Space size={4} wrap>
                                    {theme.status !== "approved" && (
                                        <Button
                                            size="small"
                                            type="primary"
                                            ghost
                                            disabled={rule.isPending}
                                            aria-label={`Approve ${theme.label}`}
                                            onClick={() =>
                                                send(theme, { status: "approved" }, "Approved.")
                                            }
                                        >
                                            Approve
                                        </Button>
                                    )}
                                    {theme.status !== "dismissed" && (
                                        <Button
                                            size="small"
                                            disabled={rule.isPending}
                                            aria-label={`Dismiss ${theme.label}`}
                                            onClick={() =>
                                                send(theme, { status: "dismissed" }, "Dismissed.")
                                            }
                                        >
                                            Dismiss
                                        </Button>
                                    )}
                                    {theme.status !== "pending" && (
                                        <Button
                                            size="small"
                                            type="text"
                                            disabled={rule.isPending}
                                            aria-label={`Mark ${theme.label} as not reviewed`}
                                            onClick={() =>
                                                send(
                                                    theme,
                                                    { status: "pending" },
                                                    "Back to not reviewed.",
                                                )
                                            }
                                        >
                                            Undo
                                        </Button>
                                    )}
                                    {others.length > 0 && (
                                        <Dropdown
                                            trigger={["click"]}
                                            disabled={rule.isPending}
                                            menu={{
                                                items: others.map((into) => ({
                                                    key: into.theme_key,
                                                    label: into.label,
                                                    onClick: () => merge(theme, into),
                                                })),
                                            }}
                                        >
                                            <Button
                                                size="small"
                                                type="text"
                                                aria-label={`Merge ${theme.label} into another theme`}
                                            >
                                                Merge into…
                                            </Button>
                                        </Dropdown>
                                    )}
                                </Space>
                            );
                        },
                    },
                ]}
            />
        </Card>
    );
}

export function BrandThemesSection({
    projectId,
    filters,
}: {
    projectId: string;
    /** The page's own filters and period: themes count the same answers. */
    filters: BrandFilters;
}) {
    const [picked, setPicked] = useState<string | null>(null);
    const {
        data: view,
        isLoading,
        error,
    } = useBrandThemes(projectId, { ...filters, brand: picked });
    const client = view?.brands[0] ?? "";
    const about = view?.quotes_for || client;
    const ofBrand = (theme: ThemeRow) => (view ? tallyOf(theme, about, client) : theme.client);
    const drawn = view !== undefined && view.built && hasThemes(view);
    return (
        <section aria-label="What the answers say, by theme" data-testid="brand-themes">
            <div
                style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    gap: 12,
                    margin: "20px 0 12px",
                }}
            >
                <Typography.Text strong>What the answers say</Typography.Text>
                {view && view.built && view.brands.length > 1 && (
                    <span data-testid="theme-about">
                        <Select
                            aria-label="Sentences about"
                            size="small"
                            value={about}
                            onChange={(brand) => setPicked(brand === client ? null : brand)}
                            style={{ minWidth: 200 }}
                            options={view.brands.map((brand) => ({ value: brand, label: brand }))}
                        />
                    </span>
                )}
                {view && view.coverage.sentences > 0 && (
                    <Typography.Text type="secondary" data-testid="theme-scope">
                        {coverageText(view.coverage)}
                    </Typography.Text>
                )}
                {view && view.built && (
                    <ExportButton title="Themes" blocks={() => themeBlocks(view)} />
                )}
            </div>
            {isLoading ? (
                <Skeleton active paragraph={{ rows: 4 }} />
            ) : error || !view ? (
                <Alert
                    type="error"
                    showIcon
                    message={
                        error instanceof Error ? error.message : "The themes could not be read."
                    }
                />
            ) : !view.built ? (
                <Alert
                    type="info"
                    showIcon
                    data-testid="no-themes"
                    message="Themes have not been built for this project"
                    description={
                        view.coverage.phrases > 0 ? (
                            <>
                                The scored sentences of this scope carry{" "}
                                {counted(view.coverage.phrases, "short phrase")} about what each
                                brand is praised or criticised for. An owner groups them into themes
                                from the command line:{" "}
                                <Typography.Text code>
                                    python scripts/research.py themes --project {projectId}
                                </Typography.Text>
                                . That command prints its price and spends nothing; it runs only
                                when repeated with{" "}
                                <Typography.Text code>--approve-spend</Typography.Text>.
                            </>
                        ) : (
                            (view.notes[view.notes.length - 1] ??
                            "No sentence in this scope has been scored yet.")
                        )
                    }
                />
            ) : (
                <>
                    {view.notes.length > 0 && (
                        <ul
                            data-testid="theme-notes"
                            style={{
                                margin: "0 0 12px",
                                paddingInlineStart: 18,
                                color: "var(--ant-color-text-secondary)",
                                fontSize: 12,
                            }}
                        >
                            {view.notes.map((note) => (
                                <li key={note}>{note}</li>
                            ))}
                        </ul>
                    )}
                    {drawn && (
                        <>
                            <Row gutter={[12, 12]}>
                                <Col xs={24} xl={12}>
                                    <AboutBrand view={view} brand={about} />
                                </Col>
                                <Col xs={24} xl={12}>
                                    <ThemesByBrand view={view} />
                                </Col>
                            </Row>
                            <Row gutter={[12, 12]} style={{ marginTop: 12 }}>
                                <Col xs={24} lg={8}>
                                    <ThemeList
                                        testId="theme-strengths"
                                        title="Strengths"
                                        hint={`Themes with a positive sentence about ${about}, the most praised first.`}
                                        empty={`No positive sentence about ${about} falls under a theme.`}
                                        themes={strengths(view, about)}
                                        detail={(t) => tallyText(ofBrand(t))}
                                        quotes={(t) =>
                                            t.quotes.filter((q) => q.polarity === "positive")
                                        }
                                    />
                                </Col>
                                <Col xs={24} lg={8}>
                                    <ThemeList
                                        testId="theme-improve"
                                        title="Areas to improve"
                                        hint={`Themes with a negative sentence about ${about}, the most criticised first.`}
                                        empty={`No negative sentence about ${about} falls under a theme.`}
                                        themes={toImprove(view, about)}
                                        detail={(t) => tallyText(ofBrand(t))}
                                        quotes={(t) =>
                                            t.quotes.filter((q) => q.polarity === "negative")
                                        }
                                    />
                                </Col>
                                <Col xs={24} lg={8}>
                                    <ThemeList
                                        testId="theme-rivals"
                                        title={`Said of rivals, not of ${client}`}
                                        hint={`Themes a rival is praised for where no scored sentence about ${client} appears. The numbers are positive sentences.`}
                                        empty={`Every theme a rival is praised for has a sentence about ${client} too.`}
                                        themes={rivalOnly(view)}
                                        detail={praisedRivals}
                                        quotes={() => []}
                                    />
                                </Col>
                            </Row>
                        </>
                    )}
                    <Review view={view} projectId={projectId} />
                </>
            )}
        </section>
    );
}
