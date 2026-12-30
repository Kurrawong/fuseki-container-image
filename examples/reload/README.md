# Reload data automatically

If your data lives in files that change, you can have the server reload them by itself: every night, when the files change, or when another system tells it to.

These examples are a starting point to copy and adapt, not a finished product. They're written for a Linux server.

## How it works

Loading can take a long time, and a server can't use a dataset while it's being loaded. So **load the new data separately, and only switch when it's ready:**

1. **Load** the files into a new, empty volume. The old server keeps answering queries.
2. **Test** the new data by starting a second server on a spare port and asking it a question.
3. **Switch.** Stop the old server and start a new one with the new volume.
4. **Keep the old version** for a while, in case you need to go back.

The server is only offline during step 3, usually for a few seconds. If the load or the test fails, the old server never stops.

Without the safety checks, it's just this:

```sh
# 1. Load the files into a new volume.
docker run --rm -v fuseki-data-2:/fuseki -v /srv/fuseki/files:/rdf:ro \
  ghcr.io/kurrawong/fuseki:6.4.0-0 build

# 2. Stop the old server, but keep it under another name.
docker stop fuseki
docker rename fuseki fuseki-previous

# 3. Start a new server with the new volume.
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -v fuseki-data-2:/fuseki ghcr.io/kurrawong/fuseki:6.4.0-0
```

**[reload.sh](reload.sh)** does the same, and adds the test, going back if something fails, and tidying up. Every step has a comment explaining it.

**Before you use it:**

- **Edits made on the server are lost** at each reload. The files are the only source of the data.
- **You need disk space for three copies:** the new one, the current one and the previous one.
- **You need enough memory for two servers,** or for one server and a load, at the same time.
- **Change the settings at the top,** especially `CHECK`, the question that decides whether the new data is good.

## Choose what starts it

Every option below runs the same script. The examples assume you've copied this folder to `/opt/fuseki-reload`, your files are in `/srv/fuseki/files`, and the user running it can use Docker.

### By hand

Try this first, to make sure it works:

```sh
ADMIN_PASSWORD=your-password /opt/fuseki-reload/reload.sh
```

### On a schedule

Use `cron`, which comes with most Linux servers. Run `crontab -e` and add:

```cron
ADMIN_PASSWORD=your-password

# minute hour day month weekday   command
# This means 03:00 every day. The output goes to a log file, so you can see what happened.
0 3 * * *   /opt/fuseki-reload/reload.sh >> "$HOME/fuseki-reload.log" 2>&1
```

### When the files change

**[reload-if-changed.sh](reload-if-changed.sh)** looks at the files and only reloads if they're different from last time. Have `cron` run it every five minutes:

```cron
ADMIN_PASSWORD=your-password
MEMORY=/home/you/.fuseki-reload

*/5 * * * *   /opt/fuseki-reload/reload-if-changed.sh >> "$HOME/fuseki-reload.log" 2>&1
```

It waits until the files have stopped changing, so new data takes 5 to 10 minutes to start loading. `MEMORY` is a folder where it remembers what it last saw.

### When another system asks (webhook)

A webhook is a web address that another system calls when something happens, such as a new export being ready. **[webhook.py](webhook.py)** waits for that call, then runs the script:

```sh
RELOAD_TOKEN=a-long-secret ADMIN_PASSWORD=your-password python3 /opt/fuseki-reload/webhook.py
```

The other system then sends:

```sh
curl -X POST -H "Authorization: Bearer a-long-secret" http://localhost:9000/reload
```

- **It only accepts calls from the same computer.** To let others in, put it behind a web server with HTTPS.
- **Some services, such as GitHub, sign their requests** instead of sending a token. You'd need to change the check in `webhook.py` to match.
- **To keep it running** after you log out or restart, set it up as a service. With systemd, that's a file like this at `/etc/systemd/system/fuseki-webhook.service`:

```ini
[Unit]
Description=Reload Fuseki when asked
# Wait for Docker, because the script needs it.
After=docker.service
Requires=docker.service

[Service]
ExecStart=/usr/bin/python3 /opt/fuseki-reload/webhook.py
# A private file with the RELOAD_TOKEN=... and ADMIN_PASSWORD=... lines.
EnvironmentFile=/etc/fuseki-webhook.env
# Start it again if it stops.
Restart=always

[Install]
# Start it when the computer starts.
WantedBy=multi-user.target
```

Then run `sudo systemctl enable --now fuseki-webhook`.

### From your build system

If something like GitHub Actions or Jenkins makes your files, you may not need a webhook. Add a last step that copies the files to the server and runs `reload.sh` over SSH.

## Go back to the previous version

The script keeps the last version, stopped, as `fuseki-previous`. To swap back:

```sh
docker rm -f fuseki
docker rename fuseki-previous fuseki
docker start fuseki
```

## If you can't have any time offline

Put a reverse proxy in front of Fuseki. Start the new server on a different port, point the proxy at it, then stop the old one.

## A stricter version

The [systemd example](../systemd/README.md) follows the same steps, with more checks for running unattended: memory and disk limits, recovery after a power cut, and skipping reloads when nothing has changed. It's much longer, so start here first.
