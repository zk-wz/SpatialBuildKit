"""Docker side of SpatialBuildKit. Host code needs only Python 3.11 and Docker."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

KIT = Path(__file__).resolve().parent
SDK = 'spatial-android-sdk'
DEVICE = 'spatial-adb'
SEED = os.getenv('SBK_GRADLE_SEED', 'spatial-gradle-seed')
JDK = 'eclipse-temurin:17-jdk-noble@sha256:1f007816337aa8825999d48a14f2891baee0a52fafe572c17d0b88ddb4163158'
PLATFORM = ['--platform', 'linux/amd64']


def docker(*args, **kwargs):
    return subprocess.run(['docker', *args], check=True, **kwargs)


def inspect(kind, name):
    result = subprocess.run(['docker', kind, 'inspect', name], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    return json.loads(result.stdout)[0] if result.returncode == 0 else None


def mount(source, target, *, writable=False):
    return ['--mount', f'type=bind,src={source},dst={target}' + ('' if writable else ',readonly')]


def volumes(*specs):
    return [word for spec in specs for word in ('--volume', spec)]


def image(build=False):
    explicit = os.getenv('SBK_IMAGE')
    recipe = sha256((KIT / 'Dockerfile').read_bytes()).hexdigest()[:16]
    local = f'spatialbuildkit:{recipe}'
    if not build:
        if explicit:
            return explicit
        if inspect('image', local):
            return local
        published = (KIT / 'image.lock').read_text().strip()
        if inspect('image', published):
            return published
        pull = subprocess.run(['docker', 'pull', *PLATFORM, published], stdout=sys.stderr)
        if pull.returncode == 0:
            return published
        print('GHCR pull unavailable; building the pinned local recipe.', file=sys.stderr)
    docker('build', *PLATFORM, '--tag', local, KIT)
    return local


def init(tag, mode):
    args = volumes(f'{SDK}:/opt/android-sdk')
    if mode != 'cloud':
        args += volumes('spatial-android-identity:/identity')
    if mode == 'device':
        args += volumes('spatial-pico-cli:/opt/pico')
    docker('run', '--rm', *PLATFORM, '-u', '0', *mount(KIT, '/kit'), *args,
           tag, 'bash', '/kit/container/init.sh', mode)
    if mode == 'device':
        data_owner(tag, ['spatial-device:/state'])


def data_owner(tag, specs):
    # New named volumes start out owned by root. Never chown a host bind mount.
    docker('run', '--rm', *PLATFORM, '--network=none', '-u', '0', *volumes(*specs), tag,
           'chown', 'builder:builder', *(item.split(':')[1] for item in specs))


def live(name, tag, args, command):
    current = inspect('container', name)
    if current:
        if current['Config']['Labels'].get('org.spatialbuildkit.owner') != 'sbk':
            raise SystemExit(f'Container name is already in use: {name}')
        if current['Config']['Image'] != tag or current['Config']['Labels'].get('org.spatialbuildkit.args') != fingerprint(args):
            raise SystemExit(f'Container settings changed; run sbk stop first: {name}')
        if not current['State']['Running']:
            docker('start', name, stdout=subprocess.DEVNULL)
    else:
        docker('run', '-d', '--init', '--name', name, *PLATFORM,
               '--label=org.spatialbuildkit.owner=sbk', f'--label=org.spatialbuildkit.args={fingerprint(args)}',
               *args, tag, *command, stdout=subprocess.DEVNULL)


def fingerprint(args):
    return sha256(json.dumps(list(map(str, args))).encode()).hexdigest()[:16]


def stop(name):
    data = inspect('container', name)
    if not data:
        return
    if data['Config']['Labels'].get('org.spatialbuildkit.owner') != 'sbk':
        raise SystemExit(f'Not a SpatialBuildKit container: {name}')
    if data['State']['Running']:
        docker('stop', '--timeout=15', name)
    docker('rm', name)


def device(tag, command, args):
    shared = [*volumes(f'{SDK}:/opt/android-sdk:ro', 'spatial-pico-cli:/opt/pico:ro',
                       'spatial-device:/state'), '-e', 'HOME=/state', '-e', 'PICO_HOME=/state/pico/toolbox',
              '-e', 'JAVA_HOME=/opt/pico/jdk-21.0.13.1',
              '-e', 'PATH=/state/.local/bin:/opt/pico/jdk-21.0.13.1/bin:/opt/pico/bin:/opt/android-sdk/platform-tools:/usr/bin']
    device_commands = {'adb', 'app', 'device', 'files', 'log', 'shell', 'capture', 'scene-inspector',
                       'perf', 'camera', 'interact', 'app-function', 'accessibility', 'url'}
    if command == 'adb' or (args and args[0] in device_commands):
        usb = os.getenv('SBK_USB')
        access = [] if not usb else ['--device', usb, '--group-add', str(Path(usb).stat().st_gid)]
        live(DEVICE, tag, [*shared, *access], ['adb', '-P', '5037', 'nodaemon', 'server'])
        shared += ['--network', f'container:{DEVICE}']
    cwd = Path.cwd()
    # Only the active project is shared, never the host home, SSH keys or Docker socket.
    if cwd != Path.home() and cwd.parent != cwd:
        project = str(cwd) if os.name == 'posix' else '/project'
        shared += [*mount(cwd, project, writable=True), '-w', project]
    tty = ['-t'] if sys.stdin.isatty() and sys.stdout.isatty() else []
    docker('run', '--rm', '--init', '-i', *tty, *PLATFORM, *shared, tag,
           'pico-cli' if command == 'pico' else 'adb', *args)


class Builder:
    def __init__(self, root, name):
        self.root = root
        self.input_volume = f'spatial-{name}-inputs'
        self.name = f'sbk-{name}-{fingerprint([root])[:10]}'

    def start(self, tag):
        self.tag = tag
        specs = [self.name + '-work:/work', self.name + '-state:/state',
                 'spatial-gradle-dists:/dists', 'spatial-crates:/registry']
        args = [*mount(self.root, '/source'), *mount(KIT, '/kit'), *volumes(*specs,
                f'{SDK}:/opt/android-sdk:ro', f'{self.input_volume}:/inputs:ro',
                'spatial-android-identity:/identity:ro', f'{SEED}:/shared:ro'),
                '-e', 'HOME=/state/home', '-e', 'GRADLE_USER_HOME=/state/gradle',
                '-e', 'CARGO_HOME=/state/cargo', '-e', 'SPATIAL_INPUTS=/inputs',
                '-e', f'SPATIAL_JOBS={os.getenv("SPATIAL_JOBS", "4")}',
                '-e', 'GRADLE_OPTS=-Dorg.gradle.workers.max=4', '-w', '/work']
        if not inspect('container', self.name):
            data_owner(tag, specs)
        live(self.name, tag, args, ['sleep', 'infinity'])

    def run(self, *args):
        docker('exec', '-i', self.name, 'bash', '/kit/container/run.sh', *args)

    def export(self, src, dest):
        docker('cp', f'{self.name}:{src}', dest)

    def seed(self):
        # Publish once. Never mutate a seed while another Gradle process may be reading it.
        self.run('bash', '-c', 'cd "$GRADLE_USER_HOME"; test -d caches/modules-2')
        docker('run', '--rm', *PLATFORM, '--network=none', '--user=0',
               *volumes(self.name + '-state:/state:ro', f'{SEED}:/seed'), self.tag,
               'bash', '-euc', 'exec 9>/seed/.lock; flock 9; test ! -d /seed/modules-2 || exit 0; '
               'rsync -a --exclude="*.lock" --exclude=gc.properties /state/gradle/caches/modules-2/ /seed/.next/; '
               'mv /seed/.next /seed/modules-2')


def cloud_build(path):
    args = []
    for folder in ('platforms/android-36', 'build-tools/35.0.0', 'licenses'):
        args.extend(['--mount', f'type=volume,src={SDK},dst=/sdk/{folder},volume-subpath={folder},readonly'])
    # No producer, repository parent, NDK, credentials, existing Gradle home or extra flags.
    uid = f'{os.getuid()}:{os.getgid()}' if os.name == 'posix' else '1000:1000'
    docker('run', '--rm', '--init', *PLATFORM, '--user', uid, *args,
           *mount(path, '/project', writable=True), '-w', '/project', '-e', 'HOME=/tmp',
           '-e', 'ANDROID_HOME=/sdk', '-e', 'GRADLE_USER_HOME=/tmp/gradle',
           '-e', 'JAVA_TOOL_OPTIONS=-Duser.home=/tmp -XX:ActiveProcessorCount=4',
           JDK, './gradlew', 'assembleRelease')
