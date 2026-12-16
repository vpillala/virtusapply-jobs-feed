# VirtusApply free jobs sync kit — $0/month

The job board page already shows live jobs free in the browser (60+ company
career pages across Greenhouse/Lever/Ashby/Recruitee/Personio/BambooHR/
Teamtailor/Workable/Rippling + Remotive/Arbeitnow/Jobicy/Remote OK/
We Work Remotely). This kit adds the platforms a browser cannot reach
directly — Workday, iCIMS, SmartRecruiters, SuccessFactors, Oracle,
USAJobs, and LinkedIn/Indeed/Glassdoor/ZipRecruiter-labelled jobs —
using only free tiers, with hard stops so nothing can charge you.

## How it works

```
Free APIs ──hourly──> GitHub Actions (free, public repo) ──> jobs.json in repo
                                                              │
virtusapply.com/jobs page <── fetches raw jobs.json every 5 min, merges,
                              dedupes, badges NEW jobs automatically
```

The page is already pointed at:
`https://raw.githubusercontent.com/vpillala/virtusapply-jobs-feed/main/jobs.json`
Until that repo exists it quietly shows "Extended feed: not connected yet"
and the free in-browser jobs keep working. The moment the first sync runs,
the extended jobs appear on the page by themselves. No page edit needed.

## Free sources and quota math

| Source | Covers | Free limit | How the kit stays inside |
|---|---|---|---|
| Headcount Labs | Workday, iCIMS, SmartRecruiters, SuccessFactors, Oracle, Greenhouse, Lever, Ashby + company career sites (13M+ postings) | 100,000 records/month, no card | 2 searches × 50 jobs × hourly × 31 days = 74,400 worst case. **Do not enable overage billing** — then the API hard-stops at the free cap instead of charging. |
| USAJobs | US federal jobs | Free key, generous limits | 50 jobs/hour |
| JSearch (RapidAPI) | LinkedIn, Indeed, Glassdoor, ZipRecruiter, Google Jobs (labelled by publisher) | 200 requests/month, no card | 1 rotating query every 4 hours ≈ 186/month; previous results are kept between runs |

Honest limits: JSearch free tier means LinkedIn/Indeed-labelled jobs refresh
a few times a day for a few core searches, not every job on those sites.
Headcount reads employers' own career sites and ATS boards, not LinkedIn/
Indeed themselves — a job posted only on LinkedIn won't be in it, but the
same opening on the company site (where it usually appears first) will.
Adzuna is deliberately excluded: its terms allow commercial use only as a
14-day trial.

## Setup (about 15 minutes, one time)

1. **Get the free keys** (each is a signup form in your name; never paste
   keys into chat, email, or code):
   - Headcount Labs: https://api.headcountlabs.com/data/signup → create API
     key. Leave overage/pay-as-you-go **off**.
   - USAJobs: https://developer.usajobs.gov/apirequest/ (free key by form).
   - JSearch: https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch →
     subscribe to the free Basic plan (200 requests/month, no card).
   You can start with just Headcount Labs; the others are optional and the
   script skips any source whose key is missing.

2. **Create the feed repo** on GitHub (your existing account):
   - New **public** repository named exactly `virtusapply-jobs-feed`.
     Public = GitHub Actions minutes are free and unlimited, and the page
     can read `jobs.json` without a token. No secrets live in the repo;
     keys go in repo Secrets (step 4), which are never shown in logs.
   - Upload `fetch_jobs.py` and the `.github/workflows/sync-jobs.yml`
     file from this kit (keep the folder path exactly).

3. **Add the keys as repo secrets**: repo → Settings → Secrets and
   variables → Actions → New repository secret:
   `HEADCOUNT_API_KEY`, `USAJOBS_API_KEY`, `USAJOBS_EMAIL`, `JSEARCH_API_KEY`
   (only the ones you got).

4. **Run it once**: repo → Actions → "Sync VirtusApply jobs feed (free)" →
   Run workflow. It creates `jobs.json`. After that it runs hourly by
   itself. Note: GitHub pauses scheduled workflows after 60 days with no
   repo activity — the bot's own hourly commits count as activity, so it
   keeps itself alive.

5. **Check the board**: open virtusapply.com/jobs, look at Source Status.
   "Extended feed updated …" with Workday/iCIMS/USAJobs/LinkedIn/Indeed
   source chips = it's live.

## Alternative: Cloudflare Worker instead of GitHub

`cloudflare-worker.js` does the Headcount part on Cloudflare's free plan
(100,000 requests/day, edge-cached 60 min). Use one route or the other,
not both, so the free quota is spent once. Instructions are at the top of
the file. The GitHub route is recommended: it also covers USAJobs and
JSearch, and you already have a GitHub account.

## Changing what jobs it pulls

Edit `HEADCOUNT_TITLES` / `JSEARCH_QUERIES` in `fetch_jobs.py` (student-
relevant searches by default). Keep the math in the file header in mind:
more searches per run = more Headcount records per month.

## If something stops

- Source Status on the page shows each feed's state and last update.
- GitHub repo → Actions tab shows each hourly run and its log.
- A source hitting its free cap shows as an error for that source only;
  the rest of the board keeps working, and it recovers next month.
