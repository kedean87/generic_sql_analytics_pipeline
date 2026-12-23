import argparse
import csv
import json
from .core import load_config, run, export_views, history

def main():
    parser = argparse.ArgumentParser(description="Generic SQL analytics pipeline")
    parser.add_argument("command", choices=["run", "export", "history"])
    parser.add_argument("--config", required=True)
    parser.add_argument("--output", default="reports", help="Export directory")
    args = parser.parse_args()
    config = load_config(args.config)
    if args.command == "run":
        result = run(config)
    elif args.command == "export":
        result = export_views(config, args.output)
    else:
        result = history(config)
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
