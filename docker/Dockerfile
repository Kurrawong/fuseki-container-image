# syntax=docker/dockerfile:1
ARG JENA_VERSION=6.4.0
ARG JENA_HOME=/opt/jena
ARG FUSEKI_HOME=/opt/fuseki
ARG FUSEKI_BASE=/fuseki

FROM amazoncorretto:27-alpine3.23 AS builder
ARG JENA_VERSION
ARG JENA_HOME
ARG FUSEKI_HOME
# Maven Central mirrors Apache's binary release archives. Check these pins
# against the Apache distribution checksums when updating Jena.
ADD --checksum=sha256:940c007486a5ce085ab197f5b7268c7e55a4d091d7ff106502a5ea05dd5b6f92 https://repo.maven.apache.org/maven2/org/apache/jena/apache-jena/${JENA_VERSION}/apache-jena-${JENA_VERSION}.tar.gz /tmp/jena.tgz
ADD --checksum=sha256:7841831a77a968f2862b2684cf85c8982309f559040d858ef094b95b334347b5 https://repo.maven.apache.org/maven2/org/apache/jena/apache-jena-fuseki/${JENA_VERSION}/apache-jena-fuseki-${JENA_VERSION}.tar.gz /tmp/fuseki.tgz
RUN mkdir -p "$JENA_HOME" "$FUSEKI_HOME" && \
    tar -xzf /tmp/jena.tgz --strip-components=1 -C "$JENA_HOME" && \
    tar -xzf /tmp/fuseki.tgz --strip-components=1 -C "$FUSEKI_HOME"
COPY spatial/ /tmp/spatial/
RUN mkdir -p /tmp/classes "$FUSEKI_HOME/lib" && \
    javac --release 21 -cp "$FUSEKI_HOME/fuseki-server.jar" -d /tmp/classes /tmp/spatial/SpatialIndexer.java && \
    jar cf "$FUSEKI_HOME/lib/spatial-indexer.jar" -C /tmp/classes . -C /tmp/spatial LICENSE

# Optional Fuseki ServiceLoader module. Only the stock entry document gets a
# link; the release jar still serves every compiled UI asset unchanged.
COPY dataset-info/ /tmp/dataset-info/
RUN cd /tmp/dataset-info && sh package.sh

FROM amazoncorretto:27-alpine3.23
ARG JENA_VERSION
ARG JENA_HOME
ARG FUSEKI_HOME
ARG FUSEKI_BASE
ENV JENA_VERSION=$JENA_VERSION JENA_HOME=$JENA_HOME FUSEKI_HOME=$FUSEKI_HOME FUSEKI_BASE=$FUSEKI_BASE ADMIN_PASSWORD=admin
RUN apk upgrade --no-cache && apk add --no-cache bash curl jq gettext-envsubst coreutils parallel gzip findutils python3 util-linux && \
    addgroup -g 1000 fuseki && adduser -D -u 1000 -G fuseki fuseki && mkdir -p "$FUSEKI_BASE" && chown fuseki:fuseki "$FUSEKI_BASE"
COPY --from=builder ${JENA_HOME} ${JENA_HOME}
COPY --from=builder ${FUSEKI_HOME} ${FUSEKI_HOME}
# Keep a reference outside the volume so the fallback loader can recognize
# unmodified image settings without guessing from an arbitrary assembler.
COPY config.ttl ${FUSEKI_HOME}/defaults/config.ttl
COPY config.ttl ${FUSEKI_BASE}/config.ttl
COPY shiro.ini runtime-options.sh ${FUSEKI_HOME}/
COPY --chmod=755 entrypoint.sh build.sh spatial-index ${FUSEKI_HOME}/
COPY loader/ ${FUSEKI_HOME}/loader/
ARG JAVA_OPTS=""
ENV JAVA_OPTS=$JAVA_OPTS
ENV PATH="${JENA_HOME}/bin:${FUSEKI_HOME}:${PATH}"
USER fuseki
EXPOSE 3030
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 CMD curl -f 'http://localhost:3030/$/ping' || exit 1
ENTRYPOINT ["entrypoint.sh"]
CMD ["serve"]
