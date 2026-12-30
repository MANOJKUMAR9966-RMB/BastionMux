import React from "react";

export default function ControlBar({ health, onRefresh }) {
  const isFailure = Boolean(health?.simulate_cloud_failure);
  const rawCircuit = health?.circuit_state ?? health?.circuit;
  const circuit =
    typeof rawCircuit === "string"
      ? rawCircuit
      : rawCircuit?.state || (isFailure ? "OPEN" : "CLOSED");

  const toggleCloudFailure = async () => {
    const next = !isFailure;
    try {
      await fetch(`http://127.0.0.1:8000/admin/simulate-cloud-failure?enabled=${next}`, {
        method: "POST",
      });
      if (onRefresh) onRefresh();
    } catch {
      // ignore network error
    }
  };

  return (
    <header className="topbar">
      <div className="brand-group">
        <div className="brand-mark">A</div>
        <div>
          <div className="brand-title">
            AEGIS Engine
          </div>
        </div>
        <div className="brand-divider" />
        <span className="brand-subtitle">
          Hybrid Local-and-Cloud AI Inference Router &amp; Security Control Plane
        </span>
      </div>

      <div className="status-group">
        <span className="pill pill-pine">
          <span className="dot" />
          Airlock: C++ Native
        </span>
        <span className={`pill ${circuit === "OPEN" ? "pill-circuit-open" : "pill-circuit"}`}>
          <span className="dot" />
          Circuit: {String(circuit)}
        </span>
        <button
          type="button"
          className={`btn-failure ${isFailure ? "active" : ""}`}
          onClick={toggleCloudFailure}
          title="Trip the circuit breaker to test live local failover"
        >
          <span className="dot" style={{ color: isFailure ? "#FFFFFF" : "#E6482E" }} />
          {isFailure ? "Cloud Failure: ON" : "Simulate Cloud Failure"}
        </button>
      </div>
    </header>
  );
}

