"""Log what a test script can read, so run_parallel.py knows when to rerun it.

run_parallel.py puts this directory in PYTHONPATH: Python imports this module
at startup in the script and in every Python it starts. Each line it appends to
TEST_INPUT_LOG is a kind, a tab and a name:

  file  a file the script opened, or one a compiler or assembler can reach
        from its command line through INCLUDEs; it may not exist (yet)
  dir   a directory it listed
  tool  a program it started
  deny  something whose inputs are unknown: the script always reruns
"""

import os
import re
import shutil
import sys

LOG = os.environ.get("TEST_INPUT_LOG")
TOOLS = {
    "zcc",
    "z80asm",
    "z88dk-z80asm",
    "z88dk-ticks",
    "z88dk-dis",
    "z88dk-zx0",
    "z88dk-z80nm",
    "z88dk-copt",
    "z88dk-appmake",
    "gcc",
    "cc",
    "sjasmplus",
}
SOURCES = (".c", ".h", ".inc", ".asm", ".i")
INCLUDE = re.compile(
    rb'^[^;"\n]*\b(?:include|incbin|binary)\s*"([^"\n]+)"', re.I | re.M
)


def install() -> None:
    import tempfile

    skipped = tuple(
        os.path.normcase(os.path.realpath(path)) + os.sep
        for path in (tempfile.gettempdir(), sys.base_prefix)
    )
    log = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
    logged = set()
    scanned = {}

    def note(kind: str, name: str) -> None:
        if (kind, name) not in logged:
            logged.add((kind, name))
            os.write(log, f"{kind}\t{name}\n".encode())

    def temporary(path: str) -> bool:
        path = os.path.normcase(os.path.realpath(path)) + os.sep
        return path.startswith(skipped)

    def note_path(kind: str, path: str) -> None:
        if not temporary(path):
            note(kind, os.path.abspath(path))

    def scan(path: str, search: tuple[str, ...]) -> None:
        """Log PATH and everything it can INCLUDE, wherever it may resolve."""
        key = path, search
        kept = not temporary(path)
        if kept:
            if key in scanned:
                return
            scanned[key] = True
            note("file", os.path.abspath(path))
        if not path.lower().endswith(SOURCES):
            return
        with open(path, "rb") as stream:
            names = set(INCLUDE.findall(stream.read()))
        for name in names:
            for base in (os.path.dirname(path), *search):
                found = os.path.normpath(os.path.join(base, os.fsdecode(name)))
                if os.path.isfile(found):
                    scan(found, search)
                else:
                    note_path("file", found)

    def started(command, cwd, env) -> None:
        if isinstance(command, str):
            words = [
                quoted or bare
                for quoted, bare in re.findall(r'"([^"]*)"|(\S+)', command)
            ]
        else:
            words = [os.fsdecode(word) for word in command]
        program, *words = words
        name = os.path.basename(program).lower().removesuffix(".exe")
        cwd = os.path.abspath(os.fsdecode(cwd) if cwd else ".")
        if name.startswith("python"):
            if (
                "-I" in words
                or "-E" in words
                or "-S" in words
                or (env is not None and "TEST_INPUT_LOG" not in env)
            ):
                note("deny", name)
            return  # It logs its own inputs.
        if name in TOOLS:
            note("tool", name)
        elif os.path.isfile(program):
            note_path("file", program)  # Built by the script or by make.
            if not temporary(program) and not os.path.abspath(program).startswith(
                os.getcwd() + os.sep
            ):
                note("deny", name)
        else:
            note("deny", name)
        search = (
            cwd,
            *(
                os.path.join(cwd, word[2:].lstrip("="))
                for word in words
                if word.startswith("-I")
            ),
        )
        for word in words:
            for part in {word, word.partition("=")[2]}:
                for base in search:
                    path = os.path.normpath(os.path.join(base, part))
                    if part and os.path.isfile(path):
                        scan(path, search)

    def hook(event: str, args) -> None:
        if event == "open":
            path, mode, flags = args
            if not isinstance(path, (str, bytes, os.PathLike)):
                return
            path = os.fsdecode(path)
            if path == LOG or path.lower() in ("nul", os.devnull):
                return
            if (mode and set(mode) & set("wax+")) or flags & (os.O_WRONLY | os.O_RDWR):
                if "__pycache__" not in path and not temporary(path):
                    note("deny", "writes " + path)
                return
            # A cached module stands for its source.
            cached = re.fullmatch(r"(.*)__pycache__[\\/]([^.]+)\..*pyc", path)
            note_path("file", cached[1] + cached[2] + ".py" if cached else path)
        elif event in ("os.listdir", "os.scandir"):
            path = args[0]
            # The import system lists every directory it searches.
            importing = "importlib" in sys._getframe(1).f_code.co_filename
            if not importing and not isinstance(path, int):
                note_path("dir", os.fsdecode(path) if path else ".")
        elif event == "subprocess.Popen":
            started(*args[1:4])
        elif event in ("os.system", "os.exec", "os.spawn", "os.startfile"):
            note("deny", event)

    sys.addaudithook(hook)
    note_path("file", __file__)


if LOG:
    install()
