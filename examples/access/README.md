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
- **These rules cover a whole dataset.** To keep some data private, put it in a separate dataset.
- **Before going public,** use HTTPS and don't expose port 3030 directly. See [Settings](../../docs/runtime.md#let-other-computers-connect).
