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
sudo ADMIN_PASSWORD=your-password /opt/fuseki-reload/reload.sh
```

### On a schedule

Use a systemd timer. It needs two files: one says what to run, and the other says when.

**1. What to run:** `/etc/systemd/system/fuseki-reload.service`

```ini
[Unit]
Description=Reload the data in Fuseki
# The script needs Docker.
Wants=docker.service
After=docker.service

[Service]
# This runs once and finishes, unlike a server that stays on.
Type=oneshot
ExecStart=/opt/fuseki-reload/reload.sh
# A private file with your settings, one on each line, such as ADMIN_PASSWORD=...
EnvironmentFile=/etc/fuseki-reload.env
```

**2. When to run it:** `/etc/systemd/system/fuseki-reload.timer`

```ini
[Unit]
Description=Reload the data in Fuseki every night

[Timer]
# Every day at 03:00. For Sundays only, use: Sun *-*-* 03:00:00
OnCalendar=*-*-* 03:00:00
# If the computer was off at 03:00, run it when it's next on.
Persistent=true

[Install]
# Start the timer when the computer starts.
WantedBy=timers.target
```

**3. Add your password** to `/etc/fuseki-reload.env`, as `ADMIN_PASSWORD=your-password`. Then make the file private and turn the timer on:

```sh
sudo chmod 600 /etc/fuseki-reload.env
sudo systemctl daemon-reload
sudo systemctl enable --now fuseki-reload.timer
```

| To… | Run |
| --- | --- |
| See when it runs next | `systemctl list-timers fuseki-reload.timer` |
| Reload now | `sudo systemctl start fuseki-reload` |
| See what happened | `journalctl -u fuseki-reload` |

### When the files change

**[reload-if-changed.sh](reload-if-changed.sh)** looks at the files and only reloads if they're different from last time. Set it up like the schedule above, with two changes.

In `fuseki-reload.service`, run this script instead:

```ini
ExecStart=/opt/fuseki-reload/reload-if-changed.sh
```

In `fuseki-reload.timer`, replace the `[Timer]` part, so it looks every five minutes:

```ini
[Timer]
# Look for the first time 5 minutes after the computer starts...
OnBootSec=5min
# ...then 5 minutes after each look or reload finishes.
OnUnitInactiveSec=5min
```

It waits until the files have stopped changing, so new data takes 5 to 10 minutes to start loading.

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
# The script needs Docker.
Wants=docker.service
After=docker.service

[Service]
ExecStart=/usr/bin/python3 /opt/fuseki-reload/webhook.py
# A private file with the RELOAD_TOKEN=... and ADMIN_PASSWORD=... lines.
EnvironmentFile=/etc/fuseki-reload.env
# Start it again if it stops.
Restart=always

[Install]
# Start it when the computer starts.
WantedBy=multi-user.target
```

Then run `sudo systemctl daemon-reload` and `sudo systemctl enable --now fuseki-webhook`.

### From your build system

If something like GitHub Actions or Jenkins makes your files, you may not need a webhook. Add a last step that copies the files to the server and runs `reload.sh` over SSH.

## Go back to the previous version

The script keeps the last version, stopped, as `fuseki-previous`. To swap back:

```sh
docker rm -f fuseki
docker rename fuseki-previous fuseki
docker start fuseki
```

The next reload deletes the version you removed, so your disk doesn't fill up with old copies.

If you [run Fuseki with systemd](../../docs/runtime.md#keep-it-running-with-systemd), leave the service on. It looks after whichever container is called `fuseki`, so it works with reloads and with going back.

## If you can't have any time offline

Put a reverse proxy in front of Fuseki. Start the new server on a different port, point the proxy at it, then stop the old one.
