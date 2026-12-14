"""Check both compatible wheels before downloading multi-GB PyTorch packages."""
import argparse
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

from pip._vendor.packaging.tags import sys_tags
from pip._vendor.packaging.utils import InvalidWheelFilename, parse_wheel_filename
from pip._vendor.packaging.version import Version


class WheelLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.extend(value for key, value in attrs if key == "href" and value)


def has_wheel(html, package, version, tags):
    parser = WheelLinks()
    parser.feed(html)
    for link in parser.links:
        filename = unquote(urlsplit(link).path.rsplit("/", 1)[-1])
        try:
            name, found_version, _, wheel_tags = parse_wheel_filename(filename)
        except InvalidWheelFilename:
            continue
        if name == package and found_version.base_version == Version(version).base_version and wheel_tags & tags:
            return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--index-url", required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    tags = set(sys_tags())
    for package in ("torch", "torchaudio"):
        url = f"{args.index_url.rstrip('/')}/{package}/"
        with urlopen(url, timeout=30) as response:
            html = response.read().decode("utf-8")
        if not has_wheel(html, package, args.version, tags):
            raise SystemExit(f"No compatible {package} {args.version} wheel at {url}. No packages downloaded.")
        print(f"Confirmed compatible wheel: {package} {args.version}", flush=True)


if __name__ == "__main__":
    main()
