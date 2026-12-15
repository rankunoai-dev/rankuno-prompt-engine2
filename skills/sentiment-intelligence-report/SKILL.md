---
name: sentiment-intelligence-report
description: Run brand and competitor sentiment analysis, contextual snippet extraction, and intent intelligence across media outlets, publisher URLs, and AI answer snippets.
---

# Sentiment & Mention Intelligence Reporting Skill

A comprehensive methodology and pipeline for extracting, evaluating, and reporting on **Brand Sentiment**, **Contextual Snippets**, and **Mention Intent** across AI answer engines, digital publisher outlets, and target URLs.

---

## 1. When to Use This Skill

Activate this skill when:
- Evaluating public sentiment towards a client brand (e.g., Manulife / John Hancock) versus industry competitors (e.g., Sun Life, Canada Life).
- Analyzing media coverage, publisher outlets, or AI-generated answers for brand perception.
- Classifying mentions into **Positive**, **Neutral**, or **Negative** with evidence snippets and intent categorization.
- Producing client-facing Excel / Markdown intelligence reports (e.g., `Target_URLs_Sentiment_Intent_Report.xlsx`).

---

## 2. Core Evaluation Framework & Rubric

Every mention is evaluated across three distinct dimensions:

### A. Sentiment Polarity Rubric

| Polarity | Criteria & Indicators | Typical Financial / Insurance Examples |
| :--- | :--- | :--- |
| **Positive** | Clear praise, market leadership, innovation, awards, strong financial performance, top-tier recommendations, customer satisfaction, dividend increases. | Record core earnings, top dividend yield, award-winning AI claims processing, high customer satisfaction ratings, premier longevity partnerships. |
| **Neutral** | Factual reporting, directory listings, basic comparison tables, standard market data, general industry news without editorial praise or criticism. | Automated stock price updates, inclusion in an alphabetical list of Canadian insurers, central bank rate overview, demographic survey stats. |
| **Negative** | Criticism, customer service complaints, denied claims, regulatory investigations, enforcement actions, high fees, underperformance. | Legacy claims dispute delays, regulatory warnings or fines against advisers, complaints regarding policy surrender charges or denied coverage. |

### B. Mention Intent Classification

Categorize *why* and *how* the brand is referenced:
1. **Direct Recommendation / Best-in-Class:** Explicitly advised as a top choice for a specific product category (e.g., *"Best for Term Life"*).
2. **Comparative Benchmark:** Evaluated side-by-side with rivals on pricing, features, or coverage limits.
3. **Product / Feature Listing:** Listed in a round-up or directory with factual product specifications.
4. **Corporate & Financial News:** Cited regarding quarterly earnings, executive leadership, M&A, or ESG initiatives.
5. **Passive / Incidental Citation:** Mentioned only as a source of market data or quoted as an industry expert.

### C. Mention Context & Container Structure

Deterministic extraction of container structure (no LLM guessing required):
- **Container Type:** `Prose Paragraph`, `Ranked List Item`, `Comparison Table Row`, or `Header/Sub-heading`.
- **Placement:** Early placement (first third of the answer), middle, or closing summary.
- **Co-occurring Entities:** Other brands listed in the same block (e.g., listed alongside Sun Life and Canada Life).

---

## 3. Step-by-Step Execution Workflow

### Step 1: Input Data Preparation
Ingest the target URLs, crawled media articles, or LLM-generated answer samples:
- Extract `Target Entity` (Brand or Competitor).
- Extract `Target Sentence` and contextual window ($\pm 1$ surrounding sentence).
- Ensure source URL, publisher domain, and market locale (Canada, US, HK, Global) are mapped.

### Step 2: Contextual Sentence Extraction & Deduplication
1. Generate a SHA-1 hash for each unique `(sentence, target_entity)` pair.
2. Short-circuit repeated sentences using a local cache to avoid duplicate judging costs and ensure 100% score consistency.

### Step 3: LLM Judge Scoring (Structured JSON)
Pass the sentence and surrounding context to the judge model (e.g., Claude Haiku or Gemini Flash at `temperature=0`):

```json
{
  "entity": "Manulife",
  "polarity": "Positive | Neutral | Negative",
  "confidence": 0.95,
  "intent": "Direct Recommendation",
  "attributes": ["competitive rates", "digital underwriting", "financial strength"],
  "evidence_snippet": "Exact quote backing the sentiment score",
  "reasoning": "Brief explanation of the rating"
}
```

### Step 4: Quality & Sanity Guardrails
- **Self-Citation Exclusion:** Ensure client's own press releases (`manulife.com/newsroom`) are not categorized as earned neutral/positive media without a clear flag.
- **Multi-Brand Isolation:** When a sentence mentions both Manulife and Sun Life, score them independently (one may be framed positively and the other critically).
- **Ambiguity Fallback:** If confidence is $< 0.70$ or polarity is ambiguous, classify as `Neutral` and flag for human review.

---

## 4. Standard Report Schema & Deliverable Structure

When building the final Excel / Markdown workbook:

| Column # | Field Name | Description |
| :---: | :--- | :--- |
| 1 | **ID / #** | Sequential row index. |
| 2 | **Market / Locale** | Canada, US, Hong Kong, Global Asset Management. |
| 3 | **Publisher / Source** | Media outlet name or AI platform (e.g., *Globe and Mail*, *Ratehub*, *Google AI Mode*). |
| 4 | **Target URL** | Full article link or destination source link. |
| 5 | **Brand Analyzed** | Manulife, John Hancock, or Competitor. |
| 6 | **Sentiment Polarity** | `Positive` (Green), `Neutral` (Grey), `Negative` (Red). |
| 7 | **Sentiment Confidence** | Score from 0.00 to 1.00. |
| 8 | **Mention Intent** | Recommendation, Comparison, Financial News, or Listing. |
| 9 | **Contextual Snippet** | The exact 1–2 sentences containing the brand mention. |
| 10 | **Key Brand Attributes** | Up to 3 detected traits (e.g., *low premiums*, *strong dividends*). |
| 11 | **Container Type** | Prose, List Item, or Table Row. |
| 12 | **Analyst Action / Notes** | Strategic recommendation or discrepancy flags. |

---

## 5. Summary Statistics to Include in Executive Overviews

Always generate the aggregate scorecards:
1. **Sentiment Distribution:** Total count and percentage of Positive / Neutral / Negative.
2. **Net Sentiment Score (NSS):**
   $$\text{NSS} = \% \text{Positive} - \% \text{Negative}$$
3. **Intent Distribution:** Breakdown of Direct Recommendations vs. Passive Listings.
4. **Key Competitor Comparison:** Manulife NSS vs. Sun Life NSS across the same prompt set.
