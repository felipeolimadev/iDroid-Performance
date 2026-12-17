from pathlib import Path, PurePosixPath
from zipfile import ZipFile
import argparse
import shutil
import sys

TREE_MAPS = {
    "assets/gpu/": "build/gpu/bundle",
    "assets/gpu-watch/": "build/gpu/bundle-watch",
    "assets/gpu-mac/": "build/gpu/bundle-mac",
    "assets/audio/": "build/guest-audio",
    "assets/audio-mac/": "build/guest-audio-mac",
    "assets/camera/": "build/camera",
    "assets/share/": "build/guest-installer/share",
}
FILE_MAPS = {
    "assets/daemons/idroid-installd": "build/guest-installer/idroid-installd",
    "assets/daemons/idroid-pkgclient": "build/guest-installer/idroid-pkgclient",
    "assets/daemons/idroid-map-snapshot.dylib": "build/guest-installer/idroid-map-snapshot.dylib",
    "assets/daemons/idroid-sensors.dylib": "build/guest-installer/idroid-sensors.dylib",
    "assets/daemons/idroid-dns": "build/guest-dns/idroid-dns",
    "assets/daemons/idroid-location": "build/guest-location/idroid-location",
    "assets/daemons-mac/idroid-dns": "build/guest-dns/idroid-dns-mac",
}
DRIVER_LIBS = (
    "libidroid_vulkan.so",
    "libvulkan_freedreno.so",
    "libfile_redirect_hook.so",
    "libgsl_alloc_hook.so",
    "libhook_impl.so",
    "libmain_hook.so",
)
REQUIRED = (
    "build/gpu/bundle/reims-graphics.bundle/reims-graphics",
    "build/gpu/bundle/reims-graphics.bundle/wire-version-3",
    "build/gpu/bundle-watch/reims-graphics.bundle/reims-graphics",
    "build/gpu/bundle-mac/reims-graphics.bundle/Contents/MacOS/reims-graphics",
    "build/guest-audio/iDroidAudio.driver/iDroidAudio",
    "build/guest-audio-mac/iDroidAudio.driver/Contents/MacOS/iDroidAudio",
    "build/camera/ISP.mediacapture",
    "build/guest-installer/idroid-installd",
    "build/guest-installer/idroid-pkgclient",
    "build/guest-installer/idroid-map-snapshot.dylib",
    "build/guest-installer/idroid-sensors.dylib",
    "build/guest-installer/share/Payload/Install.app/Install",
    "build/guest-dns/idroid-dns",
    "build/guest-dns/idroid-dns-mac",
    "build/guest-location/idroid-location",
    "build/gpu/driver/libidroid_vulkan.so",
)

def safe_relative(name: str) -> Path:
    rel = PurePosixPath(name)
    if rel.is_absolute() or not rel.parts or any(part in ("", ".", "..") for part in rel.parts):
        raise ValueError(f"unsafe archive path: {name!r}")
    return Path(*rel.parts)

def copy_member(archive: ZipFile, member: str, destination: Path) -> None:
    info = archive.getinfo(member)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(archive.read(member))
    mode = (info.external_attr >> 16) & 0o777
    if mode:
        destination.chmod(mode)

def copy_tree(archive: ZipFile, prefix: str, destination: Path) -> int:
    copied = 0
    for info in archive.infolist():
        name = info.filename
        if not name.startswith(prefix) or info.is_dir():
            continue
        rel = safe_relative(name[len(prefix):])
        copy_member(archive, name, destination / rel)
        copied += 1
    if not copied:
        raise FileNotFoundError(f"release APK has no files under {prefix}")
    return copied

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract pinned upstream iDroid v0.10 guest assets for a Linux APK build."
    )
    parser.add_argument("apk", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.root.resolve()
    apk = args.apk.resolve()
    if not apk.is_file():
        parser.error(f"APK not found: {apk}")

    destinations = set(TREE_MAPS.values()) | {str(Path(x).parent) for x in FILE_MAPS.values()}
    destinations |= {"build/gpu/driver"}
    for relative in destinations:
        path = root / relative
        if path.exists():
            shutil.rmtree(path)

    counts = {}
    with ZipFile(apk) as archive:
        for prefix, relative in TREE_MAPS.items():
            counts[prefix] = copy_tree(archive, prefix, root / relative)

        for member, relative in FILE_MAPS.items():
            copy_member(archive, member, root / relative)
            counts[member] = 1

        copy_member(archive, "assets/NOTICES.txt", root / "build/gpu/driver/LICENSES.txt")
        counts["assets/NOTICES.txt"] = 1

        for name in DRIVER_LIBS:
            member = f"lib/arm64-v8a/{name}"
            copy_member(archive, member, root / "build/gpu/driver" / name)
            counts[member] = 1

    missing = [relative for relative in REQUIRED if not (root / relative).is_file()]
    if missing:
        print("Missing required assets:", file=sys.stderr)
        for relative in missing:
            print(f"  {relative}", file=sys.stderr)
        return 1

    print(f"Extracted pinned guest assets from {apk.name}:")
    for name, count in counts.items():
        print(f"  {name}: {count} file(s)")
    print("Verified wire-version-3 bundle, guest daemons, audio, camera and Vulkan driver assets.")
    print("GPU host/runtime binaries are intentionally supplied separately by the Android arm64 build artifact.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
