# Pick a Fuseki access policy

Choose **one row**. Its Turtle file defines what the service can do; its Shiro file defines who can call it. Use the matching pair on a fresh base.

| If you're deploying… | Who can do what | Worked example |
|---|---|---|
| A private team notebook | Members query, update and replace graphs; only admins manage Fuseki | [Team](team/README.md) |
| A public catalogue refreshed from files | Anyone queries; **no HTTP write operation** on the published service | [Catalogue](catalogue/README.md) |
| An editorial pipeline | Analysts query and fetch graphs; publishers can also update; neither can administer | [Editorial](editorial/README.md) |

<details>
<summary>1. Prepare an isolated local deployment and accounts</summary>

From `examples/access/` in **Bash** on Linux, with Docker, curl and OpenSSL. Change `SITE` to the directory from your chosen row. These commands generate disposable accounts; the repository contains **no passwords**.

```bash
SITE=team                      # team | catalogue | editorial
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.3.0-0}  # or your local build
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

`as reader …`, for instance, runs curl with only the reader's credentials. Use these netrc files **only** with this loopback instance. In a real deployment provision individual accounts via your secret manager/realm rather than distributing a shared role login. [Credential handling and rotation](reference.md#credentials-and-rotation).

</details>

<details>
<summary>2. Seed if needed, then serve on a random loopback port</summary>

Use the same shell. Start with an independent persistent volume; don't reuse one with older services or admin registrations.

```bash
STATE=$(docker volume create)
mounts=(-v "$STATE:/fuseki" -v "$PWD/$SITE/site.ttl:/site.ttl:ro" -e ASSEMBLER=/site.ttl)
start_site() {
  if [[ $SITE == catalogue ]]; then
    # Only against a fresh volume. Never start the server after a failed build.
    docker run --rm "${mounts[@]}" -v "$PWD/../rdf:/rdf:ro" "$IMAGE" build || return 1
  fi
  ID=$(docker run -d "${mounts[@]}" -v "$POLICY:/opt/fuseki/shiro.ini:ro" \
    -p 127.0.0.1::3030 "$IMAGE") || return 1
  BASE=http://$(docker port "$ID" 3030/tcp)
  curl --retry 30 --retry-delay 1 --retry-all-errors -fsS "$BASE/\$/ping"
}
start_site
```

Now run the curl checks in your chosen row. After `docker start "$ID"`, refresh `BASE=http://$(docker port "$ID" 3030/tcp)`; **don't** rebuild the catalogue. To stop and remove the container, `docker rm -f "$ID"`. Keep the volume and protected policy to redeploy; **only for a throwaway run**, `docker volume rm "$STATE"; rm -rf "$PRIVATE"` deletes the data and credentials.

</details>

**Before exposing anything:** put HTTPS and a path/method allowlist at the proxy, keep port 3030 unreachable directly, and separate management traffic. [Configuration, access boundaries and official references](reference.md).

**Verify all three locally:** `IMAGE=my-local-6.3.0-build ./smoke.sh` (Bash, Docker, curl, jq, OpenSSL). Uses temporary volumes, random loopback ports and real RDF reads/writes; enables the optional dataset-info route to check its policy too.
