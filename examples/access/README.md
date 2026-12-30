# Access rules

By default, only `admin` can use the server. Two files let you change that:

- **`shiro.ini`** says who can sign in, and which addresses they can use.
- **`site.ttl`**, the assembler file, says what each address does. It can also limit datasets and endpoints to certain people, and offer only some of a dataset's graphs.

**Both have to allow a request.** The examples below show the parts that matter; each links to the full files. [Settings](../../docs/runtime.md) explains what these files are.

## The whole team can edit

[Full example](team/)

A team shares a dataset called `projects`. **`site.ttl`** gives it an address for reading and one for editing:

```turtle
<#projects> a fuseki:Service ;
    fuseki:name "projects" ;
    fuseki:endpoint [ fuseki:operation fuseki:query ; fuseki:name "query" ] ;
    fuseki:endpoint [ fuseki:operation fuseki:update ; fuseki:name "update" ] ;
    fuseki:dataset <#store> .
```

**`shiro.ini`** lets members use both:

```ini
[users]
admin = choose-a-password, admin
sam = another-password, member

[roles]
member = projects:read, projects:write
admin = *

[urls]
/$/ping = anon
/projects/query = authcBasic,perms[projects:read]
/projects/update = authcBasic,perms[projects:write]
/** = authcBasic,roles[admin]
```

- **`[users]`** lists people as `name = password, role`.
- **`[roles]`** gives each role its permissions. Here, `member` can read and write. `projects:read` and `projects:write` are just names we chose, and `*` means everything.
- **`[urls]`** says which permission each address needs. **The first match wins**, so keep `/**`, which makes everything else admin-only, at the end.

## Some people edit, others only read

[Full example](editorial/)

Writers publish to a dataset called `articles`, and everyone else reads it. `site.ttl` is the same as above, with the name `articles`. **`shiro.ini`** splits the permissions between two roles:

```ini
[roles]
reader = articles:read
writer = articles:read, articles:write
admin = *

[urls]
/$/ping = anon
/articles/query = authcBasic,perms[articles:read]
/articles/update = authcBasic,perms[articles:write]
/** = authcBasic,roles[admin]
```

## Different permissions on different datasets

[Full example](multiple-datasets/)

One server has both `projects` and `articles`. Researchers can edit projects and read articles. Editors can edit articles, but can't see projects.

**`site.ttl`** has a service like the one above for each dataset. **`shiro.ini`** gives each dataset its own permissions:

```ini
[roles]
researcher = projects:read, projects:write, articles:read
editor = articles:read, articles:write
admin = *

[urls]
/$/ping = anon
/projects/query = authcBasic,perms[projects:read]
/projects/update = authcBasic,perms[projects:write]
/articles/query = authcBasic,perms[articles:read]
/articles/update = authcBasic,perms[articles:write]
/** = authcBasic,roles[admin]
```

## Anyone can read, nobody can edit

[Full example](catalogue/)

**`site.ttl`** only has an address for reading:

```turtle
<#catalogue> a fuseki:Service ;
    fuseki:name "catalogue" ;
    fuseki:endpoint [ fuseki:operation fuseki:query ; fuseki:name "query" ] ;
    fuseki:dataset <#store> .
```

**`shiro.ini`** opens it to everyone. `anon` means no password:

```ini
[urls]
/$/ping = anon
/catalogue/query = anon
/** = authcBasic,roles[admin]
```

## Name people in the assembler file

You can also name people in `site.ttl`. Use their usernames from `shiro.ini`, not their roles. Shiro still has to let them reach the address first.

**List everyone who needs access, even `admin`.** Nobody gets in automatically. This also works on datasets with a text or spatial index.

For example, Alice and Bob can read, but only Alice can edit:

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

## Everyone sees some graphs, members see them all

[Full example](library/)

A library shares its books and events with everyone, but keeps its other graphs for members. Shiro can't tell graphs apart, so each group gets its own address.

**`site.ttl`** makes two addresses for the same database. `library` has everything. `library-public` has only the graphs you list:

```turtle
<#everything> a fuseki:Service ;
    fuseki:name "library" ;
    fuseki:endpoint [ fuseki:operation fuseki:query ; fuseki:name "query" ] ;
    fuseki:dataset <#database> .

<#public> a fuseki:Service ;
    fuseki:name "library-public" ;
    fuseki:endpoint [ fuseki:operation fuseki:query ; fuseki:name "query" ] ;
    fuseki:dataset <#public-graphs> .

<#public-graphs> a ja:RDFDataset ;
    ja:namedGraph [
        ja:graphName <https://example.org/books> ;
        ja:graph [ a tdb2:GraphTDB2 ; tdb2:dataset <#database> ; tdb2:graphName <https://example.org/books> ]
    ] ;
    ja:namedGraph [
        ja:graphName <https://example.org/events> ;
        ja:graph [ a tdb2:GraphTDB2 ; tdb2:dataset <#database> ; tdb2:graphName <https://example.org/events> ]
    ] .
```

**`shiro.ini`** opens the public address to everyone and the full one to members:

```ini
[roles]
member = library:read
admin = *

[urls]
/$/ping = anon
/library-public/query = anon
/library/query = authcBasic,perms[library:read]
/** = authcBasic,roles[admin]
```

- **New graphs stay private** until you list them. Edits to a listed graph show up straight away.
- **For more groups,** add an address and a list of graphs for each one.
- **Text and spatial searches only work at the full address.** To let the public search, give them a separate dataset with its own index.

> [!WARNING]
> Jena also has its own graph rules, `access:AccessControlledDataset`. **Don't use them to hide private data.** In our tests on `6.4.0-0` they didn't hide everything, with or without a text or spatial index.

## Hash the passwords

The examples use plain text passwords. On a real server, store hashes instead, so the file doesn't show the passwords.

In `shiro.ini`, use `PasswordMatcher` and put each hash in quotes:

```ini
[main]
ssl.enabled = false
passwordMatcher = org.apache.shiro.authc.credential.PasswordMatcher
iniRealm.credentialsMatcher = $passwordMatcher

[users]
sam = "$shiro2$argon2id$v=19$t=1,m=65536,p=4$+33hrtWwnhcMXGsGQPzmRQ$cSYIE9Kx55yLztSNxZ1kx/hM3zIyjkWrI4wVFbBgn+w", member
```

To make a hash, run this from the top folder of this repository and type the password when asked:

```sh
docker run --rm -it \
  -v "$PWD/examples/access/HashPassword.java:/HashPassword.java:ro" \
  ghcr.io/kurrawong/fuseki:6.4.0-0 \
  java -cp /opt/fuseki/fuseki-server.jar /HashPassword.java
```

Every user in the file needs a hash, including `admin`. Put the admin's hash in the file too: **hashes don't work in `ADMIN_PASSWORD` yet**, because it can't contain commas. That's [issue #30](https://github.com/Kurrawong/fuseki-container-image/issues/30).

## Use your organisation's accounts

If you have more than a few people, you may not want to keep passwords in a file at all.

| Option | Good for | What to know |
| --- | --- | --- |
| Active Directory | Organisations using Microsoft accounts on their own servers | Shiro can check passwords and turn AD groups into roles, such as `member`. See [ActiveDirectoryRealm](https://shiro.apache.org/static/current/apidocs/org/apache/shiro/realm/activedirectory/ActiveDirectoryRealm.html). |
| LDAP | Other company directories | Shiro can check passwords, but **doesn't get roles from LDAP by itself**. The rules in these examples need roles, so you'd have to add some Java code. See [DefaultLdapRealm](https://shiro.apache.org/static/current/apidocs/org/apache/shiro/realm/ldap/DefaultLdapRealm.html). |
| Sign-in proxy | Single sign-on, such as Microsoft Entra ID, Google or Okta | A proxy such as [OAuth2 Proxy](https://oauth2-proxy.github.io/oauth2-proxy/) handles signing in before anyone reaches Fuseki. Fuseki doesn't know who each person is, so the proxy has to decide who can reach which addresses. |

Active Directory and LDAP support is already in the image. You set it up under `[main]` in `shiro.ini`. Shiro calls each source of users a "realm"; see its [realms guide](https://shiro.apache.org/realm.html). Use an encrypted `ldaps://` connection.

We don't have a tested example for these yet.

## Before you go public

- Use HTTPS, and don't expose port 3030 directly.
- Keep `shiro.ini` private and out of Git.
- Sign in as each person and check what they **can't** do.

<details>
<summary>Run one of the examples</summary>

**1. Copy an example.** This uses `team`:

```sh
cp -r examples/access/team my-site
```

**2. Add people** at the end of `my-site/shiro.ini`:

```ini
admin = choose-a-password, admin
sam = another-password, member
```

**3. Start the server.** If you already have a container called `fuseki`, remove it first with `docker rm -f fuseki`.

```sh
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -v fuseki-team:/fuseki \
  -v "$PWD/my-site/site.ttl:/site.ttl:ro" -e ASSEMBLER=/site.ttl \
  -v "$PWD/my-site/shiro.ini:/opt/fuseki/shiro.ini:ro" \
  ghcr.io/kurrawong/fuseki:6.4.0-0
```

**4. Try it:**

```sh
curl -u sam:another-password "http://localhost:3030/projects/query?query=ASK%7B%7D"
```

To use your own dataset name, replace every `projects` in both files.

To [load files](../../docs/loader.md) first, use the same volume and set `DATASET` to the `tdb2:location` in `site.ttl`, such as `-e DATASET=/fuseki/databases/projects`.

</details>
