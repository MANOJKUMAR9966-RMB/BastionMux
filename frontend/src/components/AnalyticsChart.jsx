import React, { useMemo } from "react";

export default function AnalyticsChart({ spans = [] }) {
  const series = useMemo(() => {
    const ordered = [...spans].reverse().slice(-24);
    if (ordered.length === 0) {
      return [{ idx: 1, cache: 0, local: 0, ms: 0, label: "now" }];
    }
    let cacheCount = 0;
    let localCount = 0;
    return ordered.map((s, i) => {
      const route = String(s.route || "").toLowerCase();
      if (route.includes("cache")) cacheCount += 1;
      else if (route.includes("local")) localCount += 1;
      const ms = Number(s.total_ms ?? s.latency_ms ?? 0);
      return {
        idx: i + 1,
        cache: cacheCount,
        local: localCount,
        ms: Number.isFinite(ms) ? ms : 0,
        label: `#${i + 1}`,
      };
    });
  }, [spans]);

  const W = 560;
  const H = 175;
  const pad = { top: 14, right: 44, bottom: 26, left: 34 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const maxCount = Math.max(1, ...series.map((d) => Math.max(d.cache, d.local)));
  const maxMs = Math.max(1, ...series.map((d) => d.ms));

  const x = (i) =>
    series.length === 1 ? pad.left + innerW / 2 : pad.left + (i / (series.length - 1)) * innerW;
  const yCount = (v) => pad.top + innerH - (v / maxCount) * innerH;
  const yMs = (v) => pad.top + innerH - (v / maxMs) * innerH;

  const linePath = (fn) =>
    series.map((d, i) => `${i === 0 ? "M" : "L"} ${x(i).toFixed(1)} ${fn(d).toFixed(1)}`).join(" ");

  const cachePath = linePath((d) => yCount(d.cache));
  const localPath = linePath((d) => yCount(d.local));
  const msPath = linePath((d) => yMs(d.ms));

  const cacheArea = `${cachePath} L ${x(series.length - 1).toFixed(1)} ${(pad.top + innerH).toFixed(1)} L ${x(0).toFixed(1)} ${(pad.top + innerH).toFixed(1)} Z`;

  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title">Traffic &amp; Latency Analytics</span>
        <div className="legend">
          <span className="legend-item">
            <span className="legend-dot" style={{ background: "#145A4A" }} />
            Cache Hits
          </span>
          <span className="legend-item">
            <span className="legend-dot" style={{ background: "#2F54EB" }} />
            Local Calls
          </span>
          <span className="legend-item">
            <span className="legend-dot" style={{ background: "#E6482E" }} />
            Latency (ms)
          </span>
        </div>
      </div>
      <div className="panel-body" style={{ paddingTop: 12, paddingBottom: 10 }}>
        <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto", display: "block" }}>
          {[0, 0.5, 1].map((t) => {
            const yPos = pad.top + innerH * (1 - t);
            return (
              <g key={t}>
                <line
                  x1={pad.left}
                  y1={yPos}
                  x2={W - pad.right}
                  y2={yPos}
                  stroke="#E5E4DF"
                  strokeDasharray={t === 0 ? undefined : "3 3"}
                />
                <text x={pad.left - 8} y={yPos + 3} textAnchor="end" fontSize="9.5" fill="#8A8A84">
                  {Math.round(maxCount * t)}
                </text>
                <text x={W - pad.right + 6} y={yPos + 3} textAnchor="start" fontSize="9.5" fill="#E6482E">
                  {Math.round(maxMs * t)}ms
                </text>
              </g>
            );
          })}

          <path d={cacheArea} fill="rgba(20, 90, 74, 0.08)" />
          <path d={cachePath} fill="none" stroke="#145A4A" strokeWidth="2" />
          <path d={localPath} fill="none" stroke="#2F54EB" strokeWidth="2" />
          <path d={msPath} fill="none" stroke="#E6482E" strokeWidth="1.6" strokeDasharray="3 3" />

          {series.map((d, i) => (
            <circle key={d.idx} cx={x(i)} cy={yMs(d.ms)} r="2.2" fill="#E6482E" />
          ))}

          <text x={pad.left} y={H - 8} fontSize="9.5" fill="#8A8A84">
            {series[0]?.label}
          </text>
          <text x={W - pad.right} y={H - 8} textAnchor="end" fontSize="9.5" fill="#8A8A84">
            {series[series.length - 1]?.label}
          </text>
        </svg>
      </div>
    </div>
  );
}
