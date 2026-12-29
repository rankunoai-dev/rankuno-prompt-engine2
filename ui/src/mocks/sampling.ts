/**
 * A sampling view for the mock server: every tracked prompt on every platform
 * of the project, with a stability verdict chosen by position so that each
 * state appears and a test can count them.
 */
import type {
    Project,
    SamplingDecision,
    SamplingPolicy,
    SamplingView,
    TrackedPrompt,
} from "@/api/endpoints";

const STATES = ["stable", "stable", "volatile", "unknown", "stable", "failing"] as const;

/** Pooled rate and stored band for each state; `unknown` and `failing` carry none. */
const BAND: Record<string, [number, number, number] | null> = {
    stable: [0.92, 0.74, 0.98],
    volatile: [0.5, 0.25, 0.75],
    unknown: null,
    failing: null,
};

export function buildSampling(
    project: Project,
    prompts: TrackedPrompt[],
    policy: SamplingPolicy | null,
): SamplingView {
    const applied = policy ?? "fixed";
    const decisions: SamplingDecision[] = [];
    prompts.forEach((prompt, i) => {
        project.engines.forEach((engine, j) => {
            const state = STATES[(i + j) % STATES.length]!;
            const band = BAND[state];
            const skipped = applied !== "fixed" && state === "stable";
            const boosted = applied === "reallocate" && state === "volatile";
            const samples = boosted ? 6 : 3;
            decisions.push({
                tracked_id: prompt.id,
                prompt_id: prompt.prompt_id,
                prompt_text: prompt.prompt_text,
                engine,
                stability: {
                    state,
                    score: band ? Math.abs(band[0] - 0.5) * 2 : null,
                    crawls: 4,
                    ok_samples: band ? 12 : 0,
                    cited_samples: band ? Math.round(band[0] * 12) : 0,
                    rate: band ? band[0] : null,
                    rate_low: band ? band[1] : null,
                    rate_high: band ? band[2] : null,
                    flips: state === "volatile" ? 2 : 0,
                    streak: state === "stable" ? 4 : 1,
                    newest_at: "2026-09-17T07:12:20Z",
                    reason: `Mock verdict: ${state}.`,
                },
                base_samples: 3,
                samples,
                multiplier: skipped ? 3 : 1,
                stretched: skipped,
                boosted,
                due: !skipped,
                skipped,
                expected_calls: skipped ? 0 : samples,
                baseline_calls: 3,
                next_due_at: null,
                note: "",
            });
        });
    });
    const sum = (pick: (d: SamplingDecision) => number) =>
        decisions.reduce((total, d) => total + pick(d), 0);
    const saved = sum((d) => (d.skipped ? d.baseline_calls : 0));
    const boostedCalls = sum((d) => (d.boosted ? d.samples - d.base_samples : 0));
    const baseline = sum((d) => d.baseline_calls);
    return {
        project_id: project.id,
        policy: applied,
        simulated: policy !== null,
        window_crawls: 4,
        min_crawls: 3,
        stretch_max: 3,
        volatile_boost: 2,
        computed_at: "2026-09-17T08:00:00Z",
        decisions,
        summary: {
            policy: applied,
            pairs: decisions.length,
            due_pairs: decisions.filter((d) => d.due).length,
            stretched_pairs: decisions.filter((d) => d.stretched).length,
            skipped_pairs: decisions.filter((d) => d.skipped).length,
            boosted_pairs: decisions.filter((d) => d.boosted).length,
            calls_planned: baseline - saved + boostedCalls,
            calls_baseline: baseline,
            calls_saved: saved,
            calls_boosted: boostedCalls,
            carry_calls: 0,
            est_cost_planned_usd: (baseline - saved + boostedCalls) * 0.025,
            est_cost_baseline_usd: baseline * 0.025,
            next_due_at: null,
        },
        warnings:
            applied === "fixed"
                ? ["The project's policy is fixed. Verdicts are shown for information."]
                : [],
    };
}
