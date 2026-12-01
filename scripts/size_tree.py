#!/bin/python
import sys, os, subprocess

def sizeof_fmt(num, suffix="B"):
    for unit in ("", "Ki", "Mi", "Gi", "Ti", "Pi", "Ei", "Zi"):
        if abs(num) < 1024.0:
            return f"{num:3.1f}{unit}{suffix}"
        num /= 1024.0
    return f"{num:.1f}Yi{suffix}"

class Tree:
    def __init__(self):
        self.childs = []
        self.size = 0
        self.size_self = 0
        self.name = ""

    def add(self, fn, size):
        path = fn.split("/")
        #print(path)
        if (len(path) == 1):
            ch = Tree()
            ch.name = path[0]
            ch.size = size
            self.size += size
            self.size_self  += size
            self.childs.append(ch)
            return
        for ch in self.childs:
            if (ch.name == path[0]):
                ch.add("/".join(path[1:]), size)
                self.size += size
                return
        ch = Tree()
        ch.name = path[0]
        ch.add("/".join(path[1:]), size)
        self.size += size
        self.childs.append(ch)

    def print(self, level, level_max, minsz):
        self.childs = sorted(self.childs, key=lambda x: x.size, reverse=True)
        if (level > level_max) or (self.size == 0) or (self.size < minsz):
            return
        s = "\t" * level
        sz = sizeof_fmt(self.size - self.size_self)
        sz_self = sizeof_fmt(self.size_self)
        s += f"+{self.name} [ch={sz}:self={sz_self}]"
        print(s)
        for ch in self.childs:
            ch.print(level + 1, level_max, minsz)

if len(sys.argv) != 2:
    print(f"Usage: {sys.argv[0]} PATH", file=sys.stderr)
    raise SystemExit(1)

path = sys.argv[1]
bn = os.path.dirname(path)
root = Tree()
root.name = "."
if os.path.isdir(path) or not os.path.isfile(path):
    print(f"Invalid binary path: {path}", file=sys.stderr)
    raise SystemExit(1)

try:
    p = subprocess.Popen(["size", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
except FileNotFoundError:
    print("Required tool 'size' was not found", file=sys.stderr)
    raise SystemExit(1)
stdout, stderr = p.communicate()
if p.returncode != 0:
    print(stderr.decode("utf-8", errors="replace"), file=sys.stderr)
    raise SystemExit(p.returncode)
for line in stdout.splitlines():
    parts = line.split()
    if (parts[0] == b'text'):
        continue
    if len(parts) < 6:
        print(f"Unrecognized size output: {line.decode('utf-8', errors='replace')}", file=sys.stderr)
        raise SystemExit(1)
    try:
        size = int(parts[3])
    except ValueError:
        print(f"Invalid size value in size output: {parts[3]!r}", file=sys.stderr)
        raise SystemExit(1)
    fn = parts[5].decode("utf-8", errors="replace").replace(f"{bn}/", "")
    root.add(fn, size)
root.print(0, 3, 1024*2)
