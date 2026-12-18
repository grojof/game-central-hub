"""Probe (throwaway, never merged): can a LocalSystem service launch a game under a limited local
account, and can the panel still watch it, ask it to close with Ctrl+Break and end it by force?

Run as SYSTEM (the workflow uses a scheduled task). Arguments: <repo> <game_dir> <user> <password>
<report.json>. Every step is recorded in the report; nothing raises past main().
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
import traceback
from ctypes import wintypes
from pathlib import Path

repo, game_dir, user, password, report_path = (Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4],
                                                Path(sys.argv[5]))
sys.path.insert(0, str(repo))
report: dict = {"steps": []}


def step(name, **data):
    report["steps"].append({"step": name, **data})
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")


advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
userenv = ctypes.WinDLL("userenv", use_last_error=True)

LOGON32_LOGON_INTERACTIVE, LOGON32_LOGON_BATCH, LOGON32_PROVIDER_DEFAULT = 2, 4, 0
CREATE_NEW_PROCESS_GROUP, CREATE_NO_WINDOW = 0x200, 0x08000000
CREATE_UNICODE_ENVIRONMENT, CREATE_BREAKAWAY_FROM_JOB = 0x400, 0x01000000
STARTF_USESTDHANDLES = 0x100
GENERIC_WRITE, FILE_SHARE_READ, FILE_SHARE_WRITE, OPEN_ALWAYS = 0x40000000, 1, 2, 4
FILE_APPEND_DATA = 0x4


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p),
                ("bInheritHandle", wintypes.BOOL)]


class PROFILEINFOW(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("lpUserName", wintypes.LPWSTR),
                ("lpProfilePath", wintypes.LPWSTR), ("lpDefaultPath", wintypes.LPWSTR),
                ("lpServerName", wintypes.LPWSTR), ("lpPolicyPath", wintypes.LPWSTR),
                ("hProfile", wintypes.HANDLE)]


netapi32 = ctypes.WinDLL("netapi32", use_last_error=True)


class USER_INFO_1003(ctypes.Structure):
    _fields_ = [("usri1003_password", wintypes.LPWSTR)]


class LSA_UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", wintypes.LPWSTR)]


class LSA_OBJECT_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Length", wintypes.ULONG), ("RootDirectory", wintypes.HANDLE), ("ObjectName", ctypes.c_void_p),
                ("Attributes", wintypes.ULONG), ("SecurityDescriptor", ctypes.c_void_p),
                ("SecurityQualityOfService", ctypes.c_void_p)]


def _lsa_string(text: str) -> LSA_UNICODE_STRING:
    return LSA_UNICODE_STRING(len(text) * 2, (len(text) + 1) * 2, text)


class USER_INFO_1(ctypes.Structure):
    _fields_ = [("usri1_name", wintypes.LPWSTR), ("usri1_password", wintypes.LPWSTR),
                ("usri1_password_age", wintypes.DWORD), ("usri1_priv", wintypes.DWORD),
                ("usri1_home_dir", wintypes.LPWSTR), ("usri1_comment", wintypes.LPWSTR),
                ("usri1_flags", wintypes.DWORD), ("usri1_script_path", wintypes.LPWSTR)]


UF_SCRIPT, UF_PASSWD_CANT_CHANGE, UF_DONT_EXPIRE_PASSWD = 0x1, 0x40, 0x10000
USER_PRIV_USER, NERR_UserExists = 1, 2224


def add_user(name: str, new: str) -> int:
    info = USER_INFO_1(name, new, 0, USER_PRIV_USER, None, "Game Central Hub: runs the game servers",
                       UF_SCRIPT | UF_PASSWD_CANT_CHANGE | UF_DONT_EXPIRE_PASSWD, None)
    err = wintypes.DWORD()
    return netapi32.NetUserAdd(None, 1, ctypes.byref(info), ctypes.byref(err))


def set_password(name: str, new: str) -> int:
    info = USER_INFO_1003(new)
    return netapi32.NetUserSetInfo(None, name, 1003, ctypes.byref(info), None)


def account_sid(name: str) -> ctypes.Array:
    sid = ctypes.create_string_buffer(256)
    size, dsize, use = wintypes.DWORD(256), wintypes.DWORD(256), wintypes.DWORD()
    domain = ctypes.create_unicode_buffer(256)
    if not advapi32.LookupAccountNameW(None, name, sid, ctypes.byref(size), domain, ctypes.byref(dsize), ctypes.byref(use)):
        raise OSError(ctypes.get_last_error(), "LookupAccountNameW failed")
    return sid


def add_rights(name: str, rights: list[str]) -> int:
    policy = wintypes.HANDLE()
    attrs = LSA_OBJECT_ATTRIBUTES()
    status = advapi32.LsaOpenPolicy(None, ctypes.byref(attrs), 0x00000800 | 0x00000010, ctypes.byref(policy))
    if status:
        return advapi32.LsaNtStatusToWinError(status)
    strings = (LSA_UNICODE_STRING * len(rights))(*[_lsa_string(r) for r in rights])
    status = advapi32.LsaAddAccountRights(policy, account_sid(name), strings, len(rights))
    advapi32.LsaClose(policy)
    return advapi32.LsaNtStatusToWinError(status) if status else 0


def logon(kind: int) -> wintypes.HANDLE:
    token = wintypes.HANDLE()
    ok = advapi32.LogonUserW(user, ".", password, kind, LOGON32_PROVIDER_DEFAULT, ctypes.byref(token))
    if not ok:
        raise OSError(ctypes.get_last_error(), f"LogonUserW({kind}) failed")
    return token


def env_block(token, extra: dict[str, str]) -> ctypes.Array:
    block = ctypes.c_void_p()
    if not userenv.CreateEnvironmentBlock(ctypes.byref(block), token, False):
        raise OSError(ctypes.get_last_error(), "CreateEnvironmentBlock failed")
    env: dict[str, str] = {}
    pos = block.value
    while True:
        entry = ctypes.wstring_at(pos)
        if not entry:
            break
        if "=" in entry[1:]:
            name, value = entry.split("=", 1) if not entry.startswith("=") else ("=" + entry[1:].split("=", 1)[0], entry[1:].split("=", 1)[1])
            env[name] = value
        pos += (len(entry) + 1) * 2
    userenv.DestroyEnvironmentBlock(block)
    env.update(extra)
    text = "".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())) + "\0"
    return ctypes.create_unicode_buffer(text, len(text))


def launch_as_user(token, command: list[str], cwd: Path, console_log: Path, extra_env: dict[str, str],
                   desktop: str | None) -> tuple[int, int]:
    sa = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    out = kernel32.CreateFileW(str(console_log), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                               ctypes.byref(sa), OPEN_ALWAYS, 0, None)
    if out in (None, wintypes.HANDLE(-1).value):
        raise OSError(ctypes.get_last_error(), "CreateFileW(console log) failed")
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(STARTUPINFOW)
    si.dwFlags = STARTF_USESTDHANDLES
    si.hStdOutput = si.hStdError = out
    si.hStdInput = None
    if desktop is not None:
        si.lpDesktop = desktop
    pi = PROCESS_INFORMATION()
    block = env_block(token, extra_env)
    cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
    flags = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT | CREATE_BREAKAWAY_FROM_JOB
    ok = advapi32.CreateProcessAsUserW(token, None, cmdline, None, None, True, flags, block, str(cwd),
                                       ctypes.byref(si), ctypes.byref(pi))
    err = ctypes.get_last_error()
    if not ok and err == 5:      # not allowed to break away from the job: try without
        flags &= ~CREATE_BREAKAWAY_FROM_JOB
        ok = advapi32.CreateProcessAsUserW(token, None, cmdline, None, None, True, flags, block, str(cwd),
                                           ctypes.byref(si), ctypes.byref(pi))
        err = ctypes.get_last_error()
    kernel32.CloseHandle(out)
    if not ok:
        raise OSError(err, "CreateProcessAsUserW failed")
    kernel32.CloseHandle(pi.hThread)
    return pi.dwProcessId, pi.hProcess


def wait_exit(handle, seconds: float) -> int | None:
    kernel32.WaitForSingleObject(handle, int(seconds * 1000))
    code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    return None if code.value == 259 else code.value


def main() -> None:
    import psutil

    from core import console_signal
    from core.processes import kill_tree

    global password
    step("whoami", user=os.environ.get("USERNAME"), python=sys.executable)
    mock = repo / "tools" / "mock_server.py"
    # The panel's own account management, from SYSTEM: create if missing, fresh password, rights
    import secrets as _secrets
    step("create_account", result=add_user(user, _secrets.token_urlsafe(24) + "aA1!"))   # 2224: already there
    password = _secrets.token_urlsafe(24) + "aA1!"
    step("set_password", result=set_password(user, password))
    step("rights", result=add_rights(user, ["SeBatchLogonRight", "SeDenyInteractiveLogonRight",
                                            "SeDenyNetworkLogonRight", "SeDenyRemoteInteractiveLogonRight"]))
    grants = {}
    for folder, right in ((game_dir, "(OI)(CI)M"), (repo, "(OI)(CI)RX"), (Path(sys.executable).parent, "(OI)(CI)RX")):
        done = subprocess.run(["icacls", str(folder), "/grant", f"{user}:{right}"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=120)
        grants[str(folder)] = done.returncode
    step("folder_grants", **grants)
    try:
        logon(LOGON32_LOGON_INTERACTIVE)
        step("interactive_denied", ok=False)
    except OSError as exc:
        step("interactive_denied", ok=True, winerror=exc.args[0])
    for kind_name, kind in (("batch", LOGON32_LOGON_BATCH), ("interactive", LOGON32_LOGON_INTERACTIVE)):
        try:
            token = logon(kind)
            step("logon", kind=kind_name, ok=True)
            break
        except OSError as exc:
            step("logon", kind=kind_name, ok=False, error=str(exc), winerror=exc.args[0])
    else:
        return
    profile = PROFILEINFOW(ctypes.sizeof(PROFILEINFOW), 1, user)
    step("load_profile", ok=bool(userenv.LoadUserProfileW(token, ctypes.byref(profile))),
         error=ctypes.get_last_error())

    for desktop in (None, "", "winsta0\\default"):
        label = repr(desktop)
        log = game_dir / f"console-{len(report['steps'])}.log"
        try:
            pid, handle = launch_as_user(token, [sys.executable, str(mock), "--on-break", "save"], game_dir, log,
                                         {"GAME_SECRET": "abc123"}, desktop)
        except OSError as exc:
            step("launch", desktop=label, ok=False, error=str(exc), winerror=exc.args[0])
            continue
        time.sleep(4)
        code = wait_exit(handle, 0)
        info = {"desktop": label, "pid": pid, "exited_early_code": code}
        try:
            proc = psutil.Process(pid)
            info.update(username=proc.username(), exe=proc.exe(), env_secret=proc.environ().get("GAME_SECRET"))
        except psutil.Error as exc:
            info["psutil_error"] = repr(exc)
        info["console"] = log.read_text(encoding="utf-8", errors="replace")[-600:] if log.exists() else None
        step("launch", ok=code is None, **info)
        if code is not None:
            continue
        # The limited account: can it write where it must, and not where it must not?
        probe = [sys.executable, "-c",
                 "import pathlib, sys\n"
                 "def w(p):\n"
                 "    try:\n"
                 "        pathlib.Path(p).write_text('x'); pathlib.Path(p).unlink(); return 'ok'\n"
                 "    except Exception as e: return type(e).__name__\n"
                 f"print('game_dir', w(r'{game_dir}\\probe.txt'))\n"
                 "print('windows', w(r'C:\\Windows\\probe.txt'))\n"
                 "print('program_files', w(r'C:\\Program Files\\probe.txt'))\n"
                 f"print('repo', w(r'{repo}\\probe.txt'))\n"]
        plog = game_dir / "access.log"
        try:
            ppid, phandle = launch_as_user(token, probe, game_dir, plog, {}, desktop)
            step("access", exit=wait_exit(phandle, 30), output=plog.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            step("access", ok=False, error=str(exc))
        # Ctrl+Break through the panel's own helper (SYSTEM attaching to the game's console)
        delivered = console_signal.send_break(pid)
        code = wait_exit(handle, 20)
        step("ctrl_break", delivered=delivered, exit_code=code,
             console=log.read_text(encoding="utf-8", errors="replace")[-400:])
        # A game that ignores it is ended by force
        ign_log = game_dir / "ignore.log"
        ipid, ihandle = launch_as_user(token, [sys.executable, str(mock), "--on-break", "ignore"], game_dir, ign_log,
                                       {}, desktop)
        time.sleep(4)
        kill_tree(ipid, timeout=10)
        step("forced", exit_code=wait_exit(ihandle, 10))
        break


try:
    main()
except Exception:
    step("crash", traceback=traceback.format_exc())
finally:
    step("done")
