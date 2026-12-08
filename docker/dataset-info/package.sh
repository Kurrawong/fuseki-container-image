#!/bin/sh
# Builder-only. Work in the copied module source directory, never the runtime base.
set -eu
mkdir classes
javac -proc:none --release 21 -cp "$FUSEKI_HOME/fuseki-server.jar" -d classes ./*.java
jar xf "$FUSEKI_HOME/fuseki-server.jar" webapp/index.html
# The stock Vue mount and every hashed asset reference stay intact. Refuse a
# changed upstream entry structure rather than producing a broken or hidden link.
test "$(grep -Fc '<div id="app"></div>' webapp/index.html)" = 1
sed '/<div id="app"><\/div>/r nav.html' webapp/index.html > stock-index.html
mkdir -p "$FUSEKI_HOME/optional"
cp reader.py "$FUSEKI_HOME/optional/"
sed -e '/<!-- stock Jena logo -->/r jena-logo.svg' -e '/<!-- stock navigation links -->/r stock-nav-links.html' page.html > classes/page.html
jar cf "$FUSEKI_HOME/optional/dataset-info.jar" -C classes . META-INF stock-index.html
