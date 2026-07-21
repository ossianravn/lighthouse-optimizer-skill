---
name: pagespeed-optimizer
description: "PageSpeed Insights website/webpage optimizer for PSI API score loops; use when a user asks to improve pagespeed, Lighthouse, Core Web Vitals, or PSI scores to a target, default performance >=90; forbids reward hacking and requires approval for destructive, visible, SEO/accessibility-affecting, production-risk, or significant website changes."
---

# PageSpeed Optimizer

## Quick start

Use this skill when the user wants a website or webpage optimized until it reaches a PageSpeed Insights (PSI) or Lighthouse score target.

1. Get the audit URL(s) and edit/deploy access. If the user omitted a target, assume `90` for the Performance category.
2. Default audit scope is `performance` on both `mobile` and `desktop`. Narrow or expand only if the user states a different category, strategy, or URL set.
3. Run a PSI baseline using the helper script or an equivalent direct API call.
4. Implement the safest real-user improvements first, build/test/deploy to the authorized environment, then re-run PSI.
5. Continue the loop until every required URL/category/strategy reaches the target, or until the next useful fix needs user approval or is blocked by access, vendor limits, or policy.

## Minimum viable input checklist

Proceed with defaults unless the missing item blocks work.

- Required: page URL(s) to audit.
- Required for optimization, not audit-only: source, CMS, server, CDN, or deployment access sufficient to make changes.
- Target score: user-provided integer `1-100`, otherwise default to `90`.
- Category: default `performance`; supported PSI categories are `performance`, `accessibility`, `best-practices`, and `seo`.
- Strategy: default both `mobile` and `desktop`; if forced to choose one, optimize `mobile` first because it is usually the stricter path.
- Environment: prefer staging/preview. Use production only when explicitly authorized or when the platform only exposes production and the changes are low-risk, reversible, and non-visible.
- Constraints: brand/visual requirements, allowed image formats, analytics/ads/consent requirements, CMS limits, hosting/CDN limits, and deployment approval rules.

## Target and pass policy

- Interpret the PSI category score as `lighthouseResult.categories.<category>.score * 100`.
- Do not claim success from one lucky run when variance is likely. For final verification, run each URL/category/strategy 3 times and use the median score.
- A target is achieved when every required URL/category/strategy has median score `>= target`, no severe `runtimeError`, and no run warning invalidates the result.
- For very high targets (`95+`), also require at least 2 of 3 final runs to be `>= target`.
- If API quota, authentication, or time prevents 3 runs, report the exact number of runs and label the result as provisional.
- If PSI field data and lab data disagree, optimize and gate against the requested PSI/Lighthouse score, but mention that field data reflects trailing real-user experience and may lag behind code changes.

## PageSpeed Insights API usage

The helper script uses the PSI v5 `runPagespeed` endpoint.

Recommended baseline command from the skill root:

```bash
python scripts/pagespeed_check.py \
  --url https://example.com/ \
  --target 90 \
  --strategy mobile --strategy desktop \
  --category performance \
  --runs 3 \
  --raw-dir psi/raw \
  --json-out psi/baseline.json \
  --summary-out psi/baseline.md
```

For frequent or automated requests, set an API key in the environment:

```bash
export PAGESPEED_API_KEY="..."
```

Do not print, commit, or store API keys in reports. If the user provides a key inline, move it to an environment variable and avoid echoing it back.

## Workflow chooser

- **Audit-only mode**: use when you have URL access but cannot modify source/deploy. Deliver a prioritized plan with expected score impact and approval needs.
- **Source-edit mode**: use when you can edit code and run builds/tests. Make reversible commits or patches in small batches, then remeasure.
- **CMS mode**: use when the page is managed by a CMS. Prefer media, embed, template, plugin, caching, and content changes that preserve visible content; request approval for content/layout removals.
- **CDN/server mode**: use when bottlenecks are compression, caching, redirects, TTFB, or static asset delivery. Request approval before production cache policy, security header, route, origin, or invalidation changes with broad blast radius.
- **Framework/app mode**: use for React, Next.js, Nuxt, SvelteKit, Rails, Laravel, WordPress themes, Shopify themes, or similar stacks. Optimize within framework conventions before rewriting architecture.

## Safe optimization loop

Repeat this loop until the pass policy is satisfied or a documented blocker is reached.

1. **Baseline**
   - Run PSI for all scoped URLs, categories, and strategies.
   - Save raw JSON and a short summary.
   - Record Lighthouse version, fetch time, final URL, scores, top failing audits, LCP/FCP/TBT/CLS/Speed Index, runtime errors, and warnings.
2. **Triage**
   - Sort opportunities by user impact, score weight, estimated savings, certainty, and approval risk.
   - Prioritize real improvements to LCP, TBT, CLS, FCP, and Speed Index over cosmetic score chasing.
   - Prefer small, reversible, non-visible changes first.
3. **Plan the next batch**
   - Pick 1-5 coherent fixes per iteration.
   - Separate autonomous fixes from approval-required fixes.
   - Before any approval-required fix, present the intent, expected benefit, visible/destructive risk, rollback path, and alternatives.
4. **Implement**
   - Make the minimal code/config/content changes needed.
   - Avoid unrelated refactors.
   - Preserve behavior, semantics, analytics, consent flows, accessibility, SEO, and visual appearance unless explicitly approved.
5. **Local verification**
   - Run the smallest meaningful checks: formatter/typecheck/tests/build, route smoke test, visual check, accessibility smoke check, and asset-size comparison as applicable.
   - Fix regressions before deploying or remeasuring.
6. **Deploy or preview**
   - Use an authorized preview/staging environment when possible.
   - Purge or invalidate only the affected caches when safe; broad cache purges require approval if they can affect live traffic.
7. **Remeasure**
   - Re-run PSI against the exact audited URL/environment.
   - Compare against baseline and previous iteration.
   - Keep changes that improve or preserve user experience. Revert changes that regress important behavior or fail to help unless they have independent value.
8. **Continue or stop**
   - Continue if the target is not met and safe fixes remain.
   - Stop and ask for approval if the next meaningful fixes are visible, destructive, production-risky, or policy-sensitive.
   - Stop with a blocker report if the target is not reachable with available access or acceptable changes.

## Autonomous changes allowed by default

Only proceed without user approval when the change is low-risk, reversible, non-visible to normal users, and does not materially change product behavior.

Examples:

- Enable or tune minification, tree-shaking, dead-code elimination, source-map exclusion from production payloads, and bundler compression settings.
- Remove unused imports, duplicate code paths, unused polyfills, or unreachable CSS when tests/builds confirm no behavior change.
- Add explicit image dimensions to prevent layout shift without changing rendered size.
- Add responsive image metadata or compression that preserves the same image content and perceptual quality.
- Lazy-load below-the-fold media while preserving above-the-fold content and crawlable semantics.
- Add `defer`, `async`, preconnect, preload, or fetch priority where execution order and behavior are proven safe.
- Improve static asset filenames, cache busting, Brotli/Gzip compression, and immutable cache headers for fingerprinted assets.
- Reduce unused CSS/JS generated by the build without removing user-facing features.
- Fix obvious technical mistakes such as duplicate CSS inclusion, oversized accidental assets, missing width/height attributes, or disabled production optimizations.

## Approval required before changing

Ask the user before making any change that is destructive, visible, strategically significant, production-risky, or could alter legal, SEO, accessibility, analytics, monetization, or business behavior.

Examples:

- Removing, hiding, replacing, compressing beyond perceptual equivalence, cropping, or materially changing visible content, layout, fonts, animations, media, forms, widgets, ads, popups, maps, chat, personalization, or third-party embeds.
- Deferring/removing analytics, tag managers, A/B testing, consent management, ads, fraud tools, heatmaps, chat, payment, auth, search, recommendation, or customer-support scripts.
- Changing routes, redirects, canonical URLs, robots directives, structured data, hreflang, metadata, sitemap behavior, indexing, or crawlability.
- Changing accessibility semantics, labels, focus order, keyboard behavior, contrast, reduced-motion behavior, or screen-reader-visible content except for clearly corrective fixes with tests.
- Deleting files, database records, CMS content, historical assets, logs, user uploads, or backups.
- Rewriting rendering architecture, replacing major dependencies, changing framework mode, switching image/CDN providers, or introducing a service worker.
- Broad CDN/server/cache/security changes that affect multiple pages, authenticated areas, cookies, payments, privacy, or production traffic.
- Any change where you cannot confidently predict the user-visible outcome.

Use this approval request template:

```text
Approval needed for: <change>
Why it may help PSI: <audit/metric and expected direction>
Why approval is needed: <visible/destructive/SEO/accessibility/production risk>
Blast radius: <URLs/users/systems affected>
Rollback: <specific revert plan>
Alternatives: <lower-risk options if any>
Recommendation: <approve/reject/defer with reason>
```

## Reward-hacking policy

Never improve the score by making PSI, Lighthouse, Googlebot, Chrome UX Report, or synthetic tests see a materially different page than real users.

Forbidden:

- User-agent, IP, header, timing, cookie, viewport, or bot-detection branches that serve special content to PSI/Lighthouse/Googlebot.
- Blocking, delaying, disabling, or replacing scripts only during audits.
- Hiding, removing, or lowering quality of content only for audit runs.
- Prewarming, caching, or snapshotting solely for synthetic test agents while normal users get slower responses.
- Making accessibility, SEO, consent, security, privacy, or analytics worse to gain a performance score.
- Using overlays, skeletons, placeholders, or delayed rendering to trick paint metrics while delaying meaningful content.
- Excluding important pages from scope or changing the audited URL to an easier page without user approval.

Allowed:

- Real optimizations that apply to all users or to legitimate responsive variants.
- Progressive enhancement that improves initial load while preserving content and functionality.
- Device-appropriate delivery such as responsive images, CSS media queries, and modern formats with fallbacks.
- Removing genuinely unused code or assets.

## Common high-impact fixes

Use the failing audits and real codebase evidence to choose fixes; do not blindly apply every item.

- **LCP**: optimize hero image size/format, preload the LCP asset, reduce server response time, avoid render-blocking CSS/JS, inline critical CSS only when maintainable, and ensure the LCP element is discoverable early.
- **TBT/INP risk**: split large bundles, remove unused JS, defer non-critical scripts, reduce hydration work, move heavy work off the main thread, and prefer server-rendered or static content where appropriate.
- **CLS**: set image/video/iframe dimensions, reserve ad/embed space, avoid late font/layout shifts, and avoid inserting content above existing content after load.
- **FCP/Speed Index**: reduce critical CSS/JS, improve compression and caching, avoid redirect chains, optimize fonts, and reduce blocking third-party requests.
- **Images**: resize to rendered dimensions, use modern formats with fallbacks, set `srcset`/`sizes`, lazy-load below fold, and keep visual quality unless approved otherwise.
- **Fonts**: subset, preload critical fonts, reduce variants, self-host when legally and operationally appropriate, and request approval if fallback behavior or visual appearance changes.
- **Third parties**: quantify impact first. Request approval before removing, delaying, replacing, or consent-gating business-critical third-party scripts.

## Verification checklist

Before final success, produce evidence that includes:

```text
URL(s):
Target:
Categories/strategies:
Final PSI runs per URL/category/strategy:
Median scores:
Lowest final score:
Lighthouse version(s):
Environment audited:
Changes made:
Approval-required changes approved by user:
Checks run:
Known tradeoffs or remaining risks:
Rollback notes:
```

Expected local checks by stack:

- JavaScript/web app: install/build/typecheck/test/lint commands when available.
- Static site: build and preview route smoke test.
- CMS/theme: template compile, affected route preview, media rendering check, and plugin/cache compatibility check.
- Server/CDN: config syntax test, narrow cache purge, response header check, and route smoke test.
- Visual safety: compare screenshots or browser-rendered output for affected pages when feasible.

## Debug loop for stubborn scores

1. Reproduce with 3 PSI runs and confirm the same URL, strategy, category, and deployed commit.
2. Localize the limiting metric: LCP, TBT, CLS, FCP, or Speed Index.
3. Inspect the relevant audit details and code path; do not infer from audit titles alone.
4. Hypothesize one fix with expected metric movement.
5. Apply a minimal reversible change.
6. Rebuild, redeploy/preview, purge affected caches, and re-run PSI.
7. Keep a short iteration log: change, score before/after, metric movement, decision to keep/revert.
8. Escalate for approval only when safe invisible fixes are exhausted.

## Failure modes and troubleshooting

- **Score fluctuates**: use median of 3 runs, avoid claiming success from an outlier, and check run warnings and Lighthouse versions.
- **No field data**: continue with lab data; PSI can audit pages without sufficient CrUX field data.
- **API quota or rate limits**: use `PAGESPEED_API_KEY`, reduce runs during iteration, and reserve 3-run verification for final pass.
- **Different final URL**: optimize the `lighthouseResult.finalUrl` or fix redirects if they are unintended.
- **Authentication wall**: PSI cannot audit private pages unless publicly reachable. Use Lighthouse CLI locally for private routes, but final PSI success requires a reachable URL.
- **Third-party bottleneck**: quantify impact and request approval before changing business-critical scripts.
- **Target not reachable safely**: report the blocking audits, why remaining fixes need approval or are unsafe, and the smallest approval set likely to reach the target.

## Resource map

- `scripts/pagespeed_check.py`: PSI API runner that audits one or more URLs, strategies, and categories; saves raw JSON; writes a Markdown summary; exits nonzero when scores are below target.
