import { ENGINE_LABEL } from "@/app/theme";

const ENGINE_KEYS = Object.keys(ENGINE_LABEL).sort((a, b) => b.length - a.length);

/** Server copy carries enum names (`CHATGPT_SEARCH`) and untrimmed subtopics; a reader gets words. */
export function humanize(text: string, subtopic = ""): string {
    let out = subtopic ? text.split(subtopic).join(subtopic.trim()) : text;
    for (const key of ENGINE_KEYS) out = out.split(key).join(ENGINE_LABEL[key] ?? key);
    return out.trim();
}

export const actionTitle = (a: { title: string; subtopic: string }): string =>
    humanize(a.title, a.subtopic);

/** What each action type is called, on screen and in a downloaded file. */
export const ACTION_TYPE_LABEL: Record<string, string> = {
    convert_mention: "Convert mention to citation",
    own_claim: "Own the claim a competitor owns",
    read_but_rejected: "Read but rejected",
    aio_gap: "AI Overview gap",
    earned_placement: "Earned placement",
    freshness: "Freshness",
    defend: "Defend",
    landing_page: "Landing page missing",
    negative_claim: "Correct a negative claim",
    fetched_not_cited: "Fetched but never cited",
};

/** One line per action type: what the section is telling the analyst. */
export const ACTION_TYPE_HELP: Record<string, string> = {
    convert_mention:
        "The platform names the brand in its answers but links to someone else. Give it a page worth linking.",
    own_claim:
        "A competitor is the source the platform cites for this topic, and the client is not cited at all.",
    read_but_rejected:
        "The platform opened a client page while answering and chose not to cite it.",
    aio_gap: "The client ranks in Google organic results but is missing from the AI Overview.",
    earned_placement:
        "The platform leans on third-party listings and reviews. Get the brand onto those pages.",
    freshness: "The sources being cited are newer than the client pages.",
    defend: "The client holds this citation today. Keep the page fresh so it stays that way.",
    landing_page: "No client page answers these prompts yet.",
    fetched_not_cited:
        "A search or live-fetch crawler read this page repeatedly and its platform never cited it. The crawl is not the problem; the page is.",
    negative_claim:
        "The platform repeats a negative framing of the brand, often sourced from a competitor or review page. Put the correction where the engine reads.",
};
