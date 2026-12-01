import os
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR=Path(os.path.abspath(__file__)).parent.parent
CONFIG_DIR=f"{ROOT_DIR}/config"
BUILD_DIR=f"{ROOT_DIR}/build"
OUT_DIR=f"{ROOT_DIR}/out"
__variables = []


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as json_data:
            return json.load(json_data)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Configuration file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Invalid JSON in {path}: line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc
    except OSError as exc:
        raise RuntimeError(f"Unable to read configuration file {path}: {exc}") from exc


def run_checked(args, *, cwd=None, env=None, stdin=None, stdout=None,
                stderr=None, shell=False, timeout=None, description=None):
    command_text = " ".join(str(arg) for arg in args) if isinstance(args, (list, tuple)) else str(args)
    try:
        result = subprocess.run(
            args,
            cwd=cwd,
            env=env,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            shell=shell,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Command not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Command timed out: {command_text}") from exc
    if result.returncode != 0:
        prefix = f"{description}: " if description else ""
        raise RuntimeError(
            f"{prefix}command failed with exit code {result.returncode}: {command_text}"
        )
    return result


def require_tools(*tools):
    missing = [tool for tool in tools if shutil.which(tool) is None]
    if missing:
        raise RuntimeError("Missing required tools: " + ", ".join(missing))

def print_vars():
    print("Variables:")
    for var_d in __variables:
        print(f"  {var_d[0]}: {var_d[1]}")

def add_var(key, value):
    __variables.append([key, value])

def add_vars(lst):
    for var_def in lst:
        vars = var_def.split(":")
        if any(var_d[0] == vars[0] for var_d in __variables):
            set_var(vars[0], vars[1])
        else:
            __variables.append(var_def.split(":"))

def set_var(key, value):
    for var_d in __variables:
        if (var_d[0] == key):
            var_d[1] = value
            return
    __variables.append([key, value])

def parse_variables(string):
    finded = True
    while finded:
        finded = False
        for var_d in __variables:
            s_var = "%{"+var_d[0]+"}%"
            if (s_var in string):
                finded = True
                string = string.replace(s_var, str(var_d[1]))
    return string

def marker_check(name, board):
    name = parse_variables(name)
    print(f"Checking marker: {name}")
    fn = f"{BUILD_DIR}/.{name}_marker"
    marker = Path(fn)
    if (marker.is_file()):
        return True
    return False

def marker_set(name, board):
    name = parse_variables(name)
    fn = f"{BUILD_DIR}/.{name}_marker"
    Path(fn).touch()
