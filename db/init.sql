CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS servers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text,
  ip text,
  tags jsonb,
  created_at timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS metrics (
  server_id uuid NOT NULL,
  metric text NOT NULL,
  ts timestamptz NOT NULL DEFAULT now(),
  value double precision NOT NULL,
  PRIMARY KEY (server_id, metric, ts)
);

SELECT create_hypertable('metrics', 'ts', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS idx_metrics_server_metric_ts
ON metrics (server_id, metric, ts DESC);

CREATE TABLE IF NOT EXISTS anomalies (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  server_id uuid,
  metric text,
  score double precision,
  window_start timestamptz,
  window_end timestamptz,
  details jsonb,
  created_at timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS alerts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  server_id uuid,
  metric text,
  severity text,
  message text,
  created_at timestamptz DEFAULT now(),
  status text DEFAULT 'open'
);
