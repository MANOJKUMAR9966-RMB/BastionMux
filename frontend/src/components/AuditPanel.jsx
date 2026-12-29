import React, { useState } from "react";

export default function AuditPanel({ history = [], redactions = [], onRefresh, routeFilter, setRouteFilter }) {
  const [tab, setTab] = useState("history");

  return (
    <div style={styles.card}>
      <div style={styles.header}>
        <div style={styles.tabs}>
          <button
            onClick={() => setTab("history")}
            style={{ ...styles.tab, ...(tab === "history" ? styles.activeTab : {}) }}
          >
            Request Spans ({history.length})
          </button>
          <button
            onClick={() => setTab("redactions")}
            style={{ ...styles.tab, ...(tab === "redactions" ? styles.activeTab : {}) }}
          >
            Redaction Audit ({redactions.length})
          </button>
        </div>

        <div style={styles.controls}>
          {tab === "history" && (
            <select
              value={routeFilter}
              onChange={(e) => setRouteFilter(e.target.value)}
              style={styles.select}
            >
              <option value="">All Routes</option>
              <option value="local">Local</option>
              <option value="cloud">Cloud</option>
              <option value="cache">Cache</option>
            </select>
          )}
          <button onClick={onRefresh} style={styles.refreshBtn}>Refresh</button>
        </div>
      </div>

      <div style={styles.tableWrap}>
        {tab === "history" ? (
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.th}>Trace ID</th>
                <th style={styles.th}>Tenant</th>
                <th style={styles.th}>Route</th>
                <th style={styles.th}>Cache</th>
                <th style={styles.th}>Total ms</th>
                <th style={styles.th}>Saved USD</th>
                <th style={styles.th}>Reason</th>
              </tr>
            </thead>
            <tbody>
              {history.length === 0 ? (
                <tr><td colSpan={7} style={styles.empty}>No request spans yet.</td></tr>
              ) : history.map((row) => (
                <tr key={row.trace_id}>
                  <td style={{ ...styles.td, fontFamily: "monospace" }}>{row.trace_id}</td>
                  <td style={styles.td}>{row.tenant_id}</td>
                  <td style={styles.td}>{row.route}</td>
                  <td style={styles.td}>{row.cache_tier}</td>
                  <td style={styles.td}>{Number(row.total_ms || 0).toFixed(1)}</td>
                  <td style={styles.td}>${Number(row.saved_usd || 0).toFixed(5)}</td>
                  <td style={{ ...styles.td, color: "#94a3b8" }}>{row.route_reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.th}>Trace ID</th>
                <th style={styles.th}>Direction</th>
                <th style={styles.th}>Entity</th>
                <th style={styles.th}>Mode</th>
                <th style={styles.th}>Engine</th>
                <th style={styles.th}>Hash</th>
              </tr>
            </thead>
            <tbody>
              {redactions.length === 0 ? (
                <tr><td colSpan={6} style={styles.empty}>No redaction events yet.</td></tr>
              ) : redactions.map((ev) => (
                <tr key={ev.event_id}>
                  <td style={{ ...styles.td, fontFamily: "monospace" }}>{ev.trace_id}</td>
                  <td style={styles.td}>{ev.direction}</td>
                  <td style={styles.td}>{ev.entity_type}</td>
                  <td style={styles.td}>{ev.mode}</td>
                  <td style={styles.td}>{ev.engine}</td>
                  <td style={{ ...styles.td, fontFamily: "monospace" }}>{ev.original_hash}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

const styles = {
  card: {
    background: "#0f172a",
    border: "1px solid #1e293b",
    borderRadius: "10px",
    padding: "14px 16px",
    marginTop: "18px",
  },
  header: { display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", marginBottom: "12px", flexWrap: "wrap" },
  tabs: { display: "flex", gap: "8px" },
  tab: { background: "#1e293b", color: "#94a3b8", border: "1px solid #334155", borderRadius: "6px", padding: "6px 12px", fontSize: "12px", cursor: "pointer" },
  activeTab: { background: "#2563eb", color: "#fff", borderColor: "#2563eb", fontWeight: 600 },
  controls: { display: "flex", gap: "8px", alignItems: "center" },
  select: { background: "#1e293b", color: "#f8fafc", border: "1px solid #334155", borderRadius: "6px", padding: "5px 8px", fontSize: "12px" },
  refreshBtn: { background: "#334155", color: "#f8fafc", border: "none", borderRadius: "6px", padding: "6px 10px", fontSize: "12px", cursor: "pointer" },
  tableWrap: { overflowX: "auto" },
  table: { width: "100%", borderCollapse: "collapse", fontSize: "12px" },
  th: { textAlign: "left", padding: "8px", borderBottom: "1px solid #334155", color: "#94a3b8", fontWeight: 600 },
  td: { padding: "8px", borderBottom: "1px solid #1e293b", color: "#e2e8f0" },
  empty: { padding: "16px", textAlign: "center", color: "#64748b" },
};
