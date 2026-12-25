/* SPDX-License-Identifier: Apache-2.0 */
/* SPDX-FileCopyrightText: Copyright contributors to the vLLM-Ascend project */
/* vLLM-Ascend Nightly performance dashboard */
(function () {
  "use strict";

  const TZ = "Asia/Shanghai";
  const TABS = ["overview", "metrics", "runs", "data"];
  const COLORS = {
    blue: "#2563eb",
    green: "#16a34a",
    red: "#dc2626",
    amber: "#d97706",
    grey: "#9ca3af",
    slate: "#64748b",
    grid: "#eef1f6",
  };

  const STATUS_META = {
    green: { label: "通过", cls: "pill-pass", color: COLORS.green, chart: "#16a34a" },
    yellow: { label: "回退通过", cls: "pill-warn", color: COLORS.amber, chart: "#d97706" },
    red: { label: "失败", cls: "pill-fail", color: COLORS.red, chart: "#dc2626" },
  };

  const state = {
    data: null,
    caseId: null,
    tab: "overview",
    rangeDays: 30,
    metricsKind: "throughput",
    metricsStage: "all",
    runsStatus: "all",
    runsLatestPerDay: false,
    groupMode: "daily",
  };

  const charts = {};
  const intFmt = new Intl.NumberFormat("en-US");
  const compactFmt = new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  });

  // ------------------------------------------------------------------
  // formatting
  // ------------------------------------------------------------------

  function tzParts(iso) {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: TZ,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      hourCycle: "h23",
    }).formatToParts(new Date(iso));
    const out = {};
    for (const part of parts) out[part.type] = part.value;
    return out;
  }

  function fmtShortTime(iso) {
    const p = tzParts(iso);
    return `${p.month}-${p.day} ${p.hour}:${p.minute}`;
  }

  function fmtDateTime(iso) {
    const p = tzParts(iso);
    return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`;
  }

  function fmtDuration(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "—";
    const s = Math.max(0, Math.round(Number(seconds)));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
    if (m > 0) return `${m}m ${String(sec).padStart(2, "0")}s`;
    return `${sec}s`;
  }

  function esc(value) {
    return String(value === null || value === undefined ? "" : value).replace(
      /[&<>"']/g,
      (ch) =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])
    );
  }

  function fmtValue(metric, value) {
    if (value === null || value === undefined || Number.isNaN(value)) return "—";
    if (metric.unit === "token/s") return intFmt.format(Math.round(value));
    if (metric.unit === "%") return value.toFixed(2);
    if (metric.unit === "ms") {
      return value >= 1000 ? intFmt.format(Math.round(value)) : value.toFixed(1);
    }
    return String(value);
  }

  function fmtRef(metric, value) {
    if (value === null || value === undefined) return "—";
    if (metric.unit === "token/s") return intFmt.format(Math.round(value));
    if (metric.unit === "%") return value.toFixed(1);
    if (metric.unit === "ms") {
      return value >= 1000 ? intFmt.format(Math.round(value)) : String(value);
    }
    return String(value);
  }

  function fmtAxis(metric, value) {
    if (metric.unit === "token/s") return compactFmt.format(value);
    if (metric.unit === "%") return value.toFixed(1);
    if (metric.unit === "ms") {
      return value >= 1000 ? compactFmt.format(value) : String(Math.round(value));
    }
    return String(value);
  }

  // ------------------------------------------------------------------
  // data / status helpers
  // ------------------------------------------------------------------

  function currentCase() {
    if (!state.data) return null;
    const cases = state.data.cases || [];
    return cases.find((c) => c.id === state.caseId) || cases[0] || null;
  }

  function metricMap(caseObj) {
    const map = {};
    for (const metric of caseObj.metrics) map[metric.key] = metric;
    return map;
  }

  function normStatus(status) {
    if (status === "green" || status === "yellow" || status === "red") return status;
    if (status === "pass") return "green";
    if (status === "fail") return "red";
    return "red";
  }

  function checkMetric(metric, value) {
    if (value === undefined || value === null || Number.isNaN(value)) return null;
    if (metric.kind === "accuracy") {
      if (
        metric.baseline === null ||
        metric.baseline === undefined ||
        metric.threshold === null ||
        metric.threshold === undefined
      ) {
        return null;
      }
      return value >= metric.baseline - metric.threshold && value <= metric.baseline + metric.threshold;
    }
    if (metric.kind === "latency") {
      if (metric.limit === null || metric.limit === undefined) return null;
      return value <= metric.limit;
    }
    if (metric.baseline === null || metric.baseline === undefined || metric.baseline <= 0) return null;
    const ratio = metric.threshold === null || metric.threshold === undefined ? 1 : metric.threshold;
    return metric.direction === "lower"
      ? value <= metric.baseline * ratio
      : value >= metric.baseline * ratio;
  }

  function computeStatusFromMetrics(caseObj, run) {
    let checked = false;
    for (const metric of caseObj.metrics) {
      const ok = checkMetric(metric, run.values[metric.key]);
      if (ok === false) return "red";
      if (ok === true) checked = true;
    }
    return checked ? "green" : "red";
  }

  function runStatus(caseObj, run) {
    if (run && (run.status === "green" || run.status === "yellow" || run.status === "red")) {
      return run.status;
    }
    if (run && (run.status === "pass" || run.status === "fail")) return normStatus(run.status);
    return computeStatusFromMetrics(caseObj, run || { values: {} });
  }

  function runIssue(caseObj, run) {
    if (run && run.issue) return run.issue;
    const failures = [];
    for (const metric of caseObj.metrics) {
      const ok = checkMetric(metric, run.values[metric.key]);
      if (ok === false) failures.push(`${metric.short || metric.label} 低于基线`);
    }
    return failures.join("；");
  }

  function runTip(caseObj, run) {
    const status = runStatus(caseObj, run);
    const meta = STATUS_META[status];
    const lines = [];
    if (run.isDaily && run.dailyRuns && run.dailyRuns.length > 1) {
      lines.push(`${run.date} 共 ${run.dailyRuns.length} 次执行：`);
      for (const one of run.dailyRuns) {
        const oneStatus = STATUS_META[runStatus(caseObj, one)].label;
        const oneIssue = runIssue(caseObj, one);
        lines.push(`· ${fmtShortTime(one.timestamp)} ${oneStatus}：${oneIssue || "无问题"}`);
      }
    } else {
      lines.push(`${meta.label}：${runIssue(caseObj, run) || "Recipe 直接通过"}`);
    }
    if (run.action) lines.push(`建议：${run.action}`);
    return lines.join("\n");
  }

  function runChecks(caseObj, run) {
    let pass = 0;
    let total = 0;
    for (const metric of caseObj.metrics) {
      const ok = checkMetric(metric, run.values[metric.key]);
      if (ok === null) continue;
      total += 1;
      if (ok) pass += 1;
    }
    return { pass, total };
  }

  function visibleRuns(caseObj) {
    const runs = (caseObj.runs || []).slice().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
    if (!runs.length) return [];
    const latest = Math.max.apply(null, runs.map((run) => Date.parse(run.timestamp)));
    const cutoff = latest - state.rangeDays * 86400000;
    return runs.filter((run) => Date.parse(run.timestamp) >= cutoff);
  }

  function dailyRuns(caseObj, runs) {
    const map = new Map();
    for (const run of runs) {
      if (!map.has(run.date)) map.set(run.date, []);
      map.get(run.date).push(run);
    }
    const out = [];
    for (const [date, list] of Array.from(map.entries()).sort((a, b) => a[0].localeCompare(b[0]))) {
      list.sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
      const primary = list[list.length - 1];
      let status = runStatus(caseObj, primary);
      let issue = runIssue(caseObj, primary);
      let action = primary.action || "";
      if (status === "green") {
        const bad = list.find((one) => runStatus(caseObj, one) !== "green");
        if (bad) {
          status = "yellow";
          issue = `当日曾出现：${runIssue(caseObj, bad)}；最新一次已通过`;
          action = bad.action || "";
        } else if (list.length > 1) {
          issue = "当日多次执行均通过";
        }
      }
      out.push({
        ...primary,
        isDaily: true,
        dailyRuns: list,
        attemptCount: list.length,
        status,
        issue,
        action,
      });
    }
    return out;
  }

  function chartRuns(caseObj, runs) {
    return state.groupMode === "daily" ? dailyRuns(caseObj, runs) : runs.slice();
  }

  function chartDate(run) {
    return run.date;
  }

  function chartLabel(run) {
    return run.isDaily ? run.date.slice(5) : fmtShortTime(run.timestamp);
  }

  function deltaInfo(metric, value, prevValue) {
    if (value === undefined || value === null) return { text: "", rest: "", cls: "" };
    if (metric.placeholder) {
      return { text: "", rest: "baseline is a placeholder", cls: "" };
    }
    if (metric.baseline !== null && metric.baseline !== undefined) {
      if (metric.kind === "accuracy") {
        const delta = value - metric.baseline;
        return {
          text: `${delta >= 0 ? "+" : "−"}${Math.abs(delta).toFixed(2)} pts`,
          rest: `vs baseline ${metric.baseline.toFixed(1)}`,
          cls: delta >= 0 ? "up" : "down",
        };
      }
      if (metric.kind === "throughput") {
        const delta = (value / metric.baseline - 1) * 100;
        return {
          text: `${delta >= 0 ? "+" : "−"}${Math.abs(delta).toFixed(1)}%`,
          rest: `vs baseline ${fmtRef(metric, metric.baseline)}`,
          cls: delta >= 0 ? "up" : "down",
        };
      }
    }
    if (prevValue !== null && prevValue !== undefined && prevValue !== 0) {
      const delta = (value / prevValue - 1) * 100;
      const worse = metric.direction === "lower" ? delta > 0 : delta < 0;
      return {
        text: `${delta >= 0 ? "+" : "−"}${Math.abs(delta).toFixed(1)}%`,
        rest: "vs prev",
        cls: worse ? "down" : "up",
      };
    }
    if (metric.kind === "latency" && metric.limit !== null && metric.limit !== undefined) {
      return { text: "", rest: `limit ${metric.limit} ${metric.unit}`, cls: "" };
    }
    return { text: "", rest: "", cls: "" };
  }

  function referenceText(metric) {
    if (metric.kind === "accuracy") {
      if (metric.baseline === null || metric.baseline === undefined) return "—";
      return `${metric.baseline.toFixed(2)} ± ${metric.threshold}`;
    }
    if (metric.kind === "latency") {
      return metric.limit === null || metric.limit === undefined
        ? "—"
        : `≤ ${metric.limit} ${metric.unit}`;
    }
    if (metric.baseline === null || metric.baseline === undefined) return "—";
    if (metric.placeholder) return `${metric.baseline} (placeholder)`;
    return `${fmtRef(metric, metric.baseline)} ${metric.unit}`;
  }

  function globalSummary() {
    const cases = state.data.cases || [];
    const now = Date.parse(state.data.generated_at);
    const last7 = now - 7 * 86400000;
    let runs7 = 0;
    let maxPerDay = 0;
    let green = 0;
    let yellow = 0;
    let red = 0;
    const perDay = {};
    for (const caseObj of cases) {
      const runs = (caseObj.runs || []).slice().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
      const latest = runs[runs.length - 1];
      if (latest) {
        const status = runStatus(caseObj, latest);
        if (status === "green") green += 1;
        else if (status === "yellow") yellow += 1;
        else red += 1;
      }
      for (const run of runs) {
        if (Date.parse(run.timestamp) >= last7) runs7 += 1;
        const key = `${caseObj.id}|${run.date}`;
        perDay[key] = (perDay[key] || 0) + 1;
        if (perDay[key] > maxPerDay) maxPerDay = perDay[key];
      }
    }
    return { cases: cases.length, tracked: cases.length, green, yellow, red, runs7, maxPerDay };
  }

  // ------------------------------------------------------------------
  // UI helpers
  // ------------------------------------------------------------------

  function pillStatus(status, tip, labelOverride) {
    const normalized = normStatus(status);
    const meta = STATUS_META[normalized];
    const label = labelOverride || meta.label;
    const tipText = tip || (normalized === "green" ? "Recipe 直接通过" : "");
    return `<span class="pill ${meta.cls}${tipText ? " has-tip" : ""}" data-tip="${esc(tipText)}" tabindex="${tipText ? "0" : "-1"}">${esc(label)}</span>`;
  }

  function pillCheck(ok) {
    if (ok === true) return pillStatus("green", "达到阈值/基线");
    if (ok === false) return pillStatus("red", "低于阈值/基线");
    return '<span class="pill pill-unknown">n/a</span>';
  }

  function sparklineSvg(values, color) {
    const nums = values.filter(
      (value) => value !== null && value !== undefined && !Number.isNaN(value)
    );
    if (nums.length < 2) return "";
    const width = 120;
    const height = 32;
    const pad = 3;
    const min = Math.min.apply(null, nums);
    const max = Math.max.apply(null, nums);
    const span = max - min || 1;
    const step = (width - pad * 2) / (values.length - 1);
    const points = [];
    values.forEach((value, index) => {
      if (value === null || value === undefined || Number.isNaN(value)) return;
      const x = pad + index * step;
      const y = height - pad - ((value - min) / span) * (height - pad * 2);
      points.push([x, y]);
    });
    if (points.length < 2) return "";
    const line = points
      .map((point, index) => `${index ? "L" : "M"}${point[0].toFixed(1)},${point[1].toFixed(1)}`)
      .join(" ");
    const last = points[points.length - 1];
    const first = points[0];
    const area = `${line} L${last[0].toFixed(1)},${height - pad} L${first[0].toFixed(1)},${height - pad} Z`;
    return `<svg class="sparkline" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" aria-hidden="true">
      <path d="${area}" fill="${color}" fill-opacity="0.09"></path>
      <path d="${line}" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"></path>
    </svg>`;
  }

  function enumerateDates(first, last) {
    const dates = [];
    const current = new Date(`${first}T00:00:00Z`);
    const end = new Date(`${last}T00:00:00Z`);
    while (current <= end) {
      dates.push(current.toISOString().slice(0, 10));
      current.setUTCDate(current.getUTCDate() + 1);
    }
    return dates;
  }

  // ------------------------------------------------------------------
  // tooltip
  // ------------------------------------------------------------------

  function showTip(el) {
    const tip = document.getElementById("tooltip");
    if (!tip) return;
    const text = el.getAttribute("data-tip") || "";
    if (!text) return;
    tip.textContent = text;
    tip.hidden = false;
    const rect = el.getBoundingClientRect();
    const tipRect = tip.getBoundingClientRect();
    let left = rect.left;
    if (left + tipRect.width > window.innerWidth - 12) left = window.innerWidth - tipRect.width - 12;
    if (left < 8) left = 8;
    let top = rect.bottom + 7;
    if (top + tipRect.height > window.innerHeight - 8) top = Math.max(8, rect.top - tipRect.height - 7);
    tip.style.left = `${left}px`;
    tip.style.top = `${top}px`;
  }

  function hideTip() {
    const tip = document.getElementById("tooltip");
    if (tip) tip.hidden = true;
  }

  function bindTooltip() {
    document.addEventListener("mouseover", (event) => {
      const el = event.target.closest("[data-tip]");
      if (el) showTip(el);
    });
    document.addEventListener("mouseout", (event) => {
      const el = event.target.closest("[data-tip]");
      if (el && !el.contains(event.relatedTarget)) hideTip();
    });
    document.addEventListener("focusin", (event) => {
      const el = event.target.closest("[data-tip]");
      if (el) showTip(el);
    });
    document.addEventListener("focusout", () => hideTip());
    window.addEventListener("scroll", hideTip, true);
  }

  // ------------------------------------------------------------------
  // charts
  // ------------------------------------------------------------------

  function setupCharts() {
    if (!window.Chart) return;
    Chart.defaults.font.family =
      "'Segoe UI', 'PingFang SC', 'Microsoft YaHei', system-ui, sans-serif";
    Chart.defaults.font.size = 11;
    Chart.defaults.color = "#64748b";
    Chart.defaults.animation = false;
    Chart.defaults.maintainAspectRatio = false;
  }

  function destroyCharts() {
    for (const key of Object.keys(charts)) {
      try {
        charts[key].destroy();
      } catch (error) {
        /* ignore */
      }
      delete charts[key];
    }
  }

  const eventMarkerPlugin = {
    id: "eventMarkers",
    afterDatasetsDraw(chart) {
      try {
        const opts = chart.options.plugins && chart.options.plugins.eventMarkers;
        if (!opts || !opts.items || !opts.items.length || !opts.runDates || !opts.runDates.length) return;
        const dates = opts.runDates;
        const area = chart.chartArea;
        const xScale = chart.scales.x;
        const ctx = chart.ctx;
        let offset = 0;
        for (const ev of opts.items) {
          let idx = dates.findIndex((date) => date >= ev.date);
          if (idx < 0) continue;
          if (dates[0] > ev.date) continue;
          const x = xScale.getPixelForValue(idx);
          ctx.save();
          ctx.strokeStyle = "#94a3b8";
          ctx.setLineDash([4, 4]);
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(x, area.top + 2);
          ctx.lineTo(x, area.bottom);
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.fillStyle = "#475569";
          ctx.font = "10px system-ui, sans-serif";
          const label = ev.title || "";
          const textWidth = ctx.measureText(label).width;
          ctx.fillText(label, Math.min(x + 3, area.right - textWidth - 2), area.top + 12 + offset * 12);
          ctx.restore();
          offset += 1;
          if (offset > 2) offset = 0;
        }
      } catch (error) {
        /* ignore event marker rendering errors */
      }
    },
  };

  function lineChart(canvasId, runs, metric, caseObj, events) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !window.Chart) return;
    const labels = runs.map((run) => chartLabel(run));
    const data = runs.map((run) =>
      run.values[metric.key] === undefined ? null : run.values[metric.key]
    );
    const pointColors = runs.map((run) => {
      const status = runStatus(caseObj, run);
      return STATUS_META[status].chart;
    });

    const datasets = [
      {
        label: metric.short || metric.label,
        data,
        borderColor: COLORS.blue,
        backgroundColor: "rgba(37, 99, 235, 0.08)",
        fill: true,
        tension: 0.18,
        pointRadius: runs.map((run) => (run.isDaily && run.dailyRuns && run.dailyRuns.length > 1 ? 5 : 4)),
        pointHoverRadius: 7,
        pointBackgroundColor: pointColors,
        pointBorderColor: "#ffffff",
        pointBorderWidth: 1.5,
        spanGaps: false,
      },
    ];
    let refCount = 0;
    if (
      metric.baseline !== null &&
      metric.baseline !== undefined &&
      metric.kind === "throughput" &&
      !metric.placeholder
    ) {
      datasets.push({
        label: `Baseline ${fmtRef(metric, metric.baseline)}`,
        data: runs.map(() => metric.baseline),
        borderColor: COLORS.grey,
        borderDash: [5, 4],
        borderWidth: 1.2,
        pointRadius: 0,
        pointHoverRadius: 0,
        tension: 0,
        isRef: true,
      });
      refCount += 1;
    }
    let thresholdValue = null;
    if (
      metric.kind === "accuracy" &&
      metric.baseline !== null &&
      metric.baseline !== undefined &&
      metric.threshold !== null &&
      metric.threshold !== undefined
    ) {
      thresholdValue = metric.baseline - metric.threshold;
    } else if (
      metric.kind === "throughput" &&
      metric.baseline !== null &&
      metric.baseline !== undefined &&
      !metric.placeholder
    ) {
      thresholdValue = metric.baseline * (metric.threshold === null || metric.threshold === undefined ? 1 : metric.threshold);
    } else if (metric.kind === "latency" && metric.limit !== null && metric.limit !== undefined) {
      thresholdValue = metric.limit;
    }
    if (thresholdValue !== null) {
      datasets.push({
        label: metric.kind === "latency" ? `Limit ${fmtRef(metric, thresholdValue)}` : `Min ${fmtRef(metric, thresholdValue)}`,
        data: runs.map(() => thresholdValue),
        borderColor: COLORS.red,
        borderDash: [3, 3],
        borderWidth: 1.2,
        pointRadius: 0,
        pointHoverRadius: 0,
        pointHitRadius: 0,
        tension: 0,
        isRef: true,
      });
      refCount += 1;
    }

    charts[canvasId] = new Chart(canvas, {
      type: "line",
      data: { labels, datasets },
      plugins: [eventMarkerPlugin],
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          eventMarkers: {
            items: events || [],
            runDates: runs.map((run) => chartDate(run)),
          },
          legend: {
            display: refCount > 0,
            position: "bottom",
            labels: {
              boxWidth: 10,
              boxHeight: 10,
              usePointStyle: true,
              pointStyle: "line",
              font: { size: 10.5 },
            },
          },
          tooltip: {
            filter: (item) => !item.dataset.isRef,
            callbacks: {
              title: (items) => {
                if (!items.length) return "";
                const run = runs[items[0].dataIndex];
                if (run.isDaily) {
                  return `${run.date} · ${run.dailyRuns ? run.dailyRuns.length : 1} 次执行`;
                }
                const meta = STATUS_META[runStatus(caseObj, run)].label;
                return `${fmtDateTime(run.timestamp)} · ${run.trigger || "Nightly"}${run.attempt > 1 ? ` #${run.attempt}` : ""} · ${meta}`;
              },
              label: (context) => {
                const run = runs[context.dataIndex];
                const value = run.values[metric.key];
                if (value === undefined || value === null) return ` ${metric.short}: 无数据`;
                const status = runStatus(caseObj, run);
                return ` ${metric.short}: ${fmtValue(metric, value)} ${metric.unit}（${STATUS_META[status].label}）`;
              },
              afterBody: (items) => {
                if (!items.length) return [];
                const run = runs[items[0].dataIndex];
                const lines = [];
                if (run.isDaily && run.dailyRuns && run.dailyRuns.length > 1) {
                  for (const one of run.dailyRuns) {
                    const st = STATUS_META[runStatus(caseObj, one)].label;
                    const oneIssue = runIssue(caseObj, one);
                    const text = `${fmtShortTime(one.timestamp)} ${st}${oneIssue ? `：${oneIssue}` : ""}`;
                    lines.push(text.length > 78 ? `${text.slice(0, 75)}...` : text);
                  }
                } else {
                  const issue = runIssue(caseObj, run);
                  if (issue) lines.push(`问题：${issue.length > 78 ? `${issue.slice(0, 75)}...` : issue}`);
                }
                if (run.hardware_actual) lines.push(`硬件：${run.hardware_actual}`);
                return lines;
              },
            },
          },
        },
        scales: {
          x: {
            grid: { display: false },
            ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 10, font: { size: 10 } },
          },
          y: {
            grid: { color: COLORS.grid },
            border: { display: false },
            ticks: { font: { size: 10 }, callback: (value) => fmtAxis(metric, value) },
          },
        },
      },
    });
  }

  function activityChart(canvasId, caseObj, runs) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !window.Chart || !runs.length) return;
    const dates = runs.map((run) => run.date).sort();
    const allDates = enumerateDates(dates[0], dates[dates.length - 1]);
    const countBy = (status) =>
      allDates.map((day) => runs.filter((run) => run.date === day && runStatus(caseObj, run) === status).length);
    charts[canvasId] = new Chart(canvas, {
      type: "bar",
      data: {
        labels: allDates.map((day) => day.slice(5)),
        datasets: [
          { label: "绿 · 通过", data: countBy("green"), backgroundColor: "#86efac", borderColor: "#22c55e", borderWidth: 0, borderRadius: 3, stack: "runs" },
          { label: "黄 · 回退通过", data: countBy("yellow"), backgroundColor: "#fde68a", borderColor: "#d97706", borderWidth: 0, borderRadius: 3, stack: "runs" },
          { label: "红 · 失败", data: countBy("red"), backgroundColor: "#fca5a5", borderColor: "#ef4444", borderWidth: 0, borderRadius: 3, stack: "runs" },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "bottom",
            labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true, font: { size: 10.5 } },
          },
          tooltip: { mode: "index", intersect: false },
        },
        scales: {
          x: { stacked: true, grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 10, font: { size: 10 } } },
          y: { stacked: true, beginAtZero: true, grid: { color: COLORS.grid }, ticks: { stepSize: 1, precision: 0, font: { size: 10 } } },
        },
      },
    });
  }

  // ------------------------------------------------------------------
  // render: header / summary / case cards / case header / tabs
  // ------------------------------------------------------------------

  function renderHeader() {
    const data = state.data;
    document.getElementById("lastUpdated").textContent = fmtDateTime(data.generated_at);
    document.getElementById("demoBadge").hidden = !data.demo;
    const footerSource = document.getElementById("footerSource");
    footerSource.textContent = data.source && data.source.description ? data.source.description : "";
  }

  function renderGlobalStats() {
    const stats = globalSummary();
    document.getElementById("globalStats").innerHTML = `
      <div class="stat-card">
        <div class="stat-value">${stats.cases}</div>
        <div class="stat-label">Tracked recipe cases</div>
        <div class="stat-hint">A2 · A3-560T · A5</div>
      </div>
      <div class="stat-card">
        <div class="stat-value"><span class="stat-green">${stats.green} 绿</span> / <span class="stat-yellow">${stats.yellow} 黄</span> / <span class="stat-red">${stats.red} 红</span></div>
        <div class="stat-label">最新一次状态</div>
        <div class="stat-hint">绿=Recipe 直通 · 黄=回退/重试通过 · 红=失败</div>
      </div>
      <div class="stat-card">
        <div class="stat-value">${stats.runs7}</div>
        <div class="stat-label">Runs · last 7 days</div>
        <div class="stat-hint">includes same-day retries</div>
      </div>
      <div class="stat-card">
        <div class="stat-value">${stats.maxPerDay}</div>
        <div class="stat-label">Max runs in one day</div>
        <div class="stat-hint">same case, Beijing date</div>
      </div>
    `;
  }

  function renderAttention() {
    const el = document.getElementById("attentionPanel");
    if (!el) return;
    const cases = state.data.cases || [];
    const items = [];
    for (const caseObj of cases) {
      const runs = (caseObj.runs || []).slice().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
      const latest = runs[runs.length - 1];
      if (!latest) continue;
      const status = runStatus(caseObj, latest);
      if (status === "green") continue;
      const issue = runIssue(caseObj, latest);
      const action = latest.action || "";
      items.push(`<button class="attention-card ${status === "red" ? "attention-red" : "attention-yellow"}" type="button" data-attention-case="${esc(caseObj.id)}">
        <div class="attention-head-row">
          <div>
            <div class="attention-name">${esc(caseObj.short_name)}</div>
            <div class="attention-meta">${esc(latest.trigger || "Nightly")}${latest.attempt > 1 ? ` #${latest.attempt}` : ""} · ${fmtShortTime(latest.timestamp)} · ${esc(latest.hardware_actual || caseObj.hardware_label || "")}</div>
          </div>
          ${pillStatus(status, runTip(caseObj, latest))}
        </div>
        <div class="attention-issue">${esc(issue || "无详细信息")}</div>
        ${action ? `<div class="attention-action">建议：${esc(action)}</div>` : ""}
      </button>`);
    }
    if (!items.length) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }
    el.hidden = false;
    el.innerHTML = `
      <div class="attention-title">
        <div><h2>需要关注</h2><p class="muted">最新一次运行非绿色的用例 · 点击卡片查看详情</p></div>
        <span class="muted">${items.length} 个用例</span>
      </div>
      <div class="attention-grid">${items.join("")}</div>
    `;
  }

  function renderCaseCards() {
    const cards = (state.data.cases || []).map((caseObj) => {
      const runs = (caseObj.runs || []).slice().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
      const latest = runs[runs.length - 1];
      if (!latest) {
        return `<button class="case-card" data-case="${esc(caseObj.id)}" type="button">
          <div class="case-card-head"><span class="pill pill-hw">${esc(caseObj.hardware)}</span>${pillStatus("red", "没有运行数据")}</div>
          <div class="case-name">${esc(caseObj.short_name)}</div>
          <div class="case-model">${esc(caseObj.model)}</div>
          <div class="empty">No runs yet</div>
        </button>`;
      }
      const status = runStatus(caseObj, latest);
      const byKey = metricMap(caseObj);
      const primary =
        byKey[caseObj.overview_primary] ||
        caseObj.metrics.find((metric) => metric.primary) ||
        caseObj.metrics[0];
      const value = latest.values[primary.key];
      const prev = runs[runs.length - 2];
      const delta = deltaInfo(primary, value, prev ? prev.values[primary.key] : undefined);
      const visible = visibleRuns(caseObj);
      const charted = chartRuns(caseObj, visible);
      const spark = sparklineSvg(
        charted.slice(-16).map((run) => run.values[primary.key]),
        STATUS_META[status].chart
      );
      const perDay = {};
      for (const run of visible) perDay[run.date] = (perDay[run.date] || 0) + 1;
      const maxPerDay = Math.max(0, ...Object.values(perDay));
      return `<button class="case-card ${caseObj.id === state.caseId ? "selected" : ""}" data-case="${esc(caseObj.id)}" type="button">
        <div class="case-card-head">
          <span class="pill pill-hw">${esc(caseObj.hardware)}</span>
          <span class="pill pill-deploy">${caseObj.deploy_type === "pd_cluster" ? "PD" : "Single-node"}</span>
          ${pillStatus(status, runTip(caseObj, latest))}
        </div>
        <div class="case-name">${esc(caseObj.short_name)}</div>
        <div class="case-model">${esc(caseObj.model)}</div>
        <div class="case-headline">${fmtValue(primary, value)}<span class="unit">${esc(primary.unit)}</span></div>
        <div class="case-sub">${esc(primary.short)} ${delta.cls ? `<span class="delta ${delta.cls}">${esc(delta.text)}</span>` : esc(delta.text)} ${esc(delta.rest)}</div>
        <div class="case-spark">${spark}</div>
        <div class="case-foot"><span>${visible.length} runs · max ${maxPerDay}/day</span><span>${esc(latest.trigger || "Nightly")}${latest.attempt > 1 ? ` #${latest.attempt}` : ""} ${fmtShortTime(latest.timestamp)}</span></div>
      </button>`;
    });
    document.getElementById("caseCards").innerHTML = cards.join("");
  }

  function renderCaseHead() {
    const caseObj = currentCase();
    const el = document.getElementById("caseHead");
    if (!caseObj) {
      el.innerHTML = '<div class="empty">No cases configured.</div>';
      return;
    }
    const runs = (caseObj.runs || []).slice().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
    const latest = runs[runs.length - 1];
    const status = latest ? runStatus(caseObj, latest) : "red";
    const visible = visibleRuns(caseObj);
    const dates = new Set(visible.map((run) => run.date));
    const perDay = {};
    for (const run of visible) perDay[run.date] = (perDay[run.date] || 0) + 1;
    const maxPerDay = Math.max(0, ...Object.values(perDay));
    const latestLink =
      latest && latest.url
        ? `<a href="${esc(latest.url)}" target="_blank" rel="noopener">run ${esc(latest.workflow_run_id || latest.id)}</a>`
        : "—";
    const recipe = caseObj.recipe || {};
    const features = (caseObj.features || [])
      .map((feature) => `<span class="pill pill-feature">${esc(feature)}</span>`)
      .join("");
    const latestStatus = latest ? status : "red";
    const latestIssue = latest ? runIssue(caseObj, latest) : "";
    const latestAction = latest ? latest.action || "" : "";
    const events = (state.data.events || []).filter(
      (ev) => !ev.case_id || ev.case_id === caseObj.id
    );
    const eventChips = events
      .map(
        (ev) =>
          `<a class="pill pill-feature event-chip" href="${esc(ev.url)}" target="_blank" rel="noopener" title="${esc(ev.detail || "")}">${esc(ev.date.slice(5))} ${esc(ev.title)}</a>`
      )
      .join("");
    el.innerHTML = `
      <div class="case-head-main">
        <div>
          <h2>${esc(caseObj.name)} ${latest ? pillStatus(status, runTip(caseObj, latest)) : ""}</h2>
          <div class="badges">
            <span class="pill pill-hw">${esc(caseObj.hardware_label || caseObj.hardware)}</span>
            <span class="pill pill-deploy">${esc(caseObj.deploy_label)}</span>
            <span class="pill pill-feature">${esc(caseObj.dtype)}</span>
            ${features}
          </div>
        </div>
        <div class="chart-latest">Latest run<br><strong>${latest ? fmtDateTime(latest.timestamp) : "—"}</strong></div>
      </div>
      <div class="meta-grid">
        <div><span>Model</span><div class="meta-value"><code>${esc(caseObj.model)}</code></div></div>
        <div><span>Recipe</span><div class="meta-value">${esc(recipe.hf_id || "—")} · ${esc(recipe.hardware || "—")} · ${esc(recipe.variant || "—")}</div></div>
        <div><span>Target hardware</span><div class="meta-value">${esc(caseObj.target_hardware || caseObj.hardware_label || "—")}</div></div>
        <div><span>Latest run</span><div class="meta-value">${latestLink} · ${latest ? fmtDateTime(latest.timestamp) : "—"}</div></div>
        <div><span>Actual hardware / Path</span><div class="meta-value">${latest ? `${esc(latest.hardware_actual || "—")} · ${esc(latest.phase || "—")}` : "—"}</div></div>
        <div><span>History</span><div class="meta-value">${visible.length} runs · ${dates.size} days · max ${maxPerDay}/day</div></div>
      </div>
      ${eventChips ? `<div class="event-row"><span class="muted">变更事件：</span>${eventChips}</div>` : ""}
      ${latest && latestStatus !== "green" ? `<div class="callout ${latestStatus === "red" ? "callout-error" : "callout-warn"}">
        <strong>${latestStatus === "red" ? "当前失败：" : "当前问题："}</strong>${esc(latestIssue || "—")}
        ${latestAction ? `<div class="callout-sub">建议：${esc(latestAction)}</div>` : ""}
      </div>` : ""}
      ${caseObj.note ? `<div class="callout callout-note">${esc(caseObj.note)}</div>` : ""}
    `;
  }

  function renderTabs() {
    document.querySelectorAll("#tabs .tab").forEach((button) => {
      button.classList.toggle("active", button.dataset.tab === state.tab);
    });
    for (const name of TABS) {
      const pane = document.getElementById(`tab-${name}`);
      if (pane) pane.hidden = name !== state.tab;
    }
    const rangeSelect = document.getElementById("rangeSelect");
    if (rangeSelect) rangeSelect.value = String(state.rangeDays);
    const groupSelect = document.getElementById("groupMode");
    if (groupSelect) groupSelect.value = state.groupMode;
  }

  // ------------------------------------------------------------------
  // tables
  // ------------------------------------------------------------------

  function metricsTable(caseObj, run, prevRun) {
    const rows = caseObj.metrics
      .map((metric) => {
        const value = run.values[metric.key];
        const ok = checkMetric(metric, value);
        const prev = prevRun ? prevRun.values[metric.key] : undefined;
        const delta = deltaInfo(metric, value, prev);
        const deltaHtml = delta.text
          ? `<span class="delta ${delta.cls}">${esc(delta.text)}</span> <span class="muted">${esc(delta.rest)}</span>`
          : `<span class="muted">${esc(delta.rest || "—")}</span>`;
        return `<tr class="${ok === false ? "fail-run" : ""}">
          <td>${esc(metric.stage_label)}</td>
          <td><strong>${esc(metric.short)}</strong> <span class="muted">${esc(metric.label)}</span></td>
          <td class="num cell-value">${fmtValue(metric, value)} <span class="muted">${esc(metric.unit)}</span></td>
          <td class="num cell-ref">${esc(referenceText(metric))}</td>
          <td class="num">${deltaHtml}</td>
          <td class="status-cell">${pillCheck(ok)}</td>
        </tr>`;
      })
      .join("");
    return `<div class="table-wrap"><table class="table">
      <thead><tr><th>Stage</th><th>Metric</th><th class="num">Value</th><th class="num">Baseline / limit</th><th class="num">Delta</th><th>Status</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></div>`;
  }

  function renderKpis(caseObj, runs) {
    const byKey = metricMap(caseObj);
    const latest = runs[runs.length - 1];
    if (!latest) return "";
    return caseObj.kpis
      .map((key) => {
        const metric = byKey[key];
        if (!metric) return "";
        const value = latest.values[metric.key];
        const status = runStatus(caseObj, latest);
        const prevRun = runs[runs.length - 2];
        const prev = prevRun ? prevRun.values[metric.key] : undefined;
        const delta = deltaInfo(metric, value, prev);
        const spark = sparklineSvg(
          runs.slice(-18).map((run) => run.values[metric.key]),
          STATUS_META[status].chart
        );
        const deltaHtml = delta.text
          ? `<span class="delta ${delta.cls}">${esc(delta.text)}</span> <span class="muted">${esc(delta.rest)}</span>`
          : `<span class="muted">${esc(delta.rest)}</span>`;
        return `<div class="kpi-card">
          <div class="kpi-head">
            <div>
              <div class="kpi-label">${esc(metric.label)}</div>
              <div class="kpi-stage" title="${esc(metric.stage_label)}">${esc(metric.stage_label)}</div>
            </div>
            ${pillStatus(status, runTip(caseObj, latest))}
          </div>
          <div class="kpi-body">
            <div class="kpi-value">${fmtValue(metric, value)}<span class="kpi-unit">${esc(metric.unit)}</span></div>
          </div>
          <div class="kpi-delta">${deltaHtml}</div>
          <div class="kpi-spark">${spark}</div>
        </div>`;
      })
      .join("");
  }

  // ------------------------------------------------------------------
  // overview
  // ------------------------------------------------------------------

  function renderOverview() {
    const caseObj = currentCase();
    const pane = document.getElementById("tab-overview");
    if (!caseObj) {
      pane.innerHTML = '<div class="empty">No data</div>';
      return;
    }
    const runs = visibleRuns(caseObj);
    if (!runs.length) {
      pane.innerHTML = '<div class="empty">No runs in the selected range.</div>';
      return;
    }
    const latest = runs[runs.length - 1];
    const prev = runs.length > 1 ? runs[runs.length - 2] : null;
    const charted = chartRuns(caseObj, runs);
    const byKey = metricMap(caseObj);
    const primary =
      byKey[caseObj.overview_primary] || caseObj.metrics.find((metric) => metric.kind === "throughput");
    const secondary =
      byKey[caseObj.overview_secondary] ||
      caseObj.metrics.find((metric) => metric.kind === "throughput" && metric !== primary);
    const latency =
      byKey[caseObj.overview_latency] || caseObj.metrics.find((metric) => metric.kind === "latency");
    const accuracy = caseObj.metrics.find((metric) => metric.kind === "accuracy");
    const events = (state.data.events || []).filter(
      (ev) => !ev.case_id || ev.case_id === caseObj.id
    );
    const groupLabel = state.groupMode === "daily" ? "每日主点（最后一次执行）" : "全部尝试";

    const latestBlock = (metric) => {
      if (!metric) return "";
      const value = latest.values[metric.key];
      const status = runStatus(caseObj, latest);
      return `<div class="chart-latest">Latest<br><strong>${fmtValue(metric, value)} ${esc(metric.unit)}</strong> ${pillStatus(status, runTip(caseObj, latest))}</div>`;
    };
    const chartCard = (id, metric, extraClass, sub) => `
      <div class="card chart-card ${extraClass || ""}">
        <div class="card-head">
          <div><h3>${esc(metric.label)}</h3><p class="muted">${esc(sub || metric.stage_label)}</p></div>
          ${latestBlock(metric)}
        </div>
        <div class="chart-wrap"><canvas id="${id}"></canvas></div>
      </div>`;

    pane.innerHTML = `
      <div class="kpi-grid">${renderKpis(caseObj, runs)}</div>
      <div class="charts-grid">
        ${primary ? chartCard("chart-primary", primary, "", `${primary.stage_label} · ${primary.short} trend · ${groupLabel}`) : ""}
        ${latency ? chartCard("chart-latency", latency, "", `${latency.stage_label} · ${latency.short} trend · ${groupLabel}`) : ""}
        ${secondary ? chartCard("chart-secondary", secondary, "", `${secondary.stage_label} · input throughput trend · ${groupLabel}`) : ""}
        <div class="card chart-card">
          <div class="card-head">
            <div><h3>Runs per day</h3><p class="muted">每天执行次数（含同一天重试）· 绿 / 黄 / 红</p></div>
            <div class="chart-latest">${runs.length} runs<br><strong>${new Set(runs.map((run) => run.date)).size} days</strong></div>
          </div>
          <div class="chart-wrap short"><canvas id="chart-activity"></canvas></div>
        </div>
        ${accuracy ? chartCard("chart-accuracy", accuracy, "span-2", `${accuracy.stage_label} · tolerance ± ${accuracy.threshold} ${accuracy.unit} · ${groupLabel}`) : ""}
      </div>
      <div class="card table-card">
        <div class="card-head">
          <div>
            <h3>Latest run · all metrics</h3>
            <p class="muted">${latest.url ? `run ${esc(latest.workflow_run_id || latest.id)}` : "—"} · ${fmtDateTime(latest.timestamp)} · ${esc(latest.trigger || "Nightly")}${latest.attempt > 1 ? ` #${latest.attempt}` : ""} · ${esc(latest.phase || "")}</p>
          </div>
          ${pillStatus(runStatus(caseObj, latest), runTip(caseObj, latest))}
        </div>
        ${runs.length && Object.keys(latest.values || {}).length === 0 ? '<div class="empty">该次运行在指标产出前已失败，暂无性能/精度数据。</div>' : metricsTable(caseObj, latest, prev)}
      </div>
    `;

    if (primary) lineChart("chart-primary", charted, primary, caseObj, events);
    if (latency) lineChart("chart-latency", charted, latency, caseObj, events);
    if (secondary) lineChart("chart-secondary", charted, secondary, caseObj, events);
    activityChart("chart-activity", caseObj, runs);
    if (accuracy) lineChart("chart-accuracy", charted, accuracy, caseObj, events);
  }

  // ------------------------------------------------------------------
  // metrics tab
  // ------------------------------------------------------------------

  function renderMetricsTab() {
    const caseObj = currentCase();
    const pane = document.getElementById("tab-metrics");
    if (!caseObj) {
      pane.innerHTML = '<div class="empty">No data</div>';
      return;
    }
    const runs = visibleRuns(caseObj);
    const charted = chartRuns(caseObj, runs);
    const stages = [];
    for (const metric of caseObj.metrics) {
      if (!stages.some((stage) => stage.id === metric.stage)) {
        stages.push({ id: metric.stage, label: metric.stage_label });
      }
    }
    if (state.metricsStage !== "all" && !stages.some((stage) => stage.id === state.metricsStage)) {
      state.metricsStage = "all";
    }
    const kinds = [
      { id: "throughput", label: "Throughput" },
      { id: "latency", label: "Latency" },
      { id: "accuracy", label: "Accuracy" },
    ];
    const list = caseObj.metrics.filter(
      (metric) =>
        (state.metricsStage === "all" || metric.stage === state.metricsStage) &&
        (state.metricsKind === "all" || metric.kind === state.metricsKind)
    );
    const latest = runs[runs.length - 1];
    const events = (state.data.events || []).filter(
      (ev) => !ev.case_id || ev.case_id === caseObj.id
    );
    const cards = list
      .map((metric, index) => {
        const value = latest ? latest.values[metric.key] : undefined;
        const ok = checkMetric(metric, value);
        return `<div class="card chart-card">
          <div class="card-head">
            <div><h3>${esc(metric.short)} · ${esc(metric.label)}</h3><p class="muted">${esc(metric.stage_label)}</p></div>
            <div class="chart-latest"><strong>${fmtValue(metric, value)} ${esc(metric.unit)}</strong> ${pillCheck(ok)}</div>
          </div>
          <div class="chart-wrap"><canvas id="metric-chart-${index}"></canvas></div>
        </div>`;
      })
      .join("");

    pane.innerHTML = `
      <div class="filter-row">
        <label>Stage
          <select id="metricsStage" class="select">
            <option value="all">All stages</option>
            ${stages.map((stage) => `<option value="${esc(stage.id)}" ${stage.id === state.metricsStage ? "selected" : ""}>${esc(stage.label)}</option>`).join("")}
          </select>
        </label>
        <label>Kind
          <select id="metricsKind" class="select">
            <option value="all" ${state.metricsKind === "all" ? "selected" : ""}>All kinds</option>
            ${kinds.map((kind) => `<option value="${kind.id}" ${kind.id === state.metricsKind ? "selected" : ""}>${kind.label}</option>`).join("")}
          </select>
        </label>
        <span class="muted">${list.length} metrics · ${charted.length} points in range (${state.groupMode === "daily" ? "每日主点" : "全部尝试"})</span>
      </div>
      ${list.length ? `<div class="charts-grid">${cards}</div>` : '<div class="empty">No metrics match the current filters.</div>'}
    `;

    const stageSelect = document.getElementById("metricsStage");
    if (stageSelect) {
      stageSelect.addEventListener("change", () => {
        state.metricsStage = stageSelect.value;
        render();
      });
    }
    const kindSelect = document.getElementById("metricsKind");
    if (kindSelect) {
      kindSelect.addEventListener("change", () => {
        state.metricsKind = kindSelect.value;
        render();
      });
    }
    list.forEach((metric, index) => lineChart(`metric-chart-${index}`, charted, metric, caseObj, events));
  }

  // ------------------------------------------------------------------
  // runs tab
  // ------------------------------------------------------------------

  function renderRunsTab() {
    const caseObj = currentCase();
    const pane = document.getElementById("tab-runs");
    const all = visibleRuns(caseObj);
    const perDay = {};
    for (const run of all) perDay[run.date] = (perDay[run.date] || 0) + 1;
    const maxPerDay = Math.max(0, ...Object.values(perDay));
    let runs = all.slice().sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp));
    if (state.runsLatestPerDay) {
      const seen = new Set();
      runs = runs.filter((run) => {
        if (seen.has(run.date)) return false;
        seen.add(run.date);
        return true;
      });
    }
    if (state.runsStatus !== "all") {
      runs = runs.filter((run) => runStatus(caseObj, run) === state.runsStatus);
    }
    const groups = [];
    for (const run of runs) {
      if (!groups.length || groups[groups.length - 1].date !== run.date) {
        groups.push({ date: run.date, runs: [] });
      }
      groups[groups.length - 1].runs.push(run);
    }
    const rows = groups
      .map(
        (group) => `<tr class="group-row"><td colspan="9"><strong>${esc(group.date)}</strong> <span class="muted">· ${group.runs.length} 次执行</span></td></tr>` +
          group.runs
            .map((run) => {
              const status = runStatus(caseObj, run);
              const issue = runIssue(caseObj, run);
              const tip = runTip(caseObj, run);
              return `<tr class="run-row status-${status}" data-run-id="${esc(run.id)}">
                <td class="nowrap">${fmtShortTime(run.timestamp)}</td>
                <td>${run.url ? `<a href="${esc(run.url)}" target="_blank" rel="noopener">run ${esc(run.workflow_run_id || run.id)}</a>` : `<span class="muted">${esc(run.id)}</span>`}<span class="muted"> · job ${esc(run.job_id || "—")}</span></td>
                <td class="nowrap">${esc(run.trigger || "Nightly")}${run.attempt > 1 ? ` #${run.attempt}` : ""}</td>
                <td class="nowrap">${esc(run.hardware_actual || "—")}</td>
                <td class="nowrap">${esc(run.phase || "—")}</td>
                <td class="status-cell">${pillStatus(status, tip)}</td>
                <td class="issue-cell"><span data-tip="${esc(tip)}">${esc(issue || "—")}</span></td>
                <td class="num nowrap">${fmtDuration(run.duration_seconds)}</td>
                <td><button class="btn btn-ghost btn-sm" type="button" data-run-view="${esc(run.id)}">Details</button></td>
              </tr>`;
            })
            .join("")
      )
      .join("");

    pane.innerHTML = `
      <div class="filter-row">
        <div class="runs-summary"><strong>${all.length}</strong> runs · <strong>${new Set(all.map((run) => run.date)).size}</strong> days · max <strong>${maxPerDay}</strong> runs/day</div>
        <span class="spacer"></span>
        <label>Status
          <select id="runsStatus" class="select">
            <option value="all" ${state.runsStatus === "all" ? "selected" : ""}>All</option>
            <option value="green" ${state.runsStatus === "green" ? "selected" : ""}>绿 · 通过</option>
            <option value="yellow" ${state.runsStatus === "yellow" ? "selected" : ""}>黄 · 回退通过</option>
            <option value="red" ${state.runsStatus === "red" ? "selected" : ""}>红 · 失败</option>
          </select>
        </label>
        <label class="checkbox-label"><input type="checkbox" id="runsLatestPerDay" ${state.runsLatestPerDay ? "checked" : ""}> 每天只看最后一次</label>
      </div>
      <div class="card table-card">
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Time (Beijing)</th><th>Run / Attempt</th><th>Trigger</th><th>Hardware</th><th>Path</th><th>Status</th><th>Issue</th><th class="num">Duration</th><th></th></tr></thead>
            <tbody>${rows || '<tr><td colspan="9"><div class="empty">No runs match the current filters.</div></td></tr>'}</tbody>
          </table>
        </div>
      </div>
    `;

    const statusSelect = document.getElementById("runsStatus");
    if (statusSelect) {
      statusSelect.addEventListener("change", () => {
        state.runsStatus = statusSelect.value;
        render();
      });
    }
    const latestCheck = document.getElementById("runsLatestPerDay");
    if (latestCheck) {
      latestCheck.addEventListener("change", () => {
        state.runsLatestPerDay = latestCheck.checked;
        render();
      });
    }
    pane.querySelectorAll("[data-run-view]").forEach((button) => {
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        openRunModal(caseObj, button.dataset.runView);
      });
    });
    pane.querySelectorAll(".run-row").forEach((row) => {
      row.addEventListener("click", () => openRunModal(caseObj, row.dataset.runId));
    });
  }

  // ------------------------------------------------------------------
  // run details modal
  // ------------------------------------------------------------------

  function openRunModal(caseObj, runId) {
    const run = caseObj.runs.find((candidate) => candidate.id === runId);
    if (!run) return;
    const modal = document.getElementById("runModal");
    const status = runStatus(caseObj, run);
    const checks = runChecks(caseObj, run);
    const sorted = (caseObj.runs || []).slice().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
    const index = sorted.indexOf(run);
    const prevRun = index > 0 ? sorted[index - 1] : null;
    const issue = runIssue(caseObj, run);
    const action = run.action || "";
    document.getElementById("runModalTitle").textContent = `Run ${run.workflow_run_id || run.id}`;
    document.getElementById("runModalSub").textContent = `${fmtDateTime(run.timestamp)} (Beijing) · ${run.trigger || "Nightly"}${run.attempt > 1 ? ` #${run.attempt}` : ""} · ${run.hardware_actual || "—"} · commit ${String(run.vllm_version || run.commit || "").slice(0, 12)}`;
    const checksText = checks.total > 0 ? `${checks.pass}/${checks.total} checks passed` : "该次运行未产出指标";
    document.getElementById("runModalBody").innerHTML = `
      <div class="filter-row" style="box-shadow:none;margin-top:0">
        <div class="runs-summary">${pillStatus(status, runTip(caseObj, run))} <span class="muted">${checksText}</span></div>
        <span class="spacer"></span>
        ${run.url ? `<a class="btn btn-ghost btn-sm" href="${esc(run.url)}" target="_blank" rel="noopener">Open in GitHub →</a>` : ""}
      </div>
      <div class="modal-meta">
        <div><span>Trigger</span><strong>${esc(run.trigger || "Nightly")}${run.attempt > 1 ? ` · attempt ${run.attempt}` : ""}</strong></div>
        <div><span>Path</span><strong>${esc(run.phase || "—")}</strong></div>
        <div><span>Recipe / SIT</span><strong>${esc(run.recipe_result || "—")} / ${esc(run.sit_result || "—")}</strong></div>
        <div><span>Hardware</span><strong>${esc(run.hardware_actual || "—")}</strong></div>
        <div><span>Runner</span><strong><code>${esc(run.runner || "—")}</code></strong></div>
        <div><span>Duration</span><strong>${fmtDuration(run.duration_seconds)}</strong></div>
        <div><span>Workflow / Job</span><strong>${esc(run.workflow_run_id || "—")} / ${esc(run.job_id || "—")}</strong></div>
        <div><span>Commit</span><strong><code>${esc(String(run.commit || "").slice(0, 12))}</code></strong></div>
      </div>
      ${issue || action ? `<div class="callout ${status === "red" ? "callout-error" : "callout-warn"}">
        <strong>${status === "green" ? "说明：" : "问题："}</strong>${esc(issue || "—")}
        ${action ? `<div class="callout-sub">建议：${esc(action)}</div>` : ""}
      </div>` : ""}
      ${Object.keys(run.values || {}).length ? metricsTable(caseObj, run, prevRun) : '<div class="empty">该次运行在指标产出前已失败，没有性能/精度数据；请查看 GitHub 日志。</div>'}
      ${run.synthetic ? '<div class="callout">This run is generated demo history.</div>' : ""}
    `;
    modal.hidden = false;
    document.body.style.overflow = "hidden";
  }

  function closeRunModal() {
    const modal = document.getElementById("runModal");
    if (!modal) return;
    modal.hidden = true;
    document.body.style.overflow = "";
  }

  // ------------------------------------------------------------------
  // data tab
  // ------------------------------------------------------------------

  function exportRunsCsv() {
    const caseObj = currentCase();
    if (!caseObj) return;
    const keys = caseObj.metrics.map((metric) => metric.key);
    const header = [
      "case", "timestamp", "date", "trigger", "attempt", "hardware_actual",
      "phase", "recipe_result", "sit_result", "status", "failure_class",
      "issue", "action", "run_id", "job_id", "workflow_run_id", "commit",
      "vllm_version", "duration_seconds", "synthetic", ...keys,
    ];
    const lines = [header.join(",")];
    for (const run of caseObj.runs) {
      const row = [
        caseObj.id,
        run.timestamp,
        run.date,
        run.trigger || "",
        run.attempt || 1,
        run.hardware_actual || "",
        run.phase || "",
        run.recipe_result || "",
        run.sit_result || "",
        runStatus(caseObj, run),
        run.failure_class || "",
        runIssue(caseObj, run),
        run.action || "",
        run.id,
        run.job_id || "",
        run.workflow_run_id || "",
        run.commit || "",
        run.vllm_version || "",
        run.duration_seconds || "",
        run.synthetic,
        ...keys.map((key) => (run.values[key] === undefined ? "" : run.values[key])),
      ];
      lines.push(row.map((value) => `"${String(value).replace(/"/g, '""')}"`).join(","));
    }
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${caseObj.id}-runs.csv`;
    link.click();
    URL.revokeObjectURL(url);
    showToast("Runs CSV downloaded");
  }

  function exportDashboardJson() {
    if (!state.data) return;
    const blob = new Blob([JSON.stringify(state.data, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "dashboard.json";
    link.click();
    URL.revokeObjectURL(url);
    showToast("dashboard.json downloaded");
  }

  function renderDataTab() {
    const data = state.data;
    const pane = document.getElementById("tab-data");
    const caseRows = data.cases
      .map((caseObj) => {
        const runs = (caseObj.runs || []).slice().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
        const latest = runs[runs.length - 1];
        return `<tr>
          <td>${esc(caseObj.name)}</td>
          <td>${esc(caseObj.model)}</td>
          <td>${esc(caseObj.hardware_label || caseObj.hardware)}</td>
          <td>${esc(caseObj.deploy_label)}</td>
          <td class="num">${runs.length}</td>
          <td>${latest ? pillStatus(runStatus(caseObj, latest), runTip(caseObj, latest)) : "—"}</td>
        </tr>`;
      })
      .join("");
    const eventRows = (data.events || [])
      .map(
        (ev) => `<tr>
          <td class="nowrap">${esc(ev.date)}</td>
          <td>${esc(ev.title)}</td>
          <td>${esc(ev.detail || "")}</td>
          <td>${ev.url ? `<a href="${esc(ev.url)}" target="_blank" rel="noopener">PR</a>` : "—"}</td>
        </tr>`
      )
      .join("");
    const refreshUrl =
      data.source && data.source.refresh_url
        ? `<a class="btn btn-ghost btn-sm" href="${esc(data.source.refresh_url)}" target="_blank" rel="noopener">Open refresh workflow →</a>`
        : "";
    pane.innerHTML = `
      <div class="data-grid">
        <div class="card data-card">
          <h3>Data sources</h3>
          <p>${esc(data.source.description)}</p>
          <ul>
            <li>绿色 = Recipe 直通；黄色 = Recipe 回退 SIT 通过 / 重试恢复；红色 = 失败。</li>
            <li>保留同一天多个 attempt / 重跑；Overview 默认显示每日主点（最后一次执行），可切换“全部尝试”。</li>
            <li>hover 状态胶囊或问题列可查看小浮窗里的失败原因与建议。</li>
            <li>硬件型号来自节点日志（例如 Ascend950DT / Ascend950PR）。</li>
          </ul>
        </div>
        <div class="card data-card">
          <h3>Refresh</h3>
          <p>当前版本为首版真实数据快照（2026-12-18 ~ 2026-12-21）；后续 live 刷新可沿用同样的字段结构。</p>
          <ul>
            <li><strong>Data snapshot:</strong> ${data.summary ? `${data.summary.runs} runs · ${data.summary.dates} dates` : "—"}</li>
            <li><strong>Generated:</strong> ${fmtDateTime(data.generated_at)} (Beijing)</li>
          </ul>
          <div class="download-row">
            ${refreshUrl}
            <button id="downloadJsonBtn" class="btn btn-ghost btn-sm" type="button">Download dashboard.json</button>
            <button id="exportRunsCsv" class="btn btn-ghost btn-sm" type="button">Export runs CSV</button>
          </div>
        </div>
      </div>
      <div class="card table-card">
        <div class="card-head"><div><h3>Tracked cases</h3><p class="muted">Recipe Nightly cases included in this dashboard</p></div></div>
        <div class="table-wrap">
          <table class="table case-table">
            <thead><tr><th>Case</th><th>Model</th><th>Hardware</th><th>Deployment</th><th class="num">Runs</th><th>Latest</th></tr></thead>
            <tbody>${caseRows}</tbody>
          </table>
        </div>
      </div>
      ${eventRows ? `<div class="card table-card" style="margin-top:16px">
        <div class="card-head"><div><h3>Recipe / config events</h3><p class="muted">观察趋势时可参考的配置变更</p></div></div>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Date</th><th>Event</th><th>Detail</th><th>Link</th></tr></thead>
            <tbody>${eventRows}</tbody>
          </table>
        </div>
      </div>` : ""}
      <details class="card raw-json" style="margin-top:16px">
        <summary>Raw dashboard.json (preview)</summary>
        <pre>${esc(JSON.stringify(data, null, 2).slice(0, 6000))}</pre>
      </details>
    `;
    const exportButton = document.getElementById("exportRunsCsv");
    if (exportButton) exportButton.addEventListener("click", exportRunsCsv);
    const downloadJsonButton = document.getElementById("downloadJsonBtn");
    if (downloadJsonButton) downloadJsonButton.addEventListener("click", exportDashboardJson);
  }

  // ------------------------------------------------------------------
  // render dispatch / data loading
  // ------------------------------------------------------------------

  function render() {
    if (!state.data) return;
    const cases = state.data.cases || [];
    if (!cases.length) {
      document.getElementById("caseHead").innerHTML = '<div class="empty">No cases configured.</div>';
      return;
    }
    if (!state.caseId || !cases.some((caseObj) => caseObj.id === state.caseId)) {
      state.caseId = cases[0].id;
    }
    renderHeader();
    renderGlobalStats();
    renderAttention();
    renderCaseCards();
    renderCaseHead();
    renderTabs();
    destroyCharts();
    if (state.tab === "overview") renderOverview();
    else if (state.tab === "metrics") renderMetricsTab();
    else if (state.tab === "runs") renderRunsTab();
    else renderDataTab();
  }

  let toastTimer = null;
  function showToast(message) {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = message;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 2800);
  }

  async function loadData(fromInit) {
    const button = document.getElementById("refreshBtn");
    const errorBox = document.getElementById("loadError");
    if (button) {
      button.disabled = true;
      button.classList.add("loading");
    }
    try {
      const response = await fetch(`data/dashboard.json?t=${Date.now()}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      state.data = data;
      if (!state.caseId) state.caseId = data.cases[0].id;
      if (errorBox) errorBox.hidden = true;
      if (window.Chart) destroyCharts();
      render();
      if (!fromInit) showToast("Dashboard data refreshed");
    } catch (error) {
      if (window.__DASHBOARD_DATA__) {
        if (!fromInit) showToast("Embedded data shown; open over HTTP to reload dashboard.json");
      } else if (errorBox) {
        errorBox.hidden = false;
        errorBox.textContent = `Could not load data/dashboard.json: ${error.message}`;
      }
    } finally {
      if (button) {
        button.disabled = false;
        button.classList.remove("loading");
      }
    }
  }

  function bindEvents() {
    const tabs = document.getElementById("tabs");
    if (tabs) {
      tabs.addEventListener("click", (event) => {
        const button = event.target.closest(".tab");
        if (!button) return;
        state.tab = button.dataset.tab;
        render();
      });
    }
    const rangeSelect = document.getElementById("rangeSelect");
    if (rangeSelect) {
      rangeSelect.addEventListener("change", (event) => {
        state.rangeDays = Number(event.target.value);
        render();
      });
    }
    const groupSelect = document.getElementById("groupMode");
    if (groupSelect) {
      groupSelect.addEventListener("change", (event) => {
        state.groupMode = event.target.value;
        render();
      });
    }
    const refreshButton = document.getElementById("refreshBtn");
    if (refreshButton) refreshButton.addEventListener("click", () => loadData(false));
    const caseCards = document.getElementById("caseCards");
    if (caseCards) {
      caseCards.addEventListener("click", (event) => {
        const card = event.target.closest(".case-card");
        if (!card) return;
        state.caseId = card.dataset.case;
        render();
      });
    }
    const attention = document.getElementById("attentionPanel");
    if (attention) {
      attention.addEventListener("click", (event) => {
        const card = event.target.closest("[data-attention-case]");
        if (!card) return;
        state.caseId = card.dataset.attentionCase;
        state.tab = "overview";
        render();
      });
    }
    const modal = document.getElementById("runModal");
    if (modal) {
      modal.addEventListener("click", (event) => {
        if (event.target.matches("[data-close-modal]")) closeRunModal();
      });
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeRunModal();
    });
    bindTooltip();
  }

  function init() {
    setupCharts();
    bindEvents();
    if (window.__DASHBOARD_DATA__) {
      state.data = window.__DASHBOARD_DATA__;
      state.caseId = state.data.cases[0].id;
      render();
    } else {
      loadData(true);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
