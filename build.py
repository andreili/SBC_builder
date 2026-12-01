#!/bin/python

import argparse, json, fnmatch
from scripts import *

os = OS()
#os.umount_safe()
os_actions = ",".join(os.actions_list())
targets = "uboot,kernel,initramfs"

parser = argparse.ArgumentParser()
parser.add_argument('--board', type=str, default='', help='Select board to build')
parser.add_argument('--target', type=str, default='', help=f'Target to build, default "{targets}".' +
    ' Kernel target supports sub-targets: "kernel-defconfig,kernel-config"')
parser.add_argument('--sync', action='store_true', help='Sync all source with latest')
parser.add_argument('--kernel-scan', action='store_true', help='Scan all kernel drivers with DTS')
parser.add_argument('--os_target', type=str, default='printer', help=f'Target for OS installation')
parser.add_argument('--os_act', type=str, default='', help=f'Actions to OS ({os_actions}), comma separated list')
parser.add_argument('--install', type=str, default='', help='Install to selected directory/device')
parser.add_argument('--dry-run', action='store_true', help='Validate configuration and print the build plan')
args = parser.parse_args()

if (args.board == ''):
    parser.print_help()
    exit(1)

targets_meta = Target.load_meta(f"config/target_meta.json")
target_board = Board(args.board, f"config/board/{args.board}.json", targets_meta)
os.set_board(target_board, args.os_target)
os.load_info()
target_board.load_info()

requested_targets = [target.strip() for target in args.target.split(",")] if args.target else []
requested_actions = [action.strip() for action in args.os_act.split(",")] if args.os_act else []

for target in requested_targets:
    if target == "":
        parser.error("--target contains an empty target")
    base_target = target.split("-", 1)[0]
    if target != "initramfs" and base_target not in target_board.targets_list():
        parser.error(
            f"Unknown target '{target}'. Available: {', '.join(target_board.targets_list())}"
        )

for action in requested_actions:
    if action == "":
        parser.error("--os_act contains an empty action")
    if action not in os.actions_list():
        parser.error(f"Unknown OS action '{action}'. Available: {', '.join(os.actions_list())}")

if args.dry_run:
    print(f"Board: {args.board}")
    print(f"OS target: {args.os_target}")
    print("Targets: " + (args.target if args.target else targets))
    print("OS actions: " + (args.os_act if args.os_act else "(none)"))
    print("Install: " + (args.install if args.install else "(none)"))
    exit(0)

if not (fnmatch.fnmatch(args.target, "kernel*")):
    os.check_rootfs()

if (args.sync):
    target_board.sync()

if (args.kernel_scan):
    target_board.scan_kernel()

if (args.target != ""):
    targets = args.target.split(",")
    for target in targets:
        target = target.strip()
        if target == "":
            parser.error("--target contains an empty target")
        if (target == "initramfs"):
            init = Initramfs()
            init.build(os)
        elif target.split("-", 1)[0] not in target_board.targets_list():
            parser.error(
                f"Unknown target '{target}'. Available: {', '.join(target_board.targets_list())}"
            )
        else:
            target_board.build(target)

if (args.os_act != ""):
    acts = args.os_act.split(",")
    for act in acts:
        act = act.strip()
        if act == "":
            parser.error("--os_act contains an empty action")
        if act not in os.actions_list():
            parser.error(f"Unknown OS action '{act}'. Available: {', '.join(os.actions_list())}")
        os.action(act)

if (args.install != ""):
    os.install(args.install)
