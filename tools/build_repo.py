#!/usr/bin/env python3
"""Build the Kodi repository from the current commit.

Usage: python tools/build_repo.py OUTPUT_DIR

OUTPUT_DIR is a checkout of the "kodi-repo" branch. Zips of earlier versions
are kept there. A version that is already published is never changed, since
Kodi would not notice: raise the version in addon.xml instead.
"""
import hashlib
import io
import os
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
import zipfile

# Folder of each add-on in this repository, "" being the root.
ADDONS = ("", "repository/repository.jfdl07")


def git(*args):
    # Line endings must not depend on the computer that builds the zip.
    return subprocess.run(("git", "-c", "core.autocrlf=false") + args,
                          check=True, stdout=subprocess.PIPE).stdout


def contents(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()
                if not name.endswith("/")}


def write_with_hash(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as output:
        output.write(data)
    with open(path + ".sha256", "w") as output:
        output.write(hashlib.sha256(data).hexdigest())


def main(output):
    os.chdir(git("rev-parse", "--show-toplevel").decode().strip())
    index = []
    zips = []
    for folder in ADDONS:
        addon_xml = git("show", "HEAD:%saddon.xml" % (folder + "/" if folder else ""))
        root = ElementTree.fromstring(addon_xml)
        addon_id, version = root.get("id"), root.get("version")
        data = git("archive", "--format=zip", "--prefix=%s/" % addon_id,
                   "HEAD:" + folder if folder else "HEAD")
        path = os.path.join(output, addon_id, "%s-%s.zip" % (addon_id, version))
        if os.path.exists(path):
            with open(path, "rb") as published:
                published_data = published.read()
            if contents(published_data) != contents(data):
                sys.exit("%s %s is already published with other contents: "
                         "raise its version in addon.xml" % (addon_id, version))
            data = published_data
        zips.append((path, data))
        index.append(addon_xml.decode("utf-8").split("?>", 1)[1].strip())
        print("%s %s" % (addon_id, version))

    addons = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n%s\n</addons>\n'
              % "\n".join(index)).encode("utf-8")
    ElementTree.fromstring(addons)
    for path, data in zips:
        write_with_hash(path, data)
    write_with_hash(os.path.join(output, "addons.xml"), addons)
    # Git must not convert line endings here, or the hashes would not match.
    with open(os.path.join(output, ".gitattributes"), "w") as attributes:
        attributes.write("* -text")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(os.path.abspath(sys.argv[1]))
