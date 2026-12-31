/**
 * One project at a glance: verdict, next crawl, consolidation progress and the
 * top action. Detail lives behind the card.
 */
import { Button, Card, Dropdown, Skeleton, Space, Tooltip, Typography } from "antd";
import {
    DeleteOutlined,
    EditOutlined,
    LockOutlined,
    MoreOutlined,
    StarFilled,
} from "@ant-design/icons";
import { Link, useNavigate } from "react-router-dom";
import type { Project } from "@/api/endpoints";
import { useInsights, usePositions, useResults } from "@/api/queries";
import { intervalText, relative } from "@/app/format";
import { EngineTag } from "@/components/EngineTag";
import { UnmeasuredTag, VerdictTag } from "@/components/VerdictTag";
import { MiniBars, engineColor, engineName, orderEngines } from "@/components/viz";
import { actionTitle } from "@/lib/actionTypes";
import { summariseDue } from "@/lib/due";

interface Props {
    project: Project;
    running: boolean;
    canManage: boolean;
    onEdit: (p: Project) => void;
    onDelete: (p: Project) => void;
}

export function ProjectCard({ project, running, canManage, onEdit, onDelete }: Props) {
    const navigate = useNavigate();
    const { data: results } = useResults(project.id);
    const { data: positions } = usePositions(project.id);
    const { data: insights, isLoading: insightsLoading } = useInsights(project.id);
    const due = summariseDue(results);
    const runsSince = positions?.runs_since_last ?? 0;
    const window = project.consolidation_runs;
    const topAction = insights?.actions.find((a) => a.status === "open");
    // A platform with no answers was not measured, so it has no verdict to count.
    const health = (insights?.health ?? []).filter((h) => h.samples > 0);
    const winning = health.filter((h) => h.verdict === "winning").length;
    const losing = health.filter((h) => h.verdict === "losing");
    // One small column per platform that has answers; no answers, no column.
    const measured = orderEngines(health.map((h) => h.engine)).map((e) =>
        health.find((h) => h.engine === e)!,
    );
    const overall = !health.length
        ? null
        : winning === health.length
          ? ("winning" as const)
          : losing.length
            ? ("losing" as const)
            : health.some((h) => h.verdict === "present" || h.verdict === "winning")
              ? ("present" as const)
              : ("invisible" as const);

    return (
        <Card
            hoverable
            onClick={() => navigate(`/projects/${project.id}/overview`)}
            style={{ height: "100%" }}
            styles={{ body: { display: "flex", flexDirection: "column", gap: 10, height: "100%" } }}
            role="link"
            aria-label={`Open ${project.name}`}
            tabIndex={0}
            onKeyDown={(e) => {
                if (e.key === "Enter") navigate(`/projects/${project.id}/overview`);
            }}
        >
            <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                    <Typography.Text strong style={{ fontSize: 16 }}>
                        {running && (
                            <span
                                className="pe-dot"
                                title="Run in progress"
                                style={{ marginRight: 8 }}
                            />
                        )}
                        {project.name}
                        {project.protected && (
                            <Tooltip
                                title={`Read-only for everyone except the owner (${project.owner}).`}
                            >
                                <LockOutlined
                                    aria-label="Protected by an owner credential"
                                    className="pe-muted"
                                    style={{ marginLeft: 8, fontSize: 13 }}
                                />
                            </Tooltip>
                        )}
                    </Typography.Text>
                    <div>
                        <Typography.Text type="secondary">
                            {project.client.brand_name} · {project.client.lob}
                            {project.enabled ? "" : " · paused"}
                        </Typography.Text>
                    </div>
                </div>
                {canManage && (
                    <Dropdown
                        trigger={["click"]}
                        menu={{
                            items: [
                                { key: "edit", icon: <EditOutlined />, label: "Edit" },
                                {
                                    key: "delete",
                                    icon: <DeleteOutlined />,
                                    label: "Delete",
                                    danger: true,
                                },
                            ],
                            onClick: ({ key, domEvent }) => {
                                domEvent.stopPropagation();
                                if (key === "edit") onEdit(project);
                                if (key === "delete") onDelete(project);
                            },
                        }}
                    >
                        <Button
                            type="text"
                            icon={<MoreOutlined />}
                            aria-label={`Actions for ${project.name}`}
                            onClick={(e) => e.stopPropagation()}
                        />
                    </Dropdown>
                )}
            </div>

            <div>
                {orderEngines(project.engines).map((e) => (
                    <EngineTag key={e} engine={e} short />
                ))}
            </div>

            <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 16px", fontSize: 13 }}>
                <span>
                    <Typography.Text type="secondary">Runs </Typography.Text>
                    {intervalText(project.interval)}
                </span>
                <Tooltip
                    title={
                        results
                            ? `${due.dueNow} prompt × platform checks due now (${due.neverSampled} never sampled)`
                            : "Loading…"
                    }
                >
                    <span>
                        <Typography.Text type="secondary">Next crawl </Typography.Text>
                        {!project.enabled
                            ? "paused"
                            : !results
                              ? "…"
                              : due.dueNow
                                ? `due now (${due.promptsDue} prompt${due.promptsDue === 1 ? "" : "s"})`
                                : due.nextDueAt
                                  ? relative(due.nextDueAt.toISOString())
                                  : "no prompts"}
                    </span>
                </Tooltip>
                <Tooltip
                    title={`Positions consolidate automatically after every ${window} full crawls`}
                >
                    <span>
                        <Typography.Text type="secondary">Consolidation </Typography.Text>
                        {positions ? `${runsSince} of ${window} crawls` : "…"}
                    </span>
                </Tooltip>
            </div>

            <div style={{ marginTop: "auto", display: "flex", flexDirection: "column", gap: 6 }}>
                {measured.length > 0 && (
                    <div
                        data-testid="card-rates"
                        style={{ display: "flex", alignItems: "flex-end", gap: 8 }}
                    >
                        <MiniBars
                            items={measured.map((h) => ({
                                key: h.engine,
                                label: engineName(h.engine),
                                value: h.cited_rate,
                                color: engineColor(h.engine),
                            }))}
                        />
                        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                            cited rate by platform
                        </Typography.Text>
                    </div>
                )}
                {insightsLoading ? (
                    <Skeleton active paragraph={{ rows: 1 }} title={false} />
                ) : overall ? (
                    <Space size={6} wrap>
                        <VerdictTag verdict={overall} losingTo={losing[0]?.losing_to ?? null} />
                        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                            {winning}/{health.length} platforms winning
                            {insights?.basis.low_confidence ? " · low confidence" : ""}
                        </Typography.Text>
                    </Space>
                ) : (
                    <div>
                        <UnmeasuredTag />
                    </div>
                )}
                {topAction && (
                    <Link
                        to={`/projects/${project.id}/actions#${topAction.id}`}
                        onClick={(e) => e.stopPropagation()}
                        style={{ display: "flex", gap: 6, alignItems: "flex-start", fontSize: 13 }}
                    >
                        <StarFilled className="pe-star-on" style={{ marginTop: 3 }} />
                        <span className="pe-ellipsis" title={actionTitle(topAction)}>
                            {actionTitle(topAction)}
                        </span>
                    </Link>
                )}
            </div>
        </Card>
    );
}
