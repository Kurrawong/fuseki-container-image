# Which layer should I change?

Use this reference when adapting a [worked policy](README.md) to your own clients or ingress. If the examples already match your needs, verify the allowed **and** denied operations rather than adding more rules. A named query endpoint, a successful login and a network boundary answer three different questions:

| Change | Edit |
|---|---|
| Timeout, service name, TDB2 location or supported protocol | `site.ttl` |
| Which callers reach a path | The operator's Shiro **source** INI |
| Which networks/paths/methods may reach the port | Firewall/ingress and TLS reverse proxy |

<details>
<summary>Follow a request: port → URL rule → Fuseki operation → dataset</summary>

For `PUT /editorial/data?graph=https://example.org/draft`:

1. The proxy should accept that method/path only on the authenticated publishing ingress. Never publish a second unrestricted route to the origin. The examples bind to IPv4 loopback; also isolate the Docker network from untrusted containers. TLS must protect credentials all the way across untrusted links: Basic is not encryption.
2. Shiro matches the **path**, relative to the web context, not `?graph=…`, a SPARQL statement or a role in an HTTP header. `[urls]` is ordered: **first match wins**, then the listed filters run left to right. `anon` skips login; `authcBasic` checks credentials; `perms[editorial:write]` authorizes a permission assigned via `[roles]`. A reader can authenticate but gets 403 here. `roles[admin]` tests role membership, not a username. `*` in the admin **permission list** grants all permissions; it doesn't assign other roles.
3. The `fuseki:Service` named `editorial` maps `data` to `gsp-rw`. `PUT` replaces that graph in the `fuseki:dataset` selected by this service. `?default` selects the default graph. On `graphs`, `gsp-r` allows fetch but not replacement; on `query`, GET or POST supplies a SPARQL **query**, not an update. Content type and method matter, not just the path or the fact a request is a POST.
4. The backing `tdb2:DatasetTDB2` writes to `tdb2:location`, independent of the service name. Change a service name and its Shiro/proxy paths **together**; changing just the store directory points the service at a different database.

The `/**` catch-all in these INIs is **admin-only**, not public or merely “logged in”. Keep it **last**; `*` matches within a path segment, `**` spans segments. Don't open `/service/**` just to allow `/service/query`. Fuseki can dispatch by operation at the dataset URL; dataset-root, graph URLs, upload, quads and future endpoints must not become alternate entry points. Don't rely on differences in trailing slashes to separate privileges. Restrict proxy paths **and** verbs, default-deny everything else, and test the externally visible routes after any rewrite. An admin catch-all is not a substitute for a private management ingress.

[Shiro web filters and URL syntax](https://shiro.apache.org/web.html) · [Shiro INI, roles and permissions](https://shiro.apache.org/configuration.html) · [Jena endpoint syntax and dispatch](https://jena.apache.org/documentation/fuseki2/fuseki-config-endpoint.html)

</details>

<details>
<summary>Server defaults, discovery and persistent storage</summary>

Each `site.ttl` is a **complete explicit server configuration**. `fuseki:Server` sets a global ARQ query timeout in milliseconds via `ja:context`; it does not create a dataset. A `fuseki:Service` supplies a URL name and named `fuseki:endpoint` operations; its `fuseki:dataset` points to the actual TDB2 assembler. The public example omits update, write-GSP and upload entirely. Authentication alone wouldn't do that. Conversely, a query-only assembler doesn't hide the UI or administrative APIs.

Mount the trusted assembler read-only at `/site.ttl` and set `ASSEMBLER=/site.ttl` for both `build` and `serve`. Relative `ASSEMBLER` paths resolve from `/fuseki` and the process then runs in the assembler's directory. Absolute store paths avoid accidentally writing beside a read-only config. The named volume at `/fuseki` retains data when replacing a container. A bind-mounted base must already be writable by UID:GID **1000:1000**; use a dedicated directory, not world-write permissions. One active process per store/base, including offline jobs.

For directory discovery **instead**, leave `ASSEMBLER` unset. The bundled `/fuseki/config.ttl` contains settings, not a service; only a [plain start on a marked base](../../docs/runtime.md#server-wide-settings-and-the-query-timeout) applies it automatically. The entrypoint copies optional `/opt/fuseki/configuration/` into `/fuseki/configuration/` at start; the latter can hold one service assembler per file. Copying isn't pruning. Audit persistent service definitions and the admin registry; don't mix old registrations and a new public policy. See the [image runtime contract](../../docs/runtime.md).

[Jena configuration](https://jena.apache.org/documentation/fuseki2/fuseki-configuration.html) · [Assembler how-to](https://jena.apache.org/documentation/assembler/assembler-howto.html) · [TDB2 with Fuseki](https://jena.apache.org/documentation/tdb2/tdb2_fuseki.html)

</details>

## Credentials and rotation

<details>
<summary>What to mount, where the secrets go, and why these INIs have no passwords</summary>

Mount the operator-provisioned INI **read-only at `/opt/fuseki/shiro.ini`**, readable by UID 1000. On each `serve`, the image atomically replaces `/fuseki/shiro.ini` with its rendered copy, mode 0600. The runtime copy is **not** the input: don't mount a secret over it or edit it in a running volume. Protect both copies and volume backups. To rotate, provision a new source file and **recreate** the container with the same base; single-file bind mounts can still point to the old inode after atomic replacement on the host. Test new credentials and retirement of old ones.

The image runs `envsubst` **only for `${ADMIN_PASSWORD}`** (the variable `ADMIN_PASSWORD`). The stock policy uses this placeholder and a compatibility default of `admin`; **override it** if using stock. The entrypoint rejects an empty value, comma, CR/LF or leading/trailing whitespace when the literal placeholder is present. Prefer random hex to dealing with INI syntax. Other shell variables are **not** expanded by the entrypoint. The worked policies don't reference `ADMIN_PASSWORD`: an admin account exists only when your provisioning adds one to `[users]`.

For the local exercise the operator writes `username = password, role` lines into a private copy using generated secrets. To supply your own, have the secret manager materialize the **complete INI** at deployment time, using INI-safe unique values (e.g. random hex); don't commit a credential-bearing file, print it in logs or assume `.env` supplies arbitrary users. `[main]` explicitly selects `SimpleCredentialsMatcher`, so these passwords are **cleartext at rest**, not hashes. Keep plaintext INI accounts for controlled demonstrations. For production use a reviewed credential store/realm and matching strategy, individual identities, least privilege and rotation. `ssl.enabled = false` does **not** provide TLS: it accommodates the local HTTP hop.

[Jena Fuseki security](https://jena.apache.org/documentation/fuseki2/fuseki-security.html) · [Shiro realms and credentials matchers](https://shiro.apache.org/realm.html) · [Shiro module in the exact Jena 6.3.0 release](https://github.com/apache/jena/blob/jena-6.3.0/jena-fuseki2/jena-fuseki-main/src/main/java/org/apache/jena/fuseki/mod/shiro/FMod_Shiro.java). Use the upstream guides for concepts, not as a description of **this image's** paths or defaults. These examples use its packaged Shiro 2.2.1 Basic/INI filters.

</details>

<details>
<summary>When access needs to be per dataset or per graph</summary>

Shiro is a request filter. A Jena assembler ACL such as `fuseki:allowedUsers` instead constrains admitted principals on server/service/endpoint resources; these are **users**, not the Shiro role or permission strings above. It needs a matching authenticated identity passed to Fuseki. Don't assume a proxy username header establishes that identity. Neither mechanism alone makes triples inside one dataset private from its readers.

A `GRAPH <iri>` clause or GSP `?graph=` selects data, not an audience. A query user can enumerate/query named graphs; a union default graph may expose their contents too. For separate audiences, prefer **separate stores/services** with distinct endpoint and ingress policies. For filtered views within one dataset, study Jena's **graph-level data access control** (access-controlled dataset, security registry and authenticated principal); do not add raw write/GSP aliases to that design. Test default/named/union graph visibility as each actual identity before publishing.

[Jena server/endpoint ACLs and graph security](https://jena.apache.org/documentation/fuseki2/fuseki-data-access-control.html) · [Optional dataset-info admin checks](../../docs/dataset-info.md)

</details>
