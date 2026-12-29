/**
 * Trends: one project over time. Per run (every pipeline run on its own
 * date) or consolidated (every stored position set); all platforms as
 * separate lines or a single one; citation rate and mention rate always in
 * separate charts, optionally narrowed to one prompt.
 */
import { useMemo, useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { Alert, Card, Col, Empty, Row, Segmented, Select, Skeleton, Space, Typography } from "antd";
import { useSearchParams } from "react-router-dom";
import { endpoints, type Engine, type PositionsView } from "@/api/endpoints";
import { qk, useAtlas, usePositions, useProjects, usePrompts } from "@/api/queries";
import { ENGINE_LABEL } from "@/app/theme";
import { TrendLine } from "@/components/charts/Charts";
import { EngineDot } from "@/components/EngineTag";
import { orderEngines } from "@/components/viz";
import { AtlasIndex } from "@/lib/atlas";
import { promptBand, runFrame, windowFrame } from "@/lib/trendCharts";
import { consolidatedSeries, perRunSeries, type TrendMetric, type TrendSeries } from "@/lib/trends";
import { useUiStore } from "@/store/ui";
import { ExportButton, ExportPage } from "@/components/export";
import { trendBlocks } from "@/lib/exports/misc";
import { TrendCharts } from "./TrendCharts";

type Basis = "run" | "consolidated";
type MetricChoice = TrendMetric | "both";

/** One figure when every point rests on the same count, else each point's own. */
function basisText(basis: Record<string, number>, unit: string): string {
    const counts = Object.values(basis);
    return counts.length > 1 && new Set(counts).size === 1
        ? `${counts[0]} ${unit} at every one of the ${counts.length} points`
        : Object.entries(basis)
              .map(([label, n]) => `${label}: ${n} ${unit}`)
              .join(" · ");
}

export function TrendsPage() {
    const [params, setParams] = useSearchParams();
    const { data: projects, isLoading: projectsLoading } = useProjects();
    const lastProjectId = useUiStore((s) => s.lastProjectId);
    const projectId = params.get("project") ?? lastProjectId ?? projects?.[0]?.id ?? null;
    const project = projects?.find((p) => p.id === projectId) ?? null;
    const [basis, setBasis] = useState<Basis>("run");
    const [platform, setPlatform] = useState<Engine | "all">("all");
    const [metric, setMetric] = useState<MetricChoice>("both");
    const [promptId, setPromptId] = useState<string | "all">("all");

    const { data: prompts } = usePrompts(project?.id);
    const {
        data: atlas,
        isLoading: atlasLoading,
        error: atlasError,
    } = useAtlas(project?.client.lob ?? null, !!project);
    const { data: positions } = usePositions(project?.id);
    const history = positions?.history ?? [];
    const consolidationQueries = useQueries({
        queries: history.map((c) => ({
            queryKey: qk.positions(project?.id ?? "", c.id),
            queryFn: ({ signal }: { signal: AbortSignal }) =>
                endpoints.positions(project!.id, c.id, { signal }),
            enabled: !!project && basis === "consolidated",
        })),
    });

    const engines: Engine[] = useMemo(
        () => (platform === "all" ? (project?.engines ?? []) : [platform]),
        [platform, project],
    );
    const promptIds = useMemo<Set<string> | null>(() => {
        if (promptId !== "all") return new Set([promptId]);
        const tracked = new Set((prompts ?? []).map((p) => p.prompt_id));
        return tracked.size ? tracked : null;
    }, [prompts, promptId]);

    const index = useMemo(() => (atlas ? new AtlasIndex(atlas) : null), [atlas]);
    const series = useMemo<TrendSeries | null>(() => {
        if (!project) return null;
        if (basis === "run") {
            if (!index) return null;
            return perRunSeries(index, promptIds, engines);
        }
        const views = consolidationQueries
            .map((q) => q.data)
            .filter((v): v is PositionsView => !!v);
        return consolidatedSeries(views, promptIds, engines);
    }, [project, basis, index, promptIds, engines, consolidationQueries]);
    // The dashboard below the rate charts, on the same x axis and prompts.
    const charts = useMemo(() => {
        if (!project) return null;
        const ordered = orderEngines(engines);
        const bandMetric: TrendMetric = metric === "mention" ? "mention" : "citation";
        if (basis === "run") {
            if (!index) return null;
            return { engines: ordered, frame: runFrame(index, promptIds, ordered), band: null };
        }
        const views = consolidationQueries
            .map((q) => q.data)
            .filter((v): v is PositionsView => !!v);
        return {
            engines: ordered,
            frame: windowFrame(views, promptIds, ordered),
            band: promptId === "all" ? null : promptBand(views, promptId, ordered, bandMetric),
        };
    }, [project, basis, index, promptIds, promptId, metric, engines, consolidationQueries]);

    const consolidatedLoading =
        basis === "consolidated" && consolidationQueries.some((q) => q.isLoading);
    const loading = projectsLoading || (basis === "run" && atlasLoading) || consolidatedLoading;
    const points = Object.keys(series?.basis ?? {}).length;
    const rateBlocks = (title: string, which: TrendMetric) => () =>
        series
            ? trendBlocks(title, series, which, orderEngines(engines), {
                  point: basis === "run" ? "Run" : "Window",
                  counted: basis === "run" ? "Checks" : "Answers",
                  basis:
                      basis === "run"
                          ? "Each point is the mean over the prompts that run asked."
                          : "Each point is the mean position over its window of crawls.",
              })
            : [];

    return (
        <ExportPage
            title="Trends"
            subtitle={project?.name}
            projectId={project?.id}
            scope={[
                { label: "Basis", value: basis === "run" ? "Per run" : "Consolidated" },
                {
                    label: "Platform",
                    value: platform === "all" ? "All" : (ENGINE_LABEL[platform] ?? platform),
                },
                {
                    label: "Prompt",
                    value:
                        promptId === "all"
                            ? `All ${prompts?.length ?? 0} tracked prompts`
                            : prompts?.find((p) => p.prompt_id === promptId)?.prompt_text,
                },
            ]}
        >
            <Space direction="vertical" size={16} style={{ width: "100%" }}>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" }}>
                    <Typography.Title level={3} style={{ margin: 0 }}>
                        Trends
                    </Typography.Title>
                    <Select
                        aria-label="Project"
                        style={{ minWidth: 260 }}
                        value={project?.id}
                        placeholder="Choose a project"
                        onChange={(v) => {
                            const n = new URLSearchParams(params);
                            n.set("project", v);
                            setParams(n);
                            setPromptId("all");
                        }}
                        options={(projects ?? []).map((p) => ({
                            value: p.id,
                            label: `${p.name} · ${p.client.brand_name}`,
                        }))}
                    />
                    <Segmented<Basis>
                        aria-label="Basis"
                        value={basis}
                        onChange={setBasis}
                        options={[
                            { value: "run", label: "Per run" },
                            {
                                value: "consolidated",
                                label: `Consolidated (every ${project?.consolidation_runs ?? 3} crawls)`,
                            },
                        ]}
                    />
                    <Select<Engine | "all">
                        aria-label="Platform"
                        style={{ minWidth: 200 }}
                        value={platform}
                        onChange={setPlatform}
                        options={[
                            { value: "all", label: "All platforms (one line each)" },
                            ...(project?.engines ?? []).map((e) => ({
                                value: e,
                                label: (
                                    <span>
                                        <EngineDot engine={e} /> {ENGINE_LABEL[e] ?? e}
                                    </span>
                                ),
                            })),
                        ]}
                    />
                    <Select<MetricChoice>
                        aria-label="Metric"
                        style={{ width: 200 }}
                        value={metric}
                        onChange={setMetric}
                        options={[
                            { value: "both", label: "Citations and mentions" },
                            { value: "citation", label: "Citations only" },
                            { value: "mention", label: "Mentions only" },
                        ]}
                    />
                    <Select<string>
                        aria-label="Prompt"
                        showSearch
                        optionFilterProp="label"
                        style={{ minWidth: 280, maxWidth: 420 }}
                        value={promptId}
                        onChange={setPromptId}
                        options={[
                            {
                                value: "all",
                                label: `All tracked prompts (${prompts?.length ?? 0})`,
                            },
                            ...(prompts ?? []).map((p) => ({
                                value: p.prompt_id,
                                label: p.prompt_text,
                            })),
                        ]}
                    />
                </div>

                {!project && !projectsLoading && <Empty description="Create a project first." />}
                {atlasError && basis === "run" && (
                    <Alert type="error" showIcon message={atlasError.message} />
                )}
                {loading && <Skeleton active paragraph={{ rows: 6 }} />}

                {project && !loading && series && (
                    <>
                        <Typography.Text type="secondary">
                            {basis === "run"
                                ? `${points} pipeline run${points === 1 ? "" : "s"}, each on its own date. Every point is the mean over the prompts in scope; hover a point or open the table for the value.`
                                : points
                                  ? `${points} consolidation${points === 1 ? "" : "s"}; each point is the mean position over its window of crawls.`
                                  : `No consolidation yet: ${positions?.runs_since_last ?? 0} of ${project.consolidation_runs} crawls done. Consolidate from the Runs tab or wait for the window to complete.`}
                        </Typography.Text>
                        {points > 0 && (
                            <Row gutter={[16, 16]}>
                                {(metric === "both" || metric === "citation") && (
                                    <Col xs={24} xl={metric === "both" ? 12 : 24}>
                                        <Card
                                            size="small"
                                            title="Citation rate"
                                            extra={
                                                <Space size={4}>
                                                    <Typography.Text type="secondary">
                                                        client linked in the answer
                                                    </Typography.Text>
                                                    <ExportButton
                                                        title="Citation rate"
                                                        blocks={rateBlocks(
                                                            "Citation rate",
                                                            "citation",
                                                        )}
                                                    />
                                                </Space>
                                            }
                                        >
                                            <TrendLine
                                                points={series.citation}
                                                label={`Citation rate per ${basis === "run" ? "run" : "consolidation"}`}
                                            />
                                        </Card>
                                    </Col>
                                )}
                                {(metric === "both" || metric === "mention") && (
                                    <Col xs={24} xl={metric === "both" ? 12 : 24}>
                                        <Card
                                            size="small"
                                            title="Mention rate"
                                            extra={
                                                <Space size={4}>
                                                    <Typography.Text type="secondary">
                                                        brand named in the text
                                                    </Typography.Text>
                                                    <ExportButton
                                                        title="Mention rate"
                                                        blocks={rateBlocks(
                                                            "Mention rate",
                                                            "mention",
                                                        )}
                                                    />
                                                </Space>
                                            }
                                        >
                                            <TrendLine
                                                points={series.mention}
                                                label={`Mention rate per ${basis === "run" ? "run" : "consolidation"}`}
                                            />
                                        </Card>
                                    </Col>
                                )}
                                <Col span={24}>
                                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                                        Basis per point:{" "}
                                        {basisText(
                                            series.basis,
                                            basis === "run" ? "checks" : "samples",
                                        )}
                                    </Typography.Text>
                                </Col>
                                {charts && (
                                    <Col span={24}>
                                        <TrendCharts
                                            basis={basis}
                                            engines={charts.engines}
                                            frame={charts.frame}
                                            band={charts.band}
                                            single={promptId !== "all"}
                                            metric={metric === "mention" ? "mention" : "citation"}
                                        />
                                    </Col>
                                )}
                            </Row>
                        )}
                        {basis === "run" && points === 0 && (
                            <Empty description="No run recorded for these prompts yet." />
                        )}
                    </>
                )}
            </Space>
        </ExportPage>
    );
}
