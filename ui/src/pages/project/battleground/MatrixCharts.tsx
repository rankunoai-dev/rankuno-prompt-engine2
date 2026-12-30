/**
 * The Battleground dashboard (ADR 0036): the matrix below it, counted. It
 * follows the page's own mode, so in point-in-time it counts the chosen crawl
 * and says so; movement needs two consolidated windows and says that too.
 */
import { useMemo } from "react";
import { Col, Row } from "antd";
import type { PositionsView, Project, PromptResult } from "@/api/endpoints";
import { usePositions } from "@/api/queries";
import { fmtDate, num, pct } from "@/app/format";
import { EngineDot } from "@/components/EngineTag";
import {
    ChartCard,
    Flow,
    HeatGrid,
    Legend,
    STATUS,
    StackedBars,
    engineName,
    engineColor,
    engineShort,
    type VizColumn,
} from "@/components/viz";
import { cellFromPosition, type MatrixGroup } from "@/lib/matrix";
import {
    CELL_STATES,
    cellKinds,
    cellMovement,
    platformStates,
    topicCell,
    type CellState,
    type Movement,
    type PlatformStates,
} from "@/lib/matrixCharts";

const STATE_LABEL: Record<CellState, string> = {
    linked: "Linked",
    mentioned: "Mentioned only",
    competitor: "Competitor wins",
    absent: "Absent",
};
const STATE_COLOR: Record<CellState, string> = {
    linked: STATUS.good,
    mentioned: STATUS.warning,
    competitor: STATUS.critical,
    absent: STATUS.neutral,
};
const STATE_SERIES = CELL_STATES.map((s) => ({
    key: s,
    label: STATE_LABEL[s],
    color: STATE_COLOR[s],
}));

export function MatrixCharts({
    project,
    engines,
    groups,
    results,
    positions,
    consolidated,
    basis,
}: {
    project: Project;
    engines: string[];
    groups: MatrixGroup[];
    results: PromptResult[] | undefined;
    positions: PositionsView | undefined;
    /** The page is in its consolidated mode, whether or not a window exists yet. */
    consolidated: boolean;
    /** The page's own sentence about what the cells rest on. */
    basis: string;
}) {
    if (!groups.length) return null;
    return (
        <section aria-label="Dashboard" data-testid="matrix-charts">
            <Row gutter={[16, 16]}>
                <Col xs={24} xl={10}>
                    <States engines={engines} groups={groups} basis={basis} />
                </Col>
                <Col xs={24} xl={14}>
                    <MovementFlow
                        project={project}
                        engines={engines}
                        groups={groups}
                        results={results}
                        positions={positions}
                        consolidated={consolidated}
                    />
                </Col>
                {groups.length > 1 && (
                    <Col span={24}>
                        <TopicGrid engines={engines} groups={groups} />
                    </Col>
                )}
            </Row>
        </section>
    );
}

function States({
    engines,
    groups,
    basis,
}: {
    engines: string[];
    groups: MatrixGroup[];
    basis: string;
}) {
    const rows = useMemo(() => platformStates(groups, engines), [groups, engines]);
    const drawn = rows.filter((r) => r.sampled > 0);
    const unsampled = rows.reduce((sum, r) => sum + r.unsampled, 0);
    return (
        <ChartCard<PlatformStates>
            title="Where you stand, by platform"
            basis={drawn.length ? `Prompts in each state, per platform. ${basis}.` : undefined}
            label="For each platform, the share of sampled prompts where the brand is linked, mentioned only, beaten by a competitor, or absent."
            empty="No prompt has been sampled yet."
            note={
                unsampled > 0
                    ? `${num(unsampled)} prompt and platform pair${unsampled === 1 ? " is" : "s are"} not sampled yet and left out of the shares.`
                    : undefined
            }
            exportAs={{ shape: "stacked", series: [...CELL_STATES], colours: STATE_COLOR }}
            table={{
                rowKey: (r) => r.engine,
                rows: drawn,
                columns: [
                    { title: "Platform", key: "p", render: (r) => engineName(r.engine) },
                    ...CELL_STATES.map((s): VizColumn<PlatformStates> => ({
                        title: STATE_LABEL[s],
                        key: s,
                        align: "right",
                        render: (r) =>
                            `${num(r.counts[s])} (${pct(r.sampled ? r.counts[s] / r.sampled : null)})`,
                    })),
                    {
                        title: "Not sampled",
                        key: "u",
                        align: "right",
                        render: (r) => num(r.unsampled),
                    },
                ],
            }}
        >
            <Legend items={STATE_SERIES} />
            <StackedBars
                unit="prompts"
                series={STATE_SERIES}
                rows={drawn.map((r) => ({
                    key: r.engine,
                    label: (
                        <>
                            <EngineDot engine={r.engine} />
                            <span className="pe-viz-text">{engineShort(r.engine)}</span>
                        </>
                    ),
                    labelText: engineName(r.engine),
                    values: r.counts,
                }))}
            />
        </ChartCard>
    );
}

function MovementFlow({
    project,
    engines,
    groups,
    results,
    positions,
    consolidated,
}: {
    project: Project;
    engines: string[];
    groups: MatrixGroup[];
    results: PromptResult[] | undefined;
    positions: PositionsView | undefined;
    consolidated: boolean;
}) {
    const head = consolidated ? (positions?.consolidation ?? null) : null;
    // The window consolidated before the one on screen.
    const previous = useMemo(
        () =>
            head
                ? ((positions?.history ?? [])
                      .filter((c) => c.id !== head.id && c.consolidated_at <= head.consolidated_at)
                      .sort((a, b) => b.consolidated_at.localeCompare(a.consolidated_at))[0] ??
                  null)
                : null,
        [head, positions],
    );
    const { data: earlier } = usePositions(previous ? project.id : undefined, previous?.id ?? null);
    const summary = useMemo(() => {
        if (!previous || !earlier || !results) return null;
        const byKey = new Map(earlier.positions.map((p) => [`${p.prompt_id}|${p.engine}`, p]));
        const before = new Map(
            results.flatMap((r) =>
                engines.map((e) => {
                    const key = `${r.prompt.prompt_id}|${e}`;
                    return [key, cellFromPosition(byKey.get(key), project).kind] as const;
                }),
            ),
        );
        return cellMovement(before, cellKinds(groups, engines));
    }, [previous, earlier, results, engines, groups, project]);

    const links = summary?.links ?? [];
    const lefts = CELL_STATES.filter((s) => links.some((l) => l.from === s));
    const rights = CELL_STATES.filter((s) => links.some((l) => l.to === s));
    const fromTotal = (s: CellState) =>
        links.filter((l) => l.from === s).reduce((sum, l) => sum + l.value, 0);
    return (
        <ChartCard<Movement>
            title="How the cells moved since the window before"
            basis={
                summary && previous && head
                    ? `${num(summary.compared)} prompt and platform pairs sampled in both windows; ${num(summary.changed)} changed state. Left: the window of ${fmtDate(previous.consolidated_at)}. Right: the window of ${fmtDate(head.consolidated_at)}.`
                    : undefined
            }
            label="Prompt and platform pairs grouped by their state in the previous consolidated window and their state in this one."
            empty={
                !consolidated
                    ? "Movement compares two consolidated windows. Choose Consolidated above to see it."
                    : !head
                      ? "Movement appears once two windows have been consolidated."
                      : !previous
                        ? "This is the first consolidated window; movement appears with the second."
                        : "Loading the window before…"
            }
            note={
                summary && summary.skipped > 0
                    ? `${num(summary.skipped)} pair${summary.skipped === 1 ? " was" : "s were"} sampled in only one of the two windows and left out.`
                    : undefined
            }
            exportAs="none"
            exportText={
                summary && previous && head
                    ? {
                          basis: `${num(summary.compared)} prompt and platform pairs sampled in both windows; ${num(summary.changed)} changed state. "Was" is the window of ${fmtDate(previous.consolidated_at)}, "Now" the window of ${fmtDate(head.consolidated_at)}.`,
                      }
                    : undefined
            }
            table={{
                rowKey: (l) => `${l.from}>${l.to}`,
                rows: [...links].sort(
                    (a, b) =>
                        Number(a.from === a.to) - Number(b.from === b.to) || b.value - a.value,
                ),
                columns: [
                    { title: "Was", key: "f", render: (l) => STATE_LABEL[l.from] },
                    { title: "Now", key: "t", render: (l) => STATE_LABEL[l.to] },
                    { title: "Pairs", key: "v", align: "right", render: (l) => num(l.value) },
                    {
                        title: "Of that starting state",
                        key: "s",
                        align: "right",
                        render: (l) => pct(l.value / fromTotal(l.from)),
                    },
                ],
            }}
        >
            <Flow
                unit="pairs"
                height={240}
                left={lefts.map((s) => ({
                    key: `was:${s}`,
                    label: STATE_LABEL[s],
                    color: STATE_COLOR[s],
                }))}
                right={rights.map((s) => ({
                    key: `now:${s}`,
                    label: STATE_LABEL[s],
                    color: STATE_COLOR[s],
                }))}
                links={links.map((l) => ({
                    from: `was:${l.from}`,
                    to: `now:${l.to}`,
                    value: l.value,
                }))}
                describe={(from, to, value) =>
                    from.label === to.label
                        ? `${num(value)} pair${value === 1 ? "" : "s"} stayed ${from.label.toLowerCase()}`
                        : `${num(value)} pair${value === 1 ? "" : "s"} went from ${from.label.toLowerCase()} to ${to.label.toLowerCase()}`
                }
            />
        </ChartCard>
    );
}

interface TopicRow {
    key: string;
    label: string;
    group: MatrixGroup;
}

function TopicGrid({ engines, groups }: { engines: string[]; groups: MatrixGroup[] }) {
    const rows: TopicRow[] = groups.map((g) => ({ key: g.subtopic, label: g.subtopic, group: g }));
    const sampled = groups.reduce((sum, g) => sum + g.sampled, 0);
    return (
        <ChartCard<TopicRow>
            title="Linked share by topic and platform"
            exportAs={{
                shape: "bars",
                series: engines,
                colours: Object.fromEntries(engines.map((e) => [e, engineColor(e)])),
            }}
            basis="Each cell: the share of the topic's sampled prompts where the brand is linked on that platform, and the count behind it."
            label="Topics against platforms; each cell is the share of the topic's sampled prompts that link the brand on that platform."
            empty="No prompt has been sampled yet."
            table={{
                rowKey: (r) => r.key,
                rows: sampled ? rows : [],
                columns: [
                    { title: "Topic", key: "t", render: (r) => r.label },
                    {
                        title: "Prompts",
                        key: "n",
                        align: "right",
                        render: (r) => num(r.group.rows.length),
                    },
                    ...engines.map((e): VizColumn<TopicRow> => ({
                        title: engineShort(e),
                        key: e,
                        align: "right",
                        render: (r) => {
                            const c = topicCell(r.group, e);
                            return c.sampled
                                ? `${num(c.linked)} of ${num(c.sampled)} (${pct(c.linked / c.sampled)})`
                                : "—";
                        },
                    })),
                ],
            }}
        >
            <HeatGrid
                corner="Topic \ platform"
                scale={["0% linked", "100% linked"]}
                rows={rows}
                cols={engines.map((e) => ({ key: e, label: engineShort(e) }))}
                cell={(r, c) => {
                    const cell = topicCell(r.group, c.key);
                    const where = `${r.label} on ${engineName(c.key)}`;
                    if (!cell.sampled)
                        return { t: null, text: "—", title: `${where}: not sampled yet` };
                    const share = cell.linked / cell.sampled;
                    return {
                        t: share,
                        text: `${pct(share)} · ${num(cell.linked)}/${num(cell.sampled)}`,
                        title: `${where}: linked on ${num(cell.linked)} of ${num(cell.sampled)} sampled prompts (${pct(share)})`,
                    };
                }}
            />
        </ChartCard>
    );
}
