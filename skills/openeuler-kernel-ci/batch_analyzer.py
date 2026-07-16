#!/usr/bin/env python3
"""Batch CI/CD analysis for multiple openEuler repositories via GitCode API."""

import json, sys, os, re, time
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.error import HTTPError

TOKEN = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GC_TOKEN", "")
OUTDIR = sys.argv[2] if len(sys.argv) > 2 else "/mnt/d/AI/json_summary/Openeuler"

REPOS = [
    "openeuler/ubs-engine",
    "openeuler/ubs-comm",
    "openeuler/ubs-virt",
    "openeuler/ubs-io",
    "openeuler/ubs-mem",
    "openeuler/OmniStateStore",
    "openeuler/ham",
    "openeuler/ubturbo",
]

BASE = "https://api.gitcode.com/api/v5"

def api(path, params=None):
    url = f"{BASE}{path}?access_token={TOKEN}"
    if params:
        for k, v in params.items():
            url += f"&{k}={v}"
    req = Request(url, headers={"User-Agent": "openeuler-ci-analyzer/1.0"})
    try:
        with urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except HTTPError as e:
        body = e.read().decode()[:200] if e.fp else ""
        print(f"  API ERROR {e.code}: {body}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"  REQUEST ERROR: {e}", file=sys.stderr)
        return None

def check_ci_tools(repo_full):
    """Check repo for CI config files via API tree."""
    repo_short = repo_full.split("/")[1]
    # Try to get repo file listing via API
    contents = api(f"/repos/{repo_full}/contents")
    if not contents or not isinstance(contents, list):
        return {"has_ci_config": False, "note": "cannot fetch repo contents"}

    files = {c.get("name", ""): c for c in contents}
    dirs = {c.get("name", ""): c for c in contents if c.get("type") == "dir"}

    checks = {
        "pre-commit": ".pre-commit-config.yaml" in files,
        "codecheck": ".codecheck" in dirs,
        "github_actions": ".github" in dirs,
        "gitee_ci": ".gitee" in dirs,
        "oebuild": ".oebuild" in dirs,
        "jenkinsfile": "Jenkinsfile" in files,
        "ci_dir": "CI" in dirs or "ci" in dirs,
        "clang_format": ".clang-format" in files,
    }

    # Determine primary tool
    if checks["codecheck"]:
        tool = "codecheck"
    elif checks["pre-commit"]:
        tool = "pre-commit"
    elif checks["ci_dir"]:
        tool = "ci_dir (custom CI scripts)"
    else:
        tool = "infrastructure (embedded-ci)"

    return {
        "primary_tool": tool,
        "repo_has_ci_config": any(checks.values()),
        "detected_configs": {k: v for k, v in checks.items() if v},
    }

def extract_e2e_from_comments(comments_list):
    """Extract pipeline E2E from CI bot comments."""
    if not comments_list or not isinstance(comments_list, list):
        return None

    gate_starts = []
    build_results = []
    pr_created = None

    for c in comments_list:
        user = c.get("user", {})
        if not user:
            continue
        login = user.get("login", "")
        body = c.get("body", "") or ""
        created = c.get("created_at", "")

        if login == "openeuler-ci-bot":
            if "门禁正在运行" in body:
                gate_starts.append(created)
            if any(kw in body.lower() for kw in ["check_build", "check_sca", "check_code", "check_package"]) and \
               any(kw in body for kw in ["SUCCESS", "WARNING", "FAIL"]):
                build_results.append(created)

    # Find last valid gate cycle
    for gs in reversed(gate_starts):
        gs_dt = datetime.fromisoformat(gs)
        for br in build_results:
            br_dt = datetime.fromisoformat(br)
            diff_min = (br_dt - gs_dt).total_seconds() / 60
            if 1 < diff_min < 500:
                return {
                    "e2e_min": round(diff_min, 1),
                    "gate_start": gs,
                    "gate_end": br,
                    "gate_triggers": len(gate_starts),
                }
    return None

def compute_stats(values):
    """Compute P50, P75, P90, P95, avg, min, max."""
    if not values:
        return {}
    sv = sorted(values)
    n = len(sv)
    def pct(p):
        idx = int(n * p / 100.0)
        return sv[min(idx, n - 1)]
    return {
        "count": n,
        "avg": round(sum(sv) / n, 1),
        "min": round(min(sv), 1),
        "max": round(max(sv), 1),
        "p50": round(pct(50), 1),
        "p75": round(pct(75), 1),
        "p90": round(pct(90), 1),
        "p95": round(pct(95), 1),
        "values": [round(v, 1) for v in sv],
    }

def compute_distribution(values):
    """Compute E2E distribution buckets."""
    dist = {"under_10min": 0, "10_20min": 0, "20_30min": 0, "30_40min": 0,
            "40_60min": 0, "60_90min": 0, "90_150min": 0, "over_150min": 0}
    for v in values:
        if v < 10: dist["under_10min"] += 1
        elif v < 20: dist["10_20min"] += 1
        elif v < 30: dist["20_30min"] += 1
        elif v < 40: dist["30_40min"] += 1
        elif v < 60: dist["40_60min"] += 1
        elif v < 90: dist["60_90min"] += 1
        elif v <= 150: dist["90_150min"] += 1
        else: dist["over_150min"] += 1
    total = len(values)
    return {k: f"{v/total*100:.1f}%" if total else "0%" for k, v in dist.items()}

def analyze_repo(repo_full):
    """Full analysis of a single repo."""
    repo_short = repo_full.split("/")[1]
    print(f"\n{'='*60}")
    print(f"  Analyzing: {repo_full}")
    print(f"{'='*60}")

    result = {
        "repository": f"https://gitcode.com/{repo_full}",
        "repo_name": repo_short,
        "analysis_date": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    }

    # Step 1: CI tool check
    print("  [1/4] Checking CI tools...")
    ci_info = check_ci_tools(repo_full)
    result["code_check_tool"] = ci_info
    print(f"    → {ci_info['primary_tool']}")

    # Step 2: Fetch merged PRs
    print("  [2/4] Fetching merged PRs...")
    prs = []
    for page in [1, 2]:
        data = api(f"/repos/{repo_full}/pulls", {"state": "merged", "sort": "created",
                   "direction": "desc", "per_page": "30", "page": str(page)})
        if data and isinstance(data, list):
            prs.extend(data)
        time.sleep(0.2)

    if not prs:
        print("    → No merged PRs found")
        result["pipeline_e2e_statistics"] = {"error": "no merged PRs found"}
        result["pipeline_image_download"] = {"error": "no data"}
        return result

    print(f"    → Got {len(prs)} PRs")

    # Step 3: Extract E2E and lead time from each PR's comments
    print("  [3/4] Extracting pipeline E2E times...")
    e2e_values = []
    lead_values = []
    e2e_details = []
    anomalies = 0
    pr_checked = 0

    for pr in prs[:30]:
        pr_num = pr.get("number")
        pr_created = pr.get("created_at", "")
        pr_checked += 1

        comments = api(f"/repos/{repo_full}/pulls/{pr_num}/comments", {"per_page": "50"})
        if not comments:
            continue

        # E2E from bot comments
        e2e = extract_e2e_from_comments(comments)
        if e2e:
            e2e_values.append(e2e["e2e_min"])
            e2e_details.append({
                "pr": pr_num,
                "title": pr.get("title", "")[:80],
                "e2e_min": e2e["e2e_min"],
                "gate_start": e2e["gate_start"],
                "gate_end": e2e["gate_end"],
            })
        else:
            anomalies += 1

        # Lead time: PR created → first gate start
        gate_starts = []
        for c in comments:
            if not isinstance(c, dict): continue
            if c.get("user", {}).get("login") == "openeuler-ci-bot":
                if "门禁正在运行" in (c.get("body", "") or ""):
                    gate_starts.append(c.get("created_at", ""))

        if gate_starts and pr_created:
            pr_dt = datetime.fromisoformat(pr_created)
            first_gate_dt = datetime.fromisoformat(gate_starts[0])
            lead_min = (first_gate_dt - pr_dt).total_seconds() / 60
            if 0 <= lead_min < 120:
                lead_values.append(round(lead_min, 1))

        time.sleep(0.25)
        if pr_checked % 10 == 0:
            print(f"    ... {pr_checked}/30 PRs checked, {len(e2e_values)} valid E2E")

    print(f"    → {len(e2e_values)} valid E2E, {anomalies} anomalies excluded")

    # Step 4: Compute statistics
    print("  [4/4] Computing statistics...")

    # E2E stats
    result["pipeline_e2e_statistics"] = {
        "definition": "从CI门禁触发到最后一个构建检查完成（流水线执行时间）",
        "data_source": "GitCode PR评论中 openeuler-ci-bot 的时间戳",
        "sample_size": len(e2e_values),
        "anomalies_excluded": anomalies,
        "anomaly_reasons": ["E2E < 1min (数据异常)", "E2E > 500min (跨天/重触发)"],
        "unit": "minutes",
        **compute_stats(e2e_values),
    }
    if e2e_values:
        result["pipeline_e2e_statistics"]["distribution"] = compute_distribution(e2e_values)
        result["pipeline_e2e_statistics"]["details"] = e2e_details

    # Image download / lead time analysis
    lead_stats = compute_stats(lead_values) if lead_values else {}

    # Categorize lead times
    if lead_values:
        warm = sum(1 for v in lead_values if v < 0.5)
        light = sum(1 for v in lead_values if 0.5 <= v < 3)
        possible = sum(1 for v in lead_values if 3 <= v < 10)
        queue = sum(1 for v in lead_values if v >= 10)
        total = len(lead_values)

        image_pull_cat = "warm_cache" if (warm + light) / total > 0.9 else \
                         "mixed" if possible / total > 0.1 else "mostly_cached"
    else:
        image_pull_cat = "unknown"

    result["pipeline_image_download"] = {
        "method": "PR创建 → 第一条'门禁正在运行'评论时间差",
        "description": "时间差 = 资源分配 + 镜像拉取 + 容器启动(~10s) + Pre阶段(~5s)",
        "lead_time_stats": lead_stats,
        "categorization": {
            "warm_cache_under_0.5min": warm if lead_values else 0,
            "light_queue_0.5_3min": light if lead_values else 0,
            "possible_pull_3_10min": possible if lead_values else 0,
            "executor_queue_over_10min": queue if lead_values else 0,
            "conclusion": image_pull_cat,
        } if lead_values else {},
        "sample_prs_with_lead_time": len(lead_values),
    }

    # Total PRs info
    result["pr_overview"] = {
        "total_merged_prs_fetched": len(prs),
        "prs_with_e2e_data": len(e2e_values),
        "prs_with_lead_time_data": len(lead_values),
    }

    return result

def main():
    if not TOKEN:
        print("ERROR: No token provided. Usage: python3 batch_analyzer.py <TOKEN> [OUTDIR]")
        sys.exit(1)

    os.makedirs(OUTDIR, exist_ok=True)
    print(f"Output directory: {OUTDIR}")
    print(f"Repos to analyze: {len(REPOS)}")

    all_results = []

    for repo in REPOS:
        try:
            result = analyze_repo(repo)
            all_results.append(result)

            # Write individual report
            repo_name = repo.split("/")[1]
            outfile = os.path.join(OUTDIR, f"{repo_name}_ci_analysis.json")
            with open(outfile, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            print(f"  ✅ Saved: {outfile}")
        except Exception as e:
            print(f"  ❌ ERROR analyzing {repo}: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()

    # Write summary report
    summary = {
        "analysis_date": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "total_repos": len(REPOS),
        "repos_analyzed": len(all_results),
        "summary": []
    }

    for r in all_results:
        e2e = r.get("pipeline_e2e_statistics", {})
        lead = r.get("pipeline_image_download", {}).get("lead_time_stats", {})
        summary["summary"].append({
            "repo": r["repo_name"],
            "ci_tool": r.get("code_check_tool", {}).get("primary_tool", "?"),
            "repo_has_ci_config": r.get("code_check_tool", {}).get("repo_has_ci_config", False),
            "e2e_samples": e2e.get("count", 0),
            "e2e_avg_min": e2e.get("avg", "N/A"),
            "e2e_p50_min": e2e.get("p50", "N/A"),
            "e2e_p90_min": e2e.get("p90", "N/A"),
            "lead_avg_min": lead.get("avg", "N/A"),
            "lead_p50_min": lead.get("p50", "N/A"),
        })

    summary_file = os.path.join(OUTDIR, "_summary.json")
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"\n✅ Summary saved: {summary_file}")

    # Print summary table
    print(f"\n{'='*80}")
    print(f"{'Repo':<20} {'CI Tool':<12} {'E2E N':<7} {'Avg':<8} {'P50':<8} {'P90':<8} {'Lead Avg':<10}")
    print(f"{'='*80}")
    for s in summary["summary"]:
        print(f"{s['repo']:<20} {s['ci_tool']:<12} {s['e2e_samples']:<7} "
              f"{str(s['e2e_avg_min']):<8} {str(s['e2e_p50_min']):<8} "
              f"{str(s['e2e_p90_min']):<8} {str(s['lead_avg_min']):<10}")
    print(f"{'='*80}")

if __name__ == "__main__":
    main()
