/** How a sentence's tone is named and coloured, wherever one is shown. */
import { STATUS } from "@/components/viz/palette";

/** AntD tag presets, by the polarity the server stores. */
export const POLARITY_COLOR: Record<string, string> = {
    positive: "success",
    neutral: "default",
    negative: "error",
    not_about_brand: "default",
};

/** The three parts of a split, in the chart kit's colours. */
export const SENTIMENT = {
    negative: STATUS.critical,
    neutral: STATUS.neutral,
    positive: STATUS.good,
};

export const SENTIMENT_LEGEND = [
    { key: "n", label: "Negative", color: SENTIMENT.negative },
    { key: "u", label: "Neutral", color: SENTIMENT.neutral },
    { key: "p", label: "Positive", color: SENTIMENT.positive },
];
