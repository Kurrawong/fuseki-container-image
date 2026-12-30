# Choose who can access your server

By default, only the admin can use the server. If that's what you want, [keep the default](../../docs/runtime.md) and skip this guide.

If other people need access, pick the example closest to your situation:

| Example | Who can read | Who can change data | Who can manage the server |
|---|---|---|---|
| [**Team**](team/README.md): a private shared notebook | Team members | Team members | Admin only |
| [**Catalogue**](catalogue/README.md): public data loaded from files | **Anyone**, no password | Nobody, over the web | Admin only |
| [**Editorial**](editorial/README.md): a few people publish, others read | Readers and writers | Writers | Admin only |

Each example has two files:

- `site.ttl` says what the server **can do**, such as answer queries or accept changes.
- `shiro.ini` says **who** is allowed to do it.

Names like `team` and `catalogue` are only examples. First you'll run one as it is, to see how it works. Then you'll [use it for your own data](#4-use-it-for-your-own-data).

You'll run your chosen example on your own machine and check that it allows the right things **and blocks the rest**.

## 1. Make the accounts

You need Linux, Bash, Docker, curl and OpenSSL. Work in this folder (`examples/access/`) and use **one terminal** for all the steps.

Change the first line to the example you chose. The script then makes a private copy of the rules and adds accounts with random passwords.

```bash
SITE=team                      # team | catalogue | editorial
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}  # or your local build
umask 077
PRIVATE=$(mktemp -d)           # outside the checkout
POLICY=$PRIVATE/shiro.ini
cp "$SITE/shiro.ini" "$POLICY"
accounts=(admin)
case $SITE in team) accounts+=(member);; editorial) accounts+=(reader writer);; esac
for role in "${accounts[@]}"; do
  pass=$(openssl rand -hex 24)
  printf '%s = %s, %s\n' "$role" "$pass" "$role" >> "$POLICY"  # final [users] section
  printf 'machine 127.0.0.1 login %s password %s\n' "$role" "$pass" > "$PRIVATE/$role.netrc"
done
unset pass
chmod 600 "$POLICY"
if [[ $(id -u) != 1000 ]]; then sudo chown 1000:1000 "$POLICY"; fi
as() { local user=$1; shift; curl -sS --netrc-file "$PRIVATE/$user.netrc" "$@"; }
```

It also creates a shortcut called `as`. For example, `as reader …` runs curl signed in as the reader.

**Keep passwords out of the files in this repository.** That's why the script uses a private copy. These accounts are only for this test: on a real server, give each person their own account. See [Credentials and rotation](reference.md#credentials-and-rotation).

## 2. Start the server

This starts a test server that only your machine can reach. It won't touch any database you already have. For the catalogue, it loads data first: the park sample, or your own files if you `export INPUT=/full/path/to/your/rdf`.

```bash
STATE=$(docker volume create)
mounts=(-v "$STATE:/fuseki" -v "$PWD/$SITE/site.ttl:/site.ttl:ro" -e ASSEMBLER=/site.ttl)
start_site() {
  if [[ $SITE == catalogue ]]; then
    # Only against a fresh volume. Never start the server after a failed build.
    docker run --rm --no-healthcheck "${mounts[@]}" -v "${INPUT:-$PWD/../rdf}:/rdf:ro" "$IMAGE" build || return 1
  fi
  ID=$(docker run -d "${mounts[@]}" -v "$POLICY:/opt/fuseki/shiro.ini:ro" \
    -p 127.0.0.1::3030 "$IMAGE") || return 1
  BASE=http://$(docker port "$ID" 3030/tcp)
  curl --retry 30 --retry-delay 1 --retry-all-errors -fsS "$BASE/\$/ping"
}
start_site
```

## 3. Check it's really locked down

Follow the checks for your example: [team](team/README.md), [catalogue](catalogue/README.md) or [editorial](editorial/README.md). Don't skip this. A server that responds isn't necessarily one that blocks the right people.

## 4. Use it for your own data

The dataset's name appears in **both** files, and they must match. If you change it in only one, the access rules won't apply to the right address.

This makes your own copy of both files and changes the name everywhere. Set `FROM` to the example you chose and `NAME` to a short name, using only letters, numbers and hyphens:

```bash
FROM=team
NAME=parks
DEST=$HOME/fuseki-$NAME
mkdir -p "$DEST"
for file in site.ttl shiro.ini; do
  sed "s/$FROM/$NAME/g" "$FROM/$file" > "$DEST/$file"
done
```

With these values, `/team/query` becomes `/parks/query`, and members can use it just as before.

Then:

1. **Add your people** at the end of your new `shiro.ini`, under `[users]`, one per line: `username = password, role`. The roles are the ones in the example: `member` for team; `reader` and `writer` for editorial; and `admin` for all three. **Always add an admin.** This file now holds passwords, so keep it private and out of Git, but make sure user 1000 can read it.
2. **Start the server** with your two files, in the same terminal. Port 3030 must be free:

   ```bash
   docker run -d --name "fuseki-${NAME:?}" -p 127.0.0.1:3030:3030 -v "fuseki-$NAME:/fuseki" \
     -v "${DEST:?}/site.ttl:/site.ttl:ro" -e ASSEMBLER=/site.ttl \
     -v "$DEST/shiro.ini:/opt/fuseki/shiro.ini:ro" "${IMAGE:?}"
   ```

   For a catalogue, [load your files](../../docs/loader.md) first, using the same volume, `site.ttl` mount and `ASSEMBLER` setting.
3. **Repeat the checks** from step 3, using your own name and accounts. Test what should be blocked, not just what should work.

## Stop, restart or delete

This is for the test server from step 2. Stop it with `docker stop "$ID"`. To start it again:

```bash
docker start "$ID"
BASE=http://$(docker port "$ID" 3030/tcp)   # the port may have changed
```

**Don't** load the catalogue again.

To **permanently delete** the test server, its data and its passwords, stop it first and then run:

```bash
docker rm "$ID"
docker volume rm "$STATE"
rm -rf "${PRIVATE:?}"
```

## Before you let anyone else connect

- Put a web proxy with HTTPS in front of the server.
- Have the proxy allow only the addresses and request types people need.
- Make sure nobody can reach port 3030 directly.
- Keep admin access on a separate, private route.

The [reference page](reference.md) explains how these layers fit together.

<details><summary>For maintainers: test all three examples</summary>

Run `IMAGE=my-local-6.4.0-build ./smoke.sh`. You need Bash, Docker, curl, jq and OpenSSL. It uses temporary databases and random local ports, reads and writes real data, and also checks the rules for the optional provenance page.

</details>
