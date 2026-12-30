/** Ant Design theme tokens for both modes; brand colours from the build brief. */
import { theme as antTheme, type ThemeConfig } from "antd";

export const BRAND = {
    accent: "#1f5eff",
    success: "#157a41",
    warning: "#91600f",
    danger: "#c0392b",
    star: "#e0a400",
} as const;

/**
 * The same four roles for the dark surface. Ant Design darkens a seed again in
 * dark mode, so the light seeds came out near-black on near-black: links sat at
 * about 2.6:1 against a card, status tags lower.
 */
const DARK_SEED = {
    accent: "#7da5ff",
    success: "#45d08a",
    warning: "#f0b354",
    danger: "#ff8278",
} as const;

/**
 * Fixed colour per platform so a series never changes hue when filtered.
 * Copilot is a yellow, not a grey: a grey series reads as "other" in a chart
 * and sat 1.4 away from AI Mode's pink for a red-green colour-blind reader
 * (ADR 0036). Six fixed hues cannot all clear the colour-blind floor against
 * each other, so a chart always names the platform beside its mark.
 */
export const ENGINE_COLOR: Record<string, string> = {
    GOOGLE_AI_OVERVIEW: "#2a78d6",
    CHATGPT_SEARCH: "#eb6834",
    PERPLEXITY: "#1baf7a",
    GEMINI: "#7c6ce0",
    GOOGLE_AI_MODE: "#d95f9a",
    COPILOT: "#d99a00",
};

export const ENGINE_LABEL: Record<string, string> = {
    GOOGLE_AI_OVERVIEW: "Google AI Overview",
    CHATGPT_SEARCH: "ChatGPT Search",
    PERPLEXITY: "Perplexity",
    GEMINI: "Gemini",
    GOOGLE_AI_MODE: "Google AI Mode",
    COPILOT: "Microsoft Copilot",
};

export const ENGINE_SHORT: Record<string, string> = {
    GOOGLE_AI_OVERVIEW: "Google AIO",
    CHATGPT_SEARCH: "ChatGPT",
    PERPLEXITY: "Perplexity",
    GEMINI: "Gemini",
    GOOGLE_AI_MODE: "AI Mode",
    COPILOT: "Copilot",
};

export function buildTheme(dark: boolean, reducedMotion = false): ThemeConfig {
    const seed = dark ? DARK_SEED : BRAND;
    return {
        cssVar: true,
        hashed: false,
        algorithm: dark ? antTheme.darkAlgorithm : antTheme.defaultAlgorithm,
        token: {
            colorPrimary: seed.accent,
            colorSuccess: seed.success,
            colorWarning: seed.warning,
            colorError: seed.danger,
            colorInfo: seed.accent,
            colorLink: seed.accent,
            motion: !reducedMotion,
            borderRadius: 8,
            fontFamily:
                'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
            fontSize: 14,
            colorBgLayout: dark ? "#0f1218" : "#f6f7f9",
            colorBgContainer: dark ? "#171b23" : "#ffffff",
            colorBorderSecondary: dark ? "#2a3140" : "#e3e6eb",
            // Secondary words must still be read: 4.5:1 or better on a card.
            colorTextTertiary: dark ? "rgba(255, 255, 255, 0.58)" : "rgba(0, 0, 0, 0.58)",
            // The generated light green is a murky grey-green; these are the tints meant.
            ...(dark
                ? { colorPrimaryBg: "#1b2a4d" }
                : {
                      colorSuccessBg: "#e9f7ef",
                      colorSuccessBgHover: "#d5efe0",
                      colorSuccessBorder: "#9ad5b4",
                      colorWarningBg: "#fff7e6",
                      colorWarningBgHover: "#ffeecb",
                      colorWarningBorder: "#e8cf9a",
                  }),
        },
        components: {
            Layout: {
                siderBg: dark ? "#12151c" : "#ffffff",
                headerBg: dark ? "#171b23" : "#ffffff",
                headerHeight: 52,
                headerPadding: "0 16px",
                triggerBg: dark ? "#12151c" : "#ffffff",
                triggerColor: dark ? "rgba(255, 255, 255, 0.65)" : "rgba(0, 0, 0, 0.65)",
            },
            Menu: {
                itemBorderRadius: 8,
                itemBg: "transparent",
                ...(dark ? { itemSelectedColor: "#a9c4ff" } : {}),
            },
            // White words sit on these, so they keep the deeper brand fills.
            Button: {
                colorPrimary: BRAND.accent,
                colorPrimaryHover: "#4a7dff",
                colorPrimaryActive: "#1749cc",
            },
            Card: { paddingLG: 16 },
            Table: { cellPaddingBlock: 10 },
        },
    };
}
