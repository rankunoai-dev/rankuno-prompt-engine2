/**
 * One prompt on one platform, crawl by crawl: the line above the drawer's
 * history table (ADR 0036). The table below it is its table view.
 */
import type { AtlasSnapshot } from "@/api/endpoints";
import { fmtDate, fmtDateTime, num, pct } from "@/app/format";
import { Legend, LineChart, seriesColor, type LineMarker } from "@/components/viz";

const NO_MODEL = "unavailable";

export function CrawlTrend({ history }: { history: AtlasSnapshot[] }) {
    // The drawer keeps its history newest first; a time axis reads left to right.
    const crawls = [...history].sort((a, b) => a.captured_at.localeCompare(b.captured_at));
    if (crawls.length < 2) return null;
    const perDay = new Map<string, number>();
    for (const c of crawls) {
        const d = fmtDate(c.captured_at);
        perDay.set(d, (perDay.get(d) ?? 0) + 1);
    }
    const usable = (c: AtlasSnapshot) => c.samples - c.failed_samples;
    const changes = new Map<number, string>();
    let model: string | null = null;
    crawls.forEach((c, i) => {
        if (!c.model || c.model === NO_MODEL) return;
        if (model && model !== c.model) changes.set(i, `model changed from ${model} to ${c.model}`);
        model = c.model;
    });
    const markers: LineMarker[] = [...changes.keys()].map((index) => ({
        index,
        label: "Model changed",
    }));
    return (
        <div
            className="pe-viz"
            role="group"
            aria-label="Cited rate and named rate of this prompt on this platform, crawl by crawl"
            data-testid="crawl-trend"
            style={{ marginTop: 8 }}
        >
            <Legend
                items={[
                    { key: "cited", label: "Cited rate", color: seriesColor(0), shape: "line" },
                    { key: "named", label: "Named rate", color: seriesColor(1), shape: "line" },
                    ...(markers.length
                        ? [
                              {
                                  key: "model",
                                  label: "The model changed",
                                  color: "var(--viz-ink-2)",
                                  shape: "dash" as const,
                              },
                          ]
                        : []),
                ]}
            />
            <LineChart
                height={160}
                max={1}
                format={(v) => pct(v)}
                markers={markers}
                labels={crawls.map((c) =>
                    (perDay.get(fmtDate(c.captured_at)) ?? 0) > 1
                        ? fmtDateTime(c.captured_at)
                        : fmtDate(c.captured_at),
                )}
                basis={(i) => {
                    const c = crawls[i]!;
                    return [
                        usable(c) > 0
                            ? `${num(c.client_cited_samples)} of ${num(usable(c))} answers cited`
                            : "no usable answer",
                        changes.get(i),
                    ]
                        .filter(Boolean)
                        .join(" · ");
                }}
                series={[
                    {
                        key: "cited",
                        label: "Cited",
                        color: seriesColor(0),
                        values: crawls.map((c) => (usable(c) > 0 ? c.client_citation_rate : null)),
                    },
                    {
                        key: "named",
                        label: "Named",
                        color: seriesColor(1),
                        values: crawls.map((c) => (usable(c) > 0 ? c.mention_rate : null)),
                    },
                ]}
            />
        </div>
    );
}
