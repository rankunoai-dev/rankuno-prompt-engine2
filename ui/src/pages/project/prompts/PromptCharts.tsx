/**
 * The Prompts dashboard (ADR 0036): the tracked prompts counted by verdict and
 * by intent and stage, and the sampling view drawn: how settled each answer
 * is, and what the next crawl will spend because of it (ADR 0025).
 */
import { useMemo, useState } from "react";
import { Col, Row, Segmented } from "antd";
import type { Project, SamplingDecision, SamplingPolicy } from "@/api/endpoints";
import { useSampling } from "@/api/queries";
import { num, pct, pctRange } from "@/app/format";
import {
    ChartCard,
    Donut,
    HeatGrid,
    Legend,
    ROLE,
    RangePlot,
    STATUS,
    SegBar,
    Waterfall,
    engineColor,
    engineShort,
} from "@/components/viz";
import {
    UNCLASSIFIED,
    callPlan,
    intentStageGrid,
    stabilityCounts,
    unsettledPairs,
    verdictCounts,
    type PlanStep,
    type StabilityState,
} from "@/lib/promptCharts";
import type { PromptRowView, PromptVerdict } from "@/lib/promptView";

const VERDICT: Record<PromptVerdict, { label: string; color: string }> = {
    linked: { label: "Linked", color: STATUS.good },
    mentioned: { label: "Mentioned only", color: STATUS.warning },
    absent: { label: "Absent", color: ROLE.competitor },
    unsampled: { label: "Not sampled", color: ROLE.other },
};

const STATE: Record<StabilityState, { label: string; color: string }> = {
    stable: { label: "Settled", color: STATUS.good },
    volatile: { label: "Still moving", color: STATUS.warning },
    failing: { label: "Calls failing", color: STATUS.critical },
    unknown: { label: "Not judged yet", color: ROLE.other },
};

const PLAN: Record<PlanStep["key"], { label: string; color: string }> = {
    baseline: { label: "A fixed plan would spend", color: ROLE.competitor },
    saved: { label: "Saved on settled pairs", color: STATUS.good },
    boosted: { label: "Added to pairs still moving", color: STATUS.warning },
    planned: { label: "This crawl will spend", color: ROLE.client },
};

const titleCase = (v: string) =>
    v === UNCLASSIFIED
        ? "Not classified"
        : v
              .toLowerCase()
              .replace(/_/g, " ")
              .replace(/(^|\s)\S/g, (c) => c.toUpperCase());

const clip = (text: string, max = 46) =>
    text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;

export function PromptCharts({
    project,
    rows,
    onPick,
}: {
    project: Project;
    rows: PromptRowView[];
    /** Narrow the table to one intent and stage. */
    onPick: (intent: string, stage: string) => void;
}) {
    if (!rows.length) return null;
    return (
        <section aria-label="Dashboard" data-testid="prompt-charts">
            <Row gutter={[16, 16]}>
                <Col xs={24} xl={9}>
                    <Verdicts rows={rows} />
                </Col>
                <Col xs={24} xl={15}>
                    <IntentStage rows={rows} onPick={onPick} />
                </Col>
                <Col span={24}>
                    <Stability project={project} />
                </Col>
            </Row>
        </section>
    );
}

function Verdicts({ rows }: { rows: PromptRowView[] }) {
    const counts = useMemo(() => verdictCounts(rows), [rows]);
    return (
        <ChartCard
            title="Where the prompts stand"
            basis={`${num(rows.length)} tracked prompts, each by its best result on any platform in the latest crawl.`}
            label="Tracked prompts split by verdict: linked, mentioned only, absent, or not sampled."
            exportAs={{ shape: "donut", series: ["c"], rowColour: (c) => VERDICT[c.verdict].color }}
            table={{
                rowKey: (c) => c.verdict,
                rows: counts,
                columns: [
                    { title: "Verdict", key: "v", render: (c) => VERDICT[c.verdict].label },
                    { title: "Prompts", key: "c", align: "right", render: (c) => num(c.count) },
                    {
                        title: "Share",
                        key: "s",
                        align: "right",
                        render: (c) => pct(c.count / rows.length),
                    },
                ],
            }}
        >
            <Donut
                unit="prompts"
                slices={counts.map((c) => ({
                    key: c.verdict,
                    label: VERDICT[c.verdict].label,
                    value: c.count,
                    color: VERDICT[c.verdict].color,
                }))}
            />
        </ChartCard>
    );
}

function IntentStage({
    rows,
    onPick,
}: {
    rows: PromptRowView[];
    onPick: (intent: string, stage: string) => void;
}) {
    const grid = useMemo(() => intentStageGrid(rows), [rows]);
    const classified = grid.intents.some((i) => i !== UNCLASSIFIED);
    const cells = grid.intents.flatMap((intent) =>
        grid.stages
            .map((stage) => ({ intent, stage, ...grid.cell(intent, stage) }))
            .filter((c) => c.prompts > 0),
    );
    return (
        <ChartCard
            title="Linked prompts by intent and stage"
            basis="Each cell: the share of its sampled prompts that are linked on at least one platform, and how many prompts it holds."
            label="Search intent against decision stage; each cell shows the share of prompts linked and the number of prompts."
            empty="No prompt carries an intent or a decision stage yet."
            note="Select a cell to narrow the table below to it."
            exportText={{ note: "" }}
            exportAs="none"
            table={{
                rowKey: (c) => `${c.intent}|${c.stage}`,
                rows: classified ? cells : [],
                columns: [
                    { title: "Intent", key: "i", render: (c) => titleCase(c.intent) },
                    { title: "Stage", key: "s", render: (c) => titleCase(c.stage) },
                    { title: "Prompts", key: "p", align: "right", render: (c) => num(c.prompts) },
                    { title: "Sampled", key: "m", align: "right", render: (c) => num(c.sampled) },
                    { title: "Linked", key: "l", align: "right", render: (c) => num(c.linked) },
                    {
                        title: "Share linked",
                        key: "r",
                        align: "right",
                        render: (c) => pct(c.sampled ? c.linked / c.sampled : null),
                    },
                ],
            }}
        >
            <HeatGrid
                corner="Intent \ stage"
                scale={["0% linked", "100% linked"]}
                rows={grid.intents.map((key) => ({ key, label: titleCase(key) }))}
                cols={grid.stages.map((key) => ({ key, label: titleCase(key) }))}
                onCell={(r, c) => {
                    if (r.key !== UNCLASSIFIED && c.key !== UNCLASSIFIED) onPick(r.key, c.key);
                }}
                cell={(r, c) => {
                    const cell = grid.cell(r.key, c.key);
                    const where = `${r.label}, ${c.label}`;
                    if (!cell.prompts) return { t: null, text: "", title: `${where}: no prompt` };
                    if (!cell.sampled) {
                        return {
                            t: null,
                            text: `${num(cell.prompts)} · —`,
                            title: `${where}: ${num(cell.prompts)} prompts, none sampled yet`,
                        };
                    }
                    const share = cell.linked / cell.sampled;
                    return {
                        t: share,
                        text: `${pct(share)} · ${num(cell.prompts)}`,
                        title: `${where}: ${num(cell.linked)} of ${num(cell.sampled)} sampled prompts linked (${pct(share)}); ${num(cell.prompts)} prompts in all`,
                    };
                }}
            />
        </ChartCard>
    );
}

const POLICIES: { value: SamplingPolicy | "own"; label: string }[] = [
    { value: "own", label: "Configured" },
    { value: "save", label: "Save" },
    { value: "reallocate", label: "Reallocate" },
];

function Stability({ project }: { project: Project }) {
    const [policy, setPolicy] = useState<SamplingPolicy | "own">("own");
    const { data, isLoading, error } = useSampling(project.id, policy === "own" ? null : policy);
    const decisions = useMemo(() => data?.decisions ?? [], [data]);
    const states = useMemo(() => stabilityCounts(decisions), [decisions]);
    const moving = useMemo(() => unsettledPairs(decisions), [decisions]);
    const plan = useMemo(() => (data ? callPlan(data.summary) : []), [data]);
    const judged = states.filter((s) => s.state !== "unknown").reduce((sum, s) => sum + s.pairs, 0);
    const summary = data?.summary;
    const toggle = (
        <Segmented
            size="small"
            value={policy}
            onChange={(v) => setPolicy(v as SamplingPolicy | "own")}
            options={POLICIES}
        />
    );
    return (
        <Row gutter={[16, 16]}>
            <Col xs={24} xl={14}>
                <ChartCard
                    title="How settled each answer is"
                    basis={
                        decisions.length
                            ? `${num(decisions.length)} prompt and platform pairs over the last ${data?.window_crawls} crawls; ${num(judged)} have been judged.`
                            : undefined
                    }
                    label="Prompt and platform pairs by stability, and the pairs whose 95% range still reaches across 50%."
                    empty={
                        error
                            ? "The sampling view could not be read."
                            : isLoading
                              ? "Reading the sampling view…"
                              : "No prompt has been planned for a crawl yet."
                    }
                    note={
                        moving.length
                            ? "Below the bar: the pairs nearest to turning. A range that crosses the dashed line could be read either way."
                            : judged
                              ? "No judged pair has a range that reaches across 50%."
                              : "A pair is judged once it has enough recent crawls; until then nothing says where it stands."
                    }
                    exportAs="none"
                    exportText={{
                        note: "A pair is judged once it has enough recent crawls. A 95% range that reaches across 50% could be read either way.",
                    }}
                    table={{
                        rowKey: (d) => `${d.tracked_id}:${d.engine}`,
                        rows: decisions,
                        columns: [
                            { title: "Prompt", key: "p", render: (d) => d.prompt_text },
                            { title: "Platform", key: "e", render: (d) => engineShort(d.engine) },
                            {
                                title: "State",
                                key: "s",
                                render: (d) => STATE[d.stability.state].label,
                            },
                            {
                                title: "Cited",
                                key: "r",
                                align: "right",
                                render: (d) => pct(d.stability.rate),
                            },
                            {
                                title: "Likely",
                                key: "b",
                                align: "right",
                                render: (d) =>
                                    pctRange(d.stability.rate_low, d.stability.rate_high),
                            },
                            {
                                title: "Crawls",
                                key: "c",
                                align: "right",
                                render: (d) => num(d.stability.crawls),
                            },
                        ],
                    }}
                >
                    <Legend
                        items={states
                            .filter((s) => s.pairs > 0)
                            .map((s) => ({
                                key: s.state,
                                label: `${STATE[s.state].label} ${num(s.pairs)}`,
                                color: STATE[s.state].color,
                            }))}
                    />
                    <SegBar
                        unit="pairs"
                        segments={states.map((s) => ({
                            key: s.state,
                            label: STATE[s.state].label,
                            value: s.pairs,
                            color: STATE[s.state].color,
                        }))}
                    />
                    {moving.length > 0 && (
                        <div style={{ marginTop: 14 }}>
                            <RangePlot
                                reference={0.5}
                                referenceLabel="50%, where a verdict turns"
                                rows={moving.map((d: SamplingDecision) => ({
                                    key: `${d.tracked_id}:${d.engine}`,
                                    label: (
                                        <span className="pe-viz-text" title={d.prompt_text}>
                                            {engineShort(d.engine)} · {clip(d.prompt_text)}
                                        </span>
                                    ),
                                    labelText: `${engineShort(d.engine)}, ${d.prompt_text}`,
                                    low: d.stability.rate_low ?? 0,
                                    high: d.stability.rate_high ?? 0,
                                    mid: d.stability.rate ?? 0,
                                    color: engineColor(d.engine),
                                    detail: `${num(d.stability.cited_samples)} of ${num(d.stability.ok_samples)} answers cited · ${num(d.stability.flips)} flips`,
                                }))}
                            />
                        </div>
                    )}
                </ChartCard>
            </Col>
            <Col xs={24} xl={10}>
                <ChartCard<PlanStep>
                    title="Calls in the next crawl"
                    basis={
                        summary
                            ? `${num(summary.calls_planned)} calls for ${num(summary.due_pairs)} due pairs${
                                  data?.simulated ? ", simulated" : ""
                              }; policy: ${summary.policy}.`
                            : undefined
                    }
                    label="The next crawl's calls: a fixed plan, less the calls saved on settled pairs, plus the calls added to pairs still moving."
                    extra={toggle}
                    empty={
                        summary
                            ? `Nothing is skipped or added under this policy: ${num(summary.calls_planned)} calls, the same as a fixed plan.`
                            : "No plan to show yet."
                    }
                    note={data?.warnings?.[0]}
                    exportAs="none"
                    table={{
                        rowKey: (s) => s.key,
                        rows: plan,
                        columns: [
                            { title: "Step", key: "l", render: (s) => PLAN[s.key].label },
                            {
                                title: "Calls",
                                key: "v",
                                align: "right",
                                render: (s) =>
                                    s.kind === "total"
                                        ? num(s.value)
                                        : `${s.value > 0 ? "+" : "−"}${num(Math.abs(s.value))}`,
                            },
                        ],
                    }}
                >
                    <Waterfall
                        steps={plan.map((s) => ({
                            key: s.key,
                            label: <span className="pe-viz-text">{PLAN[s.key].label}</span>,
                            labelText: PLAN[s.key].label,
                            kind: s.kind,
                            value: s.value,
                            color: PLAN[s.key].color,
                        }))}
                    />
                </ChartCard>
            </Col>
        </Row>
    );
}
