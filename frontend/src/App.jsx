import { useState, useEffect } from "react";
import "./App.css";

const API_BASE = "http://127.0.0.1:8000";

export default function App() {
  const [prompt, setPrompt] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [stats, setStats] = useState(null);

  const fetchTelemetry = async () => {
    try {
      const res = await fetch(`${API_BASE}/telemetry`);
      if (res.ok) setStats(await res.json());
    } catch {
      // Backend might be restarting
    }
  };

  useEffect(() => {
    fetchTelemetry();
    const id = setInterval(fetchTelemetry, 5000);
    return () => clearInterval(id);
  }, []);

  const handleAsk = async (e) => {
    e.preventDefault();
    if (!prompt.trim()) return;
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt }),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Request failed");
      }
      const data = await res.json();
      setResult(data);
      fetchTelemetry();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const t = stats?.telemetry;

  return (
    <div className="container">
      <header className="header">
        <h1>AEGIS <span>Engine</span></h1>
        <p>Hybrid Local-and-Cloud AI Inference Router</p>
      </header>

      <section className="stats-grid">
        <div className="stat-card">
          <span className="stat-label">Total Requests</span>
          <span className="stat-value">{t?.total_requests ?? 0}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Cache Hits</span>
          <span className="stat-value accent">{t?.cache_hits ?? 0}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Local Calls</span>
          <span className="stat-value">{t?.local_calls ?? 0}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Cloud Calls</span>
          <span className="stat-value">{t?.cloud_calls ?? 0}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Airlock Blocks</span>
          <span className="stat-value warn">{t?.airlock_blocks ?? 0}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Avg Latency</span>
          <span className="stat-value">{t?.avg_latency_ms ?? 0} ms</span>
        </div>
      </section>

      <form onSubmit={handleAsk} className="prompt-form">
        <textarea
          rows="4"
          placeholder="Ask Aegis anything... (Try a simple question, a repeat question, or include 'password=12345' to test the Privacy Airlock)"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
        />
        <button type="submit" disabled={loading}>
          {loading ? "Routing..." : "Send to Aegis"}
        </button>
      </form>

      {error && <div className="error-box">{error}</div>}

      {result && (
        <section className="result-card">
          <div className="badges">
            <span className={`badge ${result.route}`}>
              Route: {result.route.toUpperCase()} ({result.model})
            </span>
            <span className={`badge ${result.cache_hit ? "hit" : "miss"}`}>
              {result.cache_hit ? "CACHE HIT" : "CACHE MISS"}
            </span>
            {result.is_sensitive && (
              <span className="badge airlock">
                AIRLOCK: {result.flags.join(", ")}
              </span>
            )}
            <span className="badge neutral">
              Complexity: {result.complexity_score}
            </span>
            <span className="badge neutral">{result.latency_ms} ms</span>
          </div>
          <pre className="answer">{result.answer}</pre>
        </section>
      )}
    </div>
  );
}
