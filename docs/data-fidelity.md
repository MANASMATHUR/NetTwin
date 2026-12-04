# Synthetic Data Fidelity & Limitations

1. **Schema Fidelity:** Standard RAN/backhaul KPIs (`traffic_mbps`, `throughput_mbps`, `prb_utilization`, `latency_ms`, `packet_loss_pct`, `sinr_db`, `cqi`).
2. **Statistical Fidelity:** Seeded diurnal + weekday/weekend + regional profile curves (`urban_commercial`, `tech_campus`, `residential`, `industrial`) with Gaussian noise.
3. **Physical Approximation:** Simplified queuing delay, tail-drop packet loss, and 1-tick upstream-to-downstream fault propagation.
4. **Explicit Limitations:** Does **not** model 3GPP RF ray-tracing, weather attenuation, or packet-level `ns-3`/`Simu5G` dynamics.
