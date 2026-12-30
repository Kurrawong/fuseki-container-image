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

Passwords are stored as plain text, so keep this file private and out of Git.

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

## Good to know

- **To rename the dataset,** replace every `team` in **both** files with your own name.
- **Addresses:** `/team/query` reads and `/team/update` edits. The other examples follow the same pattern.
- **These rules cover a whole dataset.** To keep some data private, put it in a separate dataset.
- **Before going public,** use HTTPS and don't expose port 3030 directly. See [Settings](../../docs/runtime.md#let-other-computers-connect).
