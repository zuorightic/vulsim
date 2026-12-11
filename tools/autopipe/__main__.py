"""Maintenance commands for the AutoPipe compiler and model resources."""
import argparse
import json
from pathlib import Path
import subprocess

from .resources import ROOT, runtime, verify_models


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    p = commands.add_parser('build', help='build RTLzz from the checked-out source')
    p.add_argument('--build-dir', type=Path, default=ROOT / 'build/autopipe')
    p.add_argument('--jobs', type=int, default=4)
    commands.add_parser('check-models', help='verify frozen parameter identities and load both models')
    args = parser.parse_args()
    try:
        if args.command == 'build':
            from .compiler import build
            build(args.build_dir, args.jobs)
        else:
            manifest = verify_models()
            for platform in ['asap7', 'nangate45']:
                runtime(platform)
            print(json.dumps(dict(status='passed', platforms=['asap7', 'nangate45'],
                                  resources=len(manifest['files_sha256']), inference_backend_calls=0), indent=2))
    except (ValueError, KeyError, OSError, TimeoutError, subprocess.SubprocessError) as error:
        parser.exit(2, 'autopipe: ' + str(error) + '\n')


if __name__ == '__main__':
    main()
