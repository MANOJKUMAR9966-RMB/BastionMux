import React from "react";

const VIRTUAL_KEYS = [
  { value: "dev-student-key", label: "dev-student (all aliases, cloud allowed)" },
  { value: "strict-private-key", label: "strict-private (local only)" },
  { value: "guest-demo-key", label: "guest-demo (auto/private, local only)" },
];

const ALIASES = [
  { value: "aegis/auto", label: "aegis/auto" },
  { value: "aegis/private", label: "aegis/private" },
  { value: "aegis/flagship", label: "aegis/flagship" },
];

export default function ControlBar({
  apiKey,
  setApiKey,
  alias,
  setAlias,
  streaming,
  setStreaming,
  health,
}) {
  const toggleCloudFailure = async () => {
    const next = !health?.simulate_cloud_failure;
    try {
      await fetch(`http://127.0.0.1:8000/admin/simulate-cloud-failure?enabled=${next}`, {
        method: "POST",
      });
      if (onRefresh) onRefresh();
    } catch {
      // ignore network error
    }
  };
  const cbState = health?.circuit?.state || "UNKNOWN";
  const cbColor =
    cbState === "CLOSED" ? "#22c55e" : cbState === "HALF_OPEN" ? "#eab308" : "#ef4444";

  return (
    <div style={styles.bar}>
      <div style={styles.group}>
        <label style={styles.label}>Virtual Key</label>
        <select
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          style={styles.select}
        >
          {VIRTUAL_KEYS.map((k) => (
            <option key={k.value} value={k.value}>{k.label}</option>
          ))}
        </select>
      </div>

      <div style={styles.group}>
        <label style={styles.label}>Model Alias</label>
        <select
          value={alias}
          onChange={(e) => setAlias(e.target.value)}
          style={styles.select}
        >
          {ALIASES.map((a) => (
            <option key={a.value} value={a.value}>{a.label}</option>
          ))}
        </select>
      </div>

      <div style={styles.group}>
        <label style={styles.label}>Mode</label>
        <button
          onClick={() => setStreaming(!streaming)}
          style={{
            ...styles.toggle,
            background: streaming ? "#2563eb" : "#334155",
          }}
        >
          {streaming ? "SSE Stream ON" : "Standard /ask"}
        </button>
      </div>

      <div style={styles.badges}>
        <span style={styles.badge}>
          Airlock: {health?.cpp_airlock_ready ? "C++ Native" : "Python Fallback"}
        </span>
        <span style={{ ...styles.badge, borderColor: cbColor, color: cbColor }}>
          Circuit: {cbState}
        </span>
      </div>
    </div>
  );
}

const styles = {
  bar: {
    display: "flex",
    flexWrap: "wrap",
    gap: "12px",
    alignItems: "flex-end",
    padding: "12px 16px",
    background: "#0f172a",
    border: "1px solid #1e293b",
    borderRadius: "10px",
    marginBottom: "16px",
  },
  group: { display: "flex", flexDirection: "column", gap: "4px" },
  label: { fontSize: "11px", color: "#94a3b8", textTransform: "uppercase", letterSpacing: "0.05em" },
  select: {
    background: "#1e293b",
    color: "#f8fafc",
    border: "1px solid #334155",
    borderRadius: "6px",
    padding: "6px 10px",
    fontSize: "13px",
  },
  toggle: {
    color: "#fff",
    border: "none",
    borderRadius: "6px",
    padding: "7px 12px",
    fontSize: "12px",
    fontWeight: 600,
    cursor: "pointer",
  },
  badges: { display: "flex", gap: "8px", marginLeft: "auto", alignItems: "center" },
  badge: {
    fontSize: "12px",
    padding: "4px 10px",
    borderRadius: "999px",
    border: "1px solid #334155",
    color: "#cbd5e1",
    background: "#1e293b",
  },
};

