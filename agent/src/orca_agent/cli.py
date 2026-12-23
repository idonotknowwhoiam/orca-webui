import argparse
from importlib.metadata import version


def main() -> None:
    parser = argparse.ArgumentParser(description="ORCA calculation agent")
    parser.add_argument("--version", action="version", version=version("orca-agent"))
    parser.parse_args()
    parser.print_help()
