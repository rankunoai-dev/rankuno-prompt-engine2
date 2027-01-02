/**
 * The filters the Brand performance and Sentiment tabs share, and the line that
 * says what they selected. Both tabs read the same answers, so a reader who sets
 * the same filters on each compares like with like (ADR 0039, ADR 0044).
 */
import { useState } from "react";
import { Alert, Input, Select, Typography } from "antd";
import type { BrandFilters, BrandPerformance, Project, QuestionKind } from "@/api/endpoints";
import { fmtDate, num } from "@/app/format";
import { ENGINE_LABEL } from "@/app/theme";
import { periodLabel } from "@/lib/brandTrend";
import { counted } from "@/lib/brandView";

type Scope = BrandPerformance["scope"];

const ALL = "all";
const LATEST = "latest";
/** Not a period the server knows: it opens the two day fields. */
const CUSTOM = "custom";

const NAMES: { value: QuestionKind | typeof ALL; label: string }[] = [
    { value: ALL, label: "All questions" },
    { value: "none", label: "Name no brand" },
    { value: "client", label: "Name you" },
    { value: "rival", label: "Name a rival" },
];

export function useScopeFilters() {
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
    return { filters, set, days, setDay, setPeriod, backwards };
}

/** What was selected, for the head of a downloaded page. */
export function scopeFacts(scope: Scope, filters: BrandFilters) {
    const names = NAMES.find((n) => n.value === (filters.names ?? ALL))!.label;
    return [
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
    ];
}

export function ScopeBar({
    project,
    scope,
    state,
}: {
    project: Project;
    scope: Scope;
    state: ReturnType<typeof useScopeFilters>;
}) {
    const { filters, set, days, setDay, setPeriod, backwards } = state;
    return (
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
            <span data-testid="period-select">
                <Select
                    aria-label="Period"
                    value={
                        days ? CUSTOM : filters.period === LATEST ? scope.period : filters.period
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
                            The first day is after the last, so the days are not applied yet.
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
    );
}

/** What to know before quoting a figure; on an empty page, why it is empty. */
export function ScopeNotes({ notes, empty }: { notes: string[]; empty: string | null }) {
    if (notes.length === 0) return null;
    return (
        <Alert
            type="info"
            showIcon
            data-testid="notes"
            message={empty ?? "Before quoting a figure from this page"}
            description={
                <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                    {notes.map((note) => (
                        <li key={note}>{note}</li>
                    ))}
                </ul>
            }
        />
    );
}
