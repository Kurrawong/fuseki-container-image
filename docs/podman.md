# Use Podman instead of Docker

[Podman](https://podman.io/) runs the same images as Docker, but doesn't need a background service or root access. This image works with both.

**In most commands, just replace `docker` with `podman`:**

```sh
podman run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -v fuseki-data:/fuseki \
  ghcr.io/kurrawong/fuseki:6.4.0-0
```

If you'd rather keep typing `docker`, many Linux systems have a `podman-docker` package that makes `docker` run Podman.

These are the differences you may notice when running Podman as a normal user.

## It can't read your files

The server runs as its own user inside the container, so it can only read files that everyone can read. Either allow that with `chmod -R a+rX /path/to/your/files`, or keep them private and tell Podman to treat the server as you:

```sh
podman run --rm --userns=keep-id:uid=1000,gid=1000 \
  -v fuseki-data:/fuseki \
  -v /path/to/your/files:/rdf:ro \
  ghcr.io/kurrawong/fuseki:6.4.0-0 build
```

**If you use `--userns` to load, use it to start the server too.** Otherwise the server can't open the volume. Use a new volume if you change your mind.

**On Fedora, Red Hat and similar systems,** you may also need to add `z` to folders and files you share, such as `/path/to/your/files:/rdf:ro,z`. This changes their security labels so containers can use them. Only use it on folders you made for this, never on a system folder or your whole home folder.

## It doesn't restart by itself

Podman has no background service to start your server when the computer starts. Instead, describe the server in a small file and let systemd run it. Podman calls this [Quadlet](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html).

**1. Download the image** first, so starting the service doesn't time out: `podman pull ghcr.io/kurrawong/fuseki:6.4.0-0`

**2. Create a file** called `~/.config/containers/systemd/fuseki.container`:

```ini
[Unit]
Description=Fuseki server
# Never give up. Normally, systemd stops trying after a few quick failures.
StartLimitIntervalSec=0

[Container]
# These lines do the same as the options in the podman run command.
Image=ghcr.io/kurrawong/fuseki:6.4.0-0
ContainerName=fuseki
PublishPort=127.0.0.1:3030:3030
Volume=fuseki-data:/fuseki
# To set your own password, remove the # and change this.
# Environment=ADMIN_PASSWORD=your-password

# Give Fuseki up to a minute to finish what it's doing before stopping it.
StopTimeout=60

# Regularly check that the server answers. If it gets stuck, stop it, so that
# systemd starts it again. Allow a minute for it to start.
HealthCmd=curl -f http://localhost:3030/$/ping
HealthStartPeriod=60s
HealthOnFailure=kill

[Service]
# If it stops for any reason, wait 10 seconds and start it again.
Restart=always
RestartSec=10
# Java uses this number to say it was asked to stop. It isn't an error.
SuccessExitStatus=143

[Install]
# Start when the computer starts.
WantedBy=default.target
```

**3. Start it.** If you already have a container called `fuseki`, remove it first with `podman rm -f fuseki`. Your data stays in the volume.

```sh
systemctl --user daemon-reload
systemctl --user start fuseki
# Keep it running when you're not signed in.
loginctl enable-linger "$USER"
```

You don't need `systemctl enable`. The `[Install]` part of the file does that.

Use this instead of the [systemd service for Docker](runtime.md#keep-it-running-with-systemd).

## It doesn't check the server's health

Docker regularly checks that this server is answering. Podman ignores the check built into the image, so add your own. The file above has one. With `podman run`, add:

```sh
--health-cmd 'curl -f http://localhost:3030/$/ping'
```

## Automatic reloads

The [reload script](../examples/reload/README.md) works with Podman if you have the `podman-docker` package. Run it as the same user as the server.

**Don't use it with the Quadlet file above.** That file always starts the server with the volume it names. Instead, [load your new files](loader.md) into a new volume, change the `Volume` line, then run:

```sh
systemctl --user daemon-reload
systemctl --user restart fuseki
```

## What we've tested

We tested starting the server, loading files, health checks and the reload script with Podman 6.2 as a normal user. We haven't tested the Quadlet service on a real server, the `z` option, running the reload script from a systemd timer, or our Docker Compose example.
