/**
 * The Sentiment tab as a file (ADR 0044). Both rates keep their counts and
 * ranges, a brand nobody scored is listed as not scored, and every sentence
 * goes out word for word with its question.
 */
import type {
    BrandSentimentView,
    SentimentPhrase,
    SentimentSentence,
    SentimentTally,
    VisibilityRate,
} from "@/api/endpoints";
import { hostOf } from "@/app/format";
import { ENGINE_LABEL } from "@/app/theme";
import { words } from "@/lib/brandView";
import { link, rate, table, type Cell, type ExportBlock, type Field } from "./doc";

const platform = (e: string) => ENGINE_LABEL[e] ?? e;
const pooled = (r: VisibilityRate): Cell => (r.total ? rate(r.rate, r, r) : null);
const whose = (r: { owner: string }) => (r.owner === "client" ? "The brand" : "Rival");
const NOT_SCORED = "not scored";

const tallyFields = <R>(of: (row: R) => SentimentTally | null): Field<R>[] => [
    { title: "Positive", kind: "number", blank: NOT_SCORED, value: (r) => of(r)?.positive },
    { title: "Neutral", kind: "number", blank: NOT_SCORED, value: (r) => of(r)?.neutral },
    { title: "Negative", kind: "number", blank: NOT_SCORED, value: (r) => of(r)?.negative },
    { title: "Sentences scored", kind: "number", blank: NOT_SCORED, value: (r) => of(r)?.scored },
    {
        title: "Positive %",
        kind: "rate",
        blank: NOT_SCORED,
        value: (r) => {
            const tally = of(r);
            return tally && pooled(tally.favourable);
        },
    },
    {
        title: "Negative %",
        kind: "rate",
        blank: NOT_SCORED,
        value: (r) => {
            const tally = of(r);
            return tally && pooled(tally.critical);
        },
    },
];

interface BrandLine {
    brand: string;
    owner: string;
    tally: SentimentTally | null;
}

export const brandBlocks = (view: BrandSentimentView): ExportBlock[] => [
    table<BrandLine>(
        "Every tracked brand",
        [
            ...view.brands,
            ...view.not_scored.map((brand) => ({
                brand,
                owner: brand === view.scope.brand ? "client" : "competitor",
                tally: null,
            })),
        ],
        [
            { title: "Brand", value: (b) => b.brand },
            { title: "Whose", value: whose },
            ...tallyFields<BrandLine>((b) => b.tally),
        ],
        { empty: "No tracked brand is named in this scope." },
    ),
];

export const platformBlocks = (view: BrandSentimentView): ExportBlock[] => [
    table(
        "What each platform says",
        view.platforms,
        [
            { title: "Platform", value: (p) => platform(p.engine) },
            ...tallyFields<BrandSentimentView["platforms"][number]>((p) =>
                p.tally.scored ? p.tally : null,
            ),
            { title: "Said most", kind: "list", value: (p) => p.phrases.map((x) => x.phrase) },
            { title: "A negative sentence", blank: "none", value: (p) => p.worst?.sentence },
        ],
        { empty: "No platform was sampled in this scope." },
    ),
];

const phraseFields = (count: "positive" | "negative"): Field<SentimentPhrase>[] => [
    { title: "Phrase", value: (p) => p.phrase },
    { title: "Sentences", kind: "number", value: (p) => p[count] },
    { title: "Example", value: (p) => p.example },
];

export const phraseBlocks = (view: BrandSentimentView): ExportBlock[] => [
    table("What the criticism says", criticised(view), phraseFields("negative"), {
        empty: "No negative sentence has been scored.",
    }),
    table("What the praise says", praised(view), phraseFields("positive"), {
        empty: "No positive sentence has been scored.",
    }),
];

/** Phrases noted in negative sentences, the most used first. */
export const criticised = (view: BrandSentimentView): SentimentPhrase[] =>
    view.phrases.filter((p) => p.negative > 0).sort((a, b) => b.negative - a.negative);

/** Phrases noted in positive sentences, the most used first. */
export const praised = (view: BrandSentimentView): SentimentPhrase[] =>
    view.phrases.filter((p) => p.positive > 0).sort((a, b) => b.positive - a.positive);

export const SOURCE_OWNER: Record<BrandSentimentView["sources"][number]["owner"], string> = {
    client: "Yours",
    competitor: "A rival",
    platform: "Search engine",
    other: "Third party",
};

export const sourceBlocks = (view: BrandSentimentView): ExportBlock[] => [
    table(
        "Sites cited in the scored answers",
        view.sources,
        [
            { title: "Site", value: (s) => s.domain },
            { title: "Whose", value: (s) => SOURCE_OWNER[s.owner] },
            { title: "Page to open", kind: "link", value: (s) => link(s.url, s.url) },
            { title: "Answers citing it", kind: "number", value: (s) => s.answers },
            {
                title: "Of those, with a negative sentence",
                kind: "number",
                note: "Cited in the same answer; it does not show that the site caused the sentence",
                value: (s) => s.critical_answers,
            },
            { title: "Linked to negative", kind: "number", value: (s) => s.negative },
            { title: "Linked to neutral", kind: "number", value: (s) => s.neutral },
            { title: "Linked to positive", kind: "number", value: (s) => s.positive },
        ],
        { total: view.total_sources, empty: "No scored answer links a source." },
    ),
];

export const sentenceBlocks = (
    view: BrandSentimentView,
    rows: SentimentSentence[] = view.sentences,
): ExportBlock[] => [
    table(
        "Every scored sentence",
        rows,
        [
            { title: "Brand", value: (s) => s.brand },
            { title: "Whose", dataOnly: true, value: whose },
            { title: "Sentiment", value: (s) => words(s.polarity) },
            { title: "Sentence", value: (s) => s.sentence },
            { title: "Platform", value: (s) => platform(s.engine) },
            { title: "Question", value: (s) => view.prompts[s.prompt_id] },
            {
                title: "Page linked to it",
                kind: "link",
                blank: "none",
                value: (s) => link(s.url, s.url ? hostOf(s.url) : null),
            },
            { title: "Answered", dataOnly: true, value: (s) => s.captured_at.slice(0, 10) },
        ],
        {
            total: rows === view.sentences ? view.total_sentences : rows.length,
            empty: "No sentence has been scored in this scope.",
        },
    ),
];
