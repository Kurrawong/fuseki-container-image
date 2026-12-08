"""Move xloader's file list into a Java launcher argfile before the main class."""
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
import subprocess


def java_arg(value):
    escaped = value.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\r', '\\r')
    return f'"{escaped}"'


def main():
    java = os.environ['XLOADER_REAL_JAVA']
    inputs = Path(os.environ['XLOADER_INPUTS'])
    args = sys.argv[1:]
    if not args or args[-1] != '@'+str(inputs):
        os.execvp(java, [java, *args])
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=inputs.parent) as launch:
        for arg in args[:-1]:
            print(java_arg(arg), file=launch)
        with inputs.open(encoding='utf-8') as stream:
            for line in stream:
                print(java_arg(line.rstrip('\n')), file=launch)
        launch.flush()
        return subprocess.call([java, '@'+launch.name])


if __name__ == '__main__':
    sys.exit(main())
