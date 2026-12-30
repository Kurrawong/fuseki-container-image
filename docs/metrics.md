# Metrics

Fuseki keeps numbers about how it's running: how many requests it gets, how many fail, and how much memory it uses. You can watch them on a chart, or get an alert when something's wrong.

They're always on, at `/$/metrics`. To see them:

```sh
curl -u admin:admin 'http://localhost:3030/$/metrics'
```

It's a plain list, meant for a monitoring tool rather than for reading. These examples use two free tools: [Prometheus](https://prometheus.io/), which collects the numbers, and [Grafana](https://grafana.com/oss/grafana/), which draws charts from them.

## Try it

This starts Fuseki, Prometheus and Grafana together. If you already have a container called `fuseki` running, stop it first with `docker stop fuseki`.

**1. Start everything,** from the [examples/metrics](../examples/metrics/) folder:

```sh
docker compose up -d
```

**2. Give it something to measure.** Open Fuseki at <http://localhost:3030>, sign in as `admin` with password `admin`, create a dataset and run a few queries.

**3. See the charts.** Open Grafana at <http://localhost:3000>, sign in as `admin` with password `admin`, then go to **Dashboards** and choose **Fuseki**. New numbers take up to a minute to show. Grafana puts a small blue mark on the request charts, because of how Fuseki names those numbers. You can ignore it.

To stop, run `docker compose down`.

| File | What it does |
| --- | --- |
| [compose.yaml](../examples/metrics/compose.yaml) | Starts all three |
| [shiro.ini](../examples/metrics/shiro.ini) | Adds a user that can only read metrics |
| [prometheus.yml](../examples/metrics/prometheus.yml) | Tells Prometheus where to collect from, and how often |
| [alerts.yml](../examples/metrics/alerts.yml) | Says which problems to alert you about |
| [dashboard.json](../examples/metrics/dashboard.json) | The charts. You can also import this into your own Grafana. |

## Use your own Prometheus

**1. Add a user for monitoring,** so Prometheus doesn't need the admin password. Add these lines to your [Shiro file](runtime.md#shiro-files), and restart the server. Put the `[urls]` line above the one for `/**`:

```ini
[users]
metrics = change-this-password, monitor

[roles]
monitor = read-metrics

[urls]
/$/metrics = authcBasic, perms[read-metrics]
```

**2. Tell Prometheus about it,** in `prometheus.yml`:

```yaml
scrape_configs:
  - job_name: fuseki
    metrics_path: /$/metrics
    static_configs:
      - targets: ["your-server:3030"]
    basic_auth:
      username: metrics
      password: change-this-password
```

If your server uses HTTPS, add `scheme: https`.

## What to watch

| Number | What it tells you |
| --- | --- |
| `up` | 1 if Prometheus can reach the server, 0 if it can't. Prometheus adds this itself. |
| `fuseki_requests` | Requests since the server started, for each dataset and type, such as `query` or `update`. |
| `fuseki_requests_bad` | The ones that failed, such as mistakes in queries and queries that took too long. |
| `jvm_memory_used_after_last_gc_bytes` | Memory that's really needed. If it stays near `jvm_memory_max_bytes`, [give the server more](runtime.md#docker-settings). |
| `process_cpu_usage` | How busy the processor is with Fuseki, from 0 to 1. |
| `disk_free_bytes` | Free space on the disk Docker uses. |

Request counts go back to 0 when the server restarts. Ask Prometheus for the rate instead of the total. For example, this gives queries per minute for each dataset:

```promql
sum by (dataset) (rate(fuseki_requests{operation="query"}[5m])) * 60
```

## What it can't tell you

- **How long queries take.** The server's log shows the time for each one: `docker logs fuseki`.
- **Wrong passwords,** and anyone refused by your Shiro file. They're stopped before they're counted.
- **Space on a separate data disk.** If `/fuseki` is on a different disk, watch that disk with another tool, such as Prometheus's [Node Exporter](https://github.com/prometheus/node_exporter).
- **How much data you have,** or [when it was loaded](loader.md#see-what-was-loaded).

## Get alerts

The example checks for four problems: the server is down, many requests are failing, memory is low, or the disk is nearly full. You can see them at <http://localhost:9090/alerts>.

**Prometheus only shows alerts. It doesn't send them.** To get an email or a chat message, add [Alertmanager](https://prometheus.io/docs/alerting/latest/alertmanager/), or set up alerts in Grafana.

## Before you use this for real

- Change the monitoring password in both files, and the `admin` passwords for Fuseki and Grafana.
- Don't let the public reach the metrics. They show your dataset names.
