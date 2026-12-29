import React, { useCallback, useEffect, useState } from "react";
import ControlBar from "./components/ControlBar";
import LatencyBars from "./components/LatencyBars";
import AuditPanel from "./components/AuditPanel";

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

  const refreshObservability = useCallback(async () => {
    try {
      const hUrl = `${API_BASE}/history?limit=50${routeFilter ? `&route=${routeFilter}` : ""}`;
      const [hRes, tRes, histRes, redRes] = await Promise.all([
        fetch(`${API_BASE}/health`),
        fetch(`${API_BASE}/telemetry`),
        fetch(hUrl),
        fetch(`${API_BASE}/audit/redactions?limit=50`),
      ]);
      if (hRes.ok) setHealth(await hRes.json());
      if (tRes.ok) setStats(await tRes.json());
      if (histRes.ok) setHistory((await histRes.json()).items || []);
      if (redRes.ok) setRedactions((await redRes.json()).items || []);
    } catch {
      // Backend may be restarting
    }
  }, [routeFilter]);

  useEffect(() => {
    refreshObservability();
  }, [refreshObservability]);

  const handleSend = async () => {
    const trimmed = prompt.trim();
    if (!trimmed || loading) return;

    setLoading(true);
    setError("");
    setStreamText("");

    try {
      if (streaming) {
        const res = await fetch(`${API_BASE}/ask/stream`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Aegis-Key": apiKey,
          },
          body: JSON.stringify({ prompt: trimmed, alias }),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          throw new Error(errData?.detail?.reason || errData?.detail || `HTTP ${res.status}`);
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let assembled = "";
        let finalMeta = null;

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const chunks = buffer.split("\n\n");
          buffer = chunks.pop() || "";

          for (const chunk of chunks) {
            const eventLine = chunk.split("\n").find((l) => l.startsWith("event: "));
            const dataLine = chunk.split("\n").find((l) => l.startsWith("data: "));
            if (!eventLine || !dataLine) continue;
            const eventType = eventLine.slice(7).trim();
            const payload = JSON.parse(dataLine.slice(6));

            if (eventType === "token") {
              assembled += payload.text;
              setStreamText(assembled);
            } else if (eventType === "done") {
              finalMeta = payload;
            } else if (eventType === "error") {
              throw new Error(payload.message || "Stream error");
            }
          }
        }

        setResult({
          response: assembled,
          route: finalMeta?.route || "local",
          model: finalMeta?.model || "qwen2.5:3b",
          route_reason: finalMeta?.route_reason || "Streamed response",
          cache_tier: finalMeta?.cache_tier || "MISS",
          complexity_score: finalMeta?.complexity_score ?? 0,
          timings: finalMeta?.timings || null,
          cost: finalMeta?.cost || null,
          flags: [],
        });
      } else {
        const res = await fetch(`${API_BASE}/ask`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Aegis-Key": apiKey,
          },
          body: JSON.stringify({ prompt: trimmed, alias }),
        });

        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(data?.detail?.reason || data?.detail || `HTTP ${res.status}`);
        }
        setResult(data);
      }
      await refreshObservability();
    } catch (err) {
      setError(err.message || "Request failed");
    } finally {
      setLoading(false);
    }
  };

  const statCards = [
    { label: "Total Requests", value: stats.total_requests, color: "#f8fafc" },
    { label: "Cache Hits", value: stats.cache_hits, color: "#22c55e" },
    { label: "Local Calls", value: stats.local_calls, color: "#38bdf8" },
    { label: "Cloud Calls", value: stats.cloud_calls, color: "#a78bfa" },
    { label: "Airlock Blocks", value: stats.airlock_blocks, color: "#fb923c" },
    { label: "Avg Latency", value: `${Number(stats.avg_latency_ms || 0).toFixed(1)} ms`, color: "#facc15" },
    { label: "p50 / p95", value: `${Number(stats.p50_ms || 0).toFixed(0)} / ${Number(stats.p95_ms || 0).toFixed(0)} ms`, color: "#e2e8f0" },
    { label: "Cost Saved", value: `$${Number(stats.saved_usd || 0).toFixed(5)}`, color: "#4ade80" },
  ];

  const activeAnswer = streaming && loading ? streamText : result?.response;

  return (
    <div style={styles.page}>
      <div style={styles.container}>
        <header style={styles.header}>
          <h1 style={styles.title}>
            AEGIS <span style={{ color: "#38bdf8" }}>Engine</span>
          </h1>
          <p style={styles.subtitle}>Hybrid Local-and-Cloud AI Inference Router &amp; Security Control Plane</p>
        </header>

        <div style={styles.grid}>
          {statCards.map((c) => (
            <div key={c.label} style={styles.statCard}>
              <div style={styles.statLabel}>{c.label}</div>
              <div style={{ ...styles.statValue, color: c.color }}>{c.value}</div>
            </div>
          ))}
        </div>

        <ControlBar
          apiKey={apiKey}
          setApiKey={setApiKey}
          alias={alias}
          setAlias={setAlias}
          streaming={streaming}
          setStreaming={setStreaming}
          health={health}
          onRefresh={refreshObservability}
        />

        <div style={styles.composer}>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Ask Aegis anything (try a secret or email to test the C++ Airlock)..."
            rows={4}
            style={styles.textarea}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) handleSend();
            }}
          />
          <div style={styles.actions}>
            <span style={styles.hint}>Ctrl + Enter to send</span>
            <button onClick={handleSend} disabled={loading} style={styles.sendBtn}>
              {loading ? "Routing..." : streaming ? "Stream to Aegis" : "Send to Aegis"}
            </button>
          </div>
        </div>

        {error && <div style={styles.errorBox}>{error}</div>}

        {(activeAnswer || result) && (
          <div style={styles.responseCard}>
            <div style={styles.metaRow}>
              <span style={styles.pill}>
                Route: {(result?.route || "STREAM").toUpperCase()} ({result?.model || "qwen2.5:3b"})
              </span>
              <span style={{ ...styles.pill, background: result?.cache_tier && result.cache_tier !== "MISS" ? "#14532d" : "#1e293b" }}>
                CACHE: {result?.cache_tier || "MISS"}
              </span>
              <span style={styles.pill}>
                Complexity: {result?.complexity_score ?? 0}/10
              </span>
              {result?.timings?.total_ms != null && (
                <span style={styles.pill}>
                  {Number(result.timings.total_ms).toFixed(2)} ms
                </span>
              )}
              {result?.cost?.saved_usd != null && (
                <span style={{ ...styles.pill, color: "#4ade80" }}>
                  Saved: ${Number(result.cost.saved_usd).toFixed(6)}
                </span>
              )}
            </div>

            {result?.route_reason && (
              <div style={styles.reason}>{result.route_reason}</div>
            )}

            <div style={styles.answerText}>{activeAnswer}</div>

            <LatencyBars timings={result?.timings} />
          </div>
        )}

        <AuditPanel
          history={history}
          redactions={redactions}
          onRefresh={refreshObservability}
          routeFilter={routeFilter}
          setRouteFilter={setRouteFilter}
        />
      </div>
    </div>
  );
}

const styles = {
  page: {
    minHeight: "100vh",
    background: "#020617",
    color: "#f8fafc",
    fontFamily: "system-ui, -apple-system, sans-serif",
    padding: "24px 16px 48px",
  },
  container: { maxWidth: "980px", margin: "0 auto" },
  header: { textAlign: "center", marginBottom: "20px" },
  title: { margin: 0, fontSize: "34px", fontWeight: 800, letterSpacing: "-0.02em" },
  subtitle: { margin: "6px 0 0", color: "#94a3b8", fontSize: "14px" },
  grid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
    gap: "10px",
    marginBottom: "16px",
  },
  statCard: {
    background: "#0f172a",
    border: "1px solid #1e293b",
    borderRadius: "10px",
    padding: "12px 14px",
    textAlign: "center",
  },
  statLabel: { fontSize: "11px", color: "#94a3b8", textTransform: "uppercase", letterSpacing: "0.05em" },
  statValue: { fontSize: "20px", fontWeight: 700, marginTop: "4px" },
  composer: {
    background: "#0f172a",
    border: "1px solid #1e293b",
    borderRadius: "10px",
    padding: "12px",
  },
  textarea: {
    width: "100%",
    boxSizing: "border-box",
    background: "#020617",
    color: "#f8fafc",
    border: "1px solid #334155",
    borderRadius: "8px",
    padding: "10px 12px",
    fontSize: "14px",
    resize: "vertical",
    outline: "none",
  },
  actions: { display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: "10px" },
  hint: { fontSize: "12px", color: "#64748b" },
  sendBtn: {
    background: "#38bdf8",
    color: "#020617",
    border: "none",
    borderRadius: "8px",
    padding: "8px 18px",
    fontSize: "13px",
    fontWeight: 700,
    cursor: "pointer",
  },
  errorBox: {
    marginTop: "12px",
    padding: "10px 14px",
    borderRadius: "8px",
    background: "#450a0a",
    border: "1px solid #991b1b",
    color: "#fecaca",
    fontSize: "13px",
  },
  responseCard: {
    marginTop: "16px",
    background: "#0f172a",
    border: "1px solid #1e293b",
    borderRadius: "10px",
    padding: "14px 16px",
  },
  metaRow: { display: "flex", flexWrap: "wrap", gap: "8px", marginBottom: "8px" },
  pill: {
    fontSize: "11px",
    fontWeight: 600,
    padding: "4px 8px",
    borderRadius: "6px",
    background: "#1e293b",
    border: "1px solid #334155",
    color: "#e2e8f0",
  },
  reason: { fontSize: "12px", color: "#94a3b8", marginBottom: "10px" },
  answerText: { whiteSpace: "pre-wrap", lineHeight: 1.55, fontSize: "14px", color: "#f1f5f9" },
};

