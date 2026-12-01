#!/bin/sh
# Builder-only. Work in the copied module source directory, never the runtime base.
set -eu
mkdir classes
javac -proc:none --release 21 -cp "$FUSEKI_HOME/fuseki-server.jar" -d classes ./*.java
jar xf "$FUSEKI_HOME/fuseki-server.jar" webapp/index.html
# The stock Vue mount and every hashed asset reference stay intact. Refuse a
# changed upstream entry structure rather than producing a broken or hidden link.
test "$(grep -Fc '<div id="app"></div>' webapp/index.html)" = 1
sed '/<div id="app"><\/div>/i\    <nav aria-label="Image extensions" class="container-fluid text-end"><a href="./$/dataset-info">Dataset provenance and status</a></nav>' webapp/index.html > stock-index.html
mkdir -p "$FUSEKI_HOME/optional"
cp reader.py "$FUSEKI_HOME/optional/"
jar cf "$FUSEKI_HOME/optional/dataset-info.jar" -C classes . META-INF stock-index.html page.html
