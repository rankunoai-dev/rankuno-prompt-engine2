/**
 * Layer 1: where do we stand, what changed, what do we do now. The dashboard
 * row draws the same payloads as charts (ADR 0036); nothing here is a second
 * source of numbers.
 */
import {
    Alert,
    Button,
    Card,
    Col,
    Empty,
    Row,
    Skeleton,
    Space,
    Tag,
    Tooltip,
    Typography,
} from "antd";
import { ArrowDownOutlined, ArrowUpOutlined, RightOutlined } from "@ant-design/icons";
import { AnimatePresence } from "framer-motion";
import { Link, useOutletContext } from "react-router-dom";
import type { EngineHealth, InsightChange, Insights, Project } from "@/api/endpoints";
import { useInsights, usePositions } from "@/api/queries";
import { pct, pctRange } from "@/app/format";
import { ENGINE_LABEL } from "@/app/theme";
import { ExportButton, ExportPage } from "@/components/export";
import { ActionCardView } from "@/components/ActionCardView";
import { EngineDot } from "@/components/EngineTag";
import { UnmeasuredTag, VerdictTag } from "@/components/VerdictTag";
import { ExactPages, fromInventory } from "@/components/ExactPages";
import { SectionHead } from "@/components/SectionHead";
import { orderEngines } from "@/components/viz";
import { SentimentStrip } from "@/components/SentimentStrip";
import {
    CHANGE_LABEL,
    changeBlocks,
    confidenceNote,
    healthBlocks,
    topActionBlocks,
} from "@/lib/exports/overview";
import { pagesForEngine } from "@/lib/pages";
import { useLenis } from "@/lib/useLenis";
import { OverviewCharts } from "./overview/OverviewCharts";

export function OverviewPage() {
    const { project } = useOutletContext<{ project: Project }>();
    const { data: insights, isLoading, error } = useInsights(project.id);
    const { data: positions } = usePositions(project.id);
    useLenis();

    if (isLoading) return <Skeleton active paragraph={{ rows: 8 }} />;
    if (error) return <Alert type="error" showIcon message={error.message} />;
    if (!insights) return null;

    const open = insights.actions.filter((a) => a.status === "open");
    const top = open.slice(0, 3);
    const basis = insights.basis;
    const health = orderEngines(insights.health.map((h) => h.engine)).map((e) =>
        insights.health.find((h) => h.engine === e)!,
    );

    const still = positions?.history.length
        ? "Nothing moved between the last two consolidations."
        : `No previous consolidation to compare: ${positions?.runs_since_last ?? 0} of ${project.consolidation_runs} crawls done.`;

    return (
        <ExportPage
            title="Overview"
            subtitle={project.name}
            projectId={project.id}
            scope={[
                { label: "Answers", value: String(basis.samples) },
                { label: "Crawls", value: String(basis.crawls) },
            ]}
            notes={[confidenceNote(insights, project)]}
        >
            <Space direction="vertical" size={18} style={{ width: "100%" }}>
                {basis.low_confidence && (
                    <Alert
                        type="warning"
                        showIcon
                        message={`Low confidence: ${basis.crawls} of ${project.consolidation_runs} crawls`}
                        description={
                            basis.computed_from === "consolidation"
                                ? `Computed from consolidation ${basis.consolidation_id?.slice(0, 8)} over ${basis.samples} samples.`
                                : basis.computed_from === "latest_crawl"
                                  ? `Computed from the latest single crawl (${basis.samples} samples). Verdicts firm up after ${project.consolidation_runs} full crawls.`
                                  : basis.computed_from === "stored_run"
                                    ? `Computed from one stored run (${basis.samples} samples) that was not a full crawl of this project, so it does not count towards the ${project.consolidation_runs}.`
                                    : "No crawl yet. Run the project from the Runs tab."
                        }
                    />
                )}

                <section aria-label="Health">
                    <SectionHead title="Where you stand, by platform">
                        <ExportButton
                            title="Where you stand, by platform"
                            blocks={() => healthBlocks(insights, project)}
                        />
                    </SectionHead>
                    <Row gutter={[12, 12]}>
                        {health.map((h) => (
                            <Col key={h.engine} xs={24} sm={12} xl={6}>
                                <HealthTile
                                    h={h}
                                    insights={insights}
                                    competitors={project.client.competitor_domains}
                                />
                            </Col>
                        ))}
                        {!insights.health.length && (
                            <Col span={24}>
                                <Empty description="No platform data yet" />
                            </Col>
                        )}
                    </Row>
                </section>

                <OverviewCharts project={project} insights={insights} positions={positions} />

                {insights.health.length > 0 && <SentimentStrip insights={insights} />}

                <Row gutter={[16, 16]}>
                    <Col xs={24} lg={10}>
                        <Card
                            title="What changed"
                            size="small"
                            style={{ height: "100%" }}
                            extra={
                                <ExportButton
                                    title="What changed"
                                    blocks={() => changeBlocks(insights.changes, still)}
                                />
                            }
                        >
                            {insights.changes.length ? (
                                <Space direction="vertical" size={8} style={{ width: "100%" }}>
                                    {insights.changes.slice(0, 5).map((c, i) => (
                                        <ChangeLine key={i} c={c} projectId={project.id} />
                                    ))}
                                </Space>
                            ) : (
                                <Typography.Text type="secondary">{still}</Typography.Text>
                            )}
                        </Card>
                    </Col>
                    <Col xs={24} lg={14}>
                        <Card
                            title={`Top actions${open.length ? ` (${Math.min(3, open.length)} of ${open.length})` : ""}`}
                            size="small"
                            style={{ height: "100%" }}
                            extra={
                                <Space size={4}>
                                    {open.length > 3 && (
                                        <Link to={`/projects/${project.id}/actions`}>
                                            <Button size="small" type="link">
                                                Show all actions ({open.length}) <RightOutlined />
                                            </Button>
                                        </Link>
                                    )}
                                    <ExportButton
                                        title="Top actions"
                                        blocks={() => topActionBlocks(top, open.length)}
                                    />
                                </Space>
                            }
                        >
                            {top.length ? (
                                <div className="pe-actions-list">
                                    <AnimatePresence initial={false}>
                                        {top.map((a) => (
                                            <ActionCardView
                                                key={a.id}
                                                action={a}
                                                projectId={project.id}
                                                impactMax={Math.max(
                                                    ...open.map((x) => x.impact_score),
                                                )}
                                            />
                                        ))}
                                    </AnimatePresence>
                                </div>
                            ) : (
                                <Typography.Text type="secondary">
                                    No open action. Cards appear once a crawl finds a mention
                                    without a link, a competitor page winning a cluster, a
                                    read-but-rejected client page, or an AI Overview gap.
                                </Typography.Text>
                            )}
                        </Card>
                    </Col>
                </Row>
            </Space>
        </ExportPage>
    );
}

function HealthTile({
    h,
    insights,
    competitors,
}: {
    h: EngineHealth;
    insights: Insights | undefined;
    competitors: string[];
}) {
    const pages = pagesForEngine(insights, h.engine, competitors);
    const delta = h.delta_cited_rate;
    // No answers is not a rate of zero (ADR 0036).
    const measured = h.samples > 0;
    return (
        <Tooltip
            title={`${h.samples} samples over ${h.crawls} crawl${h.crawls === 1 ? "" : "s"} · ${h.prompts} prompts · volatility ${pct(h.volatility)}`}
        >
            <Card size="small" style={{ height: "100%" }} data-testid={`health-${h.engine}`}>
                <Space direction="vertical" size={6} style={{ width: "100%" }}>
                    <Space size={6}>
                        <EngineDot engine={h.engine} />
                        <Typography.Text strong>
                            {ENGINE_LABEL[h.engine] ?? h.engine}
                        </Typography.Text>
                    </Space>
                    {measured ? (
                        <VerdictTag verdict={h.verdict} losingTo={h.losing_to} />
                    ) : (
                        <UnmeasuredTag />
                    )}
                    <Space size={16} wrap align="start" className="pe-num">
                        <Stat
                            label="cited"
                            value={measured ? pct(h.cited_rate) : "—"}
                            band={pctRange(h.cited_rate_low, h.cited_rate_high)}
                        />
                        <Stat
                            label="mentioned"
                            value={measured ? pct(h.mention_rate) : "—"}
                            band={pctRange(h.mention_rate_low, h.mention_rate_high)}
                        />
                        <Stat label="best rank" value={h.best_rank ? `#${h.best_rank}` : "—"} />
                    </Space>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        {delta === null ? (
                            "no previous consolidation"
                        ) : delta > 0.005 ? (
                            <Tag color="success" icon={<ArrowUpOutlined />}>
                                {pct(delta)} vs previous
                            </Tag>
                        ) : delta < -0.005 ? (
                            <Tag color="error" icon={<ArrowDownOutlined />}>
                                {pct(delta)} vs previous
                            </Tag>
                        ) : (
                            "unchanged vs previous"
                        )}
                    </Typography.Text>
                    {(pages.client || pages.rival) && (
                        <ExactPages
                            compact
                            showCount={false}
                            unit="citations"
                            client={pages.client ? [fromInventory(pages.client)] : []}
                            competitor={pages.rival ? [fromInventory(pages.rival)] : []}
                            emptyClient="No client page cited here"
                            emptyCompetitor="No competitor page cited here"
                        />
                    )}
                </Space>
            </Card>
        </Tooltip>
    );
}

function Stat({ label, value, band }: { label: string; value: string; band?: string }) {
    return (
        <span>
            <Typography.Text strong style={{ fontSize: 18 }}>
                {value}
            </Typography.Text>{" "}
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {label}
            </Typography.Text>
            {band && band !== "—" && (
                <Typography.Text
                    type="secondary"
                    className="pe-num"
                    style={{ fontSize: 11, display: "block", lineHeight: 1.2 }}
                    title="95% confidence band across the samples behind this rate"
                >
                    likely {band}
                </Typography.Text>
            )}
        </span>
    );
}

function ChangeLine({ c, projectId }: { c: InsightChange; projectId: string }) {
    const up = c.kind === "flip_up" || c.kind === "rank_up";
    const down = c.kind === "flip_down" || c.kind === "rank_down" || c.kind === "lost_platform";
    return (
        <Link
            to={`/projects/${projectId}/battleground?prompt=${c.prompt_id}&engine=${c.engine}`}
            style={{ color: "inherit" }}
        >
            <Space align="start">
                <Tag color={up ? "success" : down ? "error" : "warning"} style={{ marginTop: 2 }}>
                    {CHANGE_LABEL[c.kind] ?? c.kind}
                </Tag>
                <div>
                    <div style={{ fontSize: 13 }}>{c.prompt_text}</div>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        {ENGINE_LABEL[c.engine] ?? c.engine} · {c.before} → {c.after}
                        {c.text && c.text !== c.prompt_text ? ` · ${c.text}` : ""}
                    </Typography.Text>
                </div>
            </Space>
        </Link>
    );
}
