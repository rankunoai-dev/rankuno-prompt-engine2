/**
 * Derivations behind the Atlas charts (ADR 0036). Pure. Every count is over
 * the latest answer per prompt and platform as of the chosen run, the same
 * basis as the rest of the Atlas, so a chart and the table beside it agree.
 */
import type { AtlasPrompt, Engine } from "@/api/endpoints";
import type { AtlasIndex, DomainShare } from "./atlas";

export interface CitedMembership {
    /** One entry per answered prompt: the platforms whose latest answer cites the brand. */
    memberships: Engine[][];
    /** Prompts no chosen platform has answered. Unmeasured, so not counted as "none". */
    unanswered: number;
}

export function citedMembership(
    index: AtlasIndex,
    prompts: AtlasPrompt[],
    engines: Engine[],
    asOf: string | null,
): CitedMembership {
    const memberships: Engine[][] = [];
    let unanswered = 0;
    for (const p of prompts) {
        const answered = engines.filter((e) => index.latest(p.prompt_id, e, asOf));
        if (!answered.length) {
            unanswered += 1;
            continue;
        }
        memberships.push(answered.filter((e) => index.latest(p.prompt_id, e, asOf)!.client_cited));
    }
    return { memberships, unanswered };
}

/**
 * The rows of the domain grid: the brand's own domains first, cited or not,
 * then the most cited of everyone else. A domain nobody cites is left out,
 * except the brand's, whose absence is the point.
 */
export function topCitedDomains(domains: DomainShare[], limit = 10): DomainShare[] {
    const mine = domains.filter((d) => d.role === "client");
    const rest = domains
        .filter((d) => d.role !== "client" && d.count > 0)
        .sort((a, b) => b.count - a.count || a.domain.localeCompare(b.domain));
    return [...mine, ...rest.slice(0, Math.max(0, limit - mine.length))];
}

export interface DomainOnEngine {
    cited: number;
    answers: number;
    /** Null when the platform has no answer in view: nothing to take a share of. */
    share: number | null;
}

export function domainOnEngine(
    domain: DomainShare,
    engine: string,
    perEngineTotal: Record<string, number>,
): DomainOnEngine {
    const answers = perEngineTotal[engine] ?? 0;
    const cited = domain.perEngine[engine] ?? 0;
    return { cited, answers, share: answers ? cited / answers : null };
}

/** The largest share in the grid: the top of its colour scale. */
export function peakShare(
    rows: DomainShare[],
    engines: readonly string[],
    perEngineTotal: Record<string, number>,
): number {
    let peak = 0;
    for (const d of rows)
        for (const e of engines)
            peak = Math.max(peak, domainOnEngine(d, e, perEngineTotal).share ?? 0);
    return peak;
}

export type CiteRole = DomainShare["role"];
export const CITE_ROLES: readonly CiteRole[] = ["client", "comp", "other"];

export interface RoleLink {
    engine: Engine;
    role: CiteRole;
    /** Citations: one per answer per distinct domain it cites. */
    value: number;
}

/** Who each platform's citations go to: the brand, a named rival, or any other site. */
export function roleFlow(domains: DomainShare[], engines: Engine[]): RoleLink[] {
    const out: RoleLink[] = [];
    for (const engine of engines) {
        for (const role of CITE_ROLES) {
            const value = domains
                .filter((d) => d.role === role)
                .reduce((sum, d) => sum + (d.perEngine[engine] ?? 0), 0);
            if (value > 0) out.push({ engine, role, value });
        }
    }
    return out;
}
