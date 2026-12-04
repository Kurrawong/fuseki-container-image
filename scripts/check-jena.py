"""Fail the scheduled check when Maven Central has a newer stable Fuseki release."""
from pathlib import Path
import re
from urllib.request import urlopen
import xml.etree.ElementTree as ET

url = 'https://repo.maven.apache.org/maven2/org/apache/jena/jena-fuseki-main/maven-metadata.xml'
with urlopen(url, timeout=30) as response:
    versions = ET.parse(response).findall('./versioning/versions/version')


def version(value):
    return tuple(map(int, value.split('.')))


stable = max((v.text for v in versions if re.fullmatch(r'\d+\.\d+\.\d+', v.text)), key=version)
current = re.search(r'^ARG JENA_VERSION=(\d+\.\d+\.\d+)$', Path('docker/Dockerfile').read_text(), re.M)[1]
print(f'Image: {current}; latest stable Apache Jena: {stable}')
if version(stable) > version(current):
    raise SystemExit('Update JENA_VERSION and review Jena patches and compatibility tests.')
