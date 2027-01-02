/**
 * The Runs dashboard (ADR 0036): what each pipeline run asked and what it
 * reserved, from the rows the "Pipeline runs" table lists.
 */
import { useMemo } from "react";
import { Col, Row } from "antd";
import type { RunRow } from "@/api/endpoints";
import { fmtDate, fmtDateTime, money, num, pct } from "@/app/format";
import {
    ChartCard,
    Legend,
    LineChart,
    ROLE,
    STATUS,
    TimeColumns,
    seriesColor,
} from "@/components/viz";
import { runSeries, type RunPoint } from "@/lib/activityCharts";

const SHOWN = 40;

const CALLS = [
    { key: "answered", label: "Answered", color: seriesColor(0) },
    { key: "failed", label: "Failed", color: STATUS.critical },
];

export function RunCharts({ runs }: { runs: RunRow[] | undefined }) {
    const points = useMemo(() => runSeries(runs, SHOWN), [runs]);
    const cut = (runs?.length ?? 0) > points.length;
    if (!points.length) return null;
    const scope = cut
        ? `The newest ${num(points.length)} of ${num(runs?.length)} runs`
        : "Every run";
    const calls = points.reduce((sum, p) => sum + p.answered + p.failed, 0);
    const failed = points.reduce((sum, p) => sum + p.failed, 0);
    const last = points[points.length - 1]!;
    const hasCosts = last.running !== null;
    return (
        <section aria-label="Dashboard" data-testid="run-charts">
            <Row gutter={[16, 16]}>
                <Col xs={24} xl={hasCosts ? 12 : 24}>
                    <ChartCard<RunPoint>
                        title="Platform calls per run"
                        basis={`${scope}, oldest first: ${num(calls)} calls, ${num(failed)} failed (${pct(calls ? failed / calls : null)}).`}
                        label="Platform calls per pipeline run, split into answered and failed."
                        exportAs={{
                            shape: "stacked",
                            series: ["a", "f"],
                            colours: { a: CALLS[0]!.color, f: CALLS[1]!.color },
                            limit: SHOWN,
                        }}
                        table={{
                            rowKey: (p) => p.runId,
                            rows: points,
                            columns: [
                                {
                                    title: "Started",
                                    key: "s",
                                    render: (p) => fmtDateTime(p.startedAt),
                                    value: (p) => p.startedAt,
                                    kind: "datetime",
                                },
                                {
                                    title: "Answered",
                                    key: "a",
                                    align: "right",
                                    render: (p) => num(p.answered),
                                },
                                {
                                    title: "Failed",
                                    key: "f",
                                    align: "right",
                                    render: (p) => num(p.failed),
                                },
                            ],
                        }}
                    >
                        <Legend items={CALLS} />
                        <TimeColumns
                            unit="calls"
                            height={200}
                            series={CALLS}
                            points={points.map((p) => ({
                                key: p.runId,
                                label: fmtDate(p.startedAt),
                                values: { answered: p.answered, failed: p.failed },
                            }))}
                        />
                    </ChartCard>
                </Col>
                {hasCosts && (
                    <Col xs={24} xl={12}>
                        <ChartCard<RunPoint>
                            title="Estimated spend, running total"
                            basis={`${scope}: ${money(last.running)} reserved in all. The estimate is what the ledger set aside; the Costs screen has what was paid.`}
                            label="The running total of estimated spend across pipeline runs."
                            empty="A running total needs at least two runs."
                            exportAs={{
                                shape: "line",
                                series: ["r"],
                                colours: { r: ROLE.client },
                                limit: SHOWN,
                            }}
                            table={{
                                rowKey: (p) => p.runId,
                                rows: points.length > 1 ? points : [],
                                columns: [
                                    {
                                        title: "Started",
                                        key: "s",
                                        render: (p) => fmtDateTime(p.startedAt),
                                        value: (p) => p.startedAt,
                                        kind: "datetime",
                                    },
                                    {
                                        title: "This run",
                                        key: "c",
                                        align: "right",
                                        render: (p) => money(p.cost),
                                    },
                                    {
                                        title: "Running total",
                                        key: "r",
                                        align: "right",
                                        render: (p) => money(p.running),
                                    },
                                ],
                            }}
                        >
                            <LineChart
                                height={200}
                                labels={points.map((p) => fmtDate(p.startedAt))}
                                format={(v) => money(v, v > 0 && v < 10 ? 2 : 0)}
                                basis={(i) => `this run ${money(points[i]?.cost)}`}
                                series={[
                                    {
                                        key: "running",
                                        label: "Running total",
                                        color: ROLE.client,
                                        values: points.map((p) => p.running),
                                    },
                                ]}
                            />
                        </ChartCard>
                    </Col>
                )}
            </Row>
        </section>
    );
}
