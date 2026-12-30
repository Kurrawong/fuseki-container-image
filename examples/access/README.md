# Let other people in

By default, only `admin` can use the server. These examples let in others:

| Example | Who can read | Who can edit |
| --- | --- | --- |
| [team](team/) | `member` | `member` |
| [editorial](editorial/) | `reader` and `writer` | `writer` |
| [catalogue](catalogue/) | Anyone, no password | Nobody |

In all three, only `admin` can manage the server. Each has two files: `site.ttl` sets up the dataset, and `shiro.ini` says who can use it. See [Shiro files](../../docs/runtime.md#shiro-files) for how these work.

## Use an example

**1. Copy a folder:**

```sh
cp -r examples/access/team my-site
```

**2. Add people** at the end of `my-site/shiro.ini`, as `name = password, role`. Always include an admin:

```ini
admin = choose-a-password, admin
sam = another-password, member
```

These passwords are plain text, so keep this file private and out of Git. For a real server, [hash them](#hash-the-passwords) instead.

**3. Start the server.** If you already have a container called `fuseki`, remove it first with `docker rm -f fuseki`.

```sh
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -v fuseki-team:/fuseki \
  -v "$PWD/my-site/site.ttl:/site.ttl:ro" -e ASSEMBLER=/site.ttl \
  -v "$PWD/my-site/shiro.ini:/opt/fuseki/shiro.ini:ro" \
  ghcr.io/kurrawong/fuseki:6.4.0-0
```

The catalogue can't be edited online, so [load your files](../../docs/loader.md) before this step. Use the same volume and add the same `site.ttl` line to the load command.

**4. Check it.** The first command should work. The second has no password, so it should say `401`:

```sh
curl -i -u sam:another-password "http://localhost:3030/team/query?query=ASK%7B%7D"
curl -i "http://localhost:3030/team/query?query=ASK%7B%7D"
```

Also check that people **can't** do things they shouldn't, such as a reader editing.

## Control access in the assembler file

Shiro decides who can use each **address**. The assembler file can also say which **people** can use a dataset, an endpoint or a named graph.

**Both have to say yes:**

1. **Shiro** checks the password and the address.
2. **The assembler file** checks the person's username against its own lists.

The assembler lists use Shiro **usernames**, not roles. Nobody gets in automatically, **not even `admin`**, so list everyone who needs access.

### A whole dataset

Only Alice and Bob can use this dataset:

```turtle
<#service> a fuseki:Service ;
    fuseki:name "library" ;
    fuseki:allowedUsers "alice", "bob" ;
    fuseki:endpoint [ fuseki:operation fuseki:query ; fuseki:name "query" ] ;
    fuseki:dataset <#database> .
```

Use `"*"` to allow anyone who has signed in.

### One endpoint

Alice and Bob can both read, but only Alice can edit:

```turtle
<#service> a fuseki:Service ;
    fuseki:name "library" ;
    fuseki:allowedUsers "alice", "bob" ;
    fuseki:endpoint [ fuseki:operation fuseki:query ; fuseki:name "query" ] ;
    fuseki:endpoint [
        fuseki:operation fuseki:update ;
        fuseki:name "update" ;
        fuseki:allowedUsers "alice"
    ] ;
    fuseki:dataset <#database> .
```

### Named graphs

List the graphs each person can see. Everything else is hidden from them, including the default graph:

```turtle
<#filtered> a access:AccessControlledDataset ;
    access:dataset <#database> ;
    access:registry <#graphs> .

<#graphs> a access:SecurityRegistry ;
    access:entry ( "alice" <https://example.org/public> <https://example.org/staff> ) ;
    access:entry ( "bob" <https://example.org/public> ) .
```

Then point your service at `<#filtered>` instead of `<#database>`. Add `PREFIX access: <http://jena.apache.org/access#>` at the top of the file.

To show someone the default graph, add `<urn:x-arq:DefaultGraph>` to their list. **This only works for reading.** To edit the data, add a second service that uses `<#database>` directly. Anyone who can use that service can change every graph.

### Try it

The [library example](library/) puts this together. Its Shiro file lets any `member` reach the two addresses, and its assembler file does the rest:

| Person | Shiro role | `/library/query` | `/library-edit/update` |
| --- | --- | --- | --- |
| Alice | `member` | Sees the public and staff graphs | Can edit |
| Bob | `member` | Sees only the public graph | Blocked |
| Carol | `member` | Blocked: not in the assembler file | Blocked |
| Not signed in | – | Blocked by Shiro | Blocked by Shiro |

Run it like the [team example](#use-an-example), copying `library` instead of `team`. Add `alice`, `bob` and `carol` as members, and use a new volume.

To load files into it, use this instead of `ASSEMBLER`, because `build` can't read an assembler file with graph rules:

```sh
docker run --rm \
  -v fuseki-library:/fuseki \
  -v /path/to/your/files:/rdf:ro \
  -e DATASET=/fuseki/databases/library \
  ghcr.io/kurrawong/fuseki:6.4.0-0 build
```

**Before you rely on it:**

- Sign in as each person and check what they **can't** see.
- We haven't tested graph rules with text or spatial search. A search could show things from hidden graphs.
- If a mistake would be serious, put the private data in a separate dataset instead.

See Jena's [data access control guide](https://jena.apache.org/documentation/fuseki2/fuseki-data-access-control.html) for more. Its password settings don't apply here, because Shiro handles signing in.

## Hash the passwords

A hash lets the server check a password without the file showing what it is. This carries on from the team example above.

**1. Make a hash for each person.** Run this from the top folder of this repository, and type the password when asked:

```sh
docker run --rm -it \
  -v "$PWD/examples/access/HashPassword.java:/HashPassword.java:ro" \
  ghcr.io/kurrawong/fuseki:6.4.0-0 \
  java -cp /opt/fuseki/fuseki-server.jar /HashPassword.java
```

It prints a long line starting with `$shiro2$`.

**2. Edit `my-site/shiro.ini`.** Under `[main]`, change `SimpleCredentialsMatcher` to `PasswordMatcher`:

```ini
plainMatcher = org.apache.shiro.authc.credential.PasswordMatcher
```

Then replace each password with its hash. Use your own hashes, not these. **Keep the quotes**, or signing in won't work:

```ini
admin = "$shiro2$argon2id$v=19$t=1,m=65536,p=4$Aa8UR6QXNzaDTPnMie8T8A$shBEYok4h3bMjW9cbLHx53cw5SpauggujYOICoOB3rM", admin
sam = "$shiro2$argon2id$v=19$t=1,m=65536,p=4$+33hrtWwnhcMXGsGQPzmRQ$cSYIE9Kx55yLztSNxZ1kx/hM3zIyjkWrI4wVFbBgn+w", member
```

**3. Restart the server** with `docker restart fuseki`. People sign in with their normal passwords, not the hashes.

Everyone in the file needs a hash, because you can't mix hashes and plain text. `ADMIN_PASSWORD` won't work with hashes either. You still need HTTPS, because hashing only protects the file.

## Use your organisation's accounts

If you have more than a few people, you may not want to keep passwords in a file at all.

| Option | Good for | What to know |
| --- | --- | --- |
| Active Directory | Organisations using Microsoft accounts on their own servers | Shiro can check passwords and turn AD groups into roles, such as `member`. See [ActiveDirectoryRealm](https://shiro.apache.org/static/current/apidocs/org/apache/shiro/realm/activedirectory/ActiveDirectoryRealm.html). |
| LDAP | Other company directories | Shiro can check passwords, but **doesn't get roles from LDAP by itself**. The rules in these examples need roles, so you'd have to add some Java code. See [DefaultLdapRealm](https://shiro.apache.org/static/current/apidocs/org/apache/shiro/realm/ldap/DefaultLdapRealm.html). |
| Sign-in proxy | Single sign-on, such as Microsoft Entra ID, Google or Okta | A proxy such as [OAuth2 Proxy](https://oauth2-proxy.github.io/oauth2-proxy/) handles signing in before anyone reaches Fuseki. Fuseki doesn't know who each person is, so the proxy has to decide who can reach which addresses. |

Active Directory and LDAP support is already in the image. You set it up under `[main]` in `shiro.ini`. Shiro calls each source of users a "realm"; see its [realms guide](https://shiro.apache.org/realm.html). Use an encrypted `ldaps://` connection.

We don't have a tested example for these yet.

## Good to know

- **To rename the dataset,** replace every `team` in **both** files with your own name.
- **Addresses:** `/team/query` reads and `/team/update` edits. The other examples follow the same pattern.
- **Shiro rules cover a whole address.** To hide some graphs from some people, see [Control access in the assembler file](#control-access-in-the-assembler-file).
- **Before going public,** use HTTPS and don't expose port 3030 directly. See [Settings](../../docs/runtime.md#let-other-computers-connect).
