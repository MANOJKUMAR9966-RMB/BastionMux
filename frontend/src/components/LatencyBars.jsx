import React from "react";

const STAGES = [
  { key: "airlock_in_ms", label: "Airlock In (C++)", color: "#38bdf8" },
  { key: "cache_ms", label: "Cache (L1/L2)", color: "#a78bfa" },
  { key: "ttft_ms", label: "TTFT", color: "#facc15" },
  { key: "inference_ms", label: "Inference", color: "#22c55e" },
  { key: "airlock_out_ms", label: "Airlock Out (C++)", color: "#fb923c" },
];

export default function LatencyBars({ timings }) {
  if (!timings) return null;
  const total = Math.max(timings.total_ms || 0, 1);

  return (
    <div style={styles.card}>
      <div style={styles.header}>
        <span style={styles.title}>Stage Latency Breakdown</span>
        <span style={styles.total}>Total: {Number(timings.total_ms || 0).toFixed(2)} ms</span>
      </div>

      <div style={styles.list}>
        {STAGES.map((stage) => {
          const val = Number(timings[stage.key] || 0);
          const pct = Math.min(100, Math.max(val > 0 ? 2 : 0, (val / total) * 100));
          return (
            <div key={stage.key} style={styles.row}>
              <span style={styles.label}>{stage.label}</span>
              <div style={styles.track}>
                <div
                  style={{
                    ...styles.fill,
                    width: `${pct}%`,
                    background: stage.color,
                  }}
                />
              </div>
              <span style={styles.value}>{val.toFixed(2)} ms</span>
            </div>
          );
        })}
      </div>

      {timings.trace_id && (
        <div style={styles.trace}>X-Trace-ID: {timings.trace_id}</div>
      )}
    </div>
  );
}

const styles = {
  card: {
    background: "#0f172a",
    border: "1px solid #1e293b",
    borderRadius: "10px",
    padding: "12px 16px",
    marginTop: "12px",
  },
  header: {
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: "10px",
  },
  title: { fontSize: "12px", fontWeight: 600, color: "#cbd5e1", textTransform: "uppercase", letterSpacing: "0.04em" },
  total: { fontSize: "12px", fontWeight: 700, color: "#f8fafc" },
  list: { display: "flex", flexDirection: "column", gap: "6px" },
  row: { display: "grid", gridTemplateColumns: "130px 1fr 78px", gap: "10px", alignItems: "center" },
  label: { fontSize: "12px", color: "#94a3b8" },
  track: { height: "8px", background: "#1e293b", borderRadius: "999px", overflow: "hidden" },
  fill: { height: "100%", borderRadius: "999px", transition: "width 0.25s ease" },
  value: { fontSize: "12px", color: "#e2e8f0", textAlign: "right", fontVariantNumeric: "tabular-nums" },
  trace: { marginTop: "8px", fontSize: "11px", color: "#64748b", fontFamily: "monospace" },
};
