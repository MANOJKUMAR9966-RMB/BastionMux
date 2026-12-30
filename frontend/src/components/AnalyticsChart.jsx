import React, { useMemo, useState } from "react";

export default function AnalyticsChart({ spans = [] }) {
  const [hoverIdx, setHoverIdx] = useState(null);

  const series = useMemo(() => {
    const ordered = [...spans].reverse(); // oldest -> newest
    let cacheHits = 0;
    let localCalls = 0;
    return ordered.map((s, idx) => {
      const route = String(s.route || "").toLowerCase();
      if (route.includes("cache")) cacheHits += 1;
      if (route.includes("local")) localCalls += 1;
      const latency = Number(s.total_ms ?? s.latency_ms ?? 0);
      return {
        index: idx + 1,
        trace_id: s.trace_id || `#${idx + 1}`,
        route: s.route || "unknown",
        cacheHits,
        localCalls,
        latency,
      };
    });
  }, [spans]);

  const width = 560;
  const height = 210;
  const pad = { top: 18, right: 48, bottom: 26, left: 32 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const maxCount = Math.max(
    1,
    ...series.map((d) => Math.max(d.cacheHits, d.localCalls))
  );
  const maxLatency = Math.max(100, ...series.map((d) => d.latency));

  const xPos = (i) =>
    series.length <= 1
      ? pad.left + plotW / 2
      : pad.left + (i / (series.length - 1)) * plotW;

  const yCount = (v) => pad.top + plotH - (v / maxCount) * plotH;
  const yLat = (v) => pad.top + plotH - (v / maxLatency) * plotH;

  const buildPath = (getter) =>
    series
      .map((d, i) => `${i === 0 ? "M" : "L"} ${xPos(i).toFixed(1)} ${getter(d).toFixed(1)}`)
      .join(" ");

  const cachePath = buildPath((d) => yCount(d.cacheHits));
  const localPath = buildPath((d) => yCount(d.localCalls));
  const latPath = buildPath((d) => yLat(d.latency));

  const handleMouseMove = (e) => {
    if (series.length === 0) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * width;
    const clampedX = Math.max(pad.left, Math.min(width - pad.right, relX));
    const ratio = series.length <= 1 ? 0 : (clampedX - pad.left) / plotW;
    const idx = Math.round(ratio * (series.length - 1));
    setHoverIdx(Math.max(0, Math.min(series.length - 1, idx)));
  };

  const active = hoverIdx !== null ? series[hoverIdx] : null;
  const activeX = active ? xPos(hoverIdx) : 0;
  const tooltipLeftPct = active ? (activeX / width) * 100 : 0;
  const flipLeft = tooltipLeftPct > 68;

  return (
    <div className="panel" style={{ display: "flex", flexDirection: "column" }}>
      <div className="panel-header">
        <span className="panel-title">Traffic &amp; Latency Analytics</span>
        <div style={{ display: "flex", gap: 12, fontSize: 11, color: "var(--ink-secondary)" }}>
          <span><span style={{ color: "#14532d" }}>●</span> Cache Hits</span>
          <span><span style={{ color: "#1d4ed8" }}>●</span> Local Calls</span>
          <span><span style={{ color: "#dc2626" }}>●</span> Latency (ms)</span>
        </div>
      </div>

      <div
        style={{
          position: "relative",
          padding: "8px 12px 12px",
          flex: 1,
          minHeight: 220,
        }}
        onMouseLeave={() => setHoverIdx(null)}
      >
        <svg
          viewBox={`0 0 ${width} ${height}`}
          style={{ width: "100%", height: "100%", cursor: series.length ? "crosshair" : "default", overflow: "visible" }}
          onMouseMove={handleMouseMove}
        >
          {/* Horizontal Grid Lines */}
          {[0, 0.5, 1].map((t) => {
            const y = pad.top + plotH * (1 - t);
            return (
              <g key={t}>
                <line
                  x1={pad.left}
                  y1={y}
                  x2={width - pad.right}
                  y2={y}
                  stroke="#e5e7eb"
                  strokeWidth="1"
                />
                <text
                  x={pad.left - 6}
                  y={y + 3}
                  textAnchor="end"
                  fontSize="9.5"
                  fill="#6b7280"
                >
                  {Math.round(maxCount * t)}
                </text>
                <text
                  x={width - pad.right + 6}
                  y={y + 3}
                  textAnchor="start"
                  fontSize="9.5"
                  fill="#dc2626"
                >
                  {Math.round(maxLatency * t)}ms
                </text>
              </g>
            );
          })}

          {/* Series Lines */}
          {series.length > 0 && (
            <>
              <path d={cachePath} fill="none" stroke="#14532d" strokeWidth="2" />
              <path d={localPath} fill="none" stroke="#1d4ed8" strokeWidth="2" />
              <path
                d={latPath}
                fill="none"
                stroke="#dc2626"
                strokeWidth="1.6"
                strokeDasharray="3 3"
              />
            </>
          )}

          {/* X-axis labels */}
          {series.length > 0 && (
            <>
              <text x={pad.left} y={height - 6} fontSize="9.5" fill="#6b7280">
                #1
              </text>
              <text
                x={width - pad.right}
                y={height - 6}
                textAnchor="end"
                fontSize="9.5"
                fill="#6b7280"
              >
                #{series.length}
              </text>
            </>
          )}

          {/* Crosshair & Active Dots */}
          {active && (
            <g>
              <line
                x1={activeX}
                y1={pad.top}
                x2={activeX}
                y2={pad.top + plotH}
                stroke="#374151"
                strokeWidth="1"
                strokeDasharray="3 2"
              />
              <circle cx={activeX} cy={yCount(active.cacheHits)} r="4" fill="#14532d" stroke="#fff" strokeWidth="1.5" />
              <circle cx={activeX} cy={yCount(active.localCalls)} r="4" fill="#1d4ed8" stroke="#fff" strokeWidth="1.5" />
              <circle cx={activeX} cy={yLat(active.latency)} r="4" fill="#dc2626" stroke="#fff" strokeWidth="1.5" />
            </g>
          )}
        </svg>

        {/* Floating Stock-Market Style Tooltip */}
        {active && (
          <div
            style={{
              position: "absolute",
              top: 16,
              left: flipLeft ? "auto" : `calc(${tooltipLeftPct}% + 10px)`,
              right: flipLeft ? `calc(${100 - tooltipLeftPct}% + 10px)` : "auto",
              background: "rgba(17, 24, 39, 0.94)",
              color: "#f9fafb",
              padding: "8px 10px",
              borderRadius: 8,
              fontSize: 11,
              lineHeight: 1.5,
              pointerEvents: "none",
              boxShadow: "0 6px 18px rgba(0,0,0,0.18)",
              minWidth: 150,
              zIndex: 10,
            }}
          >
            <div style={{ fontWeight: 600, marginBottom: 4, borderBottom: "1px solid rgba(255,255,255,0.15)", paddingBottom: 3 }}>
              Req #{active.index} · {active.route}
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
              <span style={{ color: "#86efac" }}>Cache Hits</span>
              <span className="mono">{active.cacheHits}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
              <span style={{ color: "#93c5fd" }}>Local Calls</span>
              <span className="mono">{active.localCalls}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
              <span style={{ color: "#fca5a5" }}>Latency</span>
              <span className="mono">{active.latency.toFixed(1)} ms</span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
