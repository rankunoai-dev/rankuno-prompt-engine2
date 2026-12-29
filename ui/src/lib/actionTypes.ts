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
