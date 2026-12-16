#!/usr/bin/env python3
"""
VirtusApply free job-feed sync. Stdlib only, no pip installs.

Runs on a free GitHub Actions cron (public repo) every 30 minutes and writes
jobs.json, which the VirtusApply job board page fetches automatically from:
  https://raw.githubusercontent.com/vpillala/virtusapply-jobs-feed/main/jobs.json

Free sources (each optional; missing key = source skipped, never faked):
  HEADCOUNT_API_KEY  Headcount Labs - 100,000 records/month free, no card.
                     Covers Workday, iCIMS, SmartRecruiters, SuccessFactors,
                     Oracle, Greenhouse, Lever, Ashby + company career sites.
                     Do NOT enable overage billing -> hard stop at free cap.
  USAJOBS_API_KEY + USAJOBS_EMAIL   US federal jobs, free key.
  JSEARCH_API_KEY    RapidAPI JSearch free tier, 200 requests/month.
                     Surfaces LinkedIn / Indeed / Glassdoor / ZipRecruiter
                     labelled by publisher. Rotated to stay inside quota.

Quota math (worst case, every run returns full pages):
  Headcount: 4 title searches x 50 jobs x 48 runs/day would be too much, so
  searches rotate: 2 searches per run, posted in last 3 days, limit 50.
  2 x 50 x 48 x 31 = 148,800 > 100,000. So default is HOURLY runs in the
  workflow (cron '7 * * * *'): 2 x 50 x 24 x 31 = 74,400 records/month,
  inside the free 100,000 with headroom. In practice posted_since filtering
  and dedupe return far fewer. Keep overage OFF as the hard safety.
  JSearch: 1 query every 4th hour = ~186/month < 200 free.
"""
import hashlib
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

OUT = os.environ.get("OUT", "jobs.json")
NOW = datetime.now(timezone.utc)

# Student-relevant title searches, rotated 2 per run.
HEADCOUNT_TITLES = [
    '("software engineer" OR "software developer") AND (entry OR junior OR associate OR "new grad" OR intern)',
    '("data analyst" OR "data engineer" OR "business analyst")',
    '("machine learning" OR "ai engineer" OR "data scientist")',
    '("product manager" OR "project manager" OR "program manager") AND (associate OR entry OR junior)',
    '("qa engineer" OR "test engineer" OR "quality engineer" OR "validation engineer")',
    '("mechanical engineer" OR "electrical engineer" OR "manufacturing engineer" OR "process engineer")',
    '("business operations" OR "operations analyst" OR "supply chain" OR "logistics")',
    '("cybersecurity" OR "security analyst" OR "cloud engineer" OR "devops")',
]

JSEARCH_QUERIES = [
    "entry level software engineer jobs in USA",
    "data analyst jobs in USA",
    "associate product manager jobs in USA",
    "qa test engineer jobs in USA",
    "mechanical engineer jobs in Michigan",
    "business analyst jobs in USA",
]


def get_json(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "VirtusApplyJobFeed/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def unwrap(v):
    """Headcount FieldState values may be plain or {value: ...} objects."""
    if isinstance(v, dict):
        for k in ("value", "text", "name", "known_value"):
            if v.get(k):
                return v[k]
        return None
    return v


def clean(s, limit=4000):
    if not s:
        return ""
    return " ".join(str(s).split())[:limit]


def job_id(source, raw_id, title, company):
    base = f"{source}|{raw_id or title}|{company}".lower()
    return hashlib.sha1(base.encode()).hexdigest()[:16]


def norm_remote(v):
    v = str(v or "").lower()
    if "remote" in v:
        return "remote"
    if "hybrid" in v:
        return "hybrid"
    if v in ("in_person", "onsite", "on-site", "on_site"):
        return "onsite"
    return ""


def fetch_headcount(status):
    key = os.environ.get("HEADCOUNT_API_KEY", "").strip()
    if not key:
        status.append({"name": "Headcount Labs (Workday/iCIMS/SmartRecruiters/+)", "status": "not_configured", "count": 0})
        return []
    jobs = []
    slot = NOW.hour % (len(HEADCOUNT_TITLES) // 2)
    titles = HEADCOUNT_TITLES[slot * 2: slot * 2 + 2]
    since = (NOW - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for title in titles:
        params = urllib.parse.urlencode({
            "country": "US",
            "title_advanced": title,
            "posted_since": since,
            "currentness": "current",
            "stale": "false",
            "sort": "updated",
            "limit": 50,
        })
        data = get_json(f"https://api.headcountlabs.com/v1/jobs?{params}",
                        {"Authorization": f"Bearer {key}"})
        for j in data.get("data", []):
            postings = j.get("postings") or [{}]
            p = postings[0]
            locs = j.get("locations") or []
            loc = ""
            if locs:
                o = unwrap(locs[0]) or {}
                if isinstance(o, dict):
                    loc = ", ".join(x for x in [o.get("city"), o.get("region"), o.get("country")] if x)
                else:
                    loc = str(o)
            pay = unwrap(p.get("pay")) or {}
            salary = ""
            if isinstance(pay, dict) and (pay.get("minimum") or pay.get("min")):
                lo = pay.get("minimum") or pay.get("min")
                hi = pay.get("maximum") or pay.get("max")
                cur = pay.get("currency") or "USD"
                per = pay.get("period") or ""
                salary = f"{cur} {lo:,.0f}" + (f" - {hi:,.0f}" if hi else "") + (f" / {per}" if per else "") \
                    if isinstance(lo, (int, float)) else clean(f"{cur} {lo} {hi or ''} {per}", 80)
            source = clean(p.get("source") or "Company careers", 40)
            jobs.append({
                "id": job_id("headcount", j.get("job_id"), unwrap(j.get("title")), unwrap(j.get("employer_name"))),
                "title": clean(unwrap(j.get("title")), 160),
                "company": clean(unwrap(j.get("employer_name")), 120),
                "location": clean(loc, 120),
                "remote": norm_remote(unwrap(j.get("work_arrangement"))),
                "type": "",
                "salary": salary,
                "postedAt": p.get("source_posted_at") or j.get("job_first_seen_at") or "",
                "source": source[:1].upper() + source[1:],
                "applyUrl": unwrap(p.get("application_url")) or unwrap(p.get("posting_url")) or "",
                "tags": [],
                "description": clean(unwrap(j.get("description")), 3000),
            })
    status.append({"name": "Headcount Labs (Workday/iCIMS/SmartRecruiters/+)", "status": "ok", "count": len(jobs)})
    return jobs


def fetch_usajobs(status):
    key = os.environ.get("USAJOBS_API_KEY", "").strip()
    email = os.environ.get("USAJOBS_EMAIL", "").strip()
    if not key or not email:
        status.append({"name": "USAJobs", "status": "not_configured", "count": 0})
        return []
    params = urllib.parse.urlencode({
        "Keyword": "data analyst software engineer",
        "ResultsPerPage": 50,
        "SortField": "opendate",
        "SortDirection": "desc",
    })
    data = get_json(f"https://data.usajobs.gov/api/search?{params}",
                    {"Authorization-Key": key, "User-Agent": email, "Host": "data.usajobs.gov"})
    jobs = []
    for item in (data.get("SearchResult", {}).get("SearchResultItems") or []):
        d = item.get("MatchedObjectDescriptor", {})
        locs = d.get("PositionLocation") or [{}]
        pay = (d.get("PositionRemuneration") or [{}])[0]
        salary = ""
        if pay.get("MinimumRange"):
            salary = f"USD {float(pay['MinimumRange']):,.0f} - {float(pay.get('MaximumRange') or 0):,.0f} / year"
        jobs.append({
            "id": job_id("usajobs", item.get("MatchedObjectId"), d.get("PositionTitle"), d.get("OrganizationName")),
            "title": clean(d.get("PositionTitle"), 160),
            "company": clean(d.get("OrganizationName"), 120),
            "location": clean(locs[0].get("LocationName"), 120),
            "remote": "remote" if "remote" in str(locs[0].get("LocationName", "")).lower() else "",
            "type": clean((d.get("PositionSchedule") or [{}])[0].get("Name"), 40),
            "salary": salary,
            "postedAt": d.get("PublicationStartDate") or "",
            "source": "USAJobs",
            "applyUrl": d.get("PositionURI") or "",
            "tags": [],
            "description": clean((d.get("UserArea", {}).get("Details", {}) or {}).get("JobSummary"), 3000),
        })
    status.append({"name": "USAJobs", "status": "ok", "count": len(jobs)})
    return jobs


def fetch_jsearch(status):
    key = os.environ.get("JSEARCH_API_KEY", "").strip()
    if not key:
        status.append({"name": "LinkedIn/Indeed/Glassdoor/ZipRecruiter (via JSearch)", "status": "not_configured", "count": 0})
        return []
    # Free tier = 200 requests/month. Run only every 4th hour (~186/month),
    # rotating one core query each time. Other hours reuse previous jobs.json
    # entries (merged by caller via --merge-existing in the workflow).
    if NOW.hour % 4 != 0 and os.environ.get("FORCE_JSEARCH") != "1":
        status.append({"name": "LinkedIn/Indeed/Glassdoor/ZipRecruiter (via JSearch)", "status": "cached", "count": 0})
        return []
    q = JSEARCH_QUERIES[(NOW.day * 6 + NOW.hour // 4) % len(JSEARCH_QUERIES)]
    params = urllib.parse.urlencode({"query": q, "page": 1, "num_pages": 1, "date_posted": "week"})
    data = get_json(f"https://jsearch.p.rapidapi.com/search?{params}",
                    {"X-RapidAPI-Key": key, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"})
    jobs = []
    for j in data.get("data", []):
        publisher = clean(j.get("job_publisher") or "Google Jobs", 40)
        salary = ""
        if j.get("job_min_salary"):
            salary = f"USD {j['job_min_salary']:,.0f} - {(j.get('job_max_salary') or 0):,.0f} / {(j.get('job_salary_period') or 'year').lower()}"
        loc = ", ".join(x for x in [j.get("job_city"), j.get("job_state"), j.get("job_country")] if x)
        jobs.append({
            "id": job_id("jsearch", j.get("job_id"), j.get("job_title"), j.get("employer_name")),
            "title": clean(j.get("job_title"), 160),
            "company": clean(j.get("employer_name"), 120),
            "location": clean(loc, 120),
            "remote": "remote" if j.get("job_is_remote") else "",
            "type": clean(j.get("job_employment_type"), 40).title(),
            "salary": salary,
            "postedAt": j.get("job_posted_at_datetime_utc") or "",
            "source": publisher,
            "applyUrl": j.get("job_apply_link") or "",
            "tags": [],
            "description": clean(j.get("job_description"), 3000),
        })
    status.append({"name": "LinkedIn/Indeed/Glassdoor/ZipRecruiter (via JSearch)", "status": "ok", "count": len(jobs)})
    return jobs


def main():
    status, jobs = [], []
    for fn in (fetch_headcount, fetch_usajobs, fetch_jsearch):
        try:
            jobs.extend(fn(status))
        except Exception as e:  # one source failing must not kill the feed
            status.append({"name": fn.__name__, "status": f"error: {type(e).__name__}", "count": 0})
            print(f"WARN {fn.__name__}: {e}", file=sys.stderr)

    # Keep still-fresh jobs from the previous feed (covers JSearch cache hours
    # and short outages), drop anything older than 14 days.
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT))
            cutoff = NOW - timedelta(days=14)
            for j in old.get("jobs", []):
                try:
                    posted = datetime.fromisoformat(str(j.get("postedAt", "")).replace("Z", "+00:00"))
                except ValueError:
                    continue
                if posted >= cutoff:
                    jobs.append(j)
        except Exception:
            pass

    seen, deduped = set(), []
    for j in jobs:
        if not j.get("title") or not j.get("applyUrl"):
            continue
        k = (j["title"].lower(), j["company"].lower(), j["location"].lower())
        if k in seen:
            continue
        seen.add(k)
        deduped.append(j)
    deduped.sort(key=lambda j: j.get("postedAt") or "", reverse=True)
    deduped = deduped[:800]

    payload = {
        "generatedAt": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": status,
        "jobs": deduped,
    }
    with open(OUT, "w") as f:
        json.dump(payload, f, indent=1)
    print(f"Wrote {len(deduped)} jobs to {OUT}; sources={status}")


if __name__ == "__main__":
    main()
