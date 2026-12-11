import subprocess, os, sys, getpass, shutil, requests, stat, re, fnmatch, platform, datetime
from pathlib import Path
if __name__ != '__main__':
    from . import *

units = { "B": 1, "K": 2**10, "M": 2**20, "G": 2**30 }
MARKER_ROOTFS_READY = "rootfs_%{ARCH}%_ready"

def qemu_arch_name(arch):
    if (arch == "x86_64"):
        return "x86_64"
    if (arch == "aarch64"):
        return "aarch64"
    if (fnmatch.fnmatch(arch, "armv*")):
        return "arm"
    return ""

def host_arch_name():
    return platform.machine()

class Partition:
    def __init__(self):
        self.name = ""
        self.first_sector = -1
        self.size = 0
        self.size_blk = 0
        self.guid_type = ""
        self.guid_part = ""

class OS:
    def __init__(self):
        self.mount_dir = f"{BUILD_DIR}/mnt_tmp"
        self.actions = [
            [ "chroot",    self.chroot        ],
            [ "sync",      self.sync_repo     ],
            [ "update",    self.update_all    ],
            [ "reinstall", self.rebuild_all   ],
            [ "pack",      self.pack          ],
            [ "sqh",       self.sqh           ],
            [ "sqh_kmod",  self.make_sqh_kmod ],
            [ "cleanup",   self.cleanup       ]
        ]
        self.st3_actions1 = [
            [ "file",      self.__st3_file    ],
            [ "copy",      self.__st3_copy    ]
        ]
        self.st3_actions2 = [
            [ "chroot",    self.__st3_chroot    ],
            [ "copy",      self.__st3_copy      ],
            [ "update",    self.__st3_update    ],
            [ "soft_inst", self.__st3_soft_inst ],
            [ "soft_clean",self.__st3_soft_clean],
            [ "sudo",      self.__st3_sudo      ],
            [ "cleanup",   self.__st3_cleanup   ],
            [ "deep_cleanup", self.__st3_deep_cleanup ]
        ]

    def __relaunch_as_sudo(self):
        if (os.geteuid() == 0):
            return
        Logger.os("Relaunch scripts with 'sudo'...")
        args = ["./build.py"]
        self.__sudo(sys.argv)
        Logger.ok_exit("Finished running from 'sudo'")

    def load_info(self):
        self.board_overlays = None
        self.board_installs = None
        js_data = load_json(f"{CONFIG_DIR}/os_base_{self.arch}.json")
        self.st3_info = js_data["stage3_info"]
        js_data = load_json(f"{CONFIG_DIR}/os.json")
        self.st3_prepare = js_data["prepare"]
        self.st3_update = js_data["update"]
        self.st3_install = js_data["install"]
        self.finalize = js_data["finalize"]
        add_vars(js_data["variables"])
        if self.os_target != "":
            js_data = load_json(f"{CONFIG_DIR}/os_{self.os_target}.json")
            if ("prepare" in js_data):
                self.st3_prepare["steps"] += js_data["prepare"]["steps"]
            if ("update" in js_data):
                self.st3_update["steps"] += js_data["update"]["steps"]
            if ("install" in js_data):
                self.st3_install["steps"] += js_data["install"]["steps"]
            if ("finalize" in js_data):
                self.finalize["steps"] += js_data["finalize"]["steps"]
            if ("variables" in js_data):
                add_vars(js_data["variables"])
            if ("board_overlays" in js_data):
                self.board_overlays = js_data["board_overlays"]
            if (self.board_overlays == None):
                self.board_installs = self.board.installs
            else:
                self.board_installs = self.board_overlays["install"]
        add_var("OS_TARGET", self.os_target)
        add_var("ROOT_FS", self.root_dir)
        #print_vars()

    def actions_list(self):
        lst = []
        for act in self.actions:
            lst.append(act[0])
        return lst

    def __get_stage3_url(self):
        url_descr = self.st3_info["server_dir"] + self.st3_info["info_file"]
        r = requests.get(url_descr, stream=True)
        descr = r.content.decode('utf-8').splitlines()
        stage3_fn = ""
        for d in descr:
            if (d.startswith("stage3")):
                stage3_fn = d.split()[0]
        arch_url = self.st3_info["server_dir"] + stage3_fn
        return [arch_url, stage3_fn]

    def __stage3_apply(self, info, text):
        self.__tmp_clean(self.root_dir)
        [url,fn] = self.__get_stage3_url()
        Logger.os(f"Download Stage3 archive '{fn}'...")
        temp_dir = f"{BUILD_DIR}/tmp"
        self.__tmp_clean(temp_dir)
        os.makedirs(temp_dir, exist_ok=True)
        r = requests.get(url, stream=True)
        arch_fn = f"{temp_dir}/{fn}"
        with open(arch_fn, 'wb') as f:
            total_length = int(r.headers.get('content-length'))
            for chunk in r.iter_content(chunk_size=1024):
                f.write(chunk)
        Logger.os(f"Extract Stage3 archive...")
        os.makedirs(self.root_dir, exist_ok=True)
        self.__extract_tar(arch_fn, self.root_dir)
        self.__tmp_clean(temp_dir)

    def __st3_file(self, dir, step):
        is_append = "-a" if step["append"] else ""
        lines = "\n".join(step["lines"])
        lines = parse_variables(lines)
        path = parse_variables(step["file"])
        directory = Path(path).parent
        cmd  = f"mkdir -p {dir}{directory} && echo '{lines}'"
        cmd += f" | sudo tee {is_append} {dir}{path} > /dev/null"
        Logger.os(f"\tCreate file {path}...")
        self.__sudo(cmd, shell=True, cwd=dir)
        if ("chmod" in step):
            mode = step["chmod"]
            self.__sudo(f"chmod {mode} {dir}{path}", shell=True, cwd=dir)

    def __st3_copy(self, dir, step):
        path_from = parse_variables(step["copy"][0])
        path_to = parse_variables(step["copy"][1])
        if (Path(path_from).is_dir()):
            self.__sudo(f"cp -r {path_from} {path_to}", cwd=dir, shell=True)
        else:
            self.__sudo(f"cp {path_from} {path_to}", cwd=dir, shell=True)

    def __st3_chroot(self, dir, step):
        cmd = parse_variables(step["chroot"])
        self.__chroot(cmd, dir=dir)

    def __st3_update(self, dir, step):
        self.update_all()

    def __st3_soft_inst(self, dir, step):
        sw_list = " ".join(step["soft_inst"])
        oneshot = "1" if step["oneshot"] else ""
        self.__chroot(f"emerge -avb{oneshot} {sw_list} -j2", dir=dir)

    def __st3_soft_clean(self, dir, step):
        clean_type = step["soft_clean"]
        if (clean_type == "default"):
            self.__chroot(f"emerge -ac", dir=dir)
        elif (clean_type == "bdeps"):
            ex_lst = ""
            ex_lst += " --exclude net-wireless/bluez"
            self.__chroot(f"emerge --depclean --with-bdeps=n {ex_lst} && ldconfig", dir=dir)
        elif (clean_type == "bdeps_light"):
            ex_lst = ""
            ex_lst += " --exclude sys-devel/gcc"
            ex_lst += " --exclude dev-build/cmake"
            ex_lst += " --exclude dev-perl/*"
            ex_lst += " --exclude dev-build/autoconf"
            ex_lst += " --exclude dev-build/automake"
            ex_lst += " --exclude net-wireless/bluez"
            self.__chroot(f"emerge --depclean --with-bdeps=n {ex_lst} && ldconfig", dir=dir)

    def __st3_sudo(self, dir, step):
        cmd = parse_variables(step["sudo"])
        Logger.os(f"\tSudo command {cmd}...")
        self.__sudo(cmd, cwd=dir, shell=True)

    def __st3_cleanup(self, dir, step):
        excl_list = step["cleanup"]
        self.cleanup(dir, excl_list)

    def __st3_deep_cleanup(self, dir, step):
        self.__deep_cleanup(dir)

    def __stage3_steps(self, info, text, dir=""):
        if (dir == ""):
            dir = self.root_dir
        Logger.os(text)
        self.__sudo(["cp", "/etc/resolv.conf", f"{dir}/etc/resolv.conf"])
        # first - apply all config files from all sources
        for step in info["steps"]:
            for act in self.st3_actions1:
                if (act[0] in step):
                    act[1](dir, step)
        # next - run actions with a fully configured step
        for step in info["steps"]:
            for act in self.st3_actions2:
                if (act[0] in step):
                    act[1](dir, step)

    def check_rootfs(self):
        if marker_check(MARKER_ROOTFS_READY, self.board):
            return
        self.__relaunch_as_sudo()
        stages = [
            [self.st3_info,     self.__stage3_apply, ""                    ],
            [self.st3_prepare,  self.__stage3_steps, "Basic preparation..."],
            [self.st3_update,   self.__stage3_steps, "System update..."    ],
            [self.st3_install,  self.__stage3_steps, "Software installation..."],
        ]
        for st in stages:
            if (not marker_check(st[0]["marker"], self.board)):
                st[1](st[0], st[2])
                marker_set(st[0]["marker"], self.board)
        marker_set(MARKER_ROOTFS_READY, self.board)

    def set_board(self, board, os_target):
        self.board = board
        self.os_target = os_target
        self.arch = parse_variables("%{ARCH}%")
        self.root_dir = f"{ROOT_DIR}/root_{self.os_target}_{self.arch}"
        add_var("ROOTFS", self.root_dir)

    def sudo(self, args, cwd=None, env=None, stdout=None, shell=None):
        self.__sudo(args, cwd, env, stdout, shell)

    def __sudo(self, args, cwd=None, env=None, stdout=None, shell=None):
        if (os.geteuid() != 0):
            if isinstance(args, str):
                args = parse_variables("sudo " + args)
                err_n = args
            else:
                args = args.copy()
                args.insert(0, "sudo")
                err_n = args[1]
        else:
            err_n = args
        if (isinstance(args, str)):
            shell=True
        try:
            run_checked(args, cwd=cwd, env=env, stdout=stdout, stderr=stdout,
                        shell=bool(shell), description=f"Command '{err_n}'")
        except RuntimeError as exc:
            Logger.os(str(exc))
            Logger.error(f"Command '{err_n}' failed")

    def __prepare(self):
        qemu_fn = qemu_arch_name(self.arch)
        host_arch = host_arch_name()
        print(f"Host arch is '{host_arch}', target arch is '{qemu_fn}'")
        if (qemu_fn.lower() == host_arch.lower()):
            print("Nothing, exit...")
            return
        qemu_f = Path(f"/proc/sys/fs/binfmt_misc/qemu-{qemu_fn}")
        if (not qemu_f.is_file()):
            self.__sudo(["python", os.path.abspath(__file__), self.arch])
        self.__sudo(f"cp -L /usr/bin/qemu-{qemu_fn} {self.root_dir}/bin/")

    def __chroot(self, command, dir="", stdout=None):
        self.__prepare()
        if (dir == ""):
            dir = self.root_dir
        k_target = self.board.get_kernel()
        if (k_target == None):
            Logger.error("Can't find kernel target for chroot!")
        Logger.os(f"Start chroot'ed command '{command}' into '{dir}', with kernel at '{k_target.sources.work_dir}'...")
        args = ["bash", f"{ROOT_DIR}/scripts/chroot.sh", dir, ROOT_DIR,
                k_target.sources.work_dir]
        if command:
            args.append(command)
        self.__sudo(args, stdout=stdout)

    def umount_safe(self):
        self.__sudo(["umount", "--all-targets", "--recursive", self.root_dir])

    def bind(self, dir, path):
        self.__sudo(["mkdir", "-p", f"{self.root_dir}/{path}"])
        self.__sudo(["mount", "--bind", dir, f"{self.root_dir}/{path}"])

    def unbind(self, path):
        self.__sudo(["umount", f"{self.root_dir}/{path}"])

    def chroot(self):
        self.__chroot("")

    def chroot_ext(self, command, dir):
        self.__chroot(command, dir)

    def sync_repo(self):
        self.__chroot("eix-sync -v")

    def update_all(self):
        self.__chroot("emerge -avuDN1b world -j2 && emerge -ac")
        self.__chroot("ldconfig")

    def rebuild_all(self):
        self.__chroot("emerge -av1be world -j2")
        self.__chroot("ldconfig")

    def custom(self, command):
        self.__chroot(command)

    def __do_archive(self, excl_list, name, dir):
        Logger.os(f"Create '{name}' archive...")
        my_env = os.environ.copy()
        my_env["XZ_OPT"] = "-9 --extreme --threads=0"
        date = datetime.datetime.today().strftime('%Y_%m_%d')
        arch_path = parse_variables("%{out_sh}%/" + f"back_{self.os_target}_{self.arch}_{name}_{date}.tar.xz")
        if (excl_list != ""):
            excl = f"--exclude-from={ROOT_DIR}/files/backups/{excl_list}.lst"
        else:
            excl = ""
        self.__sudo(f"tar -cJpf {arch_path} {excl} .", cwd=dir, env=my_env)
        return arch_path

    def pack(self):
        return self.__do_archive("excl_min", "FULL", self.root_dir)

    def __deep_cleanup(self, dir):
        root = Path(dir)
        if not root.is_dir():
            return

        Logger.os(f"Deep-clean image tree '{dir}'...")
        cache_dirs = {
            "__pycache__", ".cache", ".pytest_cache", ".mypy_cache",
            ".ruff_cache"
        }
        bytecode_suffixes = {".pyc", ".pyo"}
        temp_suffixes = ("~", ".tmp", ".temp", ".bak")
        removed = 0

        for current, dir_names, file_names in os.walk(root, topdown=True, followlinks=False):
            current_path = Path(current)

            for dir_name in list(dir_names):
                path = current_path / dir_name
                if path.is_symlink():
                    if not path.exists():
                        path.unlink()
                        removed += 1
                    dir_names.remove(dir_name)
                elif dir_name in cache_dirs:
                    shutil.rmtree(path, ignore_errors=True)
                    dir_names.remove(dir_name)
                    removed += 1

            for file_name in file_names:
                path = current_path / file_name
                if path.is_symlink():
                    if not path.exists():
                        path.unlink()
                        removed += 1
                elif path.suffix in bytecode_suffixes or file_name.endswith(temp_suffixes):
                    path.unlink(missing_ok=True)
                    removed += 1

        for rel_dir in ("var/cache", "var/tmp", "tmp", "run"):
            path = root / rel_dir
            if path.is_symlink():
                continue
            if path.is_dir():
                shutil.rmtree(path)
                path.mkdir(parents=True)
                removed += 1

        for rel_dir in ("usr/lib", "usr/lib64", "usr/libexec"):
            path = root / rel_dir
            if not path.is_dir():
                continue
            for path_obj in path.rglob("*"):
                if path_obj.is_file() and path_obj.suffix == ".a":
                    path_obj.unlink()
                    removed += 1

        venv_bak = root / "var/lib/homeassistant/venv_bak"
        if venv_bak.is_dir():
            shutil.rmtree(venv_bak)
            removed += 1

        Logger.os(f"\tDeep cleanup removed {removed} cache, temporary, or broken entries.")

    def  __tmp_clean(self, path):
        Logger.os(f"Clean directory '{path}'...")
        t_dir = Path(path)
        if (t_dir.is_dir()):
            self.__sudo(["rm", "-rf", path])

    def __extract_tar(self, arch_fn, to_path):
        Logger.os("Extract to temporary directory...")
        os.makedirs(to_path, exist_ok=True)
        my_env = os.environ.copy()
        my_env["XZ_OPT"] = "-9 --extreme --threads=0"
        self.__sudo(["tar", "xf", arch_fn], cwd=to_path, env=my_env)

    def __make_sqh(self, root_path, to_file, extra=""):
        Logger.os(f"Create squashed archive {to_file}...")
        t_file = Path(to_file)
        if (t_file.is_file()):
            # remove existing file
            os.remove(to_file)
        self.__sudo(f"mksquashfs {root_path} {to_file} -comp xz -xattrs-exclude ^system.nfs {extra}", shell=True)
        user = getpass.getuser()
        self.__sudo(["chown", user + ":" + user, to_file])

    def __finalize(self, dir):
        self.__stage3_steps(self.finalize, "Finalize system installation...", dir=dir)

    def make_sqh_kmod(self):
        self.__relaunch_as_sudo()
        mod_path = parse_variables("%{out_dir}%/modules")
        os.makedirs(mod_path, exist_ok=True)
        kmod_fn = parse_variables("%{out_dir}%/kmods/usr/lib/modules")
        kmod = Path(kmod_fn)
        for f in kmod.iterdir():
            sqh_name = f.name
            self.__make_sqh(f"{kmod_fn}/../../..", f"{mod_path}/{sqh_name}.lzm", "-all-root")
            break

    def sqh(self):
        #self.__relaunch_as_sudo()
        self.make_sqh_kmod()
        temp_dir = f"{BUILD_DIR}/tmp"
        out_dir = parse_variables("%{out_sh}%")
        # pack full system via tar
        arch_full_path = self.pack()
        self.__tmp_clean(temp_dir)
        self.__extract_tar(arch_full_path, temp_dir)
        # prepare system, remove unnecessary packages
        self.__finalize(temp_dir)
        qemu_fn = qemu_arch_name(self.arch)
        self.__sudo(f"rm -f {temp_dir}/usr/bin/qemu-{qemu_fn}")
        # pack system to archive
        arch_path = self.__do_archive("", "OS", temp_dir)
        self.__deep_cleanup(temp_dir)
        # make sqh and link it to the output directory
        sqh_fn = parse_variables(f"root_{self.os_target}_" + "%{ARCH}%_%{DATE}%.sqh")
        sqh_fn_short = parse_variables(f"root_{self.os_target}_" + "%{ARCH}%.sqh")
        self.__make_sqh(temp_dir, f"{out_dir}/{sqh_fn}")
        os.symlink(sqh_fn, f"{out_dir}/{sqh_fn_short}.tmp")
        os.rename(f"{out_dir}/{sqh_fn_short}.tmp", f"{out_dir}/{sqh_fn_short}")
        self.__tmp_clean(temp_dir)

    def cleanup(self, dir, excl_list):
        Logger.os(f"Clean up system based on list '{excl_list}'...")
        list_name = f"{ROOT_DIR}/files/backups/{excl_list}.lst"
        if (dir == ""):
            print ("Invalid directory for cleanup!")
            exit(1)
        with open(list_name) as f:
            for line in f:
                path = line.strip()
                if (path != "") and (not path.startswith("#")):
                    path = parse_variables(path)
                    print(f"\tRemove '{dir}/{path}'...")
                    self.__sudo(f"rm -rf {dir}/{path}", stdout=subprocess.DEVNULL)

    def action(self, action):
        for act in self.actions:
            if (act[0] == action):
                act[1]()
                break

    def __do_cmd(self, args, cwd=None, env=None, stdin=None, stdout=None):
        run_checked(args, cwd=cwd, env=env, stdin=stdin, stdout=stdout,
                    stderr=stdout, description="OS command")

    def __part_prepare(self):
        self.block_size = self.__parse_size(self.board_installs["block_size"])
        self.partitions = []
        for part in self.board_installs["partitions"]:
            part_obj = Partition()
            part_obj.name = part["name"]
            if "first_sector" in part:
                part_obj.first_sector = int(part["first_sector"])
            else:
                part_obj.first_sector = -1
            part_obj.size = self.__parse_size(part["size"])
            part_obj.size_blk = int(part_obj.size / self.block_size) - 1
            if ("guid_type" in part):
                part_obj.guid_type = part["guid_type"]
            else:
                part_obj.guid_type = ""
            if ("guid_part" in part):
                part_obj.guid_part = part["guid_part"]
            else:
                part_obj.guid_part = ""
            self.partitions.append(part_obj)

    def __create_img_file(self, path, size):
        Logger.install("\tCreate image file...")
        img_f = Path(path)
        if (img_f.is_file()):
            os.remove(path)
        elif (img_f.is_dir()):
            shutil.rmtree(path)
        blk_size = 1024*1024
        blk_count = int(size / blk_size)
        if blk_count <= 0:
            raise RuntimeError(f"Image size is too small: {size} bytes")
        self.__do_cmd(["dd", "if=/dev/zero", f"of={path}", f"bs={blk_size}",
            f"count={blk_count}"], stdout=subprocess.DEVNULL)

    def __parse_size(self, size):
        if not isinstance(size, str):
            raise RuntimeError("Partition size must be a string")
        size = size.upper().strip()
        match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([KMGT]?)(B)?", size)
        if not match:
            raise RuntimeError(f"Invalid size '{size}'. Expected a value such as 512B, 1M or 1G")
        number, unit, suffix = match.groups()
        unit = unit or "B"
        if unit not in units:
            raise RuntimeError(f"Unsupported size unit '{unit}'")
        value = int(float(number) * units[unit])
        if value <= 0:
            raise RuntimeError(f"Size must be positive: '{size}'")
        return value

    def __get_img_size(self):
        offset_fix = 1024 * 1024 * 1
        img_sz = offset_fix
        for part in self.partitions:
            if part.first_sector > -1:
                img_sz = offset_fix + (part.first_sector * self.block_size)
            img_sz += part.size
        return img_sz

    def __create_parts(self, img_or_dev, from_sudo):
        Logger.install("\tCreate partitions table...")
        offset = 0
        idx = 0
        cmd = ["sgdisk", "--resize-table=128", "-a", "1"]
        for part in self.partitions:
            if part.first_sector > -1:
                offset = part.first_sector
            cmd.append("-n")
            cmd.append(f"{idx+1}:{offset}:{offset + part.size_blk}")
            if (part.name != ""):
                cmd.append("-c")
                cmd.append(f"{idx+1}:{part.name}")
            if (part.guid_type != ""):
                cmd.append("-t")
                cmd.append(f"{idx+1}:{part.guid_type}")
            if (part.guid_part != ""):
                cmd.append("-u")
                cmd.append(f"{idx+1}:{part.guid_part}")
            offset += part.size_blk + 1
            idx += 1
        cmd.append("-p")
        cmd.append(img_or_dev)
        if (os.geteuid() != 0) and (from_sudo):
            cmd = ["sudo"] + cmd
        print(f"\tCommand: {' '.join(cmd)}")
        init_cmd = ["sgdisk", "-o", img_or_dev]
        if (os.geteuid() != 0) and (from_sudo):
            init_cmd.insert(0, "sudo")
        self.__do_cmd(init_cmd, stdout=subprocess.DEVNULL)
        self.__do_cmd(cmd, stdout=subprocess.DEVNULL)

    def __prepare_img(self, out_dir):
        Logger.install("\tImage. Prepare and mount it...")
        img_fn = f"{out_dir}/all.img"
        img_sz = self.__get_img_size()
        self.__create_img_file(img_fn, img_sz)
        return img_fn

    def __mount_loop(self, img_or_blk, idx):
        offset = 0
        i = 0
        for part in self.partitions:
            if part.first_sector > -1:
                offset = part.first_sector * self.block_size
            part_size = part.size
            if (part_size > (90 * 1024 * 1024)) and (i == idx):
                # required partition
                #print(f"\tIdx:{i} Size:{part_size}")
                self.__sudo(f"losetup -o {offset} --sizelimit {part_size} /dev/loop1 {img_or_blk}",
                    cwd=ROOT_DIR)#, stdout=subprocess.DEVNULL)
                return True
            i += 1
            offset += part_size
        return False

    def __umount_loop(self):
        self.__sudo("losetup -d /dev/loop1 && sleep 2s", stdout=subprocess.DEVNULL)

    def __mount_dev(self, dev, dir):
        self.__sudo(["mount", dev, dir], stdout=subprocess.DEVNULL)

    def __umount_dev(self, dir):
        self.__sudo(["umount", dir], stdout=subprocess.DEVNULL)

    def __create_fs(self, img_or_blk, is_blk):
        Logger.install("\tCreate filesystems...")
        for i in range(len(self.partitions)):
            if (not is_blk) and (self.__mount_loop(img_or_blk, i)):
                self.__sudo(["mkfs.ext2", "/dev/loop1"], stdout=subprocess.DEVNULL)
                self.__umount_loop()
            if is_blk:
                idx = i + 1
                self.__sudo(["mkfs.ext2", "-F", f"{img_or_blk}{idx}"], stdout=subprocess.DEVNULL)

    def __copy_file(self, src, dst):
        src = parse_variables(src)
        dst = parse_variables(dst)
        Logger.install(f"\tCopy {src} -> {dst}")
        if (dst[-1] != '/'):
            p_dst = Path(os.path.dirname(dst))
        else:
            p_dst = Path(dst)
        dir_ch = Path(p_dst)
        self.__sudo(["mkdir", "-p", p_dst], stdout=subprocess.DEVNULL)
        if (dir_ch.is_dir()):
            self.__sudo(["cp", "-Hr", src, dst], stdout=subprocess.DEVNULL)
        else:
            self.__sudo(["cp", src, dst], stdout=subprocess.DEVNULL)

    def __dd_bin(self, src, block_size, offset):
        src = parse_variables(src)
        blk_sz = self.__parse_size(block_size)
        Logger.install(f"\tDD {src} (+{offset}:{blk_sz})")
        self.__sudo(["dd", f"if={src}", f"of={self.out_path}",
            f"bs={blk_sz}", f"seek={offset}", "conv=notrunc"], stdout=subprocess.DEVNULL)

    def __make_extlinux(self, out_dir):
        extl_dir = f"{out_dir}/extlinux"
        extl_fn  = f"{extl_dir}/extlinux.conf"
        dtb_file = parse_variables("%{DTB_FILE}%")
        dto_dir = parse_variables("%{DTO_DIR}%")
        cmd  = f"mkdir -p {extl_dir} && touch {out_dir}/livecd && "
        cmd += f"echo 'menu title Boot Options.\n\n"
        cmd += f"timeout 20\ndefault Kernel_def\n"
        cmd_k  = f"\tkernel /Image\n"
        cmd_k += f"\tfdtdir /dtb/\n"
        cmd_k += f"\tdevicetree /dtb/{dtb_file}\n"
        cmd_k += f"\tinitrd /uInitrd\n"
        if ("overlays" in self.board_installs):
            overlays = self.board_installs["overlays"]
            overlays = " ".join(overlays)
            overlays = parse_variables(overlays)
            cmd_k += f"\tfdtoverlays {overlays}\n"
        cmd += f"\nlabel Kernel_def\n{cmd_k}"
        cmd += f"\nlabel Kernel_emergency\n{cmd_k}\tappend emergency"
        cmd += f"' >> {extl_fn}"
        self.__sudo(["sh", "-c", f"{cmd}"], stdout=subprocess.DEVNULL)

    def __install_boot(self, out_dir):
        self.__make_extlinux(out_dir)
        Logger.install(f"\tCopy target-specific files")
        for target in self.board.targets:
            if (target.is_shared):
                target.install_files(out_dir, self.board.out_sh, "boot", self.__copy_file, self.__dd_bin)
            else:
                target.install_files(out_dir, self.board.out_dir, "boot", self.__copy_file, self.__dd_bin)
        self.__copy_file(f"{self.board.out_sh}/uInitrd_{self.arch}", f"{out_dir}/uInitrd")
        self.__copy_file(f"{self.board.out_sh}/root_{self.os_target}_{self.arch}.sqh", f"{out_dir}/root.sqh")
        #Logger.install(f"\tCopy kernel modules")
        self.__copy_file(f"{self.board.out_dir}/modules", f"{out_dir}/modules")
        for ff in self.board_installs["files"]:
            if (ff["dest"] == "boot"):
                dest_dir = ff["dir"]
                self.__copy_file(ff["src"], f"{out_dir}/{dest_dir}/")

    def __install_rw(self, out_dir):
        self.__sudo(["touch", f"{out_dir}/rw_part"], stdout=subprocess.DEVNULL)
        self.__sudo(["mkdir", "-p", f"{out_dir}/.upper"], stdout=subprocess.DEVNULL)
        self.__sudo(["mkdir", "-p", f"{out_dir}/.work"], stdout=subprocess.DEVNULL)

    def __do_boot(self, img_or_blk, is_blk):
        Logger.install("\tCreate boot files...")
        i = 0
        os.makedirs(self.mount_dir, exist_ok=True)
        for part in self.partitions:
            if is_blk:
                idx = i + 1
                self.__mount_dev(f"{img_or_blk}{idx}", self.mount_dir)
            else:
                self.__mount_loop(img_or_blk, i)
                self.__mount_dev("/dev/loop1", self.mount_dir)
            if (part.name == "boot"):
                self.__install_boot(self.mount_dir)
            if (part.name == "rw"):
                self.__install_rw(self.mount_dir)
            self.__umount_dev(self.mount_dir)
            if not is_blk:
                self.__umount_loop()
            i += 1

    def install(self, dir_or_dev):
        self.__relaunch_as_sudo()
        require_tools("sgdisk", "mkfs.ext2", "losetup", "mount", "umount", "dd")
        Logger.install(f"Install to '{dir_or_dev}'")
        is_blk = False
        dir_ch = Path(dir_or_dev)
        self.__part_prepare()
        if (not dir_ch.is_dir()) and (dir_ch.is_block_device()):
            is_blk = True
            Logger.install(f"\tBlock device, need to use a sudo.")
        if (self.board_installs["target"] == "image"):
            if (not is_blk):
                dir_or_dev = self.__prepare_img(dir_or_dev)
        else:
            Logger.error("Unsupported instalation type!")
        self.out_path = dir_or_dev
        self.__create_parts(dir_or_dev, is_blk)
        self.__create_fs(dir_or_dev, is_blk)
        self.__do_boot(dir_or_dev, is_blk)
        Logger.install(f"Finished!")

if __name__ == '__main__':
    name = qemu_arch_name(sys.argv[1])
    interp = f"/usr/bin/qemu-{name}"
    if (len(sys.argv) == 2) and (sys.argv[1] == "aarch64"):
        magic  = b"\\x7fELF\\x02\\x01\\x01\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x02\\x00\\xb7\\x00"
        mask   = b"\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\x00\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\xfe\\xff\\xff\\xff"
    elif (len(sys.argv) == 2) and (fnmatch.fnmatch(sys.argv[1], "armv*")):
        magic  = b"\\x7fELF\\x01\\x01\\x01\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x02\\x00\\x28\\x00"
        mask   = b"\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\x00\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\xff\\xfe\\xff\\xff\\xff"
    else:
        print("Invalid arguments!")
        exit(1)
    if (os.path.exists(f"/proc/sys/fs/binfmt_misc/qemu-{name}")):
        exit(0)
    f = open("/proc/sys/fs/binfmt_misc/register","wb")
    _REGISTER_FORMAT = b":qemu-%(name)s:M::%(magic)s:%(mask)s:%(interp)s:%(flags)s"
    s = _REGISTER_FORMAT % {
        b"name": name.encode("utf-8"),
        b"magic": magic,
        b"mask": mask,
        b"interp": interp.encode("utf-8"),
        b"flags": b"",
    }
    f.write(s)
