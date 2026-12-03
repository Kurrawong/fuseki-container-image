# Pick a Fuseki access policy

Use these examples if you're deploying Fuseki for people who should **not** all be administrators. If only the operator needs access, keep the [stock admin-only policy](../../docs/runtime.md) and skip this setup. Choose **one row**: its Turtle assembler defines which operations exist; its Shiro policy defines who may call them. You'll run a local instance and check both an allowed operation and a denied one before exposing it.

| If you're deploying… | Who can do what | Worked example |
|---|---|---|
| A private team notebook | Members query, update and replace graphs; only admins manage Fuseki | [Team](team/README.md) |
| A public catalogue refreshed from files | Anyone queries; **no HTTP write operation** on the published service | [Catalogue](catalogue/README.md) |
| An editorial pipeline | Analysts query and fetch graphs; publishers can also update; neither can administer | [Editorial](editorial/README.md) |

## 1. Prepare an isolated deployment and accounts

From `examples/access/` in **Bash** on Linux with local Docker, curl and OpenSSL, set `SITE` to the directory from your chosen row. The example INIs contain **no account passwords**. Generate a private copy with disposable accounts; don't edit or mount a credential-bearing file in the checkout.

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

## 2. Start the chosen service on a random loopback port

Use the same shell. Start with an independent persistent volume; don't reuse one with older services or admin registrations.

```bash
STATE=$(docker volume create)
mounts=(-v "$STATE:/fuseki" -v "$PWD/$SITE/site.ttl:/site.ttl:ro" -e ASSEMBLER=/site.ttl)
start_site() {
  if [[ $SITE == catalogue ]]; then
    # Only against a fresh volume. Never start the server after a failed build.
    docker run --rm --no-healthcheck "${mounts[@]}" -v "$PWD/../rdf:/rdf:ro" "$IMAGE" build || return 1
  fi
  ID=$(docker run -d "${mounts[@]}" -v "$POLICY:/opt/fuseki/shiro.ini:ro" \
    -p 127.0.0.1::3030 "$IMAGE") || return 1
  BASE=http://$(docker port "$ID" 3030/tcp)
  curl --retry 30 --retry-delay 1 --retry-all-errors -fsS "$BASE/\$/ping"
}
start_site
```

## 3. Verify the access boundary

Follow the checks for your chosen service: [team](team/README.md), [catalogue](catalogue/README.md) or [editorial](editorial/README.md). A public ping is not proof that a member can query, or that an anonymous client cannot write.

Stop with `docker stop "$ID"`. After `docker start "$ID"`, refresh `BASE=http://$(docker port "$ID" 3030/tcp)`; **don't** rebuild the catalogue. To discard a throwaway deployment, remove the stopped container with `docker rm "$ID"` first. Only then, if you no longer need the data or credentials, remove that volume and private directory (`docker volume rm "$STATE"` and `rm -rf "${PRIVATE:?}"`).

**Before exposing anything:** put HTTPS and a path/method allowlist at the proxy, keep port 3030 unreachable directly, and separate management traffic. [Configuration, access boundaries and official references](reference.md).

**Optional maintainer check — verify all three locally:** `IMAGE=my-local-6.3.0-build ./smoke.sh` (Bash, Docker, curl, jq, OpenSSL). Uses temporary volumes, random loopback ports and real RDF reads/writes; enables the optional dataset-info route to check its policy too.
