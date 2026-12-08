#!/usr/bin/env python3
import argparse, difflib, getpass, glob, grp, hashlib, hmac, json, os, platform, re, secrets, shlex, shutil, socket
import subprocess, sys, tempfile, textwrap, threading, time, urllib.error, urllib.parse, urllib.request, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "3.1"
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "icaro")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
SELF_PATH = os.path.abspath(__file__)
DEFAULTS = {
    "base": "", "origin": "", "page": "",
    "project": "~/proyectos/mi-app", "backend": "bwrap", "cmd": "pytest -q || npm test",
    "image": "docker.io/library/python:3.12-slim",
    "copy_repo": True, "writable": True, "exec_tests": True, "no_net": True, "apply": False, "confirm": True,
    "port": 8787, "token": "", "configurado": False,
    "ampliado": "", "rutas_ro": [], "rutas_rw": [], "tiempo": 180, "memoria": "", "aviso": 0,
    "lab": {"modelo": "ollama:qwen2.5-coder:7b", "url": "", "pasos": 30, "aprobar": "comandos", "accesos": []},
    "sesion": {"modelo": "", "aprobar": "todo", "accesos": [], "pasos": 40},
}
PERM_LETTERS = [("r", "copy_repo"), ("w", "writable"), ("x", "exec_tests"), ("n", "no_net"), ("a", "apply"), ("c", "confirm")]
BACKENDS = {"bwrap": "bubblewrap", "firejail": "firejail", "podman": "podman", "worktree": "git", "host": "bash"}
ENGINE_BIN = {"bwrap": "bwrap", "firejail": "firejail", "podman": "podman", "worktree": "git", "host": "bash"}
AMPLIADO = [("g", "gpu", "GPU (/dev/dri, NVIDIA, ROCm)"), ("p", "pantalla", "Pantalla (X11 / Wayland)"), ("s", "sonido", "Sonido (PipeWire / PulseAudio)"),
            ("u", "usb", "USB y puertos serie"), ("v", "cámara", "Cámara (/dev/video*)")]
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target", ".icaro-backup", ".cache", ".idea", ".vscode",
             ".mypy_cache", ".pytest_cache", "coverage"}
MAX_TREE = 3000
MAX_READ = 400000
MAX_BODY = 20 * 1024 * 1024
MAX_OUTPUT = 20000

ORANGE, AMBER, RED, DEEP, BONE, DIM, INK = (242, 138, 36), (255, 186, 84), (224, 69, 43), (122, 28, 18), (245, 242, 235), (128, 118, 108), (11, 10, 9)
COLOR = (sys.stdout.isatty() or os.environ.get("ICARO_COLOR") == "1") and not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"


def paint(text, fg=None, bold=False, force=False):
    if not (COLOR or force) or fg is None:
        return text
    return "\x1b[" + ("1;" if bold else "") + "38;2;%d;%d;%dm" % fg + text + "\x1b[0m"


def say(text="", fg=None, bold=False):
    print(paint(text, fg, bold), flush=True)



AVISO_VERSION = 1
AVISO = [
    "Las IAs pueden cometer errores, modificar archivos o ejecutar comandos no deseados.",
    "Revisar cada cambio y elegir qué accesos concedes es responsabilidad tuya.",
    "Proyecto Ícaro se ofrece tal cual, sin garantías.",
]


def show_aviso():
    say()
    say("  ▲ AVISO DE RESPONSABILIDAD", RED, True)
    say("  " + "─" * 64, DEEP)
    for line in AVISO:
        say("  " + line, BONE)
    say("  " + "─" * 64, DEEP)


def require_aviso(cfg, force=False):
    show_aviso()
    if cfg.get("aviso") == AVISO_VERSION and not force:
        return True
    if not sys.stdin.isatty():
        say("  Ejecuta icaro en una terminal para aceptar el aviso.", RED, True)
        return False
    try:
        accepted = input(paint("  Escribe «acepto» para continuar: ", ORANGE, True)).strip().lower() == "acepto"
    except EOFError:
        accepted = False
    if not accepted:
        say("  Sin aceptar el aviso no se continúa.", RED, True)
        return False
    if not force:
        cfg["aviso"] = AVISO_VERSION
        save_config(cfg)
    return True


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            cfg.update(json.load(fh))
    except (FileNotFoundError, ValueError):
        pass
    cfg["lab"] = dict(DEFAULTS["lab"], **(cfg.get("lab") if isinstance(cfg.get("lab"), dict) else {}))
    cfg["sesion"] = dict(DEFAULTS["sesion"], **(cfg.get("sesion") if isinstance(cfg.get("sesion"), dict) else {}))
    for key in ("rutas_ro", "rutas_rw"):
        cfg[key] = list(cfg.get(key) or [])
    if not cfg["token"]:
        cfg["token"] = secrets.token_urlsafe(18)
    return cfg


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


def perms_code(cfg):
    return "".join(letter if cfg[key] else "-" for letter, key in PERM_LETTERS)


def apply_perms_code(cfg, code):
    for letter, key in PERM_LETTERS:
        cfg[key] = letter in code


def amp(cfg, letter):
    return letter in (cfg.get("ampliado") or "")


def amp_names(cfg):
    return [name for letter, name, _ in AMPLIADO if amp(cfg, letter)]


def split_paths(text):
    if isinstance(text, list):
        return text
    return [p.strip() for p in str(text or "").split(",") if p.strip() and p.strip() != "-"]


def project_path(cfg):
    return os.path.abspath(os.path.expanduser(cfg["project"]))


def ask(label, default):
    try:
        value = input(rl_safe(paint("  " + label, RED, True) + paint(" [" + str(default) + "] ", DIM)))
    except EOFError:
        value = ""
    return value.strip() or str(default)


def ask_yes(label, default):
    answer = ask(label + " (s/n)", "s" if default else "n").lower()
    return answer in ("s", "si", "sí", "y", "yes")


def interactive_config(cfg):
    if not require_aviso(cfg):
        raise SystemExit(1)
    say()
    say("  C O N F I G U R A C I Ó N", ORANGE, True)
    say("  " + "─" * 40, DEEP)
    cfg["project"] = ask("Proyecto", cfg["project"])
    backend = ask("Motor (bwrap/firejail/podman/worktree/host)", cfg["backend"])
    if backend == "host" and cfg["backend"] != "host":
        say("  host ejecuta las pruebas en una copia temporal SIN aislamiento: tienen acceso a todo tu usuario.", RED, True)
        backend = "host" if ask_yes("¿Usar host de todos modos? La responsabilidad es tuya", False) else cfg["backend"]
    cfg["backend"] = backend if backend in BACKENDS else cfg["backend"]
    cfg["cmd"] = ask("Comando de prueba", cfg["cmd"])
    if cfg["backend"] == "podman":
        cfg["image"] = ask("Imagen de podman", cfg["image"])
    cfg["copy_repo"] = ask_yes("Copiar repositorio al sandbox", cfg["copy_repo"])
    cfg["writable"] = ask_yes("Escritura en sandbox", cfg["writable"])
    cfg["exec_tests"] = ask_yes("Ejecutar pruebas", cfg["exec_tests"])
    cfg["no_net"] = ask_yes("Sin red durante las pruebas", cfg["no_net"])
    cfg["apply"] = ask_yes("Aplicar cambios", cfg["apply"])
    cfg["confirm"] = ask_yes("Confirmar antes de aplicar", cfg["confirm"])
    if ask_yes("Permisos ampliados (GPU, pantalla, sonido, USB, cámara, rutas)", bool(cfg["ampliado"] or cfg["rutas_ro"] or cfg["rutas_rw"])):
        ampliado_config(cfg)
    cfg["configurado"] = True
    return cfg


def ampliado_config(cfg):
    say()
    say("  Cada permiso ampliado da a las pruebas acceso real a tu hardware o a tus carpetas. La responsabilidad es tuya.", AMBER)
    say("  P E R M I S O S   A M P L I A D O S", ORANGE, True)
    say("  " + "─" * 40, DEEP)
    cfg["ampliado"] = "".join(letter for letter, _, label in AMPLIADO if ask_yes(label, amp(cfg, letter)))
    cfg["rutas_ro"] = split_paths(ask("Rutas de solo lectura (separadas por comas)", ", ".join(cfg["rutas_ro"]) or "-"))
    cfg["rutas_rw"] = split_paths(ask("Rutas con escritura (separadas por comas)", ", ".join(cfg["rutas_rw"]) or "-"))
    try:
        cfg["tiempo"] = max(10, int(ask("Tiempo máximo por prueba (s)", cfg["tiempo"])))
    except ValueError:
        pass
    mem = ask("Memoria máxima (ej. 4G; - = sin límite)", cfg["memoria"] or "-")
    cfg["memoria"] = "" if mem == "-" else mem
    return cfg



def _cubic(p0, p1, p2, p3, steps=24):
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1 - t
        pts.append((u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
                    u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1]))
    return pts


def _path_points(d):
    tokens = re.findall(r"[MCclLz]|-?\d*\.?\d+", d)
    pts, cur, cmd, i = [], (0.0, 0.0), None, 0
    while i < len(tokens):
        if tokens[i] in "MCclLz":
            cmd = tokens[i]
            i += 1
            if cmd == "z":
                continue
        nums = lambda n: [float(x) for x in tokens[i:i + n]]
        if cmd == "M":
            cur = tuple(nums(2)); pts.append(cur); i += 2
        elif cmd in ("C", "c"):
            v = nums(6)
            if cmd == "c":
                v = [v[0] + cur[0], v[1] + cur[1], v[2] + cur[0], v[3] + cur[1], v[4] + cur[0], v[5] + cur[1]]
            pts += _cubic(cur, (v[0], v[1]), (v[2], v[3]), (v[4], v[5]))
            cur = (v[4], v[5]); i += 6
        elif cmd in ("l", "L"):
            v = nums(2)
            cur = (cur[0] + v[0], cur[1] + v[1]) if cmd == "l" else (v[0], v[1])
            pts.append(cur); i += 2
        else:
            i += 1
    return pts


def _inside(poly, x, y):
    hit, j = False, len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


def _near(poly, x, y, r, closed=False):
    segs = list(zip(poly, poly[1:] + ([poly[0]] if closed else [])))
    for (ax, ay), (bx, by) in segs:
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1)))
        if (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2 <= r * r:
            return True
    return False


WING = _path_points("M60.5 60.5C59 42.5 48.2 26.8 19.5 17.8c7.4 5.2 12.8 10.6 16.4 15.8l-13.2-3.4c6.1 5.1 11.6 9.2 16.5 12.2l-12.4-1.5c5.8 4.8 11.4 8.2 16.9 10.5l-10.2-.4c6.6 4.4 15 7.4 27 9.5z")
FEATHERS = [_path_points(d) for d in ("M56.5 55.5C49 44.5 39.5 34.8 25.5 24.5", "M54 57C46 48.5 38 41.5 26 34.5", "M51 58.2C44 52.8 37.5 48.5 28.5 44.5")]
RAYS = [((23, 4.5), (23, 9.5)), ((23, 36.5), (23, 41.5)), ((4.5, 23), (9.5, 23)), ((36.5, 23), (41.5, 23)),
        ((9.9, 9.9), (13.5, 13.5)), ((36.1, 9.9), (32.5, 13.5)), ((9.9, 36.1), (13.5, 32.5))]
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def logo_pixels(size=40):
    scale = 64.0 / size
    grid = []
    for py in range(size):
        row = []
        for px in range(size):
            x, y = (px + 0.5) * scale, (py + 0.5) * scale
            color = None
            dsun = ((x - 23) ** 2 + (y - 23) ** 2) ** 0.5
            if _inside(WING, x, y):
                color = INK if any(_near(f, x, y, 1.1) for f in FEATHERS) else _mix(BONE, AMBER, max(0.0, (y - 30) / 40))
            elif _near(WING, x, y, 1.9, closed=True):
                color = INK if dsun <= 12.5 else None
            elif dsun <= 10.2:
                color = _mix(AMBER, RED, min(1.0, max(0.0, (y - 13) / 20)))
            elif any(_near([a, b], x, y, 1.35) for a, b in RAYS):
                color = ORANGE
            else:
                glow = max(0.0, 1 - (dsun - 10) / 15)
                if glow * 16 > BAYER[py % 4][px % 4] + 6:
                    color = DEEP
            row.append(color)
        grid.append(row)
    return grid


def logo_lines(size=40):
    grid = logo_pixels(size)
    lines = []
    for y in range(0, size, 2):
        out = ""
        for x in range(size):
            top, bottom = grid[y][x], grid[y + 1][x] if y + 1 < size else None
            if not COLOR:
                out += "#" if (top or bottom) else " "
            elif top and bottom:
                out += "\x1b[38;2;%d;%d;%dm\x1b[48;2;%d;%d;%dm▀\x1b[0m" % (top + bottom)
            elif top:
                out += "\x1b[38;2;%d;%d;%dm▀\x1b[0m" % top
            elif bottom:
                out += "\x1b[38;2;%d;%d;%dm▄\x1b[0m" % bottom
            else:
                out += " "
        lines.append(out)
    return lines


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def system_info():
    osr = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', _read("/etc/os-release"), re.M))
    mem = dict(re.findall(r"^(\w+):\s+(\d+)", _read("/proc/meminfo"), re.M))
    cpu = re.search(r"model name\s*:\s*(.+)", _read("/proc/cpuinfo"))
    up = _read("/proc/uptime").split()
    total, avail = int(mem.get("MemTotal", 0)) / 1048576, int(mem.get("MemAvailable", 0)) / 1048576
    uptime = ""
    if up:
        mins = int(float(up[0]) // 60)
        uptime = ("%d h " % (mins // 60) if mins >= 60 else "") + "%d min" % (mins % 60)
    desktop = " · ".join(v for v in (os.environ.get("XDG_CURRENT_DESKTOP"), os.environ.get("XDG_SESSION_TYPE")) if v)
    return [
        ("SO", (osr.get("PRETTY_NAME") or platform.system()) + " " + platform.machine()),
        ("KERNEL", platform.release()),
        ("ACTIVO", uptime),
        ("SHELL", os.path.basename(os.environ.get("SHELL", "")) or "—"),
        ("ESCRITORIO", desktop or "—"),
        ("CPU", (cpu.group(1).strip() if cpu else platform.processor() or "—") + " (%d)" % (os.cpu_count() or 1)),
        ("MEMORIA", "%.1f / %.1f GiB" % (total - avail, total) if total else "—"),
    ]


def ollama_status():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=0.4) as res:
            models = json.load(res).get("models", [])
        return "activo · %d modelo(s)" % len(models), True
    except Exception:
        return "no detectado", False


def gpu_vendors():
    names = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}
    found = {names.get(_read(p).strip().lower(), _read(p).strip().lower()) for p in glob.glob("/sys/class/drm/card*/device/vendor")}
    if os.path.exists("/dev/nvidia0") or shutil.which("nvidia-smi"):
        found.add("nvidia")
    return sorted(v for v in found if v)


def show_panel(cfg, serving=False):
    user = getpass.getuser()
    host = socket.gethostname()
    engine_ok = shutil.which(ENGINE_BIN[cfg["backend"]]) is not None
    project = project_path(cfg)
    ollama, ollama_ok = ollama_status()
    gpus = gpu_vendors()
    mark = lambda ok: paint("●", ORANGE if ok else RED)
    rule = paint("─" * 44, DEEP)
    rows = [
        paint("Í C A R O", ORANGE, True) + paint("  ·  v" + VERSION, DIM),
        paint(user, RED, True) + paint("@", DIM) + paint(host, BONE, True),
        rule,
    ]
    rows += [paint(k.ljust(11), RED, True) + paint(v, BONE) for k, v in system_info()]
    rows.append(rule)
    rows += [
        paint("MOTOR".ljust(11), ORANGE, True) + mark(engine_ok) + " " + paint(cfg["backend"], RED if cfg["backend"] == "host" else BONE, cfg["backend"] == "host")
        + (paint("  sin aislamiento", RED) if cfg["backend"] == "host" else "") + ("" if engine_ok else paint("  " + install_hint(BACKENDS[cfg["backend"]]), DIM)),
        paint("PROYECTO".ljust(11), ORANGE, True) + mark(os.path.isdir(project)) + " " + paint(project.replace(os.path.expanduser("~"), "~", 1), BONE),
        paint("PRUEBA".ljust(11), ORANGE, True) + paint(cfg["cmd"] or "—", BONE),
        paint("PERMISOS".ljust(11), ORANGE, True) + paint(perms_code(cfg), BONE) + paint("  r w x n a c", DIM),
        paint("OLLAMA".ljust(11), ORANGE, True) + mark(ollama_ok) + " " + paint(ollama, BONE),
        paint("GPU".ljust(11), ORANGE, True) + mark(bool(gpus)) + " " + paint(", ".join(gpus) or "no detectada", BONE),
        paint("AMPLIADO".ljust(11), ORANGE, True) + (paint(" · ".join(amp_names(cfg)), RED, True) if cfg["ampliado"] else paint("—", DIM))
        + (paint("  +%d ruta(s)" % (len(cfg["rutas_ro"]) + len(cfg["rutas_rw"])), AMBER) if cfg["rutas_ro"] or cfg["rutas_rw"] else ""),
        paint("LÍMITES".ljust(11), ORANGE, True) + paint("%d s · %s" % (cfg["tiempo"], cfg["memoria"] or "memoria sin límite"), BONE),
    ]
    if serving:
        rows += [
            paint("PUENTE".ljust(11), ORANGE, True) + paint("http://127.0.0.1:%d" % cfg["port"], BONE),
            paint("ORIGEN".ljust(11), ORANGE, True) + paint(cfg["origin"] or "—", BONE),
            paint("TOKEN".ljust(11), ORANGE, True) + paint(cfg["token"], AMBER, True),
        ]
    rows.append("")
    rows.append("".join(paint("███", c) for c in (INK, DEEP, RED, ORANGE, AMBER, BONE)))
    art = logo_lines()
    height = max(len(art), len(rows))
    art += [" " * 40] * (height - len(art))
    pad_top = max(0, (height - len(rows)) // 2)
    rows = [""] * pad_top + rows + [""] * (height - len(rows) - pad_top)
    print()
    for left, right in zip(art, rows):
        print("  " + left + "   " + right)
    print(flush=True)



PACKAGE_MANAGERS = [
    ("pacman", ["pacman", "-S", "--needed", "--noconfirm"]),
    ("apt-get", ["apt-get", "install", "-y"]),
    ("dnf", ["dnf", "install", "-y"]),
    ("zypper", ["zypper", "--non-interactive", "install"]),
    ("apk", ["apk", "add"]),
    ("xbps-install", ["xbps-install", "-Sy"]),
    ("emerge", ["emerge", "--ask=n", "--noreplace"]),
]
PKG_RENAME = {
    "emerge": {"bubblewrap": "sys-apps/bubblewrap", "firejail": "sys-apps/firejail", "podman": "app-containers/podman", "git": "dev-vcs/git",
               "bash": "app-shells/bash", "unzip": "app-arch/unzip"},
}


def root_prefix():
    if os.geteuid() == 0:
        return []
    return ["doas"] if not shutil.which("sudo") and shutil.which("doas") else ["sudo"]


def package_manager():
    for name, cmd in PACKAGE_MANAGERS:
        if shutil.which(name):
            return name, root_prefix() + cmd
    return None, None


def pkg_name(pm, name):
    return PKG_RENAME.get(pm, {}).get(name, name)


def install_hint(name):
    pm, cmd = package_manager()
    if not pm:
        return "instala «%s» con el gestor de paquetes de tu distribución" % name
    return " ".join(cmd + [pkg_name(pm, name)])


def need(binary):
    if shutil.which(binary) is None:
        pkg = {"bwrap": "bubblewrap"}.get(binary, binary)
        raise RuntimeError("Falta '%s'. Instálalo: %s" % (binary, install_hint(pkg)))


def ensure_engine(cfg):
    binary = ENGINE_BIN[cfg["backend"]]
    if shutil.which(binary) or not sys.stdin.isatty():
        return
    pm, cmd = package_manager()
    if pm and ask_yes("Falta %s. ¿Instalarlo con %s?" % (BACKENDS[cfg["backend"]], pm), True):
        subprocess.run(cmd + [pkg_name(pm, BACKENDS[cfg["backend"]])])


def can_unshare_net():
    return shutil.which("unshare") is not None and subprocess.run(["unshare", "-rn", "true"], capture_output=True).returncode == 0


def hw_access(cfg):
    run = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    devs, socks, env = [], [], {}
    if amp(cfg, "g"):
        devs += glob.glob("/dev/dri") + glob.glob("/dev/nvidia*") + glob.glob("/dev/kfd")
    if amp(cfg, "u"):
        devs += glob.glob("/dev/bus/usb") + glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")
    if amp(cfg, "v"):
        devs += glob.glob("/dev/video*") + glob.glob("/dev/media*")
    if amp(cfg, "p"):
        if os.environ.get("DISPLAY") and os.path.isdir("/tmp/.X11-unix"):
            socks.append("/tmp/.X11-unix")
            env["DISPLAY"] = os.environ["DISPLAY"]
            xauth = os.environ.get("XAUTHORITY")
            if xauth and os.path.exists(xauth):
                socks.append(xauth)
                env["XAUTHORITY"] = xauth
        wayland = os.environ.get("WAYLAND_DISPLAY")
        if wayland and os.path.exists(os.path.join(run, wayland)):
            socks.append(os.path.join(run, wayland))
            env.update({"WAYLAND_DISPLAY": wayland, "XDG_RUNTIME_DIR": run})
    if amp(cfg, "s"):
        for name in ("pipewire-0", "pulse/native"):
            path = os.path.join(run, name)
            if os.path.exists(path):
                socks.append(path)
                env["XDG_RUNTIME_DIR"] = run
        if os.path.exists(os.path.join(run, "pulse/native")):
            env["PULSE_SERVER"] = "unix:" + os.path.join(run, "pulse/native")
    socks += [p for p in cfg.get("sockets") or [] if os.path.exists(p)]
    paths = lambda key: [p for p in (os.path.abspath(os.path.expanduser(x)) for x in cfg.get(key) or []) if os.path.exists(p)]
    return sorted(set(devs)), socks, env, paths("rutas_ro"), paths("rutas_rw")


def sandbox_argv(cfg, work, cmd):
    backend, no_net, writable = cfg["backend"], cfg["no_net"], cfg["writable"]
    devs, socks, env, ro, rw = hw_access(cfg)
    if backend == "bwrap":
        need("bwrap")
        home = os.path.expanduser("~")
        argv = ["bwrap", "--ro-bind", "/usr", "/usr"]
        for path in ("/bin", "/sbin", "/lib", "/lib64", "/etc", os.path.join(home, ".local"), os.path.join(home, ".nvm")):
            argv += ["--ro-bind-try", path, path]
        argv += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--unshare-pid", "--die-with-parent", "--setenv", "HOME", "/work"]
        if no_net:
            argv.append("--unshare-net")
        if amp(cfg, "g") or amp(cfg, "u") or amp(cfg, "v"):
            argv += ["--ro-bind-try", "/sys", "/sys", "--ro-bind-try", "/run/udev", "/run/udev"]
        for dev in devs:
            argv += ["--dev-bind", dev, dev]
        for sock in socks:
            argv += ["--ro-bind", sock, sock]
        if not amp(cfg, "p"):
            argv += ["--unsetenv", "DISPLAY", "--unsetenv", "WAYLAND_DISPLAY"]
        for key, value in env.items():
            argv += ["--setenv", key, value]
        for path in ro:
            argv += ["--ro-bind", path, path]
        for path in rw:
            argv += ["--bind", path, path]
        argv += ["--bind" if writable else "--ro-bind", work, "/work", "--chdir", "/work", "/bin/bash", "-c", cmd]
        return argv, no_net
    if backend == "firejail":
        need("firejail")
        argv = ["firejail", "--quiet", "--private=" + work]
        for letter, flag in (("g", "--no3d"), ("s", "--nosound"), ("v", "--novideo"), ("u", "--nou2f")):
            if not amp(cfg, letter):
                argv.append(flag)
        if no_net:
            argv.append("--net=none")
        if not writable:
            argv.append("--read-only=~")
        return argv + ["bash", "-c", "cd ~ && " + cmd], no_net
    if backend == "podman":
        need("podman")
        argv = ["podman", "run", "--rm", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "-v", work + ":/work:" + ("Z" if writable else "ro,Z"), "-w", "/work"]
        if no_net:
            argv.append("--network=none")
        cdi = glob.glob("/etc/cdi/*nvidia*") + glob.glob("/var/run/cdi/*nvidia*")
        if any(d.startswith("/dev/nvidia") for d in devs) and cdi:
            argv += ["--device", "nvidia.com/gpu=all"]
            devs = [d for d in devs if not d.startswith("/dev/nvidia")]
        for dev in devs:
            argv += ["--device", dev]
        if devs or socks:
            argv += ["--group-add", "keep-groups", "--security-opt", "label=disable"]
        for sock in socks:
            argv += ["-v", sock + ":" + sock + ":ro"]
        for key, value in env.items():
            argv += ["-e", key + "=" + value]
        for key in cfg.get("entorno") or {}:
            argv += ["-e", key]
        for path in ro:
            argv += ["-v", path + ":" + path + ":ro"]
        for path in rw:
            argv += ["-v", path + ":" + path]
        return argv + [cfg["image"], "sh", "-c", cmd], no_net
    cd_cmd = "cd -- %s && %s" % (shlex.quote(work), cmd)
    if no_net:
        if not can_unshare_net():
            raise RuntimeError("unshare no puede aislar la red aquí: desactiva 'n' (sin red) o usa bwrap.")
        return ["unshare", "-rn", "bash", "-c", cd_cmd], True
    return ["bash", "-c", cd_cmd], False


def limit_argv(cfg, argv):
    mem = (cfg.get("memoria") or "").strip()
    if mem and shutil.which("systemd-run") and os.environ.get("XDG_RUNTIME_DIR"):
        return ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=" + mem, "--"] + argv
    return argv


def make_sandbox(cfg):
    project = project_path(cfg)
    if cfg["backend"] == "worktree":
        need("git")
        work = tempfile.mkdtemp(prefix="icaro-wt-")
        os.rmdir(work)
        run = subprocess.run(["git", "-C", project, "worktree", "add", "--detach", "--quiet", work, "HEAD"], capture_output=True, text=True)
        if run.returncode != 0:
            raise RuntimeError("git worktree falló: " + run.stderr.strip())
        return work, lambda: subprocess.run(["git", "-C", project, "worktree", "remove", "--force", work], capture_output=True)
    work = tempfile.mkdtemp(prefix="icaro-sb-")
    if cfg["copy_repo"] and os.path.isdir(project):
        shutil.copytree(project, work, dirs_exist_ok=True, symlinks=True)
    return work, lambda: shutil.rmtree(work, ignore_errors=True)


def clean_files(raw):
    if not isinstance(raw, dict) or not raw or len(raw) > 300:
        raise ValueError("Se espera 'files' con entre 1 y 300 archivos.")
    out = {}
    for rel, content in raw.items():
        if not isinstance(rel, str) or not isinstance(content, str):
            raise ValueError("Cada archivo debe ser ruta: texto.")
        parts = rel.replace("\\", "/").split("/")
        if rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
            raise ValueError("Ruta no permitida: " + rel)
        out["/".join(parts)] = content
    return out


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()


def write_files(root, files):
    for rel, content in files.items():
        dest = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(content)


def summarize(cfg, files):
    report, chunks = [], []
    for rel in sorted(files):
        old = _read(os.path.join(project_path(cfg), *rel.split("/"))) if os.path.exists(os.path.join(project_path(cfg), *rel.split("/"))) else None
        new = files[rel]
        estado = "nuevo" if old is None else ("igual" if old == new else "modificado")
        report.append({"path": rel, "estado": estado})
        if estado != "igual":
            chunks.extend(difflib.unified_diff((old or "").splitlines(True), new.splitlines(True), "a/" + rel, "b/" + rel))
    return report, "".join(chunks)[:60000]


def run_test(cfg, files):
    work, cleanup = make_sandbox(cfg)
    try:
        write_files(work, files)
        if cfg["exec_tests"] and cfg["cmd"]:
            argv, net_blocked = sandbox_argv(cfg, work, cfg["cmd"])
            limit = int(cfg.get("tiempo") or 180)
            try:
                proc = subprocess.run(limit_argv(cfg, argv), cwd=work, capture_output=True, text=True, errors="replace", timeout=limit)
                code, out, err = proc.returncode, proc.stdout, proc.stderr
            except subprocess.TimeoutExpired:
                code, out, err = 124, "", "Tiempo agotado (%d s)." % limit
        else:
            code, out, err, net_blocked = 0, "Ejecución de pruebas desactivada.", "", cfg["no_net"]
        report, diff = summarize(cfg, files)
        return {"returncode": code, "stdout": out[-MAX_OUTPUT:], "stderr": err[-MAX_OUTPUT:],
                "archivos": report, "diff": diff, "red_bloqueada": net_blocked}
    finally:
        cleanup()


def project_tree(cfg):
    root = project_path(cfg)
    if not os.path.isdir(root):
        raise RuntimeError("No existe el proyecto: " + root)
    files, truncated = [], False
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not os.path.islink(os.path.join(base, d)))
        for name in sorted(names):
            full = os.path.join(base, name)
            if os.path.islink(full) or not os.path.isfile(full) or os.path.getsize(full) > MAX_READ:
                continue
            if len(files) >= MAX_TREE:
                truncated = True
                break
            files.append({"path": os.path.relpath(full, root).replace(os.sep, "/"), "size": os.path.getsize(full)})
        if truncated:
            break
    return {"root": os.path.basename(root), "files": files, "truncated": truncated}


def read_project(cfg, paths):
    if not isinstance(paths, list) or not 0 < len(paths) <= 60:
        raise ValueError("Se esperan entre 1 y 60 rutas.")
    root = os.path.realpath(project_path(cfg))
    out = {}
    for raw in paths:
        try:
            rel = next(iter(clean_files({raw: ""})))
        except (ValueError, TypeError):
            continue
        full = os.path.realpath(os.path.join(root, *rel.split("/")))
        if not full.startswith(root + os.sep) or not os.path.isfile(full) or os.path.getsize(full) > MAX_READ:
            continue
        with open(full, "rb") as fh:
            data = fh.read()
        if b"\0" not in data[:4096]:
            out[rel] = data.decode("utf-8", errors="replace")
    return {"files": out}


def apply_files(cfg, files):
    project = project_path(cfg)
    backup = os.path.join(project, ".icaro-backup", time.strftime("%Y%m%d-%H%M%S"))
    used = False
    for rel in files:
        dest = os.path.join(project, *rel.split("/"))
        if os.path.exists(dest):
            target = os.path.join(backup, *rel.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(dest, target)
            used = True
    write_files(project, files)
    return {"aplicados": sorted(files), "respaldo": backup if used else None}



def make_handler(cfg):
    origin = cfg["origin"].rstrip("/")
    hosts = ("127.0.0.1:%d" % cfg["port"], "localhost:%d" % cfg["port"])
    lock = threading.Lock()
    last = {"digest": None}

    class Handler(BaseHTTPRequestHandler):
        server_version = "Icaro/" + VERSION

        def log_message(self, fmt, *args):
            if BRIDGE_QUIET:
                return
            sys.stderr.write(paint("  ▸ ", ORANGE) + paint(fmt % args, DIM) + "\n")

        def reply(self, code, data):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            if self.headers.get("Origin", "").rstrip("/") == origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def allowed(self, needs_json):
            if self.headers.get("Host", "") not in hosts:
                self.reply(403, {"error": "Host no permitido."})
                return False
            sent = self.headers.get("Origin")
            if sent is not None and sent.rstrip("/") != origin:
                self.reply(403, {"error": "Origen no permitido: %s. Si confías en esa página: icaro --origin %s" % (sent, sent)})
                return False
            if not hmac.compare_digest(self.headers.get("X-Icaro-Token", ""), cfg["token"]):
                self.reply(401, {"error": "Token incorrecto."})
                return False
            if needs_json and self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                self.reply(415, {"error": "Se requiere Content-Type: application/json."})
                return False
            return True

        def read_json(self):
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                raise ValueError("Petición demasiado grande.")
            return json.loads(self.rfile.read(size) or b"{}")

        def do_OPTIONS(self):
            if self.headers.get("Origin", "").rstrip("/") != origin:
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "content-type, x-icaro-token")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")
            self.end_headers()

        def do_GET(self):
            if not self.allowed(False):
                return
            if self.path == "/project/tree":
                if not cfg["copy_repo"]:
                    return self.reply(403, {"error": "El permiso 'r' (copiar repositorio) está desactivado: icaro config --permisos r..."})
                try:
                    return self.reply(200, project_tree(cfg))
                except (RuntimeError, OSError) as exc:
                    return self.reply(400, {"error": str(exc)})
            if self.path == "/lab/estado":
                return self.reply(200, lab_public(lab_load()))
            if self.path.startswith("/lab/archivo?"):
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                try:
                    return self.reply(200, lab_file(lab_load(), (query.get("ruta") or [""])[0]))
                except (ValueError, OSError) as exc:
                    return self.reply(400, {"error": str(exc)})
            if self.path != "/health":
                return self.reply(404, {"error": "No existe."})
            info = {k: cfg[k] for k in ("backend", "cmd", "copy_repo", "writable", "exec_tests", "no_net", "apply", "image", "tiempo", "memoria")}
            info.update({"ok": True, "version": VERSION, "project": project_path(cfg), "project_exists": os.path.isdir(project_path(cfg)),
                         "ampliado": amp_names(cfg), "rutas": {"ro": len(cfg["rutas_ro"]), "rw": len(cfg["rutas_rw"])}})
            self.reply(200, info)

        def do_POST(self):
            if not self.allowed(True):
                return
            try:
                body = self.read_json()
                if self.path == "/project/read":
                    if not cfg["copy_repo"]:
                        return self.reply(403, {"error": "El permiso 'r' (copiar repositorio) está desactivado."})
                    return self.reply(200, read_project(cfg, body.get("paths")))
                files = clean_files(body.get("files"))
                if self.path == "/sandbox/test":
                    with lock:
                        result = run_test(cfg, files)
                        last["digest"] = digest(files) if result["returncode"] == 0 else None
                    result["puede_aplicar"] = bool(cfg["apply"]) and result["returncode"] == 0
                    return self.reply(200, result)
                if self.path == "/sandbox/apply":
                    if not cfg["apply"]:
                        return self.reply(403, {"error": "El permiso 'Aplicar cambios' está desactivado (icaro config)."})
                    with lock:
                        if last["digest"] != digest(files):
                            return self.reply(409, {"error": "Primero prueba exactamente estos archivos; deben pasar."})
                        last["digest"] = None
                        return self.reply(200, apply_files(cfg, files))
                self.reply(404, {"error": "No existe."})
            except (ValueError, RuntimeError, OSError) as exc:
                self.reply(400, {"error": str(exc)})

    return Handler


def open_page(cfg):
    if not cfg["page"] or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) or not shutil.which("xdg-open"):
        return False
    url = cfg["page"].split("#")[0] + "#icaro-token=" + urllib.parse.quote(cfg["token"])
    subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True


def serve(cfg, open_browser):
    if not cfg["origin"]:
        say("  Falta el origen de la web. Ejecuta: icaro --origin https://tu-usuario.github.io", RED, True)
        return 2
    try:
        server = ThreadingHTTPServer(("127.0.0.1", cfg["port"]), make_handler(cfg))
    except OSError as exc:
        if service_active():
            say("  El puente ya corre como servicio. Abre la web conectada con: icaro abrir", ORANGE, True)
            return 0
        say("  No se pudo abrir el puerto %d: %s" % (cfg["port"], exc), RED, True)
        return 1
    show_panel(cfg, serving=True)
    if open_browser and open_page(cfg):
        say("  ▸ Ícaro abierto en el navegador y conectado.", ORANGE)
    say("  Ctrl+C para detener.", DIM)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        say("\n  Puente detenido.", DIM)
    return 0



def cmd_probar(cfg, zip_path):
    try:
        with zipfile.ZipFile(zip_path) as zf:
            files = {}
            for name in zf.namelist():
                if name.endswith("/") or name == "icaro-manifest.json":
                    continue
                files[name] = zf.read(name).decode("utf-8", errors="replace")
        files = clean_files(files)
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        say("  No se pudo leer %s: %s" % (zip_path, exc), RED, True)
        return 1
    if not os.path.isdir(project_path(cfg)):
        say("  No existe el proyecto: %s (icaro config)" % project_path(cfg), RED, True)
        return 1
    say("  ▸ %d archivo(s) · motor %s · %s" % (len(files), cfg["backend"], cfg["cmd"] if cfg["exec_tests"] else "sin pruebas"), ORANGE)
    try:
        result = run_test(cfg, files)
    except RuntimeError as exc:
        say("  " + str(exc), RED, True)
        return 1
    for stream in (result["stdout"], result["stderr"]):
        if stream.strip():
            print(stream.rstrip())
    if result["returncode"] != 0:
        say("  ✗ Las pruebas fallaron (código %d). No se aplica nada." % result["returncode"], RED, True)
        return result["returncode"]
    say("  ✓ Pruebas superadas · red %s" % ("bloqueada" if result["red_bloqueada"] else "abierta"), ORANGE, True)
    for line in result["diff"].splitlines():
        color = ORANGE if line.startswith("+") else RED if line.startswith("-") else DIM if line.startswith("@") else None
        print(paint(line, color))
    if not cfg["apply"]:
        say("  Aplicar está desactivado (icaro config). Tu proyecto no cambió.", DIM)
        return 0
    if cfg["confirm"] and not ask_yes("¿Copiar %d archivo(s) a %s?" % (len(files), project_path(cfg)), False):
        say("  Cancelado. Tu proyecto no cambió.", DIM)
        return 0
    done = apply_files(cfg, files)
    say("  ✓ Aplicado. Respaldo: %s" % (done["respaldo"] or "no hacía falta"), ORANGE, True)
    return 0


def run_cmd(cmd, **kw):
    say("  $ " + (cmd if isinstance(cmd, str) else " ".join(shlex.quote(c) for c in cmd)), DIM)
    try:
        return subprocess.run(cmd, **kw).returncode == 0
    except OSError as exc:
        say("  " + str(exc), RED)
        return False


PKG_SETS = {
    "pacman": {"motores": ["bubblewrap", "firejail", "podman"], "desarrollo": ["git", "python", "nodejs", "npm", "jdk-openjdk", "ffmpeg", "base-devel", "unzip"],
               "gpu": ["vulkan-tools", "mesa-utils"], "app": ["pyside6", "libsecret", "libnotify"]},
    "apt-get": {"motores": ["bubblewrap", "firejail", "podman"], "desarrollo": ["git", "python3", "python3-venv", "nodejs", "npm", "default-jdk", "ffmpeg", "build-essential", "unzip"],
                "gpu": ["vulkan-tools", "mesa-utils"]},
    "dnf": {"app": ["python3-pyside6", "libsecret", "libnotify"], "motores": ["bubblewrap", "firejail", "podman"], "desarrollo": ["git", "python3", "nodejs", "npm", "java-latest-openjdk-devel", "ffmpeg-free", "gcc", "make", "unzip"],
            "gpu": ["vulkan-tools", "glx-utils"]},
    "zypper": {"app": ["python3-pyside6", "libsecret-tools", "libnotify-tools"], "motores": ["bubblewrap", "firejail", "podman"], "desarrollo": ["git", "python3", "nodejs", "npm", "java-21-openjdk-devel", "ffmpeg", "gcc", "make", "unzip"],
               "gpu": ["vulkan-tools", "Mesa-demo-x"]},
    "apk": {"motores": ["bubblewrap", "firejail", "podman"], "desarrollo": ["git", "python3", "nodejs", "npm", "openjdk21", "ffmpeg", "build-base", "unzip"],
            "gpu": ["vulkan-tools", "mesa-demos"]},
    "xbps-install": {"motores": ["bubblewrap", "firejail", "podman"], "desarrollo": ["git", "python3", "nodejs", "openjdk21", "ffmpeg", "base-devel", "unzip"],
                     "gpu": ["Vulkan-Tools", "mesa-demos"]},
    "emerge": {"motores": ["sys-apps/bubblewrap", "sys-apps/firejail", "app-containers/podman"],
               "desarrollo": ["dev-vcs/git", "dev-lang/python", "net-libs/nodejs", "virtual/jdk", "media-video/ffmpeg", "app-arch/unzip"],
               "gpu": ["dev-util/vulkan-tools", "x11-apps/mesa-progs"]},
}
PKG_REFRESH = {"apt-get": ["apt-get", "update"], "apk": ["apk", "update"]}
HW_GROUPS = ("video", "render", "audio", "uucp", "dialout")


def missing_groups():
    user, out = getpass.getuser(), []
    mine = set(os.getgroups())
    for name in HW_GROUPS:
        try:
            g = grp.getgrnam(name)
        except KeyError:
            continue
        if g.gr_gid not in mine and user not in g.gr_mem:
            out.append(name)
    return out


def cmd_completo(cfg, yes):
    ok = lambda question, default=True: default if yes else ask_yes(question, default)
    say()
    say("  I N S T A L A C I Ó N   C O M P L E T A", ORANGE, True)
    say("  " + "─" * 40, DEEP)
    if not yes and not require_aviso(cfg):
        return 1
    pm, install = package_manager()
    vendors = gpu_vendors()
    say("  Sistema: %s · gestor: %s" % (system_info()[0][1] if system_info() else platform.system(), pm or "no detectado"), DIM)
    if pm is None:
        say("  No se detectó pacman, apt, dnf, zypper, apk, xbps ni emerge: se omiten los paquetes.", DIM)
    else:
        sets = PKG_SETS[pm]
        groups = [("motores", "Motores de sandbox (bubblewrap, firejail, podman)"), ("desarrollo", "Herramientas (git, python, node, java, ffmpeg, compiladores)")]
        if "app" in sets:
            groups.append(("app", "App de escritorio Ícaro (Qt 6 / PySide6, llavero y notificaciones)"))
        if vendors:
            groups.append(("gpu", "Utilidades de GPU (%s)" % ", ".join(vendors)))
        updated = False
        for key, label in groups:
            if ok("Instalar " + label):
                if pm in PKG_REFRESH and not updated:
                    run_cmd(root_prefix() + PKG_REFRESH[pm])
                    updated = True
                for package in sets[key]:
                    if not run_cmd(install + [package]):
                        say("  No se pudo instalar %s; se continúa." % package, AMBER)
        if "nvidia" in vendors and shutil.which("podman") and ok("GPU NVIDIA dentro de podman (nvidia-container-toolkit + CDI)"):
            if pm == "pacman":
                run_cmd(install + ["nvidia-container-toolkit"])
            if shutil.which("nvidia-ctk"):
                run_cmd(root_prefix() + ["nvidia-ctk", "cdi", "generate", "--output=/etc/cdi/nvidia.yaml"])
            else:
                say("  Instala nvidia-container-toolkit desde el repositorio de NVIDIA y repite: icaro completo", DIM)
    if ok("Instalar y configurar Ollama (IA local)", not shutil.which("ollama")):
        if not shutil.which("ollama"):
            if pm == "pacman":
                run_cmd(install + ["ollama-cuda" if "nvidia" in vendors else "ollama-rocm" if "amd" in vendors else "ollama"])
            elif pm == "apk":
                say("  Alpine (musl) no tiene paquete oficial de Ollama: usa llama.cpp o LM Studio en otro equipo.", AMBER)
            else:
                run_cmd("curl -fsSL https://ollama.com/install.sh | sh", shell=True)
        if cfg["origin"] and shutil.which("systemctl") and os.path.isdir("/run/systemd/system"):
            sudo = root_prefix()
            conf = '[Service]\nEnvironment="OLLAMA_ORIGINS=%s"\n' % cfg["origin"]
            run_cmd(sudo + ["mkdir", "-p", "/etc/systemd/system/ollama.service.d"])
            run_cmd(sudo + ["tee", "/etc/systemd/system/ollama.service.d/icaro.conf"], input=conf, text=True, stdout=subprocess.DEVNULL)
            run_cmd(sudo + ["systemctl", "daemon-reload"])
            run_cmd(sudo + ["systemctl", "enable", "ollama"])
            run_cmd(sudo + ["systemctl", "restart", "ollama"])
        elif cfg["origin"]:
            say("  Sin systemd: arranca Ollama con  OLLAMA_ORIGINS=%s ollama serve" % cfg["origin"], AMBER)
        model = "" if yes else ask("Modelo para descargar (- = ninguno)", "qwen2.5-coder:7b")
        if model and model != "-" and shutil.which("ollama"):
            run_cmd(["ollama", "pull", model])
    groups = missing_groups()
    if groups and ok("Añadir tu usuario a los grupos %s (GPU, sonido, puertos serie)" % ", ".join(groups)):
        user = getpass.getuser()
        if shutil.which("usermod"):
            added = run_cmd(root_prefix() + ["usermod", "-aG", ",".join(groups), user])
        else:
            added = all([run_cmd(root_prefix() + ["addgroup", user, g]) for g in groups])
        if added:
            say("  Cierra sesión y vuelve a entrar para que los grupos surtan efecto.", AMBER)
    if not yes:
        ampliado_config(cfg)
    cfg["configurado"] = True
    save_config(cfg)
    if ok("Arrancar icaro al iniciar sesión (servicio de usuario)", False):
        cmd_servicio(cfg, "instalar")
    show_panel(cfg)
    return 0


UNIT_PATH = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "systemd", "user", "icaro.service")


def service_active():
    return has_user_systemd() and subprocess.run(["systemctl", "--user", "is-active", "--quiet", "icaro.service"], capture_output=True).returncode == 0


AUTOSTART_PATH = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart", "icaro.desktop")


def has_user_systemd():
    return bool(shutil.which("systemctl")) and os.path.isdir("/run/systemd/system")


def cmd_servicio(cfg, accion):
    accion = accion or "estado"
    if not has_user_systemd():
        if accion == "instalar":
            os.makedirs(os.path.dirname(AUTOSTART_PATH), exist_ok=True)
            with open(AUTOSTART_PATH, "w", encoding="utf-8") as fh:
                fh.write("[Desktop Entry]\nType=Application\nName=Proyecto Icaro (puente)\nExec=%s %s --no-abrir\nTerminal=false\nX-GNOME-Autostart-enabled=true\n"
                         % (sys.executable, SELF_PATH))
            say("  ✓ Sin systemd: icaro arrancará al iniciar tu sesión gráfica (%s)." % AUTOSTART_PATH, ORANGE, True)
            return 0
        if accion == "quitar":
            if os.path.exists(AUTOSTART_PATH):
                os.remove(AUTOSTART_PATH)
            say("  ✓ Autoarranque eliminado.", ORANGE, True)
            return 0
        say("  Autoarranque: %s" % ("activo" if os.path.exists(AUTOSTART_PATH) else "no instalado"), BONE)
        return 0
    if accion == "instalar":
        os.makedirs(os.path.dirname(UNIT_PATH), exist_ok=True)
        with open(UNIT_PATH, "w", encoding="utf-8") as fh:
            fh.write("[Unit]\nDescription=Proyecto Icaro: puente local\n\n[Service]\nExecStart=%s %s --no-abrir\nRestart=on-failure\nEnvironment=NO_COLOR=1\n\n"
                     "[Install]\nWantedBy=default.target\n" % (shlex.quote(sys.executable), shlex.quote(SELF_PATH)))
        run_cmd(["systemctl", "--user", "daemon-reload"])
        if run_cmd(["systemctl", "--user", "enable", "--now", "icaro.service"]):
            say("  ✓ Servicio activo. Abre la web conectada con: icaro abrir", ORANGE, True)
        return 0
    if accion == "quitar":
        run_cmd(["systemctl", "--user", "disable", "--now", "icaro.service"])
        if os.path.exists(UNIT_PATH):
            os.remove(UNIT_PATH)
        run_cmd(["systemctl", "--user", "daemon-reload"])
        say("  ✓ Servicio eliminado.", ORANGE, True)
        return 0
    if accion == "estado":
        return subprocess.run(["systemctl", "--user", "status", "icaro.service", "--no-pager"]).returncode
    say("  Uso: icaro servicio instalar | quitar | estado", RED, True)
    return 2


def restart_service():
    if service_active():
        run_cmd(["systemctl", "--user", "restart", "icaro.service"])


def cmd_abrir(cfg):
    if open_page(cfg):
        say("  ▸ Ícaro abierto en el navegador y conectado.", ORANGE)
        return 0
    if not cfg["page"]:
        say("  No conozco la URL de la web. Reinstala con el comando de la web.", RED, True)
        return 1
    say("  Abre: " + cfg["page"].split("#")[0] + "#icaro-token=" + urllib.parse.quote(cfg["token"]), BONE)
    return 0


RECIPE_KEYS = {"permRead": "copy_repo", "permWrite": "writable", "permExec": "exec_tests", "permNoNet": "no_net", "permOrch": "apply", "permConfirm": "confirm"}


def cmd_receta(cfg, source):
    if not source:
        say("  Uso: icaro receta archivo.icaro.json | URL", RED, True)
        return 2
    try:
        path = os.path.expanduser(source)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        else:
            url = source if re.match(r"^https?://", source) else (cfg["base"].rstrip("/") + "/" + source.lstrip("/") if cfg["base"] else "")
            if not url.startswith(("https://", "http://")):
                raise ValueError("no existe el archivo y no hay URL base")
            with urllib.request.urlopen(url, timeout=20) as res:
                data = json.load(res)
    except Exception as exc:
        say("  No se pudo leer la receta: %s" % exc, RED, True)
        return 1
    linux = data.get("linux") if isinstance(data, dict) else None
    if not isinstance(linux, dict):
        say("  La receta no tiene sección linux; no hay nada que cambiar aquí.", DIM)
        return 0
    new = dict(cfg)
    if linux.get("backend") in BACKENDS:
        new["backend"] = linux["backend"]
    if isinstance(linux.get("cmd"), str) and linux["cmd"].strip():
        new["cmd"] = linux["cmd"][:300]
    if isinstance(linux.get("image"), str) and linux["image"].strip():
        new["image"] = linux["image"][:200]
    for web_key, key in RECIPE_KEYS.items():
        if isinstance(linux.get(web_key), bool):
            new[key] = linux[web_key]
    say("  Receta: %s" % str(data.get("nombre", "sin nombre"))[:80], ORANGE, True)
    for key in ("backend", "cmd", "image"):
        if new[key] != cfg[key]:
            say("  %-9s %s → %s" % (key, cfg[key], new[key]), BONE)
    say("  permisos  %s → %s" % (perms_code(cfg), perms_code(new)), BONE)
    if new["backend"] == "host" and cfg["backend"] != "host":
        say("  La receta pide 'host': pruebas SIN aislamiento.", RED, True)
    if sys.stdin.isatty() and not ask_yes("¿Aplicar?", new["backend"] != "host"):
        say("  Sin cambios.", DIM)
        return 0
    new["configurado"] = True
    save_config(new)
    restart_service()
    say("  ✓ Guardado.", ORANGE, True)
    return 0


LAB_STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "icaro", "lab")
LAB_HOME = os.path.expanduser("~/icaro-lab")
LAB_KEYS = os.path.join(CONFIG_DIR, "claves.json")
ACCESS_PATH = os.path.join(CONFIG_DIR, "accesos.json")
USAGE_PATH = os.path.join(LAB_STATE, "uso.json")
APP_FILES = os.path.dirname(SELF_PATH)
LAB_PROVIDERS = {
    "ollama": ("Ollama", "http://localhost:11434/v1", "", "qwen2.5-coder:7b", 0),
    "lmstudio": ("LM Studio", "http://localhost:1234/v1", "", "", 0),
    "llamacpp": ("llama.cpp", "http://localhost:8080/v1", "", "", 0),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "openrouter/free", 50),
    "groq": ("Groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b", 1000),
    "gemini": ("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", "gemini-3.8-flash", 250),
    "deepseek": ("DeepSeek", "https://api.deepseek.com", "DEEPSEEK_API_KEY", "deepseek-flash", 0),
    "openai": ("OpenAI", "https://api.openai.com/v1", "OPENAI_API_KEY", "gpt-4.1-mini", 0),
    "claude": ("Claude", "https://api.anthropic.com/v1", "ANTHROPIC_API_KEY", "claude-haiku-5-5", 0),
    "url": ("Servidor propio", "", "ICARO_LAB_KEY", "", 0),
}
LAB_ACCESOS = [
    ("red", "Internet dentro del sandbox"),
    ("git", "Tu nombre y correo de git"),
    ("github", "Tu cuenta de GitHub (token de gh) e internet"),
    ("ssh", "Tu agente SSH e internet"),
    ("gpu", "GPU"), ("pantalla", "Pantalla: puede abrir ventanas de tus aplicaciones"), ("sonido", "Sonido"), ("usb", "USB y serie"), ("camara", "Cámara"),
    ("app:ID", "Una aplicación instalada (la gestiona la app Ícaro)"),
    ("ro:RUTA", "Leer una carpeta tuya"),
    ("rw:RUTA", "Leer y modificar una carpeta tuya"),
    ("env:VARIABLE", "Un token de una app o servicio (de tu entorno o guardado en la app)"),
    ("perfil:NOMBRE", "Todos los accesos de un perfil creado en la app"),
    ("host", "Sin sandbox: acceso completo a tu usuario"),
]
LAB_APROBAR = {"todo": "cada escritura y cada comando", "comandos": "cada comando", "accesos": "comandos solo si hay accesos sensibles", "nada": "nada (automático)"}
LAB_ICONS = {"listar": "≡", "leer": "◇", "escribir": "✎", "parche": "±", "ejecutar": "$", "preguntar": "?", "responder": "●", "terminar": "✓", "error": "✗"}
ROOT_AVISO = [
    "Root permite a la IA proponer comandos de administrador: instalar o borrar paquetes,",
    "cambiar la configuración del sistema, tocar discos y usuarios. Se ejecutan FUERA del sandbox.",
    "Cada comando con root te pedirá aprobación, pero un comando aprobado puede dañar el sistema.",
]


CUENTAS = {
    "cuenta-chatgpt": {
        "nombre": "ChatGPT (tu cuenta)", "herramienta": "Codex CLI de OpenAI", "bin": "codex",
        "instalar_pacman": "sudo pacman -S --needed nodejs npm && sudo npm install -g @openai/codex",
        "instalar": "npm install -g @openai/codex",
        "entrar": "codex login", "entrar_nota": "Se abre el navegador: entra con tu cuenta de ChatGPT.",
        "salir": "codex logout", "plan": "Incluido en ChatGPT Plus, Pro, Business, Edu y Enterprise",
        "credenciales": ["~/.codex/auth.json"], "modelo": "",
    },
    "cuenta-claude": {
        "nombre": "Claude (tu cuenta)", "herramienta": "Claude Code de Anthropic", "bin": "claude",
        "instalar_pacman": "curl -fsSL https://claude.ai/install.sh | bash", "instalar": "curl -fsSL https://claude.ai/install.sh | bash",
        "entrar": "claude", "entrar_nota": "Escribe /login, elige tu suscripción de Claude y entra en el navegador; luego /exit.",
        "salir": "claude  (y /logout)", "plan": "Incluido en Claude Pro y Max",
        "credenciales": ["~/.claude/.credentials.json"], "modelo": "",
    },
    "cuenta-google": {
        "nombre": "Google (tu cuenta)", "herramienta": "Antigravity CLI de Google", "bin": "agy",
        "instalar_pacman": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
        "instalar": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
        "entrar": "agy", "entrar_nota": "Elige «Google OAuth», entra en el navegador, pega el código y sal con /quit.",
        "salir": "agy  (y /logout)", "plan": "Cuenta de Google gratuita (vista previa, límites ajustados); más con Google AI Pro/Ultra",
        "credenciales": [], "modelo": "",
    },
    "cuenta-copilot": {
        "nombre": "GitHub Copilot (tu cuenta)", "herramienta": "GitHub Copilot CLI", "bin": "copilot",
        "instalar_pacman": "sudo pacman -S --needed nodejs npm && sudo npm install -g @github/copilot",
        "instalar": "npm install -g @github/copilot",
        "entrar": "copilot login", "entrar_nota": "Copia el código que aparece y pégalo en github.com/login/device.",
        "salir": "copilot logout", "plan": "Copilot Free (cuota mensual pequeña), Pro y Pro+",
        "credenciales": [], "modelo": "",
    },
}


class AccountLimit(RuntimeError):
    pass


CLI_SLOTS = threading.BoundedSemaphore(3)


def cli_path(binary):
    found = shutil.which(binary)
    if found:
        return found
    for folder in ("~/.local/bin", "~/.npm-global/bin", "~/.claude/local", "/usr/local/bin"):
        path = os.path.join(os.path.expanduser(folder), binary)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return ""


def account_commands(provider):
    info = CUENTAS[provider]
    pm, _ = package_manager()
    return (info["instalar_pacman"] if pm == "pacman" else info["instalar"]), info["entrar"]


def account_status(provider):
    """instalado (bool), sesion: «iniciada», «no iniciada» o «desconocida», detalle."""
    info = CUENTAS[provider]
    exe = cli_path(info["bin"])
    if not exe:
        return {"instalado": False, "sesion": "no iniciada", "detalle": "%s no está instalado" % info["herramienta"]}
    if provider == "cuenta-chatgpt":
        try:
            res = subprocess.run([exe, "login", "status"], capture_output=True, text=True, timeout=15)
            text = (res.stdout + res.stderr).strip()
            ok = res.returncode == 0 and "not logged" not in text.lower()
            return {"instalado": True, "sesion": "iniciada" if ok else "no iniciada", "detalle": text.splitlines()[0][:120] if text else ""}
        except (OSError, subprocess.SubprocessError):
            pass
    for path in info["credenciales"]:
        if os.path.isfile(os.path.expanduser(path)):
            return {"instalado": True, "sesion": "iniciada", "detalle": exe}
    return {"instalado": True, "sesion": "desconocida", "detalle": exe + " (pulsa Probar)"}


def accounts_ai_info():
    usage = usage_today()
    out = []
    for prov, info in CUENTAS.items():
        install, login = account_commands(prov)
        row = dict(account_status(prov), proveedor=prov, nombre=info["nombre"], herramienta=info["herramienta"], plan=info["plan"],
                   instalar=install, entrar=login, entrar_nota=info["entrar_nota"], hoy=usage.get(prov, {"n": 0, "tok": 0}))
        out.append(row)
    return out


RED_PATH = os.path.join(CONFIG_DIR, "red.json")
RED_TIPOS = {
    "ollama": ("Ollama", 11434), "lmstudio": ("LM Studio", 1234), "llamacpp": ("llama.cpp", 8080),
    "vllm": ("vLLM", 8000), "jan": ("Jan", 1337), "kobold": ("KoboldCpp", 5001), "openai": ("Compatible con OpenAI", 0),
}
RED_NOMBRE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
RED_CGNAT = None


def red_load():
    try:
        with open(RED_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data.get("servidores"), dict):
        data["servidores"] = {}
    return data


def red_save(data):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    tmp = RED_PATH + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, RED_PATH)


def red_ip_local(ip):
    """IPs de la red de casa/oficina: privadas, loopback, link-local y 100.64/10 (Tailscale, Headscale)."""
    global RED_CGNAT
    import ipaddress
    if RED_CGNAT is None:
        RED_CGNAT = ipaddress.ip_network("100.64.0.0/10")
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return addr.is_private or addr.is_loopback or addr.is_link_local or (addr.version == 4 and addr in RED_CGNAT)


def red_url(url, tipo=""):
    """Normaliza «192.168.1.50», «pc.local:11434» o «http://host:puerto/v1» a http(s)://host:puerto/v1."""
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Escribe la dirección del equipo (ej. 192.168.1.50 o pc-salon.local).")
    if "://" not in raw:
        raw = "http://" + raw
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Dirección no válida: " + url)
    port = parts.port or RED_TIPOS.get(tipo, ("", 0))[1] or (443 if parts.scheme == "https" else 80)
    host = parts.hostname if ":" not in parts.hostname else "[%s]" % parts.hostname
    path = parts.path.rstrip("/") or "/v1"
    return "%s://%s:%d%s" % (parts.scheme, host, port, path)


def red_check_host(url):
    host = urllib.parse.urlsplit(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        raise ValueError("No se encuentra el equipo «%s» en la red. Prueba con su IP (ip -4 addr en ese equipo)." % host)
    ips = sorted({i[4][0] for i in infos})
    if not all(red_ip_local(ip) for ip in ips):
        raise ValueError("«%s» (%s) no es una dirección de tu red local. Para servidores en internet usa el proveedor «Servidor propio»." % (host, ", ".join(ips)))
    return ips


def red_probe(url, key="", timeout=1.5):
    started = time.time()
    req = urllib.request.Request(url.rstrip("/") + "/models", headers={"Authorization": "Bearer " + key} if key else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            data = json.load(res)
        ids = [m.get("id") for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")]
        return {"ok": True, "modelos": ids[:60], "latencia": round(time.time() - started, 2), "error": ""}
    except urllib.error.HTTPError as exc:
        msg = "pide clave (HTTP %d)" % exc.code if exc.code in (401, 403) else "HTTP %d" % exc.code
        return {"ok": False, "modelos": [], "latencia": 0, "error": msg}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"ok": False, "modelos": [], "latencia": 0, "error": str(getattr(exc, "reason", exc))[:120]}


def red_key(nombre):
    return secret_get("red:" + nombre) if nombre else ""


def red_add(nombre, url, tipo="", modelo="", clave=None):
    nombre = (nombre or "").strip().lower()
    if not RED_NOMBRE.match(nombre):
        raise ValueError("Nombre: minúsculas, números, guion o guion bajo (ej. pc-salon).")
    tipo = tipo if tipo in RED_TIPOS else "openai"
    url = red_url(url, tipo)
    red_check_host(url)
    data = red_load()
    data["servidores"][nombre] = {"url": url, "tipo": tipo, "modelo": str(modelo or "").strip()[:120], "creado": data["servidores"].get(nombre, {}).get("creado") or time.time()}
    red_save(data)
    where = ""
    if clave is not None:
        if str(clave).strip():
            where = secret_set("red:" + nombre, str(clave).strip())
        else:
            secret_del("red:" + nombre)
    return dict(data["servidores"][nombre], nombre=nombre, clave=where or ("sí" if red_key(nombre) else ""))


def red_remove(nombre):
    data = red_load()
    if data["servidores"].pop(nombre, None) is None:
        raise ValueError("No existe el servidor «%s»." % nombre)
    red_save(data)
    secret_del("red:" + nombre)


def red_info(check=True, timeout=0.9):
    rows = []
    for nombre, srv in sorted(red_load()["servidores"].items()):
        rows.append({"nombre": nombre, "url": srv["url"], "tipo": srv.get("tipo", "openai"), "tipo_nombre": RED_TIPOS.get(srv.get("tipo"), ("?",))[0],
                     "modelo": srv.get("modelo", ""), "clave": bool(red_key(nombre)), "estado": "", "modelos": [], "latencia": 0, "error": ""})
    if check and rows:
        def work(row):
            res = red_probe(row["url"], red_key(row["nombre"]), timeout)
            row.update(estado="activo" if res["ok"] else "no responde", modelos=res["modelos"], latencia=res["latencia"], error=res["error"])
            if res["ok"] and not row["modelo"] and res["modelos"]:
                row["modelo"] = res["modelos"][0]
        threads = [threading.Thread(target=work, args=(r,), daemon=True) for r in rows]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout + 1)
    return rows


def red_interfaces():
    """[(ip, red /24)] de las interfaces IPv4 de la red local de este equipo."""
    import ipaddress
    found = []
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"], capture_output=True, text=True, timeout=3).stdout
        for m in re.finditer(r"inet (\d+\.\d+\.\d+\.\d+)/(\d+)", out):
            found.append(m.group(1))
    except (OSError, subprocess.SubprocessError):
        pass
    if not found:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
                sk.connect(("10.255.255.255", 1))
                found.append(sk.getsockname()[0])
        except OSError:
            pass
    out, seen = [], set()
    for ip in found:
        net = ipaddress.ip_network(ip + "/24", strict=False)
        if red_ip_local(ip) and not ipaddress.ip_address(ip).is_loopback and str(net) not in seen:
            seen.add(str(net))
            out.append((ip, str(net)))
    return out[:3]


def red_scan(timeout=0.4, workers=96):
    """Busca servidores de IA compatibles con OpenAI en la /24 de cada interfaz local (solo redes privadas)."""
    import ipaddress
    nets = red_interfaces()
    ports = sorted({p for _, p in RED_TIPOS.values() if p})
    by_port = {p: k for k, (_, p) in RED_TIPOS.items() if p}
    targets = []
    for own, net in nets:
        for host in ipaddress.ip_network(net).hosts():
            for port in ports:
                targets.append((str(host), port))
    for port in ports:
        targets.append(("127.0.0.1", port))
    open_ports, lock, idx = [], threading.Lock(), [0]

    def worker():
        while True:
            with lock:
                if idx[0] >= len(targets):
                    return
                host, port = targets[idx[0]]
                idx[0] += 1
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:
                sk.settimeout(timeout)
                if sk.connect_ex((host, port)) == 0:
                    with lock:
                        open_ports.append((host, port))
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(workers, len(targets)) or 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    saved = {srv["url"]: n for n, srv in red_load()["servidores"].items()}
    own_ips = {ip for ip, _ in nets}
    local_ports = {p for h, p in open_ports if h == "127.0.0.1"}
    open_ports = [(h, p) for h, p in open_ports if not (h in own_ips and p in local_ports)]
    found = []
    for host, port in sorted(open_ports, key=lambda hp: (tuple(int(x) for x in hp[0].split(".")), hp[1])):
        url = "http://%s:%d/v1" % (host, port)
        res = red_probe(url, timeout=1.5)
        if not res["ok"] and "clave" not in res["error"]:
            continue
        tipo = by_port.get(port, "openai")
        local = host == "127.0.0.1" or host in own_ips
        found.append({"host": host, "puerto": port, "url": url, "tipo": tipo, "tipo_nombre": RED_TIPOS[tipo][0], "modelos": res["modelos"],
                      "error": res["error"], "este_equipo": local, "guardado": saved.get(url, ""),
                      "sugerido": ("este-" if local else "") + tipo + ("" if local else "-" + host.split(".")[-1])})
    return {"redes": [n for _, n in nets], "ips": sorted(own_ips), "encontrados": found}


def red_share_hint():
    """Comandos para que OTROS equipos de tu red usen los modelos de este equipo."""
    nets = red_interfaces()
    ip = nets[0][0] if nets else "IP-DE-ESTE-EQUIPO"
    net = nets[0][1] if nets else "192.168.1.0/24"
    fw = "sudo ufw allow from %s to any port %%d proto tcp" % net if shutil.which("ufw") else \
        "sudo firewall-cmd --permanent --add-rich-rule='rule family=ipv4 source address=%s port port=%%d protocol=tcp accept' && sudo firewall-cmd --reload" % net if shutil.which("firewall-cmd") else ""
    ollama = ("sudo mkdir -p /etc/systemd/system/ollama.service.d && printf '[Service]\\nEnvironment=\"OLLAMA_HOST=0.0.0.0:11434\"\\n' | "
              "sudo tee /etc/systemd/system/ollama.service.d/red.conf >/dev/null && sudo systemctl daemon-reload && sudo systemctl restart ollama")
    return {
        "ip": ip, "red": net,
        "pasos": [
            {"tipo": "ollama", "nombre": "Ollama", "comando": ollama + ((" && " + fw % 11434) if fw else ""), "url": "http://%s:11434/v1" % ip,
             "nota": "Ollama no tiene contraseña: cualquiera en tu red podrá usarlo." + (" El cortafuegos limita el acceso a %s." % net if fw else " Úsalo solo en redes de confianza.")},
            {"tipo": "llamacpp", "nombre": "llama.cpp", "comando": "llama-server -m RUTA/AL/MODELO.gguf --host 0.0.0.0 --port 8080 --api-key %s" % secrets.token_urlsafe(12)
             + ((" & " + fw % 8080) if fw else ""), "url": "http://%s:8080/v1" % ip, "nota": "Usa la misma --api-key como clave en el otro equipo."},
            {"tipo": "lmstudio", "nombre": "LM Studio", "comando": "", "url": "http://%s:1234/v1" % ip,
             "nota": "En LM Studio: Developer → Settings → activa «Serve on Local Network» y arranca el servidor."},
        ],
    }


def red_down_message(model):
    srv = model.get("servidor", "")
    return ("Sin respuesta de «%s» (%s). Comprueba que ese equipo está encendido y en tu red, que el servidor escucha en 0.0.0.0 "
            "(Ollama: OLLAMA_HOST=0.0.0.0) y que el cortafuegos permite el puerto. En la app: IAs → Red local → Probar." % (srv, model["url"]))


def split_spec(spec):
    """'red:pc:qwen' → ('red:pc', 'qwen'); 'ollama:qwen:7b' → ('ollama', 'qwen:7b')."""
    spec = spec or ""
    if spec.startswith("red:"):
        _, srv, rest = (spec.split(":", 2) + ["", ""])[:3]
        return "red:" + srv, rest
    prov, _, rest = spec.partition(":")
    return prov, rest


def provider_label(provider):
    if provider in CUENTAS:
        return CUENTAS[provider]["nombre"]
    if provider == "red" or provider.startswith("red:"):
        return "Red local" + (" · " + provider[4:] if provider.startswith("red:") else "")
    return LAB_PROVIDERS.get(provider, (provider,))[0]


def render_transcript(messages, limit=0, agente=True):
    parts = []
    for m in messages:
        if m["role"] == "system":
            parts.append("=== INSTRUCCIONES DE ÍCARO ===\n" + m["content"])
        elif m["role"] == "user":
            parts.append("=== PERSONA / RESULTADOS DE ÍCARO ===\n" + m["content"])
        else:
            parts.append("=== TU RESPUESTA ANTERIOR ===\n" + m["content"])
    if agente:
        parts.append("=== AHORA ===\nResponde SOLO con el siguiente objeto JSON de acción. No uses tus propias herramientas "
                     "(no leas ni escribas archivos, no ejecutes comandos): Ícaro ejecuta las acciones y te devuelve el resultado.")
    else:
        parts.append("=== AHORA ===\nResponde directamente siguiendo las instrucciones anteriores, solo con el resultado pedido. "
                     "No uses tus propias herramientas (no leas ni escribas archivos, no ejecutes comandos).")
    text = "\n\n".join(parts)
    if limit and len(text) > limit:
        head = parts[0][: limit // 3]
        text = head + "\n\n[… conversación recortada …]\n\n" + text[-(limit - len(head) - 40):]
    return text


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\r")


def run_in_pty(argv, cwd, timeout):
    """Algunas CLI (agy -p) solo escriben si su salida es una terminal."""
    import pty
    import select
    master, slave = pty.openpty()
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave, close_fds=True, start_new_session=True)
    os.close(slave)
    chunks, deadline = [], time.time() + timeout
    try:
        while True:
            if time.time() > deadline:
                proc.kill()
                raise subprocess.TimeoutExpired(argv, timeout)
            ready, _, _ = select.select([master], [], [], 0.5)
            if ready:
                try:
                    data = os.read(master, 65536)
                except OSError:
                    data = b""
                if not data:
                    break
                chunks.append(data)
            elif proc.poll() is not None:
                break
    finally:
        os.close(master)
    proc.wait(timeout=10)
    return proc.returncode, ANSI_RE.sub("", b"".join(chunks).decode("utf-8", errors="replace"))


def cli_chat(model, messages, agente=True):
    prov = model["proveedor"]
    info = CUENTAS[prov]
    exe = cli_path(info["bin"])
    install, login = account_commands(prov)
    if not exe:
        raise RuntimeError("%s no está instalado. Instálalo con:  %s   y entra con tu cuenta:  %s" % (info["herramienta"], install, login))
    work = tempfile.mkdtemp(prefix="icaro-cuenta-")
    name = model["modelo"] if model["modelo"] and model["modelo"] != "predeterminado" else ""
    started, tokens = time.time(), 0
    try:
        if prov == "cuenta-chatgpt":
            out = os.path.join(work, "respuesta.txt")
            argv = [exe, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--ephemeral", "--color", "never", "-o", out] + (["-m", name] if name else []) + ["-"]
            proc = subprocess.run(argv, input=render_transcript(messages, 0, agente), cwd=work, capture_output=True, text=True, timeout=900)
            text = _read(out).strip() if os.path.isfile(out) else proc.stdout.strip()
            code, err = proc.returncode, proc.stderr
        elif prov == "cuenta-claude":
            argv = [exe, "-p", "--output-format", "json", "--tools", ""] + (["--model", name] if name else [])
            proc = subprocess.run(argv, input=render_transcript(messages, 0, agente), cwd=work, capture_output=True, text=True, timeout=900)
            code, err, text = proc.returncode, proc.stderr, ""
            try:
                data = json.loads(proc.stdout)
                text = str(data.get("result") or "")
                usage = data.get("usage") or {}
                tokens = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
                if data.get("is_error"):
                    code, err, text = 1, text, ""
            except ValueError:
                text = proc.stdout.strip()
        elif prov == "cuenta-copilot":
            argv = [exe, "-p", render_transcript(messages, 100000, agente), "-s", "--no-ask-user"] + (["--model", name] if name else [])
            proc = subprocess.run(argv, cwd=work, capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL)
            code, err, text = proc.returncode, proc.stderr, proc.stdout.strip()
        else:
            argv = [exe, "-p", render_transcript(messages, 100000, agente), "--print-timeout", "14m"] + (["--model", name] if name else [])
            code, text = run_in_pty(argv, work, 900)
            err, text = (text, "") if code else ("", text.strip())
    except subprocess.TimeoutExpired:
        raise RuntimeError("%s no respondió en 15 minutos." % info["herramienta"])
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if code != 0 or not text:
        detail = (err or text or "").strip().splitlines()
        detail = " ".join(detail[-3:])[:300]
        low = detail.lower()
        if any(k in low for k in ("login", "log in", "logged", "auth", "credential", "sign in", "unauthor", "401")):
            raise RuntimeError("%s: no has iniciado sesión o la sesión caducó. Entra con:  %s   (%s)" % (info["nombre"], login, detail))
        if any(k in low for k in ("limit", "quota", "429", "usage")):
            raise AccountLimit("%s: has alcanzado el límite de uso de tu plan. %s" % (info["nombre"], detail))
        raise RuntimeError("%s falló (código %s): %s" % (info["herramienta"], code, detail or "sin respuesta"))
    usage_note(prov, tokens)
    return text, tokens, time.time() - started


class LabStop(Exception):
    pass


def _keys_file():
    try:
        with open(LAB_KEYS, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _keys_write(data):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    fd = os.open(LAB_KEYS + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(LAB_KEYS + ".tmp", LAB_KEYS)


def _secret_tool():
    return shutil.which("secret-tool") if os.environ.get("DBUS_SESSION_BUS_ADDRESS") else None


def secret_get(name):
    tool = _secret_tool()
    if tool:
        res = subprocess.run([tool, "lookup", "service", "icaro", "clave", name], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.rstrip("\n")
    return _keys_file().get(name, "")


def secret_where(name):
    tool = _secret_tool()
    if tool and subprocess.run([tool, "lookup", "service", "icaro", "clave", name], capture_output=True).returncode == 0:
        return "llavero"
    return "archivo" if name in _keys_file() else ""


def secret_set(name, value):
    data = _keys_file()
    tool = _secret_tool()
    if tool and subprocess.run([tool, "store", "--label", "Icaro: " + name, "service", "icaro", "clave", name], input=value, text=True, capture_output=True).returncode == 0:
        if name in data:
            data.pop(name)
            _keys_write(data)
        return "llavero"
    data[name] = value
    _keys_write(data)
    return "archivo"


def secret_del(name):
    tool = _secret_tool()
    if tool:
        subprocess.run([tool, "clear", "service", "icaro", "clave", name], capture_output=True)
    data = _keys_file()
    if name in data:
        data.pop(name)
        _keys_write(data)


def access_load():
    try:
        with open(ACCESS_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    data.setdefault("perfiles", {})
    data.setdefault("secretos", [])
    return data


def access_save(data):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    with open(ACCESS_PATH + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(ACCESS_PATH + ".tmp", ACCESS_PATH)


APP_DIRS = ["/usr/share/applications", "/usr/local/share/applications", "~/.local/share/applications",
            "/var/lib/flatpak/exports/share/applications", "~/.local/share/flatpak/exports/share/applications"]


def installed_apps():
    apps = {}
    for folder in APP_DIRS:
        for path in sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*.desktop"))):
            app_id = os.path.basename(path)[:-8]
            if app_id in apps or app_id == "icaro":
                continue
            entry, section = {}, ""
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        line = line.strip()
                        if line.startswith("["):
                            section = line
                        elif section == "[Desktop Entry]" and "=" in line:
                            key, _, value = line.partition("=")
                            entry.setdefault(key.strip(), value.strip())
            except OSError:
                continue
            if entry.get("Type") != "Application" or entry.get("NoDisplay") == "true" or entry.get("Hidden") == "true" or not entry.get("Exec"):
                continue
            command = re.sub(r"\s*%[a-zA-Z]", "", entry["Exec"]).strip()
            apps[app_id] = {"id": app_id, "nombre": entry.get("Name[es]") or entry.get("Name") or app_id, "exec": command,
                            "flatpak": command.startswith(("flatpak ", "/usr/bin/flatpak ")), "comentario": entry.get("Comment[es]") or entry.get("Comment", ""),
                            "icono": entry.get("Icon", "")}
    return sorted(apps.values(), key=lambda a: a["nombre"].lower())


def lab_slug(text, prefix=""):
    base = re.sub(r"[^a-z0-9]+", "-", text.lower().encode("ascii", "ignore").decode())[:32].strip("-") or "lab"
    return prefix + time.strftime("%Y%m%d-%H%M%S-") + base


def lab_access_list(text):
    items = text if isinstance(text, list) else (text or "").split(",")
    out = []
    for raw in items:
        item = str(raw).strip().replace("cámara", "camara")
        if item and item != "-" and item not in out:
            out.append(item)
    return out


def expand_access(accesos):
    out, profiles = [], access_load()["perfiles"]
    for a in accesos:
        if a.startswith("perfil:"):
            prof = profiles.get(a[7:])
            if prof is None:
                raise RuntimeError("No existe el perfil de accesos «%s» (créalo en la app Ícaro)." % a[7:])
            items = [x for x in prof.get("accesos", []) if not x.startswith("perfil:")]
        else:
            items = [a]
        for item in items:
            if item not in out:
                out.append(item)
    return out


def lab_sensitive(accesos):
    try:
        accesos = expand_access(accesos)
    except RuntimeError:
        pass
    return [a for a in accesos if a in ("red", "github", "ssh", "host") or a.startswith(("rw:", "env:", "perfil:"))]


def git_identity():
    env = {}
    for key, var in (("user.name", "NAME"), ("user.email", "EMAIL")):
        value = subprocess.run(["git", "config", "--global", key], capture_output=True, text=True).stdout.strip() if shutil.which("git") else ""
        if value:
            env["GIT_AUTHOR_" + var] = env["GIT_COMMITTER_" + var] = value
    return env


def lab_sandbox(cfg, accesos, tiempo):
    c = dict(cfg, writable=True, no_net=True, ampliado="", rutas_ro=[], rutas_rw=[], entorno={}, sockets=[], tiempo=tiempo, apps=[])
    secrets, letters = [], {"gpu": "g", "pantalla": "p", "sonido": "s", "usb": "u", "camara": "v"}
    apps = None
    for a in expand_access(accesos):
        if a in letters:
            c["ampliado"] += letters[a] if letters[a] not in c["ampliado"] else ""
        elif a == "red":
            c["no_net"] = False
        elif a == "git":
            c["entorno"].update(git_identity())
        elif a == "github":
            token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
            if not token and shutil.which("gh"):
                token = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()
            if not token:
                raise RuntimeError("No hay sesión de GitHub: ejecuta  gh auth login")
            secrets.append(token)
            c["no_net"] = False
            c["entorno"].update(git_identity())
            c["entorno"].update({"GH_TOKEN": token, "GITHUB_TOKEN": token, "GIT_CONFIG_COUNT": "1",
                                 "GIT_CONFIG_KEY_0": "credential.https://github.com.helper",
                                 "GIT_CONFIG_VALUE_0": "!f() { echo username=x-access-token; echo password=$GH_TOKEN; }; f"})
        elif a == "ssh":
            sock = os.environ.get("SSH_AUTH_SOCK")
            if not sock or not os.path.exists(sock):
                raise RuntimeError("No hay agente SSH activo (SSH_AUTH_SOCK).")
            c["no_net"] = False
            c["sockets"].append(sock)
            c["entorno"].update({"SSH_AUTH_SOCK": sock, "GIT_SSH_COMMAND": "ssh -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/tmp/known_hosts"})
        elif a.startswith("ro:"):
            c["rutas_ro"].append(a[3:])
        elif a.startswith("rw:"):
            c["rutas_rw"].append(a[3:])
        elif a.startswith("env:"):
            name = a[4:]
            value = os.environ.get(name)
            if value is None:
                value = secret_get("token:" + name) or None
            if value is None:
                raise RuntimeError("La variable %s no está en tu entorno ni guardada en la app Ícaro." % name)
            c["entorno"][name] = value
            if len(value) >= 6:
                secrets.append(value)
        elif a.startswith("app:"):
            apps = installed_apps() if apps is None else apps
            found = next((x for x in apps if x["id"] == a[4:]), None)
            if not found:
                raise RuntimeError("No encuentro la aplicación %s." % a[4:])
            c["apps"].append(found)
            if "p" not in c["ampliado"]:
                c["ampliado"] += "p"
        elif a == "host":
            c["backend"] = "host"
        else:
            raise RuntimeError("Acceso desconocido: %s" % a)
    for path in c["rutas_ro"] + c["rutas_rw"]:
        if not os.path.exists(os.path.expanduser(path)):
            raise RuntimeError("No existe la ruta concedida: %s" % path)
    return c, secrets


def lab_env(c, work):
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "USER", "LOGNAME", "TZ") if k in os.environ}
    env.update({"HOME": work, "TERM": "dumb", "PYTHONDONTWRITEBYTECODE": "1"})
    env.update(c.get("entorno") or {})
    return env


def redact(text, secrets):
    for secret in secrets:
        if secret:
            text = text.replace(secret, "«secreto»")
    return text


def lab_path(work, rel):
    if not isinstance(rel, str) or not rel.strip():
        raise ValueError("Falta 'ruta'.")
    rel = rel.strip().replace("\\", "/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if rel.startswith("/") or ".." in parts or not parts or parts[0] == ".git":
        raise ValueError("Ruta no permitida: %s" % rel)
    full = os.path.realpath(os.path.join(work, *parts))
    if not full.startswith(os.path.realpath(work) + os.sep):
        raise ValueError("Ruta fuera de la carpeta de trabajo: %s" % rel)
    return full, "/".join(parts)


def lab_tree(work, limit=300):
    out = []
    for base, dirs, names in os.walk(work):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            full = os.path.join(base, name)
            if os.path.isfile(full) and not os.path.islink(full):
                out.append({"path": os.path.relpath(full, work).replace(os.sep, "/"), "size": os.path.getsize(full)})
                if len(out) >= limit:
                    return out
    return out


def lab_git(work, *args):
    if not shutil.which("git"):
        return ""
    base = ["git", "-C", work, "-c", "user.name=Icaro Lab", "-c", "user.email=lab@icaro.local", "-c", "commit.gpgsign=false"]
    return subprocess.run(base + list(args), capture_output=True, text=True).stdout.strip()


def lab_commit(work, message):
    lab_git(work, "add", "-A")
    if lab_git(work, "status", "--porcelain"):
        lab_git(work, "commit", "-q", "-m", message)
        return lab_git(work, "rev-parse", "--short", "HEAD")
    return ""


SAVE_LOCK = threading.Lock()


def lab_save(state, current=True):
    with SAVE_LOCK:
        os.makedirs(LAB_STATE, mode=0o700, exist_ok=True)
        state["actualizado"] = time.time()
        path = os.path.join(LAB_STATE, state["id"] + ".json")
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)
        if current:
            with open(os.path.join(LAB_STATE, "actual"), "w", encoding="utf-8") as fh:
                fh.write(state["id"])


def lab_load(lab_id=None):
    try:
        if not lab_id:
            with open(os.path.join(LAB_STATE, "actual"), encoding="utf-8") as fh:
                lab_id = fh.read().strip()
        if not re.match(r"^[\w.-]+$", lab_id or ""):
            return None
        with open(os.path.join(LAB_STATE, lab_id + ".json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def lab_messages(lab_id, messages=None):
    path = os.path.join(LAB_STATE, lab_id + ".msgs.json")
    if messages is not None:
        fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(messages, fh, ensure_ascii=False)
        os.replace(path + ".tmp", path)
        return messages
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def lab_list(limit=40):
    os.makedirs(LAB_STATE, exist_ok=True)
    out = []
    for name in sorted((f for f in os.listdir(LAB_STATE) if f.endswith(".json") and not f.endswith(".msgs.json") and f != "uso.json" and f != "app.json"), reverse=True)[:limit]:
        st = lab_load(name[:-5])
        if st and "pasos" in st:
            out.append({"id": st["id"], "tipo": st.get("tipo", "lab"), "tarea": st["tarea"][:120], "estado": st["estado"], "pasos": len(st["pasos"]), "inicio": st.get("inicio", 0)})
    return out


def lab_public(state):
    if not state:
        return {"activo": False}
    out = dict(state, activo=True)
    out["archivos"] = lab_tree(state["carpeta"]) if os.path.isdir(state["carpeta"]) else []
    return out


def lab_file(state, rel):
    if not state:
        raise ValueError("No hay laboratorio.")
    full, rel = lab_path(state["carpeta"], rel)
    if not os.path.isfile(full) or os.path.getsize(full) > MAX_READ:
        raise ValueError("Archivo no disponible.")
    with open(full, "rb") as fh:
        data = fh.read()
    if b"\0" in data[:4096]:
        raise ValueError("Archivo binario.")
    return {"ruta": rel, "contenido": data.decode("utf-8", errors="replace")}


def lab_model(spec, url=""):
    provider, _, name = (spec or "").partition(":")
    if provider in CUENTAS:
        return {"proveedor": provider, "url": "", "modelo": name or "predeterminado", "env": "", "limite_dia": 0, "cli": True}
    if provider == "red":
        srv_name, _, model_name = name.partition(":")
        srv = red_load()["servidores"].get(srv_name)
        if not srv:
            raise RuntimeError("No hay ningún equipo de red llamado «%s». Añádelo en la app (IAs → Red local) o con: icaro red añadir NOMBRE DIRECCIÓN" % srv_name)
        return {"proveedor": "red", "servidor": srv_name, "url": srv["url"], "modelo": model_name or srv.get("modelo") or "", "env": "", "limite_dia": 0, "red": True}
    if provider not in LAB_PROVIDERS:
        provider, name = "url", spec
    _, base, key_env, default, rpd = LAB_PROVIDERS[provider]
    base = url or base
    if not base:
        raise RuntimeError("Indica la URL del servidor con --url (compatible con OpenAI, termina en /v1).")
    return {"proveedor": provider, "url": base.rstrip("/"), "modelo": name or default, "env": key_env, "limite_dia": rpd}


def model_key(model):
    if model.get("red"):
        return red_key(model.get("servidor", ""))
    if not model["env"]:
        return ""
    return os.environ.get(model["env"], "") or secret_get("proveedor:" + model["proveedor"]) or _keys_file().get(model["proveedor"], "")


def key_where(provider):
    if provider in CUENTAS:
        st = account_status(provider)
        return "sesión " + st["sesion"] if st["instalado"] else ""
    env = LAB_PROVIDERS[provider][2]
    if not env:
        return "local"
    if os.environ.get(env):
        return "entorno"
    return secret_where("proveedor:" + provider) or ("archivo" if provider in _keys_file() else "") or ("opcional" if provider == "url" else "")


def lab_key(model, interactive=True):
    key = model_key(model)
    if key or not model["env"] or model["proveedor"] == "url":
        return key
    if not interactive or not sys.stdin.isatty():
        raise RuntimeError("Falta la clave de %s: añádela en la app Ícaro (IAs), con /clave o exporta %s" % (model["proveedor"], model["env"]))
    key = getpass.getpass(paint("  Clave de %s (no se muestra): " % model["proveedor"], ORANGE)).strip()
    if key and ask_yes("¿Guardarla (llavero del sistema o archivo privado)?", True):
        say("  Guardada en: " + secret_set("proveedor:" + model["proveedor"], key), DIM)
    return key


def usage_today():
    try:
        with open(USAGE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    return data.get(time.strftime("%Y-%m-%d"), {})


def usage_note(provider, tokens):
    with SAVE_LOCK:
        try:
            with open(USAGE_PATH, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
        day = time.strftime("%Y-%m-%d")
        data = {k: v for k, v in data.items() if k >= time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))}
        row = data.setdefault(day, {}).setdefault(provider, {"n": 0, "tok": 0})
        row["n"] += 1
        row["tok"] += tokens or 0
        os.makedirs(LAB_STATE, exist_ok=True)
        with open(USAGE_PATH, "w", encoding="utf-8") as fh:
            json.dump(data, fh)


def lab_chat(model, key, messages):
    if model.get("cli"):
        return cli_chat(model, messages)
    body = json.dumps({"model": model["modelo"], "messages": messages, "temperature": 0.2, "stream": False}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    if model["proveedor"] == "openrouter":
        headers["X-Title"] = "Proyecto Icaro"
    for attempt in range(5):
        req = urllib.request.Request(model["url"] + "/chat/completions", data=body, headers=headers, method="POST")
        started = time.time()
        try:
            with urllib.request.urlopen(req, timeout=600) as res:
                data = json.load(res)
            text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            tokens = (data.get("usage") or {}).get("total_tokens") or 0
            usage_note("red:" + model["servidor"] if model.get("red") else model["proveedor"], tokens)
            return text, tokens, time.time() - started
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:400]
            if exc.code == 429 and attempt < 4:
                found = re.search(r"(?:retry|try again)[^0-9]{0,40}?(\d+(?:\.\d+)?)\s*s", detail, re.I)
                try:
                    wait = float(exc.headers.get("Retry-After") or (found.group(1) if found else 20))
                except ValueError:
                    wait = 20
                time.sleep(min(wait, 120))
                continue
            if exc.code == 404:
                raise RuntimeError(model_not_found(model, key))
            raise RuntimeError("HTTP %d del modelo: %s" % (exc.code, detail))
        except urllib.error.URLError as exc:
            if model.get("red"):
                raise RuntimeError(red_down_message(model))
            if not model["env"] and model["proveedor"] != "url":
                raise RuntimeError(local_down_message(model))
            raise RuntimeError("Sin respuesta de %s: %s" % (model["url"], exc.reason))
    raise RuntimeError("El proveedor sigue limitando las peticiones.")


def local_up(model, timeout=1.5):
    try:
        with urllib.request.urlopen(model["url"] + "/models", timeout=timeout):
            return True
    except Exception:
        return False


def local_fix(model):
    """(motivo, comando) para dejar listo un runtime local. El comando lo ejecuta la persona en su terminal."""
    prov, name = model["proveedor"], model["modelo"] or "qwen2.5-coder:7b"
    if prov == "lmstudio":
        return "LM Studio no tiene el servidor local activo.", "lms server start"
    if prov == "llamacpp":
        return "llama.cpp no tiene el servidor activo.", "llama-server -m RUTA/AL/MODELO.gguf --port 8080"
    if prov != "ollama":
        return "", ""
    pull = "ollama pull %s" % shlex.quote(name)
    if not shutil.which("ollama"):
        pm, _ = package_manager()
        if pm == "pacman":
            vendors = gpu_vendors()
            pkg = "ollama-cuda" if "nvidia" in vendors else "ollama-rocm" if "amd" in vendors else "ollama"
            return "Ollama no está instalado.", "sudo pacman -S --needed %s && sudo systemctl enable --now ollama && sleep 2 && %s" % (pkg, pull)
        return "Ollama no está instalado.", "curl -fsSL https://ollama.com/install.sh | sh && %s" % pull
    has_unit = shutil.which("systemctl") and os.path.isdir("/run/systemd/system") and \
        subprocess.run(["systemctl", "cat", "ollama"], capture_output=True).returncode == 0
    if has_unit:
        return "Ollama está instalado pero no está en marcha.", "sudo systemctl enable --now ollama && sleep 2 && %s" % pull
    return "Ollama está instalado pero no está en marcha.", "(ollama serve >/dev/null 2>&1 &) && sleep 2 && %s" % pull


def local_down_message(model):
    reason, cmd = local_fix(model)
    name = LAB_PROVIDERS[model["proveedor"]][0]
    msg = "Sin respuesta de %s (%s). %s" % (name, model["url"], reason)
    if cmd:
        msg += "  Ejecuta en tu terminal:  %s" % cmd
    return msg + "  O usa tu cuenta sin API (/entrar chatgpt · claude · google · copilot) o una IA en la nube con capa gratuita (/modelo groq:openai/gpt-oss-120b y /clave groq); en la app, todo está en IAs."


def model_not_found(model, key):
    name = "«%s»" % model["servidor"] if model.get("red") else provider_label(model["proveedor"])
    ids = []
    try:
        req = urllib.request.Request(model["url"] + "/models", headers={"Authorization": "Bearer " + key} if key else {})
        with urllib.request.urlopen(req, timeout=10) as res:
            ids = [m.get("id", "") for m in (json.load(res).get("data") or []) if m.get("id")]
    except Exception:
        return "%s respondió 404 en %s: revisa la URL (debe terminar en /v1)." % (name, model["url"] + "/chat/completions")
    msg = "El modelo «%s» no existe en %s (HTTP 404)." % (model["modelo"], name)
    if model["proveedor"] == "ollama":
        msg += " Descárgalo con:  ollama pull %s" % model["modelo"]
    elif model.get("red"):
        msg += " Descárgalo en ese equipo (Ollama: ollama pull %s)." % model["modelo"]
    if ids:
        msg += "  Disponibles: %s%s." % (", ".join(sorted(ids)[:10]), "…" if len(ids) > 10 else "")
    return msg + "  Cámbialo con /modelo %s:MODELO (terminal) o en la app." % ("red:" + model["servidor"] if model.get("red") else model["proveedor"])


def lab_parse(text):
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    start = t.find("{")
    if start < 0:
        raise ValueError("La respuesta no contiene un objeto JSON.")
    obj, _ = json.JSONDecoder(strict=False).raw_decode(t[start:])
    if not isinstance(obj, dict) or obj.get("accion") not in LAB_ICONS or obj.get("accion") == "error":
        raise ValueError("Falta una 'accion' válida.")
    return obj


def lab_short(text, head=1500, tail=2500):
    return text if len(text) <= head + tail else text[:head] + "\n… (%d caracteres omitidos) …\n" % (len(text) - head - tail) + text[-tail:]


def agent_system(ctx, c):
    sesion = ctx.get("tipo") == "sesion"
    distro = (system_info() or [("", platform.system())])[0][1]
    lines = [
        ("Eres el asistente de terminal de Proyecto Ícaro" if sesion else "Eres un agente del laboratorio de IA de Proyecto Ícaro") + " en %s." % distro,
        "Trabajas en el directorio actual (%s); usa rutas relativas a él." % ctx["carpeta"],
        "Accesos concedidos: %s. Sin el acceso «red» no hay internet." % (", ".join(ctx["accesos"]) or "ninguno"),
    ]
    if c.get("apps"):
        lines.append("Aplicaciones que puedes abrir o usar: " + "; ".join("%s (%s)" % (a["nombre"], a["exec"]) for a in c["apps"]) + ".")
    if sesion:
        lines.append("Root: " + ("CONCEDIDO. Para un comando de administrador añade \"root\": true a «ejecutar»; corre fuera del sandbox y la persona aprueba cada uno."
                                 if ctx.get("root") else "no concedido. Si hace falta, pide a la persona que escriba /root."))
    lines += [
        "Responde SIEMPRE con un único objeto JSON, sin texto adicional, con una de estas acciones:",
        '{"accion": "listar"}',
        '{"accion": "leer", "ruta": "src/app.py"}',
        '{"accion": "escribir", "ruta": "src/app.py", "contenido": "contenido completo del archivo"}',
        '{"accion": "parche", "ruta": "src/app.py", "buscar": "texto exacto actual", "reemplazar": "texto nuevo"}',
        '{"accion": "ejecutar", "comando": "python3 -m unittest -q"}',
        '{"accion": "preguntar", "pregunta": "duda concreta para la persona"}',
        '{"accion": "responder", "texto": "tu respuesta a la persona"}  (termina tu turno)' if sesion else
        '{"accion": "terminar", "resumen": "qué hiciste y cómo usarlo"}',
        "Reglas: avanza en pasos pequeños; prueba lo que escribes con «ejecutar»; usa «parche» para cambios pequeños;",
        "no intentes salir del directorio, leer credenciales ni desactivar el aislamiento.",
        "Si la persona solo conversa o pregunta, contesta directamente con «responder»." if sesion else "Cuando la tarea esté hecha y probada, usa «terminar».",
    ]
    return "\n".join(lines)


def needs_approval(ctx, action, root=False):
    if root:
        return True
    mode = ctx["aprobar"]
    return (mode == "todo" and action in ("escribir", "parche", "ejecutar")) or (mode == "comandos" and action == "ejecutar") \
        or (mode == "accesos" and action == "ejecutar" and bool(lab_sensitive(ctx["accesos"])))


def gate(ctx, ui, action, detail, preview, root=False):
    if not needs_approval(ctx, action, root):
        return True
    answer = ui.approve(ctx, action, detail, preview, root)
    if answer == "t":
        if not root:
            ctx["aprobar"] = "accesos" if lab_sensitive(ctx["accesos"]) else "nada"
            ui.note(ctx, "Aprobación cambiada a: %s" % LAB_APROBAR[ctx["aprobar"]], "warn")
        return True
    if answer == "d":
        raise LabStop()
    return answer == "s"


def session_backup(ctx, full, rel):
    folder = os.path.join(LAB_STATE, ctx["id"], "respaldo", str(len(ctx["cambios"]) + 1))
    existed = os.path.isfile(full)
    if existed:
        os.makedirs(folder, exist_ok=True)
        shutil.copy2(full, os.path.join(folder, "original"))
    ctx["cambios"].append({"n": len(ctx["cambios"]) + 1, "ruta": rel, "existia": existed, "respaldo": folder, "t": time.time()})


def agent_do(ctx, c, secrets, act, ui):
    work, action = ctx["carpeta"], act["accion"]
    if action == "listar":
        tree = lab_tree(work)
        return True, "\n".join("%s (%d B)" % (f["path"], f["size"]) for f in tree) or "(vacío)", "%d archivo(s)" % len(tree), ""
    if action == "leer":
        full, rel = lab_path(work, act.get("ruta"))
        if not os.path.isfile(full):
            return False, "No existe %s." % rel, rel, ""
        return True, lab_short(_read(full), 6000, 6000), rel, ""
    if action in ("escribir", "parche"):
        full, rel = lab_path(work, act.get("ruta"))
        old = _read(full) if os.path.isfile(full) else ""
        if action == "escribir":
            if not isinstance(act.get("contenido"), str):
                return False, "Falta 'contenido'.", rel, ""
            new = act["contenido"]
        else:
            find, repl = act.get("buscar"), act.get("reemplazar")
            if not isinstance(find, str) or not isinstance(repl, str) or not find:
                return False, "Faltan 'buscar' y 'reemplazar'.", rel, ""
            if old.count(find) != 1:
                return False, "El texto de 'buscar' aparece %d veces en %s; debe aparecer exactamente una." % (old.count(find), rel), rel, ""
            new = old.replace(find, repl)
        diff = list(difflib.unified_diff(old.splitlines(), new.splitlines(), "a/" + rel, "b/" + rel, lineterm=""))
        plus = sum(1 for d in diff if d.startswith("+") and not d.startswith("+++"))
        minus = sum(1 for d in diff if d.startswith("-") and not d.startswith("---"))
        if not gate(ctx, ui, action, rel, "\n".join(diff)):
            return False, "La persona rechazó el cambio en %s." % rel, rel, "rechazado"
        if ctx.get("tipo") == "sesion":
            session_backup(ctx, full, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(new)
        return True, "Guardado %s (+%d −%d líneas)." % (rel, plus, minus), rel, "+%d −%d" % (plus, minus)
    if action == "ejecutar":
        cmd = act.get("comando")
        root = bool(act.get("root"))
        if not isinstance(cmd, str) or not cmd.strip():
            return False, "Falta 'comando'.", "", ""
        if root and not ctx.get("root"):
            return False, "Root no concedido. La persona puede concederlo escribiendo /root en la terminal.", cmd, "sin root"
        if root and subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode != 0:
            ctx["root"] = False
            return False, "La autorización de sudo caducó; la persona debe usar /root de nuevo.", cmd, "sudo caducado"
        if not gate(ctx, ui, action, cmd, ("# COMO ROOT, fuera del sandbox\n" if root else "") + "$ " + cmd, root):
            return False, "La persona rechazó el comando.", cmd, "rechazado"
        started = time.time()
        if root:
            argv, net_blocked, env = ["sudo", "-n", "bash", "-c", "cd -- %s && %s" % (shlex.quote(work), cmd)], False, None
        else:
            argv, net_blocked = sandbox_argv(c, work, cmd)
            argv, env = limit_argv(c, argv), lab_env(c, work)
        try:
            proc = subprocess.run(argv, cwd=work, env=env, capture_output=True, text=True, errors="replace", timeout=c["tiempo"])
            code, out = proc.returncode, (proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).strip()
        except subprocess.TimeoutExpired:
            code, out = 124, "Tiempo agotado (%d s)." % c["tiempo"]
        out = redact(out, secrets)
        info = "%scódigo %d · %.1f s" % ("root · " if root else "", code, time.time() - started)
        return code == 0, "Código de salida %d%s.\n%s" % (code, " (sin red)" if net_blocked else "", lab_short(out)), cmd, info
    if action == "preguntar":
        question = str(act.get("pregunta", ""))
        answer = ui.ask(ctx, question)
        return True, answer or "(sin respuesta: decide tú con criterio y continúa)", question, ""
    return True, str(act.get("resumen") or act.get("texto") or ""), "", ""


def agent_run(cfg, ctx, messages, ui, max_steps, stop=None):
    c, secrets = lab_sandbox(cfg, ctx["accesos"], int(cfg.get("tiempo") or 180))
    ctx["motor"] = "host" if c["backend"] == "host" else c["backend"]
    key = lab_key(ctx["modelo"], ui.interactive)
    secrets.append(key)
    messages[0] = {"role": "system", "content": agent_system(ctx, c)}
    ctx["estado"] = "trabajando"
    lab_save(ctx)
    invalid, steps = 0, 0
    while steps < max_steps:
        if stop is not None and stop.is_set():
            raise LabStop()
        n = len(ctx["pasos"]) + 1
        ctx["pensando"] = True
        ui.thinking(ctx, True)
        try:
            text, used, latency = lab_chat(ctx["modelo"], key, messages[:1] + messages[1:][-30:] if ctx.get("tipo") == "sesion" else messages[:2] + messages[2:][-24:])
        finally:
            ctx["pensando"] = False
            ui.thinking(ctx, False)
        ctx["tokens"] = ctx.get("tokens", 0) + used
        ctx["latencia"] = round(latency, 1)
        try:
            act = lab_parse(text)
            invalid = 0
        except ValueError as exc:
            invalid += 1
            messages.append({"role": "assistant", "content": text[:2000]})
            messages.append({"role": "user", "content": "Respuesta no válida (%s). Responde con un único objeto JSON con una acción." % exc})
            ui.note(ctx, "Respuesta no válida del modelo: %s" % exc, "warn")
            if invalid >= 3:
                raise RuntimeError("El modelo no devuelve JSON válido; prueba otro modelo (/modelo).")
            continue
        stored = dict(act)
        if isinstance(stored.get("contenido"), str) and len(stored["contenido"]) > 400:
            stored["contenido"] = "(%d caracteres escritos en el archivo)" % len(stored["contenido"])
        messages.append({"role": "assistant", "content": json.dumps(stored, ensure_ascii=False)})
        action = act["accion"]
        steps += 1
        if action in ("terminar", "responder"):
            text_out = str(act.get("resumen") or act.get("texto") or "")[:8000]
            ctx["resumen"] = text_out
            ctx["pasos"].append({"n": n, "accion": action, "detalle": text_out[:300], "ok": True, "t": time.time()})
            ctx["estado"] = "terminado" if ctx.get("tipo") != "sesion" else "lista"
            lab_save(ctx)
            ui.say_text(ctx, text_out)
            return "fin"
        try:
            ok, result, detail, info = agent_do(ctx, c, secrets, act, ui)
        except (ValueError, RuntimeError, OSError) as exc:
            ok, result, detail, info = False, str(exc), str(act.get("ruta") or act.get("comando") or ""), ""
        if not ok and not info:
            info = result.splitlines()[0][:70] if result else "error"
        commit = lab_commit(ctx["carpeta"], "paso %d: %s %s" % (n, action, detail[:60])) if ctx.get("tipo") != "sesion" and action in ("escribir", "parche", "ejecutar") else ""
        record = {"n": n, "accion": action, "detalle": detail[:300], "ok": ok, "info": info,
                  "salida": result[:3000] if action in ("ejecutar", "preguntar") else "", "commit": commit, "t": time.time(), "root": bool(act.get("root"))}
        ctx["pasos"].append(record)
        lab_save(ctx)
        ui.step(ctx, record)
        tree = ", ".join(f["path"] for f in lab_tree(ctx["carpeta"], 60))
        messages.append({"role": "user", "content": "Resultado del paso %d (%s, %s):\n%s\n\nArchivos: %s" % (n, action, "ok" if ok else "error", redact(result, secrets), tree or "(vacío)")})
    return "limite"


class Spinner:
    FRAMES = "✶✸✹✺✹✸"

    def __init__(self, label):
        self.label, self.stop_ev, self.thread = label, threading.Event(), None

    def start(self):
        if not sys.stdout.isatty():
            return self
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        return self

    def run(self):
        started, i = time.time(), 0
        while not self.stop_ev.is_set():
            frame = self.FRAMES[i % len(self.FRAMES)]
            sys.stdout.write("\r  " + paint(frame, ORANGE, True) + " " + paint(self.label, AMBER) + paint("  %ds · Ctrl+C interrumpe" % (time.time() - started), DIM) + "\x1b[K")
            sys.stdout.flush()
            i += 1
            self.stop_ev.wait(0.12)

    def stop(self):
        self.stop_ev.set()
        if self.thread:
            self.thread.join()
            sys.stdout.write("\r\x1b[K")
            sys.stdout.flush()


def term_width():
    return max(50, min(shutil.get_terminal_size((100, 30)).columns, 140))


def render_text(text):
    width = term_width() - 6
    code = False
    first = True
    for raw in (text or "").splitlines() or [""]:
        if raw.strip().startswith("```"):
            code = not code
            continue
        bullet = paint("●", ORANGE, True) + " " if first else "  "
        first = False
        if code:
            say("    " + paint("│ ", DEEP) + paint(raw, AMBER))
            continue
        line = re.sub(r"\*\*(.+?)\*\*", lambda m: paint(m.group(1), BONE, True), raw)
        line = re.sub(r"`([^`]+)`", lambda m: paint(m.group(1), AMBER), line)
        wrapped = textwrap.wrap(raw, width) or [""]
        if len(wrapped) == 1:
            say("  " + bullet + line)
        else:
            for k, part in enumerate(wrapped):
                say("  " + (bullet if k == 0 else "  ") + paint(part, BONE))


class TermUI:
    def __init__(self):
        self.interactive = sys.stdin.isatty()
        self.spinner = None

    def thinking(self, ctx, on):
        if on:
            self.spinner = Spinner("Pensando con %s" % ctx["modelo"]["modelo"]).start()
        elif self.spinner:
            self.spinner.stop()
            self.spinner = None

    def step(self, ctx, rec):
        lab_step_line(rec["n"], rec["accion"], rec["detalle"], rec["ok"], rec.get("info", ""))
        if rec["accion"] == "ejecutar":
            lines = rec.get("salida", "").splitlines()
            if lines and lines[0].startswith("Código de salida"):
                lines = lines[1:]
            for line in [x for x in lines if x.strip()][-3:]:
                say("       │ " + line[:110], DIM)

    def approve(self, ctx, action, detail, preview, root=False):
        if not self.interactive:
            return "n"
        color = RED if root else ORANGE
        say("       " + paint("╭─ " + ("EJECUTAR COMO ROOT" if root else action) + " ", color, True) + paint("─" * 30, DEEP))
        for line in (preview or detail).splitlines()[:40]:
            tint = ORANGE if line.startswith("+") and not line.startswith("+++") else RED if line.startswith("-") and not line.startswith("---") else BONE
            say("       " + paint("│ ", DEEP) + paint(line[:term_width() - 12], tint))
        say("       " + paint("╰" + "─" * 33, DEEP))
        options = "[s]í · [n]o · [d]etener" if root else "[s]í · [n]o · [t]odo lo que queda · [d]etener"
        while True:
            try:
                answer = input(rl_prompt("       ¿Permitir? %s: " % options, color)).strip().lower()
            except EOFError:
                answer = "d"
            if answer in ("s", "si", "sí", "y"):
                return "s"
            if answer in ("n", "no"):
                return "n"
            if answer == "t" and not root:
                return "t"
            if answer == "d":
                return "d"

    def ask(self, ctx, question):
        say("       " + paint("La IA pregunta: ", ORANGE, True) + paint(question, BONE))
        if not self.interactive:
            return ""
        try:
            return input(rl_prompt("       Tu respuesta: ", ORANGE)).strip()
        except EOFError:
            return ""

    def say_text(self, ctx, text):
        if ctx.get("tipo") == "sesion":
            render_text(text)
        else:
            lab_step_line(len(ctx["pasos"]), "terminar", text.splitlines()[0] if text else "")

    def note(self, ctx, text, level="info"):
        say("       " + text, AMBER if level == "warn" else DIM)


def lab_step_line(n, action, detail, ok=True, extra=""):
    icon = LAB_ICONS.get(action, "·")
    say("  " + paint("%02d" % n, DIM) + " " + paint(icon, ORANGE if ok else RED, True) + " " + paint(action.ljust(9), AMBER if ok else RED, True)
        + " " + paint(detail[:90], BONE) + (" " + paint(extra, DIM) if extra else ""))


def lab_header(lab):
    say()
    for row in logo_lines(18):
        say("  " + row)
    say("  " + paint("L A B O R A T O R I O   I A", ORANGE, True) + paint("  ·  " + lab["id"], DIM))
    say("  " + "─" * 64, DEEP)
    rows = [("TAREA", lab["tarea"]), ("MODELO", "%s · %s" % (lab["modelo"]["proveedor"], lab["modelo"]["modelo"])),
            ("CARPETA", lab["carpeta"]), ("MOTOR", lab["motor"]), ("APROBAR", LAB_APROBAR[lab["aprobar"]])]
    for key, value in rows:
        say("  " + paint(key.ljust(10), ORANGE, True) + paint(str(value)[:100], BONE))
    sens = lab_sensitive(lab["accesos"])
    say("  " + paint("ACCESOS".ljust(10), ORANGE, True) + (paint(", ".join(lab["accesos"]), RED if sens else AMBER, True) if lab["accesos"] else paint("ninguno (sin red)", BONE)))
    say("  " + "─" * 64, DEEP)


def lab_create(cfg, tarea, modelo, url, accesos, aprobar, pasos, desde):
    model = lab_model(modelo, url)
    if aprobar not in LAB_APROBAR:
        raise RuntimeError("Aprobación no válida: " + aprobar)
    expand_access(accesos)
    lab_id = lab_slug(tarea)
    work = os.path.join(LAB_HOME, lab_id)
    src = ""
    if desde:
        src = os.path.abspath(os.path.expanduser(desde))
        if not os.path.isdir(src):
            raise RuntimeError("No existe %s" % src)
    os.makedirs(work, exist_ok=True)
    if src:
        shutil.copytree(src, work, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*SKIP_DIRS))
    lab_git(work, "init", "-q")
    lab_git(work, "add", "-A")
    lab_git(work, "commit", "-q", "--allow-empty", "-m", "inicio del laboratorio")
    lab = {"id": lab_id, "tipo": "lab", "tarea": tarea, "modelo": model, "accesos": accesos, "aprobar": aprobar, "carpeta": work, "desde": src,
           "max_pasos": pasos, "pasos": [], "estado": "iniciando", "resumen": "", "tokens": 0, "inicio": time.time(),
           "commit_inicial": lab_git(work, "rev-parse", "--short", "HEAD"), "motor": cfg["backend"]}
    task_msg = "Tarea: %s\n\nArchivos actuales: %s" % (tarea, ", ".join(f["path"] for f in lab_tree(work, 80)) or "(carpeta vacía)")
    messages = [{"role": "system", "content": ""}, {"role": "user", "content": task_msg}]
    lab_save(lab)
    lab_messages(lab_id, messages)
    return lab, messages


def lab_finish(lab, messages, status, error=""):
    if status == "limite":
        lab["estado"] = "detenido"
    elif status == "detenido":
        lab["estado"] = "detenido"
    elif status == "error":
        lab["estado"] = "error"
        lab["error"] = error
    lab["pendiente"] = None
    lab_save(lab)
    lab_messages(lab["id"], messages)


def lab_undo(st, target):
    commits = [p for p in st["pasos"] if p.get("commit") and p["n"] <= target]
    ref = commits[-1]["commit"] if commits else st.get("commit_inicial")
    if not ref:
        raise RuntimeError("No hay historial para deshacer.")
    lab_git(st["carpeta"], "reset", "-q", "--hard", ref)
    st["pasos"] = [p for p in st["pasos"] if p["n"] <= target]
    st["estado"] = "detenido"
    lab_save(st)
    messages = lab_messages(st["id"])
    if messages is not None:
        messages.append({"role": "user", "content": "La persona devolvió la carpeta al estado del paso %d: los cambios posteriores ya no existen." % target})
        lab_messages(st["id"], messages)


def lab_run_term(cfg, lab, messages):
    ui = TermUI()
    lab_header(lab)
    if lab["desde"]:
        say("  Los cambios se quedan en la carpeta del laboratorio; cópialos a tu proyecto con: icaro lab aplicar", DIM)
    say("  Ctrl+C detiene el laboratorio (se puede continuar con: icaro lab continuar).", DIM)
    say()
    try:
        status = agent_run(cfg, lab, messages, ui, lab["max_pasos"] - len(lab["pasos"]))
        if status == "limite":
            say("  Límite de %d pasos alcanzado. Sigue con: icaro lab continuar" % lab["max_pasos"], AMBER, True)
        lab_finish(lab, messages, status)
    except (KeyboardInterrupt, LabStop):
        if ui.spinner:
            ui.spinner.stop()
        say("\n  Laboratorio detenido. Sigue con: icaro lab continuar", AMBER, True)
        lab_finish(lab, messages, "detenido")
    except RuntimeError as exc:
        say("  " + str(exc), RED, True)
        lab_finish(lab, messages, "error", str(exc))
    say()
    if lab["estado"] == "terminado":
        say("  ✓ Terminado en %d pasos." % len(lab["pasos"]), ORANGE, True)
        for line in lab["resumen"].splitlines()[:12]:
            say("    " + line, BONE)
    say("  Carpeta: %s · historial: icaro lab ver · deshacer: icaro lab deshacer N" % lab["carpeta"], DIM)
    return 0 if lab["estado"] == "terminado" else 1


def lab_wizard(cfg, opts):
    defaults = cfg["lab"]
    say()
    say("  L A B O R A T O R I O   I A", ORANGE, True)
    say("  " + "─" * 40, DEEP)
    say("  Para gestionar aplicaciones, cuentas y carpetas con más comodidad usa la app: icaro app", DIM)
    opts["tarea"] = opts["tarea"] or ask("Tarea para la IA", "")
    if not opts["tarea"]:
        raise SystemExit(2)
    say("  Modelos: " + ", ".join(k for k in LAB_PROVIDERS if k != "url") + "  (formato proveedor:modelo)", DIM)
    opts["modelo"] = opts["modelo"] or ask("Modelo", defaults["modelo"])
    say("  Accesos posibles (separados por comas, - = ninguno):", DIM)
    for name, label in LAB_ACCESOS:
        say("    %-14s %s" % (name, label), DIM)
    if opts["accesos"] is None:
        opts["accesos"] = ask("Accesos", ",".join(defaults["accesos"]) or "-")
    say("  Aprobación: " + " · ".join("%s = %s" % kv for kv in LAB_APROBAR.items()), DIM)
    opts["aprobar"] = opts["aprobar"] or ask("Aprobar", defaults["aprobar"])
    return opts


def cmd_lab(cfg, words, opts):
    sub = words[0] if words else ""
    if sub == "lista":
        for st in lab_list():
            say("  %s  %-7s %-10s %s" % (paint(st["id"], ORANGE), st["tipo"], st["estado"], st["tarea"][:70]), BONE)
        return 0
    if sub == "ver":
        st = lab_load(words[1] if len(words) > 1 else None)
        if not st:
            say('  No hay laboratorios todavía: icaro lab "tu tarea"', DIM)
            return 1
        say("  " + paint(st["id"], ORANGE, True) + paint("  " + st["estado"], AMBER) + "  " + st["tarea"], BONE)
        for p in st["pasos"]:
            lab_step_line(p["n"], p["accion"], p["detalle"], p["ok"], (p.get("info") or "") + ("  " + p["commit"] if p.get("commit") else ""))
        if st.get("resumen"):
            say("  " + st["resumen"].replace("\n", "\n  "), BONE)
        say("  Carpeta: " + st["carpeta"], DIM)
        return 0
    if sub == "deshacer":
        st = lab_load()
        if not st or st.get("tipo") == "sesion" or len(words) < 2 or not words[1].isdigit():
            say("  Uso: icaro lab deshacer N   (vuelve al estado tras el paso N; 0 = inicio)", RED, True)
            return 2
        if not ask_yes("¿Volver la carpeta del laboratorio al paso %s? Se descartan los pasos posteriores" % words[1], False):
            return 1
        lab_undo(st, int(words[1]))
        say("  ✓ Carpeta en el paso %s." % words[1], ORANGE, True)
        return 0
    if sub == "aplicar":
        st = lab_load()
        if not st or not st.get("desde"):
            say("  Este laboratorio no partió de una carpeta tuya (--desde); los archivos ya están en %s." % (st or {}).get("carpeta", LAB_HOME), DIM)
            return 1
        files = {}
        for f in lab_tree(st["carpeta"], MAX_TREE):
            with open(os.path.join(st["carpeta"], f["path"]), "rb") as fh:
                data = fh.read()
            if b"\0" not in data[:4096]:
                files[f["path"]] = data.decode("utf-8", errors="replace")
        target = dict(cfg, project=st["desde"])
        report, diff = summarize(target, files)
        changed = {r["path"]: files[r["path"]] for r in report if r["estado"] != "igual"}
        if not changed:
            say("  Sin diferencias con %s." % st["desde"], DIM)
            return 0
        for line in diff.splitlines()[:200]:
            say("  " + line, ORANGE if line.startswith("+") else RED if line.startswith("-") else DIM)
        show_aviso()
        if not ask_yes("¿Copiar %d archivo(s) a %s (con respaldo)?" % (len(changed), st["desde"]), False):
            say("  Cancelado. Tu proyecto no cambió.", DIM)
            return 0
        result = apply_files(target, changed)
        say("  ✓ Copiados. Respaldo: %s" % (result["respaldo"] or "—"), ORANGE, True)
        return 0
    if sub == "continuar":
        st = lab_load()
        messages = lab_messages(st["id"]) if st else None
        if not st or st.get("tipo") == "sesion" or messages is None:
            say("  No hay laboratorio que continuar.", RED, True)
            return 1
        if lab_sensitive(st["accesos"]) and not require_aviso(cfg, force=True):
            return 1
        st["max_pasos"] = len(st["pasos"]) + (opts["pasos"] or cfg["lab"]["pasos"])
        messages.append({"role": "user", "content": " ".join(words[1:]) or "Continúa con la tarea donde la dejaste."})
        return lab_run_term(cfg, st, messages)

    opts["tarea"] = opts["tarea"] or " ".join(words)
    if sys.stdin.isatty() and (not opts["tarea"] or opts["preguntar"]):
        lab_wizard(cfg, opts)
    if not opts["tarea"]:
        say('  Uso: icaro lab "tarea" [--modelo proveedor:modelo] [--acceso red,github,...] [--aprobar comandos] [--desde RUTA]', RED, True)
        return 2
    accesos = lab_access_list(opts["accesos"] if opts["accesos"] is not None else cfg["lab"]["accesos"])
    aprobar = opts["aprobar"] or cfg["lab"]["aprobar"]
    show_aviso()
    sens = lab_sensitive(accesos)
    if sens:
        say("  Accesos sensibles: %s" % ", ".join(sens), RED, True)
        if aprobar == "nada":
            say("  Con accesos sensibles y aprobación automática la IA actuará sin preguntarte.", RED, True)
    if not sys.stdin.isatty():
        if not opts["acepto"]:
            say("  Sin terminal: añade --acepto para confirmar que aceptas el aviso.", RED, True)
            return 1
    elif not require_aviso(cfg, force=bool(sens)):
        return 1
    try:
        lab, messages = lab_create(cfg, opts["tarea"], opts["modelo"] or cfg["lab"]["modelo"], opts["url"] or cfg["lab"].get("url", ""),
                                   accesos, aprobar, opts["pasos"] or cfg["lab"]["pasos"], opts["desde"])
    except RuntimeError as exc:
        say("  " + str(exc), RED, True)
        return 1
    cfg["lab"].update({"modelo": opts["modelo"] or cfg["lab"]["modelo"], "aprobar": aprobar, "accesos": accesos})
    if opts["url"]:
        cfg["lab"]["url"] = opts["url"]
    save_config(cfg)
    return lab_run_term(cfg, lab, messages)


SESSION_HELP = [
    ("/ayuda", "esta ayuda"),
    ("/ias", "IAs: proveedor, modelo, claves, límites y uso de hoy"),
    ("/modelo [proveedor:modelo]", "ver o cambiar el modelo de la sesión"),
    ("/clave PROVEEDOR", "guardar la clave de un proveedor (llavero del sistema)"),
    ("/red [buscar|añadir|quitar|compartir]", "IAs en otro equipo de tu red local (Ollama, LM Studio, llama.cpp, vLLM…)"),
    ("/entrar chatgpt|claude|google|copilot", "usar una IA con tu cuenta, sin API (instala la CLI oficial e inicia sesión)"),
    ("/accesos", "accesos concedidos en esta sesión"),
    ("/permitir ACCESO", "conceder: red, git, github, ssh, gpu, pantalla, sonido, usb, camara, ro:RUTA, rw:RUTA, env:VAR, app:ID, perfil:NOMBRE, host"),
    ("/quitar ACCESO", "retirar un acceso"),
    ("/aprobar MODO", "todo · comandos · accesos · nada"),
    ("/root", "conceder root (sudo) a esta sesión · /root off lo retira"),
    ("/cambios", "archivos modificados por la IA en esta sesión"),
    ("/deshacer", "revierte el último cambio de archivo"),
    ("/limpiar", "empieza una conversación nueva"),
    ("/app", "abre la app Ícaro (laboratorio, aplicaciones, cuentas, carpetas)"),
    ("/web", "abre la web conectada al puente"),
    ("/salir", "termina (también Ctrl+D)"),
    ("!comando", "ejecuta tú un comando en tu terminal; su salida se añade a la conversación"),
]


def red_print_list():
    rows = red_info()
    if not rows:
        say("  Sin equipos de red. Busca con:  icaro red buscar   ·   añade con:  icaro red añadir NOMBRE DIRECCIÓN [MODELO]", DIM)
        return
    say("  " + paint("NOMBRE".ljust(16) + "DIRECCIÓN".ljust(34) + "MODELO".ljust(26) + "ESTADO", DIM))
    for r in rows:
        ok = r["estado"] == "activo"
        say("  " + paint(r["nombre"].ljust(16), ORANGE if ok else BONE, ok) + paint(r["url"][:32].ljust(34), BONE) + paint((r["modelo"] or "—")[:24].ljust(26), BONE)
            + paint(r["estado"] + (" · %d modelos" % len(r["modelos"]) if ok else (" · " + r["error"] if r["error"] else "")), BONE if ok else DIM))
    say("  Usar:  /modelo red:NOMBRE[:MODELO]   ·   icaro lab \"tarea\" --modelo red:NOMBRE:MODELO", DIM)


def red_command(words):
    """Comparte la lógica de /red (sesión) e  icaro red  (CLI). Devuelve 0/1."""
    act = (words[0] if words else "lista").lower()
    rest = words[1:]
    try:
        if act in ("lista", "ls", "ver"):
            red_print_list()
        elif act in ("buscar", "escanear", "scan"):
            say("  Buscando servidores de IA en tu red local…", DIM)
            res = red_scan()
            say("  Redes: " + (", ".join(res["redes"]) or "ninguna privada detectada"), DIM)
            if not res["encontrados"]:
                say("  No encontré servidores. En el otro equipo, el servidor debe escuchar en 0.0.0.0 (icaro red compartir).", AMBER)
            for f in res["encontrados"]:
                say("  ● %-22s %-28s %s%s" % (f["url"], f["tipo_nombre"] + (" · este equipo" if f["este_equipo"] else ""),
                                              ", ".join(f["modelos"][:3]) or f["error"], ("  (guardado como %s)" % f["guardado"]) if f["guardado"] else ""), BONE)
                if not f["guardado"]:
                    say("      icaro red añadir %s %s:%d%s" % (f["sugerido"], f["host"], f["puerto"], (" " + f["modelos"][0]) if f["modelos"] else ""), DIM)
        elif act in ("añadir", "anadir", "agregar", "add"):
            if len(rest) < 2:
                say("  Uso: icaro red añadir NOMBRE DIRECCIÓN [MODELO]   (ej. icaro red añadir pc-salon 192.168.1.50:11434 qwen2.5-coder:7b)", RED)
                return 1
            port = urllib.parse.urlsplit(rest[1] if "://" in rest[1] else "http://" + rest[1]).port
            tipo = next((k for k, (_, p) in RED_TIPOS.items() if p and p == port), "ollama" if not port else "openai")
            clave = None
            if sys.stdin.isatty() and ask_yes("¿El servidor pide clave (llama.cpp --api-key, vLLM, LiteLLM…)?", False):
                clave = getpass.getpass(paint("  Clave (no se muestra): ", ORANGE)).strip()
            srv = red_add(rest[0], rest[1], tipo, rest[2] if len(rest) > 2 else "", clave)
            res = red_probe(srv["url"], red_key(srv["nombre"]), 3)
            say("  ✓ Guardado: %s → %s" % (srv["nombre"], srv["url"]), ORANGE, True)
            say(("  Responde · modelos: " + (", ".join(res["modelos"][:6]) or "—")) if res["ok"] else "  Aún no responde: " + res["error"], BONE if res["ok"] else AMBER)
        elif act in ("quitar", "borrar", "rm"):
            if not rest:
                say("  Uso: icaro red quitar NOMBRE", RED)
                return 1
            red_remove(rest[0].lower())
            say("  ✓ Quitado: " + rest[0], ORANGE, True)
        elif act == "compartir":
            hint = red_share_hint()
            say("  Este equipo: %s  (red %s)" % (hint["ip"], hint["red"]), BONE, True)
            for step in hint["pasos"]:
                say("  " + step["nombre"], ORANGE, True)
                if step["comando"]:
                    say("    " + step["comando"], BONE)
                say("    Otros equipos: icaro red añadir NOMBRE %s · %s" % (step["url"].rsplit("/v1", 1)[0].split("://", 1)[1], step["nota"]), DIM)
        else:
            say("  Acciones: lista · buscar · añadir NOMBRE DIRECCIÓN [MODELO] · quitar NOMBRE · compartir", DIM)
            return 1
    except (ValueError, RuntimeError, OSError) as exc:
        say("  " + str(exc), RED)
        return 1
    return 0


def cmd_red(words):
    return red_command(words)


def ias_info(check_local=True):
    usage = usage_today()
    rows = []
    for prov, (name, url, env, default, rpd) in LAB_PROVIDERS.items():
        if prov == "url":
            continue
        row = {"proveedor": prov, "nombre": name, "url": url, "modelo": default, "env": env, "clave": key_where(prov), "limite_dia": rpd,
               "hoy": usage.get(prov, {"n": 0, "tok": 0}), "local": not env, "estado": "", "modelos": []}
        if not env and check_local:
            try:
                with urllib.request.urlopen(url + "/models", timeout=0.6) as res:
                    row["modelos"] = [m.get("id") for m in (json.load(res).get("data") or [])][:30]
                row["estado"] = "activo"
            except Exception:
                row["estado"] = "no responde"
        rows.append(row)
    return rows


def session_status(ctx):
    m = ctx["modelo"]
    today = usage_today().get(m["proveedor"], {"n": 0, "tok": 0})
    limit = "/%d" % m["limite_dia"] if m.get("limite_dia") else ""
    parts = [paint("●", ORANGE, True) + " " + paint("%s · %s" % ("red:" + m["servidor"] if m.get("red") else m["proveedor"], m["modelo"]), BONE, True),
             paint("%d%s hoy" % (today["n"], limit), DIM), paint("%s tok" % fmt_tokens(ctx.get("tokens", 0)), DIM)]
    if ctx.get("latencia"):
        parts.append(paint("%.1f s" % ctx["latencia"], DIM))
    parts.append(paint(ctx.get("motor") or "", DIM))
    acc = ctx["accesos"]
    parts.append(paint("accesos: " + (", ".join(acc) if acc else "ninguno"), RED if lab_sensitive(acc) else DIM))
    parts.append(paint("aprobar: " + ctx["aprobar"], DIM))
    parts.append(paint("ROOT", RED, True) if ctx.get("root") else paint("root: no", DIM))
    return "  " + paint(" · ", DEEP).join(parts)


def fmt_tokens(n):
    return "%.1fk" % (n / 1000) if n >= 1000 else str(n)


def session_welcome(cfg, ctx, bridge_on):
    say()
    logo = logo_lines(16)
    m = ctx["modelo"]
    info = [
        paint("Í C A R O", ORANGE, True) + paint("  v" + VERSION, DIM),
        paint("terminal de IA", AMBER),
        "",
        paint("IA       ", ORANGE, True) + paint("%s · %s" % (provider_label(m["proveedor"]), m["modelo"]), BONE),
        paint("CUENTA   " if m.get("cli") else "CLAVE    ", ORANGE, True) + paint(key_where(m["proveedor"]) or "falta", BONE if key_where(m["proveedor"]) else RED),
        paint("CARPETA  ", ORANGE, True) + paint(ctx["carpeta"].replace(os.path.expanduser("~"), "~"), BONE),
        paint("SANDBOX  ", ORANGE, True) + paint("%s · %s" % (cfg["backend"], "sin red" if "red" not in expand_access(ctx["accesos"]) else "con red"), BONE),
        paint("APROBAR  ", ORANGE, True) + paint(LAB_APROBAR[ctx["aprobar"]], BONE),
        paint("PUENTE   ", ORANGE, True) + paint("activo en 127.0.0.1:%d" % cfg["port"] if bridge_on else "no iniciado", BONE),
    ]
    for k in range(max(len(logo), len(info))):
        left = logo[k] if k < len(logo) else " " * 16
        say("  " + left + "   " + (info[k] if k < len(info) else ""))
    say("  " + paint("─" * min(term_width() - 4, 78), DEEP))
    say("  " + paint("▲ ", RED, True) + paint("Lo que la IA cambie o ejecute con los accesos que concedes es tu responsabilidad (icaro aviso).", DIM))
    say("  " + paint("/ayuda", ORANGE) + paint(" comandos · ", DIM) + paint("!", ORANGE) + paint(" ejecutar tú · ", DIM) + paint("/root", RED)
        + paint(" administrador · ", DIM) + paint("/app", ORANGE) + paint(" aplicaciones y cuentas · Ctrl+C interrumpe", DIM))
    say()


def start_bridge_background(cfg):
    global BRIDGE_QUIET
    if not cfg.get("origin"):
        return False
    try:
        server = ThreadingHTTPServer(("127.0.0.1", cfg["port"]), make_handler(cfg))
    except OSError:
        return service_active()
    BRIDGE_QUIET = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return True


def rl_safe(text):
    return re.sub(r"(\x1b\[[0-9;]*m)", "\001\\1\002", text) if "readline" in sys.modules else text


def rl_prompt(text, color):
    return rl_safe(paint(text, color, True))


def session_read():
    lines = []
    while True:
        line = input(rl_prompt("  › " if not lines else "  … ", ORANGE))
        if line.endswith("\\"):
            lines.append(line[:-1])
            continue
        lines.append(line)
        return "\n".join(lines).strip()


def session_root(ctx, arg):
    if arg == "off":
        subprocess.run(["sudo", "-k"], capture_output=True)
        ctx["root"] = False
        say("  Root retirado.", ORANGE, True)
        return
    if not shutil.which("sudo"):
        say("  Este sistema no tiene sudo.", RED, True)
        return
    show_aviso()
    say("  ▲ ROOT", RED, True)
    for line in ROOT_AVISO:
        say("  " + line, BONE)
    try:
        if input(rl_prompt("  Escribe «acepto root» para conceder root a esta sesión: ", RED)).strip().lower() != "acepto root":
            say("  Root no concedido.", DIM)
            return
    except EOFError:
        return
    say("  sudo te pedirá tu contraseña (la escribes en sudo, no se envía a ninguna IA).", DIM)
    if subprocess.run(["sudo", "-v"]).returncode != 0:
        say("  sudo no concedió el permiso.", RED, True)
        return
    ctx["root"] = True
    say("  ✓ Root concedido a esta sesión. Cada comando con root te pedirá aprobación. /root off para retirarlo.", RED, True)


def session_command(cfg, ctx, messages, line):
    cmd, _, arg = line[1:].partition(" ")
    arg = arg.strip()
    if cmd in ("ayuda", "help", "?"):
        for name, desc in SESSION_HELP:
            say("  " + paint(name.ljust(28), ORANGE) + paint(desc, BONE))
    elif cmd == "ias":
        say("  " + paint("PROVEEDOR".ljust(14) + "MODELO".ljust(28) + "CLAVE".ljust(10) + "HOY".ljust(14) + "ESTADO", DIM))
        for r in ias_info():
            today = "%d%s · %s" % (r["hoy"]["n"], "/%d" % r["limite_dia"] if r["limite_dia"] else "", fmt_tokens(r["hoy"]["tok"]))
            mark = r["proveedor"] == ctx["modelo"]["proveedor"]
            say("  " + paint(("● " if mark else "  ") + r["nombre"].ljust(12), ORANGE if mark else BONE, mark) + paint(r["modelo"][:26].ljust(28), BONE)
                + paint((r["clave"] or "—").ljust(10), BONE if r["clave"] else DIM) + paint(today.ljust(14), DIM) + paint(r["estado"] or "", DIM))
        say("  " + paint("CON TU CUENTA (sin API)".ljust(40) + "SESIÓN".ljust(14) + "HOY", DIM))
        for r in accounts_ai_info():
            mark = r["proveedor"] == ctx["modelo"]["proveedor"]
            state = r["sesion"] if r["instalado"] else "no instalado"
            say("  " + paint(("● " if mark else "  ") + r["nombre"].ljust(38), ORANGE if mark else BONE, mark)
                + paint(state.ljust(14), BONE if state == "iniciada" else DIM) + paint(str(r["hoy"]["n"]), DIM))
        say("  Usar: /modelo cuenta-chatgpt (o cuenta-claude, cuenta-google, cuenta-copilot) · iniciar sesión: /entrar NOMBRE", DIM)
        say("  " + paint("RED LOCAL", DIM))
        red_print_list()
        say("  Sesión: %s tokens · última respuesta %.1f s" % (fmt_tokens(ctx.get("tokens", 0)), ctx.get("latencia") or 0), DIM)
    elif cmd == "red":
        red_command(arg.split())
    elif cmd == "modelo":
        if not arg:
            say("  %s · %s · %s" % (ctx["modelo"]["proveedor"], ctx["modelo"]["modelo"], ctx["modelo"]["url"]), BONE)
            say("  Cambiar: /modelo proveedor:modelo  (" + ", ".join(k for k in LAB_PROVIDERS if k != "url") + ")", DIM)
            say("  Con tu cuenta, sin API: /modelo " + " · /modelo ".join(CUENTAS) + "   (iniciar sesión: /entrar)", DIM)
            say("  Otro equipo de tu red: /modelo red:NOMBRE[:MODELO]   (equipos: /red)", DIM)
            return
        try:
            ctx["modelo"] = lab_model(arg, cfg["lab"].get("url", "") if arg.startswith("url:") else "")
        except RuntimeError as exc:
            say("  " + str(exc), RED)
            return
        cfg["sesion"]["modelo"] = arg
        save_config(cfg)
        say("  ✓ Modelo: %s · %s" % (ctx["modelo"]["proveedor"], ctx["modelo"]["modelo"]), ORANGE, True)
    elif cmd == "entrar":
        prov = arg if arg.startswith("cuenta-") else ("cuenta-" + arg if arg else ctx["modelo"]["proveedor"])
        if prov not in CUENTAS:
            say("  Uso: /entrar chatgpt · claude · google · copilot", DIM)
            return
        info = CUENTAS[prov]
        install, login = account_commands(prov)
        if not cli_path(info["bin"]):
            say("  %s no está instalado. Comando:  %s" % (info["herramienta"], install), AMBER)
            if not ask_yes("¿Instalarlo ahora en esta terminal?", True):
                return
            subprocess.run(install, shell=True)
        say("  " + info["entrar_nota"], DIM)
        subprocess.run([cli_path(info["bin"]) or info["bin"]] + login.split()[1:])
        st = account_status(prov)
        say("  %s: sesión %s" % (info["nombre"], st["sesion"]), ORANGE if st["sesion"] != "no iniciada" else RED, True)
        if ctx["modelo"]["proveedor"] != prov and ask_yes("¿Usar %s en esta sesión?" % info["nombre"], True):
            ctx["modelo"] = lab_model(prov)
            cfg["sesion"]["modelo"] = prov
            save_config(cfg)
    elif cmd == "clave":
        prov = arg or ctx["modelo"]["proveedor"]
        if prov not in LAB_PROVIDERS or not LAB_PROVIDERS[prov][2]:
            say("  Ese proveedor no usa clave.", DIM)
            return
        key = getpass.getpass(paint("  Clave de %s (no se muestra): " % prov, ORANGE)).strip()
        if key:
            say("  ✓ Guardada en: " + secret_set("proveedor:" + prov, key), ORANGE, True)
    elif cmd == "accesos":
        acc = expand_access(ctx["accesos"])
        say("  " + (", ".join(acc) if acc else "ninguno: la IA trabaja en esta carpeta dentro del sandbox y sin red"), RED if lab_sensitive(acc) else BONE)
        say("  Perfiles de la app: " + (", ".join(access_load()["perfiles"]) or "ninguno") + " · /permitir perfil:NOMBRE", DIM)
    elif cmd in ("permitir", "quitar"):
        items = lab_access_list(arg)
        if not items:
            say("  Uso: /%s ACCESO[,ACCESO…]" % cmd, RED)
            return
        if cmd == "quitar":
            ctx["accesos"] = [a for a in ctx["accesos"] if a not in items]
            say("  ✓ Accesos: " + (", ".join(ctx["accesos"]) or "ninguno"), ORANGE, True)
            return
        try:
            lab_sandbox(cfg, ctx["accesos"] + items, 10)
        except RuntimeError as exc:
            say("  " + str(exc), RED)
            return
        sens = lab_sensitive(items)
        if sens:
            show_aviso()
            say("  Accesos sensibles: " + ", ".join(sens), RED, True)
            if not ask_yes("¿Conceder %s a esta sesión? La responsabilidad es tuya" % ", ".join(items), False):
                return
        ctx["accesos"] += [a for a in items if a not in ctx["accesos"]]
        say("  ✓ Accesos: " + ", ".join(ctx["accesos"]), RED if sens else ORANGE, True)
    elif cmd == "aprobar":
        if arg not in LAB_APROBAR:
            say("  Modos: " + " · ".join("%s = %s" % kv for kv in LAB_APROBAR.items()), DIM)
            return
        ctx["aprobar"] = arg
        cfg["sesion"]["aprobar"] = arg
        save_config(cfg)
        say("  ✓ Aprobar: " + LAB_APROBAR[arg] + (" (root siempre pide aprobación)" if arg == "nada" else ""), ORANGE, True)
    elif cmd == "root":
        session_root(ctx, arg)
    elif cmd == "cambios":
        if not ctx["cambios"]:
            say("  Sin cambios de archivos en esta sesión.", DIM)
        for ch in ctx["cambios"]:
            say("  %2d  %s%s" % (ch["n"], ch["ruta"], "" if ch["existia"] else "  (nuevo)"), BONE)
    elif cmd == "deshacer":
        if not ctx["cambios"]:
            say("  No hay cambios que deshacer.", DIM)
            return
        ch = ctx["cambios"].pop()
        full, _ = lab_path(ctx["carpeta"], ch["ruta"])
        if ch["existia"]:
            shutil.copy2(os.path.join(ch["respaldo"], "original"), full)
        elif os.path.exists(full):
            os.remove(full)
        messages.append({"role": "user", "content": "La persona deshizo el último cambio en %s." % ch["ruta"]})
        lab_save(ctx)
        say("  ✓ Deshecho: %s" % ch["ruta"], ORANGE, True)
    elif cmd == "limpiar":
        del messages[1:]
        say("  ✓ Conversación nueva.", ORANGE, True)
    elif cmd == "app":
        subprocess.Popen([sys.executable, SELF_PATH, "app"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        say("  ▸ Abriendo la app Ícaro…", ORANGE)
    elif cmd == "web":
        cmd_abrir(cfg)
    elif cmd in ("salir", "exit", "quit"):
        raise EOFError()
    else:
        say("  Comando desconocido. /ayuda", DIM)


def session_shell(ctx, messages, command):
    say("  " + paint("$ " + command, AMBER))
    try:
        proc = subprocess.run(["bash", "-c", command], cwd=ctx["carpeta"], capture_output=True, text=True, errors="replace", timeout=600)
        out = (proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).rstrip()
        code = proc.returncode
    except subprocess.TimeoutExpired:
        out, code = "Tiempo agotado.", 124
    for line in out.splitlines()[-40:]:
        say("    " + line, DIM)
    messages.append({"role": "user", "content": "La persona ejecutó en su terminal: %s\nCódigo %d. Salida:\n%s" % (command, code, lab_short(out, 1000, 2000))})


def cmd_sesion(cfg, prompt, continuar, once=False):
    if cfg.get("aviso") != AVISO_VERSION and not require_aviso(cfg):
        return 1
    sess = cfg["sesion"]
    try:
        model = lab_model(sess.get("modelo") or cfg["lab"]["modelo"], cfg["lab"].get("url", "") if (sess.get("modelo") or "").startswith("url:") else "")
    except RuntimeError:
        model = lab_model("ollama:qwen2.5-coder:7b")
    ctx = {"id": lab_slug(os.path.basename(os.getcwd()) or "sesion", "sesion-"), "tipo": "sesion", "tarea": "Sesión en " + os.getcwd(), "modelo": model,
           "accesos": list(sess.get("accesos") or []), "aprobar": sess.get("aprobar") or "todo", "carpeta": os.getcwd(), "desde": "",
           "max_pasos": 0, "pasos": [], "estado": "lista", "resumen": "", "tokens": 0, "inicio": time.time(), "root": False, "cambios": [], "motor": cfg["backend"]}
    messages = [{"role": "system", "content": ""}]
    if continuar:
        last = next((x for x in lab_list() if x["tipo"] == "sesion"), None)
        old = lab_load(last["id"]) if last else None
        if old and old["carpeta"] == os.getcwd():
            ctx.update({k: old[k] for k in ("id", "tarea", "pasos", "tokens", "cambios", "accesos", "aprobar") if k in old})
            messages = lab_messages(old["id"]) or messages
            say("  Retomando la sesión %s (%d pasos)." % (old["id"], len(old["pasos"])), DIM)
    if once:
        messages.append({"role": "user", "content": prompt})
        ui = TermUI()
        try:
            agent_run(cfg, ctx, messages, ui, int(sess.get("pasos") or 40))
        except (RuntimeError, LabStop) as exc:
            say("  " + str(exc), RED, True)
            return 1
        finally:
            ctx["estado"] = "lista"
            lab_save(ctx)
            lab_messages(ctx["id"], messages)
        return 0
    try:
        import readline
        hist = os.path.join(LAB_STATE, "historial")
        os.makedirs(LAB_STATE, exist_ok=True)
        try:
            readline.read_history_file(hist)
        except OSError:
            pass
        readline.set_history_length(1000)
    except ImportError:
        readline, hist = None, ""
    bridge_on = start_bridge_background(cfg)
    session_welcome(cfg, ctx, bridge_on)
    if not cfg.get("configurado_web") and bridge_on and open_page(cfg):
        cfg["configurado_web"] = True
        save_config(cfg)
    ui = TermUI()
    lab_save(ctx)
    pending, last_interrupt = prompt, 0
    while True:
        try:
            if pending:
                line, pending = pending, None
                say("  " + paint("› ", ORANGE, True) + paint(line, BONE))
            else:
                say(session_status(ctx))
                line = session_read()
        except KeyboardInterrupt:
            if time.time() - last_interrupt < 2:
                break
            last_interrupt = time.time()
            say("\n  (Ctrl+C otra vez o /salir para terminar)", DIM)
            continue
        except EOFError:
            break
        if not line:
            continue
        if line.startswith("/"):
            try:
                session_command(cfg, ctx, messages, line)
            except EOFError:
                break
            except (RuntimeError, ValueError, OSError) as exc:
                say("  " + str(exc), RED)
            continue
        if line.startswith("!"):
            session_shell(ctx, messages, line[1:].strip())
            continue
        if ctx["tarea"].startswith("Sesión en "):
            ctx["tarea"] = line[:200]
        messages.append({"role": "user", "content": line})
        say()
        try:
            status = agent_run(cfg, ctx, messages, ui, int(sess.get("pasos") or 40))
            if status == "limite":
                say("  Límite de pasos por mensaje alcanzado; escribe «sigue» para continuar.", AMBER)
        except (KeyboardInterrupt, LabStop):
            if ui.spinner:
                ui.spinner.stop()
                ui.spinner = None
            messages.append({"role": "user", "content": "(La persona interrumpió este turno.)"})
            say("\n  Interrumpido.", AMBER)
        except RuntimeError as exc:
            say("  " + str(exc), RED, True)
        ctx["estado"] = "lista"
        lab_save(ctx)
        lab_messages(ctx["id"], messages)
        say()
    if readline and hist:
        try:
            readline.write_history_file(hist)
        except OSError:
            pass
    if ctx.get("root"):
        subprocess.run(["sudo", "-k"], capture_output=True)
    lab_messages(ctx["id"], messages)
    say("\n  Hasta luego. Cambios de esta sesión: %d · retomar: icaro --continuar" % len(ctx["cambios"]), DIM)
    return 0


BRIDGE_QUIET = False
APP_STATE = os.path.join(LAB_STATE, "app.json")
APP_PROFILE = os.path.join(os.path.dirname(LAB_STATE), "app-perfil")
DESKTOP_PATH = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "applications", "icaro.desktop")
ICON_PATH = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "icons", "hicolor", "scalable", "apps", "icaro.svg")
APP_BROWSERS = ["chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "brave", "brave-browser", "microsoft-edge-stable", "vivaldi-stable", "vivaldi"]


def hardware_info():
    run = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return [
        {"id": "gpu", "nombre": "GPU", "detalle": ", ".join(gpu_vendors()) or "no detectada", "ok": bool(glob.glob("/dev/dri") or glob.glob("/dev/nvidia*"))},
        {"id": "pantalla", "nombre": "Pantalla", "detalle": os.environ.get("XDG_SESSION_TYPE") or ("x11" if os.environ.get("DISPLAY") else "sin sesión gráfica"),
         "ok": bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))},
        {"id": "sonido", "nombre": "Sonido", "detalle": "PipeWire" if os.path.exists(os.path.join(run, "pipewire-0")) else "PulseAudio" if os.path.exists(os.path.join(run, "pulse/native")) else "no detectado",
         "ok": os.path.exists(os.path.join(run, "pipewire-0")) or os.path.exists(os.path.join(run, "pulse/native"))},
        {"id": "usb", "nombre": "USB y serie", "detalle": "%d puerto(s) serie" % len(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")), "ok": os.path.isdir("/dev/bus/usb")},
        {"id": "camara", "nombre": "Cámara", "detalle": "%d dispositivo(s)" % len(glob.glob("/dev/video*")), "ok": bool(glob.glob("/dev/video*"))},
    ]


def accounts_info():
    out = []
    gh_user = ""
    if shutil.which("gh"):
        res = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=15)
        gh_user = res.stdout.strip() if res.returncode == 0 else ""
    out.append({"id": "github", "nombre": "GitHub", "detalle": ("@" + gh_user) if gh_user else ("sin sesión: gh auth login" if shutil.which("gh") else "falta gh"), "ok": bool(gh_user)})
    sock = os.environ.get("SSH_AUTH_SOCK")
    keys = 0
    if sock and os.path.exists(sock) and shutil.which("ssh-add"):
        res = subprocess.run(["ssh-add", "-l"], capture_output=True, text=True)
        keys = len([l for l in res.stdout.splitlines() if l.strip()]) if res.returncode == 0 else 0
    out.append({"id": "ssh", "nombre": "Agente SSH", "detalle": "%d clave(s) cargada(s)" % keys if sock else "no activo", "ok": bool(sock and os.path.exists(sock))})
    ident = git_identity()
    out.append({"id": "git", "nombre": "Identidad git", "detalle": "%s <%s>" % (ident.get("GIT_AUTHOR_NAME", "—"), ident.get("GIT_AUTHOR_EMAIL", "—")) if ident else "sin configurar", "ok": bool(ident)})
    return out


class AppUI:
    interactive = False

    def __init__(self, stop):
        self.cond = threading.Condition()
        self.answer = None
        self.stop = stop

    def _wait(self, ctx, pending):
        with self.cond:
            self.answer = None
            ctx["pendiente"] = pending
            lab_save(ctx)
            while self.answer is None and not self.stop.is_set():
                self.cond.wait(0.5)
            answer = self.answer if self.answer is not None else {"respuesta": "d"}
            self.answer = None
        ctx["pendiente"] = None
        lab_save(ctx)
        return answer

    def decide(self, answer):
        with self.cond:
            self.answer = answer
            self.cond.notify_all()

    def thinking(self, ctx, on):
        lab_save(ctx)

    def step(self, ctx, rec):
        pass

    def approve(self, ctx, action, detail, preview, root=False):
        return self._wait(ctx, {"tipo": "aprobar", "accion": action, "detalle": detail[:300], "vista": (preview or "")[:30000]}).get("respuesta", "n")

    def ask(self, ctx, question):
        answer = self._wait(ctx, {"tipo": "pregunta", "pregunta": question})
        if answer.get("respuesta") == "d":
            raise LabStop()
        return str(answer.get("texto") or "")

    def say_text(self, ctx, text):
        pass

    def note(self, ctx, text, level="info"):
        ctx.setdefault("notas", []).append({"t": time.time(), "texto": text, "nivel": level})
        lab_save(ctx)



ORQ_PRESETS = {
    "video": {
        "nombre": "App de video",
        "prompt": "Editor de video ligero en navegador con línea de tiempo, recortes y exportación.",
        "tasks": [
            {"id": "v1", "title": "Arquitectura y estado", "file": "src/state.js", "category": "architecture", "weight": 25},
            {"id": "v2", "title": "Motor de línea de tiempo", "file": "src/timeline.js", "category": "logic", "weight": 35},
            {"id": "v3", "title": "Interfaz del editor", "file": "index.html", "category": "ui", "weight": 25},
            {"id": "v4", "title": "Guía de uso", "file": "README.md", "category": "docs", "weight": 15},
        ],
    },
    "web": {
        "nombre": "Sitio web",
        "prompt": "Sitio web responsive rápido con catálogo, filtros y tema oscuro.",
        "tasks": [
            {"id": "w1", "title": "Modelo de datos", "file": "data/items.json", "category": "architecture", "weight": 20},
            {"id": "w2", "title": "Estructura HTML", "file": "index.html", "category": "ui", "weight": 30},
            {"id": "w3", "title": "Estilos CSS", "file": "styles.css", "category": "ui", "weight": 20},
            {"id": "w4", "title": "Filtros y búsqueda", "file": "app.js", "category": "logic", "weight": 30},
        ],
    },
    "code": {
        "nombre": "CLI Python",
        "prompt": "Herramienta CLI en Python con comandos, configuración y pruebas con pytest.",
        "tasks": [
            {"id": "c1", "title": "Diseño de módulos", "file": "src/core.py", "category": "architecture", "weight": 30},
            {"id": "c2", "title": "Interfaz CLI", "file": "src/cli.py", "category": "logic", "weight": 30},
            {"id": "c3", "title": "Pruebas unitarias", "file": "tests/test_core.py", "category": "logic", "weight": 25},
            {"id": "c4", "title": "Documentación", "file": "README.md", "category": "docs", "weight": 15},
        ],
    },
    "study": {
        "nombre": "Guía de estudio",
        "prompt": "Guía interactiva de estudio con resumen, ejercicios y tarjetas de repaso.",
        "tasks": [
            {"id": "s1", "title": "Temario y estructura", "file": "temario.md", "category": "architecture", "weight": 25},
            {"id": "s2", "title": "Resumen clave", "file": "resumen.md", "category": "docs", "weight": 25},
            {"id": "s3", "title": "Ejercicios resueltos", "file": "ejercicios.md", "category": "logic", "weight": 25},
            {"id": "s4", "title": "Tarjetas interactivas", "file": "tarjetas.html", "category": "ui", "weight": 25},
        ],
    },
    "research": {
        "nombre": "Investigación",
        "prompt": "Informe técnico comparativo con metodología, datos y conclusiones.",
        "tasks": [
            {"id": "r1", "title": "Esquema y fuentes", "file": "esquema.md", "category": "architecture", "weight": 25},
            {"id": "r2", "title": "Análisis de datos", "file": "analisis.py", "category": "logic", "weight": 35},
            {"id": "r3", "title": "Informe final", "file": "informe.md", "category": "docs", "weight": 40},
        ],
    },
    "sim": {
        "nombre": "Simulación rápida",
        "prompt": "Proyecto mínimo para probar orquestación, contratos y sandbox.",
        "tasks": [
            {"id": "m1", "title": "Módulo base", "file": "calc.py", "category": "architecture", "weight": 40},
            {"id": "m2", "title": "Pruebas", "file": "test_calc.py", "category": "logic", "weight": 40},
            {"id": "m3", "title": "Notas", "file": "README.md", "category": "docs", "weight": 20},
        ],
    },
}

ORQ_RECIPES = {
    "gratis": {
        "icaro": "receta", "version": 1, "nombre": "Gratis · Gemini + Ollama",
        "estrategia": "specialty", "relevo": True, "carriles": 2, "parches": True,
        "autocorregir": {"on": True, "max": 3, "agent": ""},
        "agentes": [
            {"kind": "cloud", "pid": "gemini", "skills": ["architecture", "docs"]},
            {"kind": "local", "preset": "ollama", "model": "qwen2.5-coder:7b", "skills": ["logic", "ui", "docs"]},
        ],
    },
    "rotacion": {
        "icaro": "receta", "version": 1, "nombre": "Rotación · Gemini + OpenRouter + Groq",
        "estrategia": "balanced", "relevo": True, "carriles": 3, "parches": True,
        "autocorregir": {"on": True, "max": 2, "agent": ""},
        "agentes": [
            {"kind": "cloud", "pid": "gemini", "skills": ["architecture", "docs"]},
            {"kind": "cloud", "pid": "openrouter", "skills": ["logic", "docs"]},
            {"kind": "cloud", "pid": "groq", "skills": ["ui", "logic"]},
        ],
    },
    "privacidad": {
        "icaro": "receta", "version": 1, "nombre": "Privacidad local · Ollama + bwrap",
        "estrategia": "local", "relevo": False, "carriles": 1, "parches": True,
        "autocorregir": {"on": True, "max": 3, "agent": ""},
        "agentes": [
            {"kind": "local", "preset": "ollama", "model": "qwen2.5-coder:7b", "skills": ["architecture", "logic", "ui", "docs"]},
        ],
        "linux": {"backend": "bwrap", "permRead": True, "permWrite": True, "permExec": True, "permNoNet": True, "permOrch": False, "permConfirm": True},
    },
    "especialistas": {
        "icaro": "receta", "version": 1, "nombre": "Especialistas · 4 APIs",
        "estrategia": "specialty", "relevo": True, "carriles": 2, "parches": False,
        "agentes": [
            {"kind": "cloud", "pid": "gemini"}, {"kind": "cloud", "pid": "deepseek"},
            {"kind": "cloud", "pid": "claude"}, {"kind": "cloud", "pid": "openai"},
        ],
    },
}

PATCH_SYSTEM = (
    "Modifica archivos existentes usando bloques SEARCH/REPLACE:\n"
    "<<<<<<< SEARCH\nlíneas exactas\n=======\nlíneas nuevas\n>>>>>>> REPLACE\n"
    "Responde solo con bloques válidos."
)
PATCH_RE = re.compile(r"<{5,9} ?SEARCH[^\n]*\n([\s\S]*?)\n?={5,9}[^\n]*\n([\s\S]*?)\n?>{5,9} ?REPLACE[^\n]*")


def clean_code_output(text):
    t = re.sub(r"<think>[\s\S]*?</think>", "", text or "", flags=re.I).strip()
    m = re.match(r"^```[\w.+-]*\n([\s\S]*?)\n```$", t)
    return m.group(1) if m else t


def parse_patch(text):
    return [(m.group(1), m.group(2)) for m in PATCH_RE.finditer(text or "")]


def _locate_patch(src, search):
    idx = src.find(search)
    if idx != -1:
        return idx, idx + len(search)
    src_lines = src.split("\n")
    s_lines = search.split("\n")
    if not s_lines:
        return -1, -1
    for trim in (lambda s: s.rstrip(), lambda s: s.strip()):
        needle = [trim(l) for l in s_lines]
        for i in range(len(src_lines) - len(needle) + 1):
            if all(trim(src_lines[i + j]) == needle[j] for j in range(len(needle))):
                start = sum(len(l) + 1 for l in src_lines[:i])
                end = start + sum(len(l) + 1 for l in src_lines[i:i + len(needle)]) - 1
                return start, end
    return -1, -1


def apply_patch(src, text):
    crlf = "\r\n" in src
    out = src.replace("\r\n", "\n")
    blocks = parse_patch(text)
    if not blocks:
        return {"ok": False, "content": src, "applied": 0, "failed": 1}
    applied = failed = 0
    for search, replace in blocks:
        s_norm = search.replace("\r\n", "\n")
        r_norm = replace.replace("\r\n", "\n")
        a, b = _locate_patch(out, s_norm)
        if a == -1:
            failed += 1
        else:
            out = out[:a] + r_norm + out[b:]
            applied += 1
    if crlf:
        out = out.replace("\n", "\r\n")
    return {"ok": applied > 0 and failed == 0, "content": out, "applied": applied, "failed": failed}


def extract_contract(filename, src):
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    out, seen = [], set()

    def add(sig):
        sig = re.sub(r"\s+", " ", sig).strip()
        if sig and sig not in seen and len(out) < 35:
            seen.add(sig)
            out.append(sig)

    if ext in ("js", "mjs", "cjs", "ts", "tsx", "jsx"):
        for m in re.finditer(r"^\s*export\s+(?:default\s+)?(?:async\s+)?(function|class|const|let|type|interface)\s+([\w$]+)", src, re.M):
            add(f"export {m.group(1)} {m.group(2)}")
        for m in re.finditer(r"^(?:async\s+)?function\s+([\w$]+\s*\([^)\n]{0,60}\))", src, re.M):
            add(f"function {m.group(1)}")
        for m in re.finditer(r"\.(get|post|put|patch|delete)\s*\(\s*['\"]([^'\"]+)", src):
            add(f"{m.group(1).upper()} {m.group(2)}")
    elif ext == "py":
        for m in re.finditer(r"^(class\s+\w+(?:\([^)\n]{0,40}\))?|def\s+\w+\s*\([^)\n]{0,70}\))", src, re.M):
            add(m.group(1))
        for m in re.finditer(r"@\w+\.(get|post|put|delete|route)\s*\(\s*['\"]([^'\"]+)", src):
            add(f"{m.group(1).upper()} {m.group(2)}")
    elif ext in ("html", "htm"):
        for m in re.finditer(r"<script[^>]*\ssrc=[\"']([^\"']+)", src, re.I):
            add(f"script {m.group(1)}")
        for m in re.finditer(r"\bid=[\"']([\w-]+)", src):
            add(f"#{m.group(1)}")
    elif ext == "json":
        try:
            data = json.loads(src)
            if isinstance(data, dict):
                for k in list(data.keys())[:25]:
                    add(f"key {k}")
        except ValueError:
            pass
    elif ext in ("go", "rs", "java", "kt", "cs"):
        for m in re.finditer(r"^\s*(?:pub\s+|public\s+)?(?:async\s+)?(fn|func|class|struct|interface|enum)\s+(\w+)", src, re.M):
            add(f"{m.group(1)} {m.group(2)}")
    elif ext == "sql":
        for m in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"']?(\w+)", src, re.I):
            add(f"TABLE {m.group(1)}")
    return out


def suspects_from(trace, files):
    low = (trace or "").lower()
    hits = []
    for path in files:
        base = os.path.basename(path).lower()
        stem = os.path.splitext(base)[0]
        if path.lower() in low or base in low or (len(stem) > 2 and re.search(r"\b" + re.escape(stem) + r"\b", low)):
            hits.append(path)
    return hits[:3] if hits else list(files.keys())[:2]


def normalize_recipe(raw):
    if not isinstance(raw, dict):
        raise ValueError("Receta inválida.")
    out = {
        "icaro": "receta",
        "version": 1,
        "nombre": str(raw.get("nombre") or "Receta")[:80],
        "estrategia": raw.get("estrategia") if raw.get("estrategia") in ("specialty", "local", "cost", "balanced", "manual") else "specialty",
        "relevo": bool(raw.get("relevo", True)),
        "carriles": max(1, min(int(raw.get("carriles") or 2), 4)),
        "parches": bool(raw.get("parches", False)),
        "autocorregir": {
            "on": bool((raw.get("autocorregir") or {}).get("on", False)),
            "max": max(1, min(int((raw.get("autocorregir") or {}).get("max") or 3), 10)),
            "agent": str((raw.get("autocorregir") or {}).get("agent") or "")[:40],
        },
        "agentes": [],
    }
    for a in (raw.get("agentes") or [])[:8]:
        if isinstance(a, dict):
            item = {k: v for k, v in a.items() if k not in ("apiKey", "extraKeys", "key", "token")}
            out["agentes"].append(item)
    lx = raw.get("linux")
    if isinstance(lx, dict):
        out["linux"] = {k: v for k, v in lx.items() if k in ("backend", "cmd", "image", "permRead", "permWrite", "permExec", "permNoNet", "permOrch", "permConfirm")}
    return out


class OrqRunner:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.running = False
        self.goal = ORQ_PRESETS["code"]["prompt"]
        self.strategy = "specialty"
        self.auto_relay = True
        self.threads = 2
        self.patch_mode = False
        self.autofix = {"on": False, "max": 3, "agent": ""}
        self.base_dir = ""
        self.tasks = []
        self.files = {}
        self.contracts = {}
        self.logs = []
        self.last_test = None
        self.last_digest = None
        self.load_preset("code")

    def log(self, text, level="info"):
        with self.lock:
            self.logs.append({"t": time.strftime("%H:%M:%S"), "texto": str(text), "nivel": level})
            self.logs = self.logs[-120:]

    def available_models(self):
        models = []
        for prov, info in CUENTAS.items():
            st = account_status(prov)
            if st["instalado"] and st["sesion"] != "no iniciada":
                models.append({"id": prov, "nombre": info["nombre"], "kind": "cuenta", "skills": ["architecture", "logic", "ui", "docs"]})
        for prov, (name, url, env_key, default_model, _) in LAB_PROVIDERS.items():
            if prov == "url":
                continue
            if not env_key:
                m = lab_model(f"{prov}:{default_model}")
                if local_up(m, 0.4):
                    models.append({"id": f"{prov}:{default_model}", "nombre": name, "kind": "local", "skills": ["logic", "ui", "docs"]})
            elif model_key({"proveedor": prov, "env": env_key}):
                skills = ["architecture", "docs"] if prov in ("gemini", "claude") else ["logic", "ui", "docs"]
                models.append({"id": f"{prov}:{default_model}", "nombre": name, "kind": "cloud", "skills": skills})
        for row in red_info(True, 0.6):
            if row["estado"] == "activo" and row["modelo"]:
                models.append({"id": "red:%s:%s" % (row["nombre"], row["modelo"]), "nombre": "%s (red)" % row["nombre"], "kind": "local", "skills": ["logic", "ui", "docs"]})
        return models

    def pick_agent(self, task, models, exclude=None):
        exclude = set(exclude or [])
        pool = [m for m in models if m["id"] not in exclude]
        if not pool:
            return None
        if self.strategy == "manual" and task.get("agent_id"):
            chosen = [m for m in pool if m["id"] == task["agent_id"]]
            if chosen:
                return chosen[0]
        if self.strategy in ("local", "cost"):
            order = {"local": 0, "cuenta": 1, "cloud": 2} if self.strategy == "cost" else {"local": 0}
            return sorted(pool, key=lambda m: order.get(m["kind"], 3))[0]
        if self.strategy in ("specialty", "manual"):
            matched = [m for m in pool if task.get("category") in m.get("skills", [])]
            if matched:
                return matched[0]
        stable = sum(ord(c) for c in str(task.get("id", "")))
        return pool[stable % len(pool)]

    def load_preset(self, key):
        p = ORQ_PRESETS.get(key)
        if not p:
            raise ValueError("Plantilla desconocida.")
        with self.lock:
            self.goal = p["prompt"]
            self.tasks = [dict(t, status="pending", progress=0, agent="", action="create", contract=[]) for t in p["tasks"]]
            self.files = {}
            self.contracts = {}
            self.last_test = None
            self.last_digest = None
        self.log(f"Plantilla cargada: {p['nombre']}")

    def normalize_weights(self):
        if not self.tasks:
            return
        total = sum(max(1, int(t.get("weight") or 1)) for t in self.tasks)
        acc = 0
        for i, t in enumerate(self.tasks):
            if i == len(self.tasks) - 1:
                t["weight"] = max(1, 100 - acc)
            else:
                w = max(1, round(max(1, int(t.get("weight") or 1)) * 100 / total))
                t["weight"] = w
                acc += w

    def _call_model(self, spec, system, user):
        model = lab_model(spec)
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]
        if model.get("cli"):
            with CLI_SLOTS:
                text, tokens, _ = cli_chat(model, messages, agente=False)
            return text, tokens
        text, tokens, _ = lab_chat(model, model_key(model), messages)
        return text, tokens

    def decompose(self, goal):
        goal = (goal or "").strip() or self.goal
        self.goal = goal
        models = self.available_models()
        base_tree = []
        if self.patch_mode and self.base_dir and os.path.isdir(os.path.expanduser(self.base_dir)):
            tree_res = project_tree(dict(self.cfg, project=self.base_dir))
            base_tree = [f["path"] for f in tree_res.get("files", [])[:120]]
        if models:
            try:
                sys_p = "Devuelve SOLO un JSON array de 3 a 6 tareas: [{\"title\":\"...\",\"file\":\"ruta\",\"category\":\"architecture|logic|ui|docs\",\"weight\":25,\"action\":\"create|edit\"}]. Los pesos deben sumar 100."
                usr_p = f"Objetivo: {goal}" + ("\nArchivos existentes:\n" + "\n".join(base_tree) if base_tree else "")
                planner = self.pick_agent({"id": "plan", "category": "architecture"}, models) or models[0]
                raw, _ = self._call_model(planner["id"], sys_p, usr_p)
                m = re.search(r"\[[\s\S]*\]", clean_code_output(raw))
                if m:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed, list) and parsed:
                        tasks = []
                        for i, item in enumerate(parsed[:8]):
                            path = "/".join(x for x in str(item.get("file") or "").replace("\\", "/").split("/") if x not in ("", ".", "..")) or f"archivo_{i+1}.txt"
                            cat = item.get("category") if item.get("category") in ("architecture", "logic", "ui", "docs") else "logic"
                            act = "edit" if (path in base_tree and self.patch_mode) else "create"
                            tasks.append({"id": f"t{i+1}", "title": str(item.get("title") or path)[:80], "file": path,
                                          "category": cat, "weight": int(item.get("weight") or 20), "status": "pending",
                                          "progress": 0, "agent": "", "action": act, "contract": []})
                        with self.lock:
                            self.tasks = tasks
                            self.normalize_weights()
                        self.log(f"Plan generado con {planner['nombre']}: {len(tasks)} tareas.")
                        return self.state()
            except Exception as exc:
                self.log(f"Planificador IA falló ({exc}); usando plan local.", "warn")
        if base_tree and self.patch_mode:
            words = [w for w in re.findall(r"[a-z0-9_]{3,}", goal.lower())]
            scored = sorted(base_tree, key=lambda p: sum(w in p.lower() for w in words), reverse=True)[:3]
            tasks = [{"id": f"p{i+1}", "title": f"Actualizar {os.path.basename(p)}", "file": p, "category": "logic",
                      "weight": 100 // max(1, len(scored)), "status": "pending", "progress": 0, "agent": "", "action": "edit", "contract": []}
                     for i, p in enumerate(scored)]
        else:
            tasks = [
                {"id": "d1", "title": "Arquitectura base", "file": "src/core.py", "category": "architecture", "weight": 30, "status": "pending", "progress": 0, "agent": "", "action": "create", "contract": []},
                {"id": "d2", "title": "Lógica principal", "file": "src/main.py", "category": "logic", "weight": 35, "status": "pending", "progress": 0, "agent": "", "action": "create", "contract": []},
                {"id": "d3", "title": "Pruebas", "file": "tests/test_main.py", "category": "logic", "weight": 20, "status": "pending", "progress": 0, "agent": "", "action": "create", "contract": []},
                {"id": "d4", "title": "Documentación", "file": "README.md", "category": "docs", "weight": 15, "status": "pending", "progress": 0, "agent": "", "action": "create", "contract": []},
            ]
        with self.lock:
            self.tasks = tasks
            self.normalize_weights()
        self.log(f"Plan local generado: {len(tasks)} tareas.")
        return self.state()

    def _build_prompt(self, task, existing=""):
        contracts_txt = "\n".join(f"- {f}: {', '.join(sigs[:12])}" for f, sigs in self.contracts.items() if sigs and f != task["file"])
        base = f"Proyecto: {self.goal}\nArchivo: {task['file']}\nTarea: {task['title']}"
        if contracts_txt:
            base += "\n\nContratos de archivos ya escritos:\n" + contracts_txt
        if existing and task.get("action") == "edit":
            return PATCH_SYSTEM, base + f"\n\nContenido actual de {task['file']}:\n```\n{existing}\n```"
        return "Devuelve únicamente el contenido completo y listo para usar del archivo solicitado, sin explicaciones.", base

    def _run_task(self, task, models):
        existing = ""
        if task.get("action") == "edit" and self.base_dir:
            full = os.path.join(os.path.expanduser(self.base_dir), task["file"])
            if os.path.isfile(full):
                try:
                    existing = open(full, encoding="utf-8", errors="replace").read()
                except OSError:
                    existing = ""
        if not models:
            time.sleep(0.25)
            content = f"# {task['title']}\n# Proyecto: {self.goal}\n"
            with self.lock:
                task.update(status="done", progress=100, agent="demo")
                self.files[task["file"]] = content
                sigs = extract_contract(task["file"], content)
                task["contract"] = sigs
                self.contracts[task["file"]] = sigs
            self.log(f"[demo] {task['file']} generado.")
            return
        tried = []
        while not self.stop.is_set():
            ag = self.pick_agent(task, models, exclude=tried)
            if not ag:
                with self.lock:
                    task["status"] = "error"
                self.log(f"Sin agentes disponibles para {task['file']}.", "err")
                return
            tried.append(ag["id"])
            with self.lock:
                task.update(status="running", progress=35, agent=ag["nombre"])
            try:
                sys_p, usr_p = self._build_prompt(task, existing)
                raw, _ = self._call_model(ag["id"], sys_p, usr_p)
                if existing and task.get("action") == "edit":
                    res = apply_patch(existing, raw)
                    content = res["content"] if res["ok"] else clean_code_output(raw)
                else:
                    content = clean_code_output(raw)
                sigs = extract_contract(task["file"], content)
                with self.lock:
                    self.files[task["file"]] = content
                    self.contracts[task["file"]] = sigs
                    task.update(status="done", progress=100, contract=sigs)
                self.log(f"{ag['nombre']} completó {task['file']} ({len(sigs)} firmas).")
                return
            except Exception as exc:
                self.log(f"{ag['nombre']} falló en {task['file']}: {exc}", "warn")
                if not self.auto_relay:
                    with self.lock:
                        task["status"] = "error"
                    return

    def start(self):
        if self.running:
            raise RuntimeError("El orquestador ya está en marcha.")
        if not self.tasks:
            self.decompose(self.goal)
        self.stop.clear()
        self.running = True
        for t in self.tasks:
            if t["status"] != "done":
                t.update(status="pending", progress=0)
        threading.Thread(target=self._run_loop, daemon=True).start()

    def _run_loop(self):
        models = self.available_models()
        self.log(f"Iniciando orquestación ({len(models)} IAs activas, {self.threads} carriles).")
        try:
            arch = [t for t in self.tasks if t.get("category") == "architecture" and t["status"] != "done"]
            rest = [t for t in self.tasks if t.get("category") != "architecture" and t["status"] != "done"]
            for batch in (arch, rest):
                idx = [0]
                def worker():
                    while not self.stop.is_set():
                        with self.lock:
                            if idx[0] >= len(batch):
                                return
                            t = batch[idx[0]]
                            idx[0] += 1
                        self._run_task(t, models)
                workers = [threading.Thread(target=worker, daemon=True) for _ in range(min(self.threads, max(1, len(batch))))]
                for w in workers:
                    w.start()
                for w in workers:
                    w.join()
        finally:
            self.running = False
            self.log("Orquestación finalizada." if not self.stop.is_set() else "Orquestación detenida.")

    def stop_run(self):
        self.stop.set()

    def test_and_autofix(self):
        if not self.files:
            raise ValueError("No hay archivos generados para probar.")
        target_cfg = dict(self.cfg, project=self.base_dir or self.cfg["project"])
        max_attempts = self.autofix["max"] if self.autofix.get("on") else 1
        models = self.available_models()
        res = None
        for attempt in range(1, max_attempts + 1):
            res = run_test(target_cfg, clean_files(self.files))
            self.last_test = res
            if res["returncode"] == 0:
                self.last_digest = digest(self.files)
                self.log(f"Pruebas superadas (intento {attempt}).")
                break
            self.log(f"Pruebas fallaron (código {res['returncode']}, intento {attempt}/{max_attempts}).", "warn")
            if not self.autofix.get("on") or not models or attempt >= max_attempts:
                break
            trace = (res.get("stdout", "") + "\n" + res.get("stderr", ""))[-4000:]
            fixer = self.autofix.get("agent") or models[0]["id"]
            for path in suspects_from(trace, self.files):
                try:
                    usr_p = f"Corrige {path} según este error de pruebas:\n{trace}\n\nArchivo actual:\n```\n{self.files[path]}\n```"
                    raw, _ = self._call_model(fixer, PATCH_SYSTEM, usr_p)
                    patched = apply_patch(self.files[path], raw)
                    self.files[path] = patched["content"] if patched["ok"] else clean_code_output(raw)
                    self.contracts[path] = extract_contract(path, self.files[path])
                    self.log(f"Auto-corrección aplicada en {path}.")
                except Exception as exc:
                    self.log(f"Auto-corrección falló en {path}: {exc}", "warn")
        return res

    def apply_to_project(self):
        if not self.files:
            raise ValueError("No hay archivos para aplicar.")
        target_cfg = dict(self.cfg, project=self.base_dir or self.cfg["project"])
        res = apply_files(target_cfg, clean_files(self.files))
        self.log(f"Aplicados {len(res['aplicados'])} archivos (respaldo: {res['respaldo'] or 'ninguno'}).")
        return res

    def export_zip(self, dest=""):
        if not self.files:
            raise ValueError("No hay archivos para exportar.")
        out_dir = os.path.expanduser(dest) if dest else os.path.expanduser("~/Descargas")
        if not os.path.isdir(out_dir):
            out_dir = os.path.expanduser("~")
        path = os.path.join(out_dir, f"icaro-{time.strftime('%Y%m%d-%H%M%S')}.zip")
        manifest = {"proyecto": self.goal, "generado": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "contratos": self.contracts}
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, content in clean_files(self.files).items():
                zf.writestr(rel, content)
            zf.writestr("icaro-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        self.log(f"Exportado: {path}")
        return {"ok": True, "ruta": path}

    def state(self):
        with self.lock:
            done_w = sum(t["weight"] for t in self.tasks if t["status"] == "done")
            return {
                "running": self.running, "goal": self.goal, "strategy": self.strategy,
                "autoRelay": self.auto_relay, "threads": self.threads, "patchMode": self.patch_mode,
                "autofix": dict(self.autofix), "baseDir": self.base_dir, "progress": min(100, done_w),
                "tasks": [dict(t) for t in self.tasks], "files": dict(self.files),
                "contracts": dict(self.contracts), "logs": list(self.logs[-40:]),
                "lastTest": self.last_test,
                "presets": {k: {"nombre": v["nombre"], "prompt": v["prompt"]} for k, v in ORQ_PRESETS.items()},
            }


class AppRunner:
    def __init__(self, cfg):
        self.cfg = cfg
        self.thread = None
        self.ctx = None
        self.ui = None
        self.stop = threading.Event()
        self.orq = OrqRunner(cfg)

    def busy(self):
        return bool((self.thread and self.thread.is_alive()) or self.orq.running)

    def start(self, ctx, messages):
        if self.busy():
            raise RuntimeError("Ya hay un laboratorio en marcha en la app.")
        self.stop = threading.Event()
        self.ctx, self.ui = ctx, AppUI(self.stop)
        ctx["pendiente"], ctx["origen"] = None, "app"
        self.thread = threading.Thread(target=self.run, args=(ctx, messages), daemon=True)
        self.thread.start()

    def run(self, ctx, messages):
        try:
            status = agent_run(self.cfg, ctx, messages, self.ui, ctx["max_pasos"] - len(ctx["pasos"]), self.stop)
            lab_finish(ctx, messages, status)
        except LabStop:
            lab_finish(ctx, messages, "detenido")
        except Exception as exc:
            lab_finish(ctx, messages, "error", str(exc))


def app_open_window(url):
    for name in APP_BROWSERS:
        path = shutil.which(name)
        if path:
            os.makedirs(APP_PROFILE, mode=0o700, exist_ok=True)
            subprocess.Popen([path, "--app=" + url, "--user-data-dir=" + APP_PROFILE, "--class=icaro", "--name=icaro", "--no-first-run", "--no-default-browser-check"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return name
    for name in ("firefox", "librewolf", "floorp", "zen-browser"):
        path = shutil.which(name)
        if path:
            subprocess.Popen([path, "--new-window", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return name
    if (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return "xdg-open"
    return ""


def app_existing():
    try:
        with open(APP_STATE, encoding="utf-8") as fh:
            info = json.load(fh)
        req = urllib.request.Request("http://127.0.0.1:%d/api/ping" % info["port"], headers={"X-Icaro-Token": info["token"]})
        with urllib.request.urlopen(req, timeout=1) as res:
            if json.load(res).get("ok"):
                return info
    except Exception:
        pass
    return None


def app_handler(cfg, token, port, runner, beat):
    origin = "http://127.0.0.1:%d" % port
    hosts = ("127.0.0.1:%d" % port,)
    static = {"/": ("app.html", "text/html; charset=utf-8"), "/icaro.svg": ("icaro.svg", "image/svg+xml")}

    class Handler(BaseHTTPRequestHandler):
        server_version = "IcaroApp/" + VERSION

        def log_message(self, fmt, *args):
            pass

        def send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                 "font-src https://fonts.gstatic.com; img-src 'self' data:; frame-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def reply(self, code, data):
            self.send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def guard(self, api):
            if self.headers.get("Host", "") not in hosts:
                self.reply(403, {"error": "Host no permitido."})
                return False
            sent = self.headers.get("Origin")
            if sent is not None and sent != origin:
                self.reply(403, {"error": "Origen no permitido."})
                return False
            if api and not hmac.compare_digest(self.headers.get("X-Icaro-Token", ""), token):
                self.reply(401, {"error": "Token incorrecto: abre la app desde el menú o con  icaro app"})
                return False
            if api and self.command == "POST" and self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                self.reply(415, {"error": "Se requiere JSON."})
                return False
            return True

        def do_GET(self):
            if not self.guard(self.path.startswith("/api/")):
                return
            path, _, query = self.path.partition("?")
            q = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
            if path in static:
                name, ctype = static[path]
                try:
                    with open(os.path.join(APP_FILES, name), "rb") as fh:
                        return self.send(200, fh.read(), ctype)
                except OSError:
                    return self.send(404, ("Falta %s junto a icaro.py: icaro actualizar" % name).encode(), "text/plain; charset=utf-8")
            try:
                self.reply(200, app_get(cfg, path, q, runner, beat))
            except KeyError:
                self.reply(404, {"error": "No existe."})
            except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
                self.reply(400, {"error": str(exc)})

        def do_POST(self):
            if not self.guard(True):
                return
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if size > MAX_BODY:
                    raise ValueError("Petición demasiado grande.")
                body = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("JSON no válido.")
                self.reply(200, app_post(cfg, self.path, body, runner))
            except KeyError:
                self.reply(404, {"error": "No existe."})
            except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
                self.reply(400, {"error": str(exc)})

    return Handler


def app_providers():
    out = {k: {"nombre": v[0], "modelo": v[3]} for k, v in LAB_PROVIDERS.items()}
    out.update({k: {"nombre": v["nombre"], "modelo": "", "cuenta": True} for k, v in CUENTAS.items()})
    out.update({"red:" + n: {"nombre": n + " · red local", "modelo": srv.get("modelo", ""), "red": True} for n, srv in sorted(red_load()["servidores"].items())})
    return out


def app_get(cfg, path, q, runner, beat):
    if path == "/api/ping":
        beat[0] = time.time()
        return {"ok": True}
    if path == "/api/estado":
        user = getpass.getuser()
        return {"version": VERSION, "usuario": user, "equipo": socket.gethostname(), "sistema": [list(r) for r in system_info()],
                "aviso": cfg.get("aviso") == AVISO_VERSION, "aviso_texto": AVISO, "motor": cfg["backend"], "motor_ok": shutil.which(ENGINE_BIN[cfg["backend"]]) is not None,
                "lab": cfg["lab"], "proveedores": app_providers(),
                "aprobar": LAB_APROBAR, "accesos": [list(a) for a in LAB_ACCESOS], "llavero": bool(_secret_tool()), "ocupado": runner.busy(),
                "puente": service_active(), "casa": os.path.expanduser("~"),
                "sandbox": {k: cfg[k] for k in ("backend", "project", "cmd", "image", "copy_repo", "writable", "exec_tests", "no_net", "apply", "confirm")}}
    if path == "/api/ias":
        return {"ias": ias_info()}
    if path == "/api/ias-cuenta":
        return {"cuentas": accounts_ai_info()}
    if path == "/api/red":
        usage = usage_today()
        rows = red_info(q.get("probar", "1") != "0")
        for r in rows:
            r["hoy"] = usage.get("red:" + r["nombre"], {"n": 0, "tok": 0})
        return {"servidores": rows, "tipos": {k: {"nombre": v[0], "puerto": v[1]} for k, v in RED_TIPOS.items()}, "compartir": red_share_hint(),
                "proveedores": app_providers()}
    if path == "/api/apps":
        return {"apps": installed_apps()}
    if path == "/api/cuentas":
        return {"cuentas": accounts_info(), "hardware": hardware_info()}
    if path == "/api/perfiles":
        data = access_load()
        return {"perfiles": data["perfiles"], "secretos": [{"nombre": n, "donde": secret_where("token:" + n) or "falta"} for n in data["secretos"]]}
    if path == "/api/carpetas":
        base = os.path.realpath(os.path.expanduser(q.get("ruta") or "~"))
        if not os.path.isdir(base):
            raise ValueError("No es una carpeta.")
        names = []
        try:
            for name in sorted(os.listdir(base), key=str.lower):
                if not name.startswith(".") and os.path.isdir(os.path.join(base, name)):
                    names.append(name)
        except PermissionError:
            pass
        return {"ruta": base, "padre": os.path.dirname(base) if base != "/" else "", "carpetas": names[:400]}
    if path == "/api/lab/lista":
        return {"labs": lab_list(60)}
    if path == "/api/lab/estado":
        st = lab_load(q.get("id")) if q.get("id") else (runner.ctx and lab_load(runner.ctx["id"])) or None
        out = lab_public(st)
        out["en_marcha"] = bool(st and runner.busy() and runner.ctx and runner.ctx["id"] == st["id"])
        return out
    if path == "/api/lab/archivo":
        return lab_file(lab_load(q.get("id")), q.get("ruta", ""))
    if path == "/api/lab/diferencias":
        st = lab_load(q.get("id"))
        if not st or not st.get("desde"):
            raise ValueError("Este laboratorio no partió de una carpeta tuya.")
        files = app_lab_files(st)
        report, diff = summarize(dict(cfg, project=st["desde"]), files)
        return {"destino": st["desde"], "archivos": [r for r in report if r["estado"] != "igual"], "diff": diff[:200000]}
    if path == "/api/orq/estado":
        return runner.orq.state()
    if path == "/api/recetas":
        return {"recetas": ORQ_RECIPES}
    raise KeyError(path)


def app_lab_files(st):
    files = {}
    for f in lab_tree(st["carpeta"], MAX_TREE):
        with open(os.path.join(st["carpeta"], f["path"]), "rb") as fh:
            data = fh.read()
        if b"\0" not in data[:4096]:
            files[f["path"]] = data.decode("utf-8", errors="replace")
    return files


def app_post(cfg, path, body, runner):
    if path == "/api/aviso":
        if body.get("texto", "").strip().lower() != "acepto":
            raise ValueError("Escribe «acepto».")
        cfg["aviso"] = AVISO_VERSION
        save_config(cfg)
        return {"ok": True}
    if cfg.get("aviso") != AVISO_VERSION:
        raise ValueError("Primero acepta el aviso de responsabilidad.")
    if path == "/api/clave":
        prov = body.get("proveedor", "")
        if prov not in LAB_PROVIDERS or not LAB_PROVIDERS[prov][2]:
            raise ValueError("Proveedor sin clave.")
        if body.get("borrar"):
            secret_del("proveedor:" + prov)
            return {"ok": True}
        value = str(body.get("clave") or "").strip()
        if not value:
            raise ValueError("Clave vacía.")
        return {"ok": True, "donde": secret_set("proveedor:" + prov, value)}
    if path == "/api/ia/probar":
        model = lab_model(body.get("modelo", ""), body.get("url", ""))
        if model.get("cli"):
            text, tokens, latency = cli_chat(model, [{"role": "user", "content": "Responde solo: ok"}])
            return {"ok": True, "respuesta": text.strip()[:200], "tokens": tokens, "latencia": round(latency, 2), "modelo": provider_label(model["proveedor"])}
        text, tokens, latency = lab_chat(model, model_key(model), [{"role": "user", "content": "Responde solo: ok"}])
        return {"ok": True, "respuesta": text.strip()[:200], "tokens": tokens, "latencia": round(latency, 2), "modelo": model["modelo"]}
    if path == "/api/perfil":
        name = str(body.get("nombre") or "").strip()
        if not re.match(r"^[\w.-]{1,40}$", name):
            raise ValueError("Nombre de perfil: letras, números, punto, guion (máx. 40).")
        data = access_load()
        if body.get("borrar"):
            data["perfiles"].pop(name, None)
        else:
            accesos = [a for a in lab_access_list(body.get("accesos") or []) if not a.startswith("perfil:")]
            lab_sandbox(cfg, accesos, 10)
            data["perfiles"][name] = {"accesos": accesos, "nota": str(body.get("nota") or "")[:200], "actualizado": time.time()}
        access_save(data)
        return {"ok": True, "perfiles": data["perfiles"]}
    if path == "/api/secreto":
        name = str(body.get("nombre") or "").strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$", name):
            raise ValueError("Nombre de variable no válido (ej. NOTION_TOKEN).")
        data = access_load()
        if body.get("borrar"):
            secret_del("token:" + name)
            data["secretos"] = [n for n in data["secretos"] if n != name]
            access_save(data)
            return {"ok": True}
        value = str(body.get("valor") or "")
        if not value.strip():
            raise ValueError("Valor vacío.")
        where = secret_set("token:" + name, value.strip())
        if name not in data["secretos"]:
            data["secretos"].append(name)
        access_save(data)
        return {"ok": True, "donde": where}
    if path == "/api/lab/iniciar":
        accesos = lab_access_list(body.get("accesos") or [])
        lab, messages = lab_create(cfg, str(body.get("tarea") or "").strip() or "", body.get("modelo") or cfg["lab"]["modelo"], body.get("url") or "",
                                   accesos, body.get("aprobar") or cfg["lab"]["aprobar"], max(1, min(int(body.get("pasos") or cfg["lab"]["pasos"]), 200)), body.get("desde") or "") \
            if str(body.get("tarea") or "").strip() else (None, None)
        if not lab:
            raise ValueError("Escribe una tarea.")
        cfg["lab"].update({"modelo": body.get("modelo") or cfg["lab"]["modelo"], "aprobar": lab["aprobar"], "accesos": accesos})
        save_config(cfg)
        runner.start(lab, messages)
        return {"ok": True, "id": lab["id"]}
    if path == "/api/lab/decidir":
        if not runner.busy() or not runner.ctx or runner.ctx["id"] != body.get("id"):
            raise ValueError("Ese laboratorio no está esperando.")
        runner.ui.decide({"respuesta": body.get("respuesta", "n"), "texto": str(body.get("texto") or "")[:4000]})
        return {"ok": True}
    if path == "/api/lab/detener":
        runner.stop.set()
        if runner.ui:
            runner.ui.decide({"respuesta": "d"})
        return {"ok": True}
    if path == "/api/lab/continuar":
        st = lab_load(body.get("id"))
        messages = lab_messages(st["id"]) if st else None
        if not st or st.get("tipo") == "sesion" or messages is None:
            raise ValueError("No se puede continuar ese laboratorio.")
        st["max_pasos"] = len(st["pasos"]) + max(1, min(int(body.get("pasos") or cfg["lab"]["pasos"]), 200))
        messages.append({"role": "user", "content": str(body.get("mensaje") or "").strip() or "Continúa con la tarea donde la dejaste."})
        runner.start(st, messages)
        return {"ok": True, "id": st["id"]}
    if path == "/api/lab/deshacer":
        st = lab_load(body.get("id"))
        if not st or st.get("tipo") == "sesion":
            raise ValueError("No se puede deshacer ese laboratorio.")
        if runner.busy() and runner.ctx["id"] == st["id"]:
            raise ValueError("Detén el laboratorio antes de deshacer.")
        lab_undo(st, int(body.get("paso", -1)))
        return {"ok": True}
    if path == "/api/lab/aplicar":
        st = lab_load(body.get("id"))
        if not st or not st.get("desde"):
            raise ValueError("Este laboratorio no partió de una carpeta tuya.")
        target = dict(cfg, project=st["desde"])
        files = app_lab_files(st)
        report, _ = summarize(target, files)
        changed = {r["path"]: files[r["path"]] for r in report if r["estado"] != "igual"}
        if not changed:
            return {"ok": True, "aplicados": [], "respaldo": None}
        return dict(apply_files(target, changed), ok=True)
    if path == "/api/abrir":
        st = lab_load(body.get("id"))
        if not st or not shutil.which("xdg-open"):
            raise ValueError("No se puede abrir.")
        subprocess.Popen(["xdg-open", st["carpeta"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"ok": True}
    if path == "/api/terminal":
        folder = os.path.realpath(os.path.expanduser(str(body.get("ruta") or "~")))
        if not os.path.isdir(folder):
            raise ValueError("No es una carpeta.")
        return {"ok": True, "terminal": open_terminal(folder)}
    if path == "/api/ia/entrar":
        prov = str(body.get("proveedor") or "")
        if prov not in CUENTAS:
            raise ValueError("Proveedor de cuenta desconocido.")
        inst, login = account_commands(prov)
        st = account_status(prov)
        cmd = login if st["instalado"] else f"{inst} && {login}"
        return {"ok": True, "terminal": open_terminal(os.path.expanduser("~"), command=cmd)}
    if path == "/api/red/escanear":
        return red_scan()
    if path == "/api/red/guardar":
        if body.get("borrar"):
            red_remove(str(body.get("nombre") or ""))
            return {"ok": True, "proveedores": app_providers()}
        srv = red_add(str(body.get("nombre") or ""), str(body.get("url") or ""), str(body.get("tipo") or ""), str(body.get("modelo") or ""),
                      body.get("clave") if "clave" in body else None)
        res = red_probe(srv["url"], red_key(srv["nombre"]), 3)
        return {"ok": True, "servidor": srv, "prueba": res, "proveedores": app_providers()}
    if path == "/api/sandbox/config":
        if body.get("backend") in BACKENDS:
            cfg["backend"] = body["backend"]
        for k in ("project", "cmd", "image"):
            if k in body and isinstance(body[k], str):
                cfg[k] = body[k].strip() or cfg[k]
        for k in ("copy_repo", "writable", "exec_tests", "no_net", "apply", "confirm"):
            if k in body:
                cfg[k] = bool(body[k])
        save_config(cfg)
        return {"ok": True, "sandbox": {k: cfg[k] for k in ("backend", "project", "cmd", "image", "copy_repo", "writable", "exec_tests", "no_net", "apply", "confirm")}}
    if path == "/api/orq/config":
        o = runner.orq
        if "goal" in body: o.goal = str(body["goal"])
        if body.get("strategy") in ("specialty", "local", "cost", "balanced", "manual"): o.strategy = body["strategy"]
        if "autoRelay" in body: o.auto_relay = bool(body["autoRelay"])
        if "threads" in body: o.threads = max(1, min(int(body["threads"]), 4))
        if "patchMode" in body: o.patch_mode = bool(body["patchMode"])
        if "baseDir" in body: o.base_dir = str(body["baseDir"] or "").strip()
        if isinstance(body.get("autofix"), dict):
            af = body["autofix"]
            o.autofix = {"on": bool(af.get("on", o.autofix["on"])), "max": max(1, min(int(af.get("max") or o.autofix["max"]), 10)), "agent": str(af.get("agent") or "")}
        return o.state()
    if path == "/api/orq/preset":
        runner.orq.load_preset(str(body.get("preset") or "code"))
        return runner.orq.state()
    if path == "/api/orq/descomponer":
        return runner.orq.decompose(body.get("goal"))
    if path == "/api/orq/iniciar":
        runner.orq.start()
        return runner.orq.state()
    if path == "/api/orq/detener":
        runner.orq.stop_run()
        return runner.orq.state()
    if path == "/api/orq/probar":
        return {"ok": True, "resultado": runner.orq.test_and_autofix(), "estado": runner.orq.state()}
    if path == "/api/orq/aplicar":
        return dict(runner.orq.apply_to_project(), ok=True)
    if path == "/api/orq/exportar":
        return runner.orq.export_zip(str(body.get("destino") or ""))
    if path == "/api/receta/aplicar":
        rec = normalize_recipe(body.get("receta") if isinstance(body.get("receta"), dict) else ORQ_RECIPES.get(str(body.get("clave") or "")))
        o = runner.orq
        o.strategy, o.auto_relay, o.threads, o.patch_mode, o.autofix = rec["estrategia"], rec["relevo"], rec["carriles"], rec["parches"], rec["autocorregir"]
        lx = rec.get("linux") or {}
        if lx.get("backend") in BACKENDS: cfg["backend"] = lx["backend"]
        if lx.get("cmd"): cfg["cmd"] = str(lx["cmd"])
        if lx.get("image"): cfg["image"] = str(lx["image"])
        for rk, ck in (("permRead", "copy_repo"), ("permWrite", "writable"), ("permExec", "exec_tests"), ("permNoNet", "no_net"), ("permOrch", "apply"), ("permConfirm", "confirm")):
            if rk in lx: cfg[ck] = bool(lx[rk])
        save_config(cfg)
        o.log(f"Receta aplicada: {rec['nombre']}")
        return {"ok": True, "receta": rec, "estado": o.state()}
    if path == "/api/receta/exportar":
        o = runner.orq
        return {
            "icaro": "receta", "version": 1, "nombre": str(body.get("nombre") or "Mi receta")[:80],
            "estrategia": o.strategy, "relevo": o.auto_relay, "carriles": o.threads, "parches": o.patch_mode,
            "autocorregir": dict(o.autofix),
            "linux": {"backend": cfg["backend"], "cmd": cfg["cmd"], "image": cfg["image"],
                      "permRead": cfg["copy_repo"], "permWrite": cfg["writable"], "permExec": cfg["exec_tests"],
                      "permNoNet": cfg["no_net"], "permOrch": cfg["apply"], "permConfirm": cfg["confirm"]},
        }
    raise KeyError(path)


TERMINALS = ["konsole", "gnome-terminal", "kgx", "ptyxis", "xfce4-terminal", "ghostty", "alacritty", "kitty", "foot", "wezterm", "lxterminal", "xterm"]


def open_terminal(folder, args=("sesion",), command=None):
    desktop = (os.environ.get("XDG_CURRENT_DESKTOP") or "").upper()
    order = TERMINALS[:]
    first = {"KDE": "konsole", "GNOME": "kgx", "XFCE": "xfce4-terminal"}.get(desktop.split(":")[-1] if desktop else "", "")
    if first:
        order.insert(0, first)
    env_term = os.environ.get("TERMINAL", "")
    if env_term:
        order.insert(0, env_term)
    for term in order:
        if not shutil.which(term):
            continue
        name = os.path.basename(term)
        argv = {"kgx": [term, "--working-directory", folder, "--"], "gnome-terminal": [term, "--working-directory=" + folder, "--"],
                "ptyxis": [term, "--working-directory", folder, "--"], "konsole": [term, "--workdir", folder, "-e"],
                "xfce4-terminal": [term, "--working-directory", folder, "-x"], "wezterm": [term, "start", "--cwd", folder, "--"],
                "kitty": [term, "--directory", folder], "alacritty": [term, "--working-directory", folder, "-e"],
                "foot": [term, "--working-directory", folder]}.get(name, [term, "-e"])
        tail = ["bash", "-c", command + '; echo; read -rp "Pulsa Enter para cerrar esta ventana… " _'] if command else [sys.executable, SELF_PATH] + list(args)
        subprocess.Popen(argv + tail, cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return name
    raise ValueError("No encontré un emulador de terminal (instala konsole, gnome-terminal, alacritty, kitty…).")


def native_app_error():
    if not os.path.isfile(os.path.join(APP_FILES, "icaro_app.py")):
        return "Falta icaro_app.py junto a icaro.py: icaro actualizar"
    try:
        from PySide6 import QtSvg, QtWidgets
        del QtSvg, QtWidgets
    except ImportError:
        return "falta PySide6"
    return ""


def pyside_hint():
    pm, _ = package_manager()
    return {"pacman": "sudo pacman -S --needed pyside6", "dnf": "sudo dnf install python3-pyside6", "zypper": "sudo zypper install python3-pyside6",
            "apt-get": "sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtsvg"}.get(pm, "pip install --user PySide6")


def cmd_app(cfg, no_window=False, navegador=False):
    if not navegador and not no_window:
        problem = native_app_error()
        if problem == "falta PySide6" and sys.stdin.isatty():
            pm, install = package_manager()
            pkgs = (PKG_SETS.get(pm) or {}).get("app")
            say("  La app de escritorio usa Qt 6 (PySide6) y no está instalado.", AMBER, True)
            if pkgs and ask_yes("¿Instalar %s con %s?" % (pkgs[0], pm), True):
                run_cmd(install + [pkgs[0]])
                problem = native_app_error()
        if not problem:
            if APP_FILES not in sys.path:
                sys.path.insert(0, APP_FILES)
            import icaro_app
            return icaro_app.run(sys.modules[__name__], cfg)
        if problem == "falta PySide6":
            say("  Falta PySide6 (Qt 6). Instálalo con:  " + pyside_hint(), RED, True)
            say("  Mientras tanto puedes usar la versión en el navegador:  icaro app --navegador", DIM)
            return 1
        say("  " + problem, RED, True)
        return 1
    return cmd_app_web(cfg, no_window)


def cmd_app_web(cfg, no_window=False):
    existing = app_existing()
    if existing:
        url = "http://127.0.0.1:%d/#t=%s" % (existing["port"], existing["token"])
        if no_window or not app_open_window(url):
            say("  La app ya está abierta: " + url, ORANGE)
        return 0
    token = secrets.token_urlsafe(24)
    runner, beat = AppRunner(cfg), [0.0]
    server = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = server.server_address[1]
    server.RequestHandlerClass = app_handler(cfg, token, port, runner, beat)
    os.makedirs(LAB_STATE, mode=0o700, exist_ok=True)
    fd = os.open(APP_STATE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"port": port, "token": token, "pid": os.getpid()}, fh)
    os.replace(APP_STATE + ".tmp", APP_STATE)
    url = "http://127.0.0.1:%d/#t=%s" % (port, token)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    opened = "" if no_window else app_open_window(url)
    say("  ▸ App Ícaro en " + ("una ventana (%s)" % opened if opened else url), ORANGE)
    if not opened:
        say("  Ábrela en tu navegador. Ctrl+C la cierra.", DIM)
    started = time.time()
    try:
        while True:
            time.sleep(2)
            idle = time.time() - (beat[0] or started)
            if not runner.busy() and idle > (180 if not beat[0] else 45) and (opened or beat[0]):
                break
    except KeyboardInterrupt:
        pass
    runner.stop.set()
    if runner.ui:
        runner.ui.decide({"respuesta": "d"})
    server.shutdown()
    try:
        os.remove(APP_STATE)
    except OSError:
        pass
    return 0


def raw_base(base):
    found = re.match(r"^https://([A-Za-z0-9-]+)\.github\.io/([A-Za-z0-9._-]+)/?$", base or "")
    return "https://raw.githubusercontent.com/%s/%s/main" % found.groups() if found else ""


def packaged():
    return SELF_PATH.startswith(("/usr/", "/opt/"))


def install_desktop(quiet=False):
    if packaged():
        if not quiet:
            say("  La entrada del menú la instala el paquete (/usr/share/applications/icaro.desktop).", DIM)
        return 0
    icon_src = os.path.join(APP_FILES, "icaro.svg")
    if os.path.isfile(icon_src):
        os.makedirs(os.path.dirname(ICON_PATH), exist_ok=True)
        shutil.copyfile(icon_src, ICON_PATH)
    os.makedirs(os.path.dirname(DESKTOP_PATH), exist_ok=True)
    with open(DESKTOP_PATH, "w", encoding="utf-8") as fh:
        fh.write("[Desktop Entry]\nType=Application\nName=Ícaro\nGenericName=Laboratorio de IA\n"
                 "Comment=Laboratorio de IA, aplicaciones, cuentas y accesos de Proyecto Ícaro\n"
                 "Exec=%s %s app\nIcon=%s\nTerminal=false\nCategories=Development;Utility;\nKeywords=IA;AI;laboratorio;icaro;\nStartupWMClass=icaro\n"
                 % (shlex.quote(sys.executable), shlex.quote(SELF_PATH), "icaro" if os.path.isfile(ICON_PATH) else "utilities-terminal"))
    for tool in (["update-desktop-database", os.path.dirname(DESKTOP_PATH)], ["gtk-update-icon-cache", "-q", "-t", os.path.dirname(os.path.dirname(os.path.dirname(ICON_PATH)))]):
        if shutil.which(tool[0]):
            subprocess.run(tool, capture_output=True)
    if not quiet:
        say("  ✓ App Ícaro en el menú de aplicaciones (%s)" % DESKTOP_PATH, ORANGE, True)
    return 0


def cmd_actualizar(cfg):
    if not cfg["base"]:
        say("  No sé de dónde descargar. Reinstala con el comando de la web.", RED, True)
        return 1
    if packaged():
        say("  icaro está instalado como paquete del sistema (%s)." % APP_FILES, AMBER, True)
        say("  Actualiza con:  curl -fsSL %s/i | bash -s -- --paquete" % cfg["base"].rstrip("/"), BONE)
        return 1
    got = {}
    raw = raw_base(cfg["base"])
    for name in ("icaro.py", "icaro_app.py", "app.html", "icaro.svg"):
        url = cfg["base"].rstrip("/") + "/linux/" + name
        try:
            try:
                with urllib.request.urlopen(url, timeout=20) as res:
                    got[name] = res.read()
            except urllib.error.HTTPError:
                if not raw:
                    raise
                url = raw + "/linux/" + name
                with urllib.request.urlopen(url, timeout=20) as res:
                    got[name] = res.read()
            if name == "icaro.py":
                compile(got[name], "icaro.py", "exec")
        except Exception as exc:
            say("  No se pudo actualizar desde %s: %s" % (url, exc), RED, True)
            return 1
    for name, data in got.items():
        path = os.path.join(APP_FILES, name)
        with open(path + ".tmp", "wb") as fh:
            fh.write(data)
        os.replace(path + ".tmp", path)
    install_desktop(quiet=True)
    say("  ✓ icaro y la app actualizados desde " + cfg["base"], ORANGE, True)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="icaro", description="Terminal de IA, app, puente local y sandbox Linux de Proyecto Ícaro.")
    p.add_argument("orden", nargs="?", default=None,
                   choices=["sesion", "puente", "info", "config", "probar", "completo", "servicio", "abrir", "receta", "lab", "app", "instalar-app",
                            "aviso", "actualizar", "instalado", "red"])
    p.add_argument("args", nargs="*", help="zip para 'probar', acción para 'servicio', receta, tarea/subcomando para 'lab' o acción para 'red'")
    p.add_argument("--project", "--proyecto", dest="project")
    p.add_argument("--origin", "--origen", dest="origin")
    p.add_argument("--port", "--puerto", dest="port", type=int)
    p.add_argument("--motor", choices=list(BACKENDS))
    p.add_argument("--ampliado", help="letras g p s u v: gpu, pantalla, sonido, usb, cámara (- = ninguno)")
    p.add_argument("--ruta-ro", action="append", help="ruta de solo lectura dentro del sandbox (repetible)")
    p.add_argument("--ruta-rw", action="append", help="ruta con escritura dentro del sandbox (repetible)")
    p.add_argument("--sin-rutas", action="store_true", help="quita las rutas extra")
    p.add_argument("--tiempo", type=int, help="segundos máximos por prueba")
    p.add_argument("--memoria", help="memoria máxima, ej. 4G (- = sin límite)")
    p.add_argument("--si", action="store_true", help="acepta las opciones por defecto (icaro completo)")
    p.add_argument("--prueba", help="comando de prueba")
    p.add_argument("--permisos", help="letras r w x n a c (ej. rwxn-c)")
    p.add_argument("--base", help="URL del sitio (la usa el instalador)")
    p.add_argument("--no-abrir", action="store_true", help="no abrir el navegador")
    p.add_argument("--tarea", help="lab: tarea para la IA")
    p.add_argument("--modelo", help="lab: proveedor:modelo (ollama:qwen2.5-coder:7b, groq:..., openrouter:..., gemini:...)")
    p.add_argument("--url", help="lab: URL de un servidor compatible con OpenAI (/v1)")
    p.add_argument("--acceso", "--accesos", dest="acceso", help="lab: accesos separados por comas (red, git, github, ssh, gpu, pantalla, ro:RUTA, rw:RUTA, env:VAR, host)")
    p.add_argument("--aprobar", choices=list(LAB_APROBAR), help="lab: qué pide tu aprobación")
    p.add_argument("--pasos", type=int, help="lab: número máximo de pasos")
    p.add_argument("--desde", help="lab: copia esta carpeta al laboratorio y trabaja sobre la copia")
    p.add_argument("--preguntar", action="store_true", help="lab: asistente interactivo aunque pases la tarea")
    p.add_argument("--acepto", action="store_true", help="lab: acepta el aviso de responsabilidad sin terminal")
    p.add_argument("-p", "--pedir", help="sesión: envía este mensaje; sin terminal responde y termina")
    p.add_argument("-c", "--continuar", action="store_true", help="sesión: retoma la última sesión de esta carpeta")
    p.add_argument("--sin-ventana", action="store_true", help="app --navegador: no abrir ventana, solo mostrar la URL")
    p.add_argument("--navegador", action="store_true", help="app: usar la versión web en tu navegador en lugar de la app de escritorio")
    argv = list(sys.argv[1:] if argv is None else argv)
    i = 0
    while i < len(argv) - 1:
        if argv[i] in ("--permisos", "--ampliado", "--memoria") and argv[i + 1].startswith("-"):
            argv[i:i + 2] = [argv[i] + "=" + argv[i + 1]]
        i += 1
    args = p.parse_args(argv)
    if args.orden is None:
        args.orden = "sesion" if sys.stdin.isatty() and sys.stdout.isatty() or args.pedir or args.continuar else "puente"

    cfg = load_config()
    for key, value in (("project", args.project), ("origin", args.origin), ("port", args.port), ("backend", args.motor), ("cmd", args.prueba)):
        if value is not None:
            cfg[key] = value
    if args.permisos is not None:
        apply_perms_code(cfg, args.permisos)
    if args.ampliado is not None:
        cfg["ampliado"] = "".join(letter for letter, _, _ in AMPLIADO if letter in args.ampliado)
    if args.sin_rutas:
        cfg["rutas_ro"], cfg["rutas_rw"] = [], []
    for key, values in (("rutas_ro", args.ruta_ro), ("rutas_rw", args.ruta_rw)):
        for value in values or []:
            if value not in cfg[key]:
                cfg[key].append(value)
    if args.tiempo is not None:
        cfg["tiempo"] = max(10, args.tiempo)
    if args.memoria is not None:
        cfg["memoria"] = "" if args.memoria == "-" else args.memoria
    explicit = any(v is not None for v in (args.project, args.motor, args.prueba, args.permisos, args.ampliado, args.ruta_ro, args.ruta_rw, args.tiempo, args.memoria)) or args.sin_rutas
    if args.base:
        base = args.base.rstrip("/")
        parsed = urllib.parse.urlsplit(base)
        cfg.update({"base": base, "page": base + "/", "origin": "%s://%s" % (parsed.scheme, parsed.netloc)})
    if cfg["origin"]:
        cfg["origin"] = cfg["origin"].rstrip("/")

    if args.orden == "instalado":
        save_config(cfg)
        install_desktop(quiet=True)
        say("  ✓ icaro instalado: terminal (icaro) y app Ícaro (menú de aplicaciones).", ORANGE, True)
        if native_app_error() == "falta PySide6":
            say("  Para la app de escritorio instala Qt 6:  " + pyside_hint(), AMBER)
        return 0
    if args.orden == "instalar-app":
        return install_desktop()
    if args.orden == "app":
        save_config(cfg)
        return cmd_app(cfg, args.sin_ventana, args.navegador)
    if args.orden == "config":
        if not explicit and sys.stdin.isatty():
            interactive_config(cfg)
        cfg["configurado"] = True
        save_config(cfg)
        restart_service()
        say("  ✓ Guardado en " + CONFIG_PATH, ORANGE, True)
        show_panel(cfg)
        return 0
    if args.orden == "completo":
        return cmd_completo(cfg, args.si or not sys.stdin.isatty())
    if args.orden == "servicio":
        return cmd_servicio(cfg, args.args[0] if args.args else None)
    if args.orden == "abrir":
        return cmd_abrir(cfg)
    if args.orden == "red":
        return cmd_red(args.args)
    if args.orden == "receta":
        return cmd_receta(cfg, args.args[0] if args.args else None)
    if not cfg["configurado"] and sys.stdin.isatty() and args.orden in ("puente", "sesion"):
        interactive_config(cfg)
        cfg["configurado"] = True
    save_config(cfg)
    if args.orden == "aviso":
        show_aviso()
        return 0
    if args.orden == "lab":
        ensure_engine(cfg)
        opts = {"tarea": args.tarea, "modelo": args.modelo, "url": args.url, "accesos": args.acceso, "aprobar": args.aprobar,
                "pasos": args.pasos, "desde": args.desde, "preguntar": args.preguntar, "acepto": args.acepto}
        return cmd_lab(cfg, args.args, opts)
    if args.orden == "sesion":
        ensure_engine(cfg)
        return cmd_sesion(cfg, args.pedir, args.continuar, bool(args.pedir) and not sys.stdin.isatty())
    if args.orden in ("puente", "probar"):
        ensure_engine(cfg)
    if args.orden == "info":
        show_panel(cfg, serving=True)
        return 0
    if args.orden == "probar":
        if not args.args:
            say("  Uso: icaro probar ~/Descargas/proyecto_icaro.zip", RED, True)
            return 2
        return cmd_probar(cfg, os.path.expanduser(args.args[0]))
    if args.orden == "actualizar":
        return cmd_actualizar(cfg)
    return serve(cfg, not args.no_abrir)


if __name__ == "__main__":
    sys.exit(main())
