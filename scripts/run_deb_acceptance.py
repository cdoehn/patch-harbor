"""Run the actual prepared DEB in a fresh supported Ubuntu AMD64 container."""
from __future__ import annotations
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.debian_package import UBUNTU_PROFILES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--ubuntu', choices=UBUNTU_PROFILES, required=True)
    parser.add_argument('--report-dir', type=Path, required=True)
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--apt-root', type=Path)
    args = parser.parse_args()
    report = args.report_dir.resolve(); report.mkdir(parents=True, exist_ok=True)
    image = 'patchharbor-deb-acceptance:' + args.ubuntu
    subprocess.run(['docker', 'build', '--platform=linux/amd64', '--build-arg', 'UBUNTU_VERSION=' + args.ubuntu,
                    '-f', str(ROOT / 'docker/Dockerfile.deb-acceptance'), '-t', image, str(ROOT / 'docker')], check=True)
    command = ['docker', 'run', '--rm', '--platform=linux/amd64', '--network=none',
               '-v', str(args.assets.resolve()) + ':/assets:ro',
               '-v', str(ROOT / 'scripts') + ':/proof:ro', '-v', str(report) + ':/reports']
    extra = []
    if args.previous:
        command += ['-v', str(args.previous.resolve()) + ':/previous.deb:ro']
        extra += ['--previous', '/previous.deb']
    if args.apt_root:
        command += ['-v', str(args.apt_root.resolve()) + ':/apt:ro']
        extra += ['--apt-root', '/apt']
    subprocess.run([*command, image, 'python3', '-I', '-B', '/proof/deb_container_acceptance.py',
                    '--assets', '/assets', '--ubuntu', args.ubuntu,
                    '--report', '/reports/ubuntu-' + args.ubuntu + '.json', *extra], check=True)


if __name__ == '__main__':
    main()
