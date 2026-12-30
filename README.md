# Kurrawong Fuseki

A Docker image for running [Apache Jena Fuseki](https://jena.apache.org/documentation/fuseki2/), a database for RDF data that you query with SPARQL. All you need is Docker.

## 1. Start the server

```sh
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -v fuseki-data:/fuseki \
  ghcr.io/kurrawong/fuseki:6.4.0-0
```

Open <http://localhost:3030> and sign in with username `admin` and password `admin`.

**Putting this into production?** Don't use the default password. Add `-e ADMIN_PASSWORD=your-password` to the command, and see [Settings](docs/runtime.md).

## 2. Add your data

**A few small files:** use the web page. Create a dataset, choosing the persistent (TDB2) type so your data is kept, then use **add data** to upload your files.

**Large or many files:** [load a whole folder](docs/loader.md).

## 3. Ask a question

Open your dataset's **query** page and run this to see ten facts from your data:

```sparql
SELECT * WHERE {
  { ?s ?p ?o } UNION { GRAPH ?g { ?s ?p ?o } }
} LIMIT 10
```

## Stop and start

```sh
docker stop fuseki
docker start fuseki
```

Your data is kept in the `fuseki-data` volume, even if you remove the container.

## More

| I want to… | See |
| --- | --- |
| Load a folder of files | [Load RDF files](docs/loader.md) |
| Search by words or location | [Dataset templates](templates/README.md) |
| Change the password, memory or time limit | [Settings](docs/runtime.md) |
| Use Docker Compose | [Compose example](examples/README.md) |
| Let other people in | [Access rules](examples/access/README.md) |
| Reload data every night | [Scheduled reloads](examples/systemd/README.md) |
| Upgrade (6.4.0 has important security fixes) | [6.4.0-0 release notes](docs/releases/6.4.0-0.md) |
| Work on this image | [For maintainers](docs/ci.md) |
