"""Conservative native Windows trust policy for the user's Codex executable.

This is intentionally not a Windows implementation of os.stat().st_mode.
The owner and discretionary ACL of each path component determine whether
another account can replace the executable or inject a file beside it.
Unrecognised ACL layouts and unverified paths fail closed.
"""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
from dataclasses import dataclass
from pathlib import Path
import re
import stat
import sys
from functools import lru_cache

# Fixed well-known SIDs (not locale-dependent account names).
SYSTEM = "S-1-5-18"
ADMINISTRATORS = "S-1-5-32-544"
TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
TRUSTED_SYSTEM = frozenset({SYSTEM, ADMINISTRATORS, TRUSTED_INSTALLER})

# WinNT FILE_* and standard/generic access rights. A directory above the
# executable's directory may allow creation of unrelated siblings, but never
# deletion/replacement of its existing child, writing attributes/EA (reparse
# points), or changing its security descriptor.
DELETE = 0x00010000
WRITE_DAC = 0x00040000
WRITE_OWNER = 0x00080000
GENERIC_ALL = 0x10000000
GENERIC_WRITE = 0x40000000
MAXIMUM_ALLOWED = 0x02000000
FILE_DELETE_CHILD = 0x00000040
FILE_WRITE_EA = 0x00000010
FILE_WRITE_ATTRIBUTES = 0x00000100
FILE_WRITE_DATA = 0x00000002
FILE_APPEND_DATA = 0x00000004
REPLACE_RIGHTS = (DELETE | WRITE_DAC | WRITE_OWNER | GENERIC_ALL | GENERIC_WRITE |
                  MAXIMUM_ALLOWED | FILE_DELETE_CHILD | FILE_WRITE_EA | FILE_WRITE_ATTRIBUTES)
WRITE_RIGHTS = REPLACE_RIGHTS | FILE_WRITE_DATA | FILE_APPEND_DATA
ALLOW_ACE = 0
DENY_ACE = 1
INHERIT_ONLY = 0x08
REPARSE_POINT = 0x0400
FILE_PERSISTENT_ACLS = 0x00000008


@dataclass(frozen=True)
class Ace:
    kind: int
    flags: int
    mask: int
    sid: str


def acl_is_trusted(owner: str, aces: list[Ace] | None, user_sid: str, *, strict: bool) -> bool:
    """Pure policy. Treat every effective allow as a possible grant.

    Don't subtract deny ACEs: that could get group membership or ordering
    wrong. Consequently this can reject otherwise safe installations.
    Null DACLs allow access to everyone. An unknown effective ACE is refused.
    """
    if not user_sid or aces is None:
        return False
    trusted = TRUSTED_SYSTEM | {user_sid}
    if owner not in trusted:
        return False
    # OWNER RIGHTS is the current object owner, already checked above.
    # Python 3.13 mkdir(mode=0o700) uses this native SID.
    trusted = trusted | {"S-1-3-4"}
    dangerous = WRITE_RIGHTS if strict else REPLACE_RIGHTS
    for ace in aces:
        if ace.flags & INHERIT_ONLY:
            continue
        if ace.kind == DENY_ACE:
            continue
        if ace.kind != ALLOW_ACE or not ace.sid:
            return False
        # An AppContainer package SID (S-1-15-2-...) names a sandbox this user
        # runs; installers such as the ChatGPT app's sandbox grant one access
        # to the profile. It is not another account.
        if ace.sid not in trusted and not ace.sid.startswith("S-1-15-2-") and ace.mask & dangerous:
            return False
    return True


class _ACL(C.Structure):
    _fields_ = [("revision", C.c_ubyte), ("reserved", C.c_ubyte), ("size", C.c_ushort),
                ("ace_count", C.c_ushort), ("reserved2", C.c_ushort)]


class _ACE_HEADER(C.Structure):
    _fields_ = [("kind", C.c_ubyte), ("flags", C.c_ubyte), ("size", C.c_ushort)]


class _TOKEN_USER(C.Structure):
    # TOKEN_USER contains SID_AND_ATTRIBUTES.
    _fields_ = [("sid", C.c_void_p), ("attributes", W.DWORD)]


class WindowsApi:
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise OSError("Windows ACL API is unavailable")
        # LOAD_LIBRARY_SEARCH_SYSTEM32: don't search the repo or PATH for DLLs.
        self.kernel = C.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800)
        self.security = C.WinDLL("advapi32.dll", use_last_error=True, winmode=0x800)
        ptr = C.c_void_p
        pp = C.POINTER(ptr)

        def bind(dll, name, restype, *argtypes):
            f = getattr(dll, name)
            f.restype, f.argtypes = restype, argtypes
            return f

        self.current_process = bind(self.kernel, "GetCurrentProcess", W.HANDLE)
        self.close_handle = bind(self.kernel, "CloseHandle", W.BOOL, W.HANDLE)
        self.local_free = bind(self.kernel, "LocalFree", ptr, ptr)
        self.drive_type = bind(self.kernel, "GetDriveTypeW", W.UINT, W.LPCWSTR)
        self.volume_info = bind(self.kernel, "GetVolumeInformationW", W.BOOL,
                                W.LPCWSTR, W.LPWSTR, W.DWORD, ptr, ptr,
                                C.POINTER(W.DWORD), W.LPWSTR, W.DWORD)
        self.windows_directory = bind(self.kernel, "GetWindowsDirectoryW", W.UINT, W.LPWSTR, W.UINT)
        self.system_directory = bind(self.kernel, "GetSystemDirectoryW", W.UINT, W.LPWSTR, W.UINT)
        self.open_token = bind(self.security, "OpenProcessToken", W.BOOL,
                               W.HANDLE, W.DWORD, C.POINTER(W.HANDLE))
        self.token_info = bind(self.security, "GetTokenInformation", W.BOOL,
                               W.HANDLE, W.DWORD, ptr, W.DWORD, C.POINTER(W.DWORD))
        self.sid_to_string = bind(self.security, "ConvertSidToStringSidW", W.BOOL, ptr, pp)
        self.valid_sid = bind(self.security, "IsValidSid", W.BOOL, ptr)
        self.get_security = bind(self.security, "GetNamedSecurityInfoW", W.DWORD,
                                 W.LPCWSTR, W.DWORD, W.DWORD, pp, pp, pp, pp, pp)
        self.valid_acl = bind(self.security, "IsValidAcl", W.BOOL, ptr)
        self.get_ace = bind(self.security, "GetAce", W.BOOL, ptr, W.DWORD, pp)

    def sid_string(self, sid: int | None) -> str:
        if not sid or not self.valid_sid(sid):
            raise OSError("invalid SID")
        output = C.c_void_p()
        if not self.sid_to_string(sid, C.byref(output)) or not output.value:
            raise OSError("could not read SID")
        try:
            return C.wstring_at(output.value)
        finally:
            self.local_free(output)

    def current_sid(self) -> str:
        token = W.HANDLE()
        if not self.open_token(self.current_process(), 0x0008, C.byref(token)):  # TOKEN_QUERY
            raise OSError("could not open process token")
        try:
            length = W.DWORD()
            self.token_info(token, 1, None, 0, C.byref(length))  # TokenUser
            if not length.value or length.value > 65536:
                raise OSError("invalid token information size")
            buf = C.create_string_buffer(length.value)
            if not self.token_info(token, 1, buf, length.value, C.byref(length)):
                raise OSError("could not read token user")
            return self.sid_string(C.cast(buf, C.POINTER(_TOKEN_USER)).contents.sid)
        finally:
            self.close_handle(token)

    def fixed_acl_volume(self, root: str) -> bool:
        if self.drive_type(root) != 3:  # DRIVE_FIXED
            return False
        flags = W.DWORD()
        return bool(self.volume_info(root, None, 0, None, None, C.byref(flags), None, 0)
                    and flags.value & FILE_PERSISTENT_ACLS)

    def read_acl(self, path: Path) -> tuple[str, list[Ace] | None]:
        owner, dacl, descriptor = C.c_void_p(), C.c_void_p(), C.c_void_p()
        # SE_FILE_OBJECT=1, OWNER_SECURITY_INFORMATION|DACL_SECURITY_INFORMATION.
        rc = self.get_security(str(path), 1, 0x5, C.byref(owner), None, C.byref(dacl),
                               None, C.byref(descriptor))
        try:
            if rc or not descriptor.value or not owner.value:
                raise OSError(f"could not read file security (Win32 status {rc})")
            owner_sid = self.sid_string(owner.value)
            if not dacl.value:
                return owner_sid, None
            if not self.valid_acl(dacl):
                raise OSError("invalid ACL")
            acl = C.cast(dacl, C.POINTER(_ACL)).contents
            aces: list[Ace] = []
            for index in range(acl.ace_count):
                address = C.c_void_p()
                if not self.get_ace(dacl, index, C.byref(address)) or not address.value:
                    raise OSError("could not read ACL entry")
                h = _ACE_HEADER.from_address(address.value)
                # Standard access ACE: DWORD mask at +4, SID starts at +8.
                # Object/callback/etc. ACEs use different layouts; reject
                # effective ones in the pure policy instead of guessing.
                if h.kind not in (ALLOW_ACE, DENY_ACE):
                    aces.append(Ace(h.kind, h.flags, 0, ""))
                    continue
                if h.size < 16:
                    raise OSError("invalid access ACE size")
                mask = C.c_uint32.from_address(address.value + 4).value
                sid = self.sid_string(address.value + 8)
                aces.append(Ace(h.kind, h.flags, mask, sid))
            return owner_sid, aces
        finally:
            if descriptor.value:
                self.local_free(descriptor)

    def system_dirs(self) -> list[str]:
        out = []
        for get in (self.system_directory, self.windows_directory):
            b = C.create_unicode_buffer(32768)
            n = get(b, len(b))
            if 0 < n < len(b):
                out.append(b.value)
        return out


@lru_cache(maxsize=1)
def _api() -> WindowsApi:
    return WindowsApi()


def available() -> bool:
    try:
        return bool(_api().current_sid())
    except (OSError, ValueError, AttributeError):
        return False


def system_dirs() -> list[str]:
    try:
        return _api().system_dirs()
    except (OSError, ValueError, AttributeError):
        return []


def trusted_path(path: Path, *, directory: bool, api=None) -> bool:
    """Fixed local ACL volume, absolute non-reparse path, protected chain.

    Parent directories above the immediate executable folder are checked
    for replacement rights, not the ability to create an unrelated sibling.
    The executable's directory and executable itself use the stricter mask.
    No .cmd/.bat/PowerShell shim, no links, no share or alternate stream.
    """
    try:
        if not path.is_absolute() or not re.fullmatch(r"[A-Za-z]:", path.drive):
            return False
        if any(":" in part or part.endswith((".", " ")) for part in path.parts[1:]):
            return False
        if not directory and path.suffix.lower() != ".exe":
            return False
        api = api if api is not None else _api()
        if not api.fixed_acl_volume(path.anchor):
            return False
        user_sid = api.current_sid()
        chain = [*reversed(path.parents), path]
        for i, part in enumerate(chain):
            meta = part.lstat()
            if getattr(meta, "st_file_attributes", 0) & REPARSE_POINT or stat.S_ISLNK(meta.st_mode):
                return False
            last = i == len(chain) - 1
            if not last or directory:
                if not stat.S_ISDIR(meta.st_mode):
                    return False
            elif not stat.S_ISREG(meta.st_mode):
                return False
            # For a directory being placed on PATH, it too must be strict.
            strict = last or (not directory and i == len(chain) - 2)
            owner, aces = api.read_acl(part)
            if not acl_is_trusted(owner, aces, user_sid, strict=strict):
                return False
        return True
    except (OSError, ValueError, RuntimeError, AttributeError):
        return False
