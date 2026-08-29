# PROBLEM_STATEMENT — SIH26073 (§0.4)

**Status: NOT independently verified against sih.gov.in verbatim.** The official portal
(`sih.gov.in`) requires an authenticated team login to view full problem-statement detail pages
and returned `403` to an unauthenticated fetch. The text below is compiled from two independent
third-party mirrors that scrape the official SIH 2026 listing and agree closely with each other
and with the roadmap's own summary. Treat this as high-confidence but not verbatim-official.
**Action item:** log in to the team's sih.gov.in dashboard and paste the verbatim official text
here, replacing this notice, when convenient — see `docs/DECISIONS.md` ADR-0002.

**Sources:**
- https://sih2026-ps-viewer.vercel.app/ps/SIH26073
- https://github.com/vedantchalke36/sih-2026-problem-statements (ps_2026/SIH26073)

---

## SIH26073 — AI/ML-Based Intelligent Anomaly Detection for Automatic Weather Stations (AWS)

**Organization:** Ministry of Earth Sciences (MoES)
**Department:** India Meteorological Department (IMD)
**Category:** Software
**Theme:** Disaster Management
**Submission deadline:** 20 September 2026

### Problem statement

AWS observations often contain anomalies caused by sensor malfunction, communication failures,
calibration drift, and other environmental factors that compromise forecasting accuracy.
Traditional quality-control methods fail to catch complex anomalies in meteorological data
streams that impact forecast accuracy.

Participants must develop an AI/ML-based intelligent anomaly detection system capable of
automatically identifying faulty readings from weather stations using three parameters:

- Temperature (°C)
- Atmospheric Pressure (hPa)
- Relative Humidity (%)

### Core objectives

The system should:
- Detect anomalies in real-time data streams
- Identify sensor faults, spikes, and frozen values (and communication errors)
- Learn normal temporal and seasonal patterns
- Perform multivariate consistency analysis
- Provide explainable AI-based reasoning
- Predict sensor degradation

### Expected deliverables

- Real-time alerts
- Confidence scores
- Root-cause classification
- Visualization dashboard
- Sensor health status
- Optionally, corrected data estimates
- Submission format: fully executable code with example usage and a document (comprehensive
  documentation) explaining various use cases

### Evaluation criteria (weights)

| Criterion | Weight |
|---|---|
| Innovation & Novelty | 25% |
| Detection Accuracy | 20% |
| Real-Time Capability | 15% |
| Explainability | 10% |
| Scalability | 10% |
| Practical Deployability | 10% |
| Visualization / UI | 5% |
| Energy Efficiency | 5% |
