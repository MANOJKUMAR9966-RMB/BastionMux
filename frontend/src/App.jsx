import React, { useCallback, useEffect, useState } from "react";
import ControlBar from "./components/ControlBar";
import AnalyticsChart from "./components/AnalyticsChart";

const API_BASE = "http://127.0.0.1:8000";

export default function App() {
  const [prompt, setPrompt] = useState("");
  const [apiKey, setApiKey] = useState("dev-student-key");
  const [alias, setAlias] = useState("aegis/auto");
  const [streaming, setStreaming] = useState(false);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [streamText, setStreamText] = useState("");

  const [health, setHealth] = useState(null);
  const [stats, setStats] = useState({
    total_requests: 0,
    cache_hits: 0,
    local_calls: 0,
    cloud_calls: 0,
    airlock_blocks: 0,
    avg_latency_ms: 0,
    p50_ms: 0,
    p95_ms: 0,
    saved_usd: 0,
  });
  const [history, setHistory] = useState([]);
  const [redactions, setRedactions] = useState([]);
  const [routeFilter, setRouteFilter] = useState("");
  const [activeTab, setActiveTab] = useState("spans");

  const refreshObservability = useCallback(async () => {
    try {
      const hUrl = `${API_BASE}/history?limit=50${routeFilter ? `&route=${routeFilter}` : ""}`;
      const [hRes, tRes, histRes, redRes] = await Promise.all([
        fetch(`${API_BASE}/health`),
        fetch(`${API_BASE}/telemetry`),
        fetch(hUrl),
        fetch(`${API_BASE}/redactions?limit=50`),
      ]);
      if (hRes.ok) setHealth(await hRes.json());
      if (tRes.ok) {
        const t = await tRes.json();
        setStats((prev) => ({ ...prev, ...t }));
      }
      if (histRes.ok) {
        const data = await histRes.json();
        setHistory(Array.isArray(data) ? data : data.items || data.history || []);
      }
      if (redRes.ok) {
        const r = await redRes.json();
        setRedactions(Array.isArray(r) ? r : r.items || r.redactions || []);
      }
    } catch {
      // backend might be restarting
    }
  }, [routeFilter]);

  useEffect(() => {
    refreshObservability();
    const id = setInterval(refreshObservability, 5000);
    return () => clearInterval(id);
  }, [refreshObservability]);

  const handleSend = async () => {
    if (!prompt.trim() || loading) return;
    setLoading(true);
    setError("");
    setResult(null);
    setStreamText("");

    try {
      const endpoint = streaming ? "/ask/stream" : "/ask";
      const res = await fetch(`${API_BASE}${endpoint}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": apiKey,
        },
        body: JSON.stringify({ prompt, model: alias, alias }),
      });

      if (!res.ok) {
        const errText = await res.text();
        setError(`HTTP ${res.status}: ${errText}`);
        return;
      }

      if (streaming && res.body) {
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let acc = "";
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          acc += decoder.decode(value, { stream: true });
          setStreamText(acc);
        }
      } else {
        const data = await res.json();
        setResult(data);
      }
      await refreshObservability();
    } catch (e) {
      setError(e.message || "Request failed");
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.ctrlKey && e.key === "Enter") {
      e.preventDefault();
      handleSend();
    }
  };

  const hitRate =
    stats.total_requests > 0
      ? ((stats.cache_hits / stats.total_requests) * 100).toFixed(1)
      : "0.0";

  const localPct =
    stats.total_requests > 0
      ? ((stats.local_calls / stats.total_requests) * 100).toFixed(1)
      : "0.0";

  const routeBadgeClass = (route = "") => {
    const r = String(route).toLowerCase();
    if (r.includes("cache")) return "badge-route badge-cache";
    if (r.includes("local")) return "badge-route badge-local";
    if (r.includes("block") || r.includes("airlock")) return "badge-route badge-blocked";
    return "badge-route badge-cloud";
  };

  return (
    <div className="aegis-shell">
      <ControlBar health={health} onRefresh={refreshObservability} />

      {/* 8 KPI Cards (4x2 Architectural Grid) */}
      <section className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Total Requests</div>
          <div className="kpi-value-row">
            <span className="kpi-value">{stats.total_requests}</span>
          </div>
          <div className="kpi-sub">All routed &amp; cached spans</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Cache Hits</div>
          <div className="kpi-value-row">
            <span className="kpi-value">{stats.cache_hits}</span>
            <span className="kpi-badge">{hitRate}% rate</span>
          </div>
          <div className="kpi-sub">
            {stats.local_calls} local · {stats.cloud_calls} cloud
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Local Calls</div>
          <div className="kpi-value-row">
            <span className="kpi-value">{stats.local_calls}</span>
          </div>
          <div className="kpi-sub">{localPct}% of total volume</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Cloud Calls</div>
          <div className="kpi-value-row">
            <span className={`kpi-value ${stats.cloud_calls === 0 ? "muted" : ""}`}>
              {stats.cloud_calls}
            </span>
          </div>
          <div className="kpi-sub">
            {stats.cloud_calls === 0 ? "0% upstream cloud load" : "Escalated via router"}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Airlock Blocks</div>
          <div className="kpi-value-row">
            <span className={`kpi-value ${stats.airlock_blocks > 0 ? "vermilion" : ""}`}>
              {stats.airlock_blocks}
            </span>
          </div>
          <div className="kpi-sub">Sensitive leaks prevented</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Avg Latency</div>
          <div className="kpi-value-row">
            <span className="kpi-value">
              {Number(stats.avg_latency_ms || 0).toFixed(1)} ms
            </span>
          </div>
          <div className="kpi-sub">C++ Daemon IPC: ~0.11 ms</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">P50 / P95</div>
          <div className="kpi-value-row">
            <span className="kpi-value">
              {Math.round(stats.p50_ms || 0)} / {Math.round(stats.p95_ms || 0)} ms
            </span>
          </div>
          <div className="kpi-sub">Median vs. tail latency</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Cost Saved</div>
          <div className="kpi-value-row">
            <span className="kpi-value">${Number(stats.saved_usd || 0).toFixed(5)}</span>
            <span className="kpi-badge">+100% avoided</span>
          </div>
          <div className="kpi-sub">Estimated cloud spend saved</div>
        </div>
      </section>

      {/* Split Row: Composer + Live Traffic & Latency Graph */}
      <section className="mid-grid">
        <div className="panel">
          <div className="panel-header">
            <span className="panel-title">AI Command Center / Composer</span>
            <span className="hint">{loading ? "Routing..." : "Ready"}</span>
          </div>
          <div className="panel-body">
            <div className="controls-row">
              <div className="field">
                <label>Virtual Key</label>
                <select
                  className="select-input"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                >
                  <option value="dev-student-key">dev-student (all aliases, cloud allowed)</option>
                  <option value="rate-test-tenant">rate-test-tenant</option>
                  <option value="local-only-key">local-only-key</option>
                </select>
              </div>

              <div className="field">
                <label>Model Alias</label>
                <select
                  className="select-input"
                  value={alias}
                  onChange={(e) => setAlias(e.target.value)}
                >
                  <option value="aegis/auto">aegis/auto</option>
                  <option value="aegis/local">aegis/local</option>
                  <option value="aegis/cloud">aegis/cloud</option>
                </select>
              </div>

              <div className="field">
                <label>Mode</label>
                <select
                  className="select-input"
                  value={streaming ? "stream" : "standard"}
                  onChange={(e) => setStreaming(e.target.value === "stream")}
                >
                  <option value="standard">Standard /ask</option>
                  <option value="stream">Stream /ask/stream</option>
                </select>
              </div>
            </div>

            <textarea
              className="prompt-textarea"
              placeholder="Ask Aegis anything (try a secret or email to test the C++ Airlock)..."
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={handleKeyDown}
            />

            <div className="composer-footer">
              <span className="hint">Ctrl + Enter to send</span>
              <button
                type="button"
                className="btn-primary"
                onClick={handleSend}
                disabled={loading || !prompt.trim()}
              >
                {loading ? "Sending..." : "Send to Aegis →"}
              </button>
            </div>

            {error && (
              <div style={{ marginTop: 10, fontSize: 12, color: "var(--vermilion)" }}>
                {error}
              </div>
            )}

            {(result || streamText) && (
              <div
                className="mono"
                style={{
                  marginTop: 12,
                  padding: "10px 12px",
                  borderRadius: 8,
                  border: "1px solid var(--border)",
                  background: "var(--surface-subtle)",
                  fontSize: 11.5,
                  maxHeight: 140,
                  overflowY: "auto",
                  whiteSpace: "pre-wrap",
                }}
              >
                {streamText || result?.response || result?.answer || JSON.stringify(result, null, 2)}
              </div>
            )}
          </div>
        </div>

        <AnalyticsChart spans={history} />
      </section>

      {/* Telemetry Table */}
      <section className="panel">
        <div className="table-toolbar">
          <div className="tabs">
            <button
              type="button"
              className={`tab-btn ${activeTab === "spans" ? "active" : ""}`}
              onClick={() => setActiveTab("spans")}
            >
              Request Spans ({stats.total_requests || history.length})
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "redactions" ? "active" : ""}`}
              onClick={() => setActiveTab("redactions")}
            >
              Redaction Audit ({stats.airlock_blocks || redactions.length})
            </button>
          </div>

          <div className="table-actions">
            {activeTab === "spans" && (
              <select
                className="select-input"
                style={{ height: 30 }}
                value={routeFilter}
                onChange={(e) => setRouteFilter(e.target.value)}
              >
                <option value="">All Routes</option>
                <option value="cache">cache</option>
                <option value="local">local</option>
                <option value="cloud">cloud</option>
              </select>
            )}
            <button type="button" className="btn-secondary" onClick={refreshObservability}>
              Refresh
            </button>
          </div>
        </div>

        <div className="table-wrap">
          {activeTab === "spans" ? (
            <table className="telemetry">
              <thead>
                <tr>
                  <th>Trace ID</th>
                  <th>Tenant</th>
                  <th>Route</th>
                  <th>Cache</th>
                  <th>Total ms</th>
                  <th>Saved USD</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {history.length === 0 ? (
                  <tr>
                    <td colSpan={7} style={{ color: "var(--ink-muted)" }}>
                      No request spans yet. Send a prompt above to populate live telemetry.
                    </td>
                  </tr>
                ) : (
                  history.map((row, i) => (
                    <tr key={row.trace_id || i}>
                      <td className="mono">{row.trace_id || "-"}</td>
                      <td>{row.tenant || row.tenant_id || "dev-student"}</td>
                      <td>
                        <span className={routeBadgeClass(row.route)}>
                          {row.route || "unknown"}
                        </span>
                      </td>
                      <td>{row.cache_tier || row.cache || "-"}</td>
                      <td className="mono">
                        {Number(row.total_ms ?? row.latency_ms ?? 0).toFixed(1)} ms
                      </td>
                      <td className="mono">${Number(row.saved_usd || 0).toFixed(5)}</td>
                      <td style={{ color: "var(--ink-secondary)" }}>{row.reason || "-"}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          ) : (
            <table className="telemetry">
              <thead>
                <tr>
                  <th>Trace ID</th>
                  <th>Tenant</th>
                  <th>Rule / Finding</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {redactions.length === 0 ? (
                  <tr>
                    <td colSpan={4} style={{ color: "var(--ink-muted)" }}>
                      No redactions recorded yet. Try sending a prompt containing an email or API key.
                    </td>
                  </tr>
                ) : (
                  redactions.map((row, i) => (
                    <tr key={row.trace_id || i}>
                      <td className="mono">{row.trace_id || "-"}</td>
                      <td>{row.tenant || row.tenant_id || "dev-student"}</td>
                      <td>{row.reason || row.rule || row.finding || "sensitive_data"}</td>
                      <td>
                        <span className="badge-route badge-blocked">
                          {row.action || "REDACTED"}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          )}
        </div>
      </section>
    </div>
  );
}
