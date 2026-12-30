/**
 * Entity-name anonymization for client users viewing beta-v mode.
 *
 * Replaces brand names, competitor names, domains and project names with
 * stable pseudonyms so the same entity always gets the same label within a
 * session, but no real client identity leaks.
 */

const BRAND_NAMES = [
    "Acme Corp",
    "Zenith Labs",
    "Nova Systems",
    "Prism Tech",
    "Apex Digital",
    "Vertex AI",
    "Orion Data",
    "Nebula Co",
    "Titan Group",
    "Lunar Inc",
];
const DOMAIN_NAMES = [
    "acme-corp.com",
    "zenith-labs.com",
    "nova-sys.com",
    "prismtech.io",
    "apex-digital.com",
    "vertex-ai.com",
    "orion-data.com",
    "nebula-co.com",
    "titan-grp.com",
    "lunar-inc.com",
];
const COMPETITOR_NAMES = [
    "Rival Alpha",
    "Contender Beta",
    "Challenger Gamma",
    "Opponent Delta",
    "Adversary Epsilon",
    "Peer Zeta",
    "Foe Eta",
    "Match Theta",
];
const PROJECT_NAMES = [
    "Project Mercury",
    "Project Venus",
    "Project Mars",
    "Project Jupiter",
    "Project Saturn",
    "Project Neptune",
    "Project Pluto",
    "Project Comet",
];

const _map = new Map<string, string>();
let _brandIdx = 0;
let _domainIdx = 0;
let _competitorIdx = 0;
let _projectIdx = 0;

function pick(key: string, pool: string[], idxRef: { v: number }): string {
    const cached = _map.get(key);
    if (cached) return cached;
    const name = pool[idxRef.v % pool.length]!;
    idxRef.v++;
    _map.set(key, name);
    return name;
}

const _bIdx = { v: 0 };
const _dIdx = { v: 0 };
const _cIdx = { v: 0 };
const _pIdx = { v: 0 };

function anon(value: string, pool: string[], idx: { v: number }): string {
    return pick(value.toLowerCase(), pool, idx);
}

export interface AnonProject {
    name: string;
    client: {
        brand_name: string;
        aliases: string[];
        domains: string[];
        competitor_domains: string[];
        competitor_names: string[];
        lob: string;
        [key: string]: unknown;
    };
    [key: string]: unknown;
}

/** Return a shallow copy of the project with anonymized entity names. */
export function anonymizeProject<T extends AnonProject>(project: T): T {
    _bIdx.v = _brandIdx;
    _dIdx.v = _domainIdx;
    _cIdx.v = _competitorIdx;
    _pIdx.v = _projectIdx;

    const c = project.client;
    const result = {
        ...project,
        name: anon(project.name, PROJECT_NAMES, _pIdx),
        client: {
            ...c,
            brand_name: anon(c.brand_name, BRAND_NAMES, _bIdx),
            aliases: c.aliases.map((a) => anon(a, BRAND_NAMES, _bIdx)),
            domains: c.domains.map((d) => anon(d, DOMAIN_NAMES, _dIdx)),
            competitor_domains: c.competitor_domains.map((d) => anon(d, DOMAIN_NAMES, _dIdx)),
            competitor_names: c.competitor_names.map((n) => anon(n, COMPETITOR_NAMES, _cIdx)),
            lob: anon(c.lob, ["Technology", "Healthcare", "Finance", "Retail", "Energy"], { v: 0 }),
        },
    };

    _brandIdx = _bIdx.v;
    _domainIdx = _dIdx.v;
    _competitorIdx = _cIdx.v;
    _projectIdx = _pIdx.v;

    return result;
}

/** Reset all cached mappings (e.g. on logout). */
export function resetAnonymization(): void {
    _map.clear();
    _brandIdx = 0;
    _domainIdx = 0;
    _competitorIdx = 0;
    _projectIdx = 0;
}
