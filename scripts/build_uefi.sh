#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 || ($# -eq 3 && "${3:-}" != --run) ]]; then
    echo 'Usage: bash scripts/build_uefi.sh NATIVE_COMPILER FRESH_DIRECTORY [--run]' >&2
    exit 1
fi
repository="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
compiler="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
[[ -x "$compiler" && ! -e "$2" ]] || { echo 'Require a native compiler and a fresh output directory.' >&2; exit 1; }

mkdir -p "$2/esp/EFI/BOOT" "$2/src/sotlas/runtime"
output="$(cd "$2" && pwd)"
image="$output/esp/EFI/BOOT/BOOTX64.EFI"
cp "$repository"/examples/native_uefi_boot/*.sotlas "$output/src/"
for name in kernel_x86 kernel_memory pages; do
    cp "$repository/runtime/native/$name.sotlas" "$output/src/sotlas/runtime/"
done
environment="$(command -v env)"
native() { "$environment" PATH="$output/no-host-tools" "$compiler" "$@"; }
native --build-obj "$output/loader.o" "$output/src" "$output/src/loader.sotlas"
native --build-obj "$output/kernel.o" "$output/src" "$output/src/kernel.sotlas"
native --link-uefi "$output/loader.o" "$output/kernel.o" "$image"
native --link-uefi "$output/loader.o" "$output/kernel.o" "$output/rebuilt.efi"
cmp "$image" "$output/rebuilt.efi"
reject() {
    local status=0
    native --link-uefi "$1" "$2" "$output/rebuilt.efi" > "$output/$3.log" 2>&1 || status=$?
    [[ $status == 9 ]] || { echo "Expected EFI linker rejection: $3 (exit $status)." >&2; exit 1; }
    cmp "$image" "$output/rebuilt.efi"
}
reject "$output/kernel.o" "$output/kernel.o" invalid-loader
reject "$output/loader.o" "$output/loader.o" invalid-kernel
echo "UEFI image: $image"

if [[ $# -eq 3 ]]; then
    code="${OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.fd}"
    vars="${OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.fd}"
    [[ -r "$code" && -r "$vars" ]] || { echo 'Provide matching OVMF_CODE and OVMF_VARS files.' >&2; exit 1; }
    cp "$vars" "$output/vars.fd"
    set +e
    (cd "$output" && timeout 45s qemu-system-x86_64 -machine q35 -accel tcg -cpu qemu64 -m 256M \
        -drive "if=pflash,format=raw,readonly=on,file=$code" \
        -drive if=pflash,format=raw,file=vars.fd -drive format=raw,file=fat:rw:esp \
        -device isa-debug-exit,iobase=0xf4,iosize=0x04 \
        -display none -monitor none -serial file:serial.log -net none -no-reboot)
    status=$?
    set -e
    if [[ -f "$output/serial.log" ]]; then cat "$output/serial.log"; fi
    if [[ $status != 85 ]] \
        || ! grep -Fq 'SOTLAS: UEFI kernel entered' "$output/serial.log" \
        || ! grep -Fq 'SOTLAS: UEFI memory map and stack OK' "$output/serial.log" \
        || ! grep -Fxq 'SOTLAS: UEFI physical pages allocated and reclaimed' "$output/serial.log"; then
        echo "UEFI boot check failed (QEMU exit $status)." >&2
        exit 1
    fi
    echo 'UEFI boot verified: ExitBootServices, ELF kernel, private stack and physical page allocation.'
fi
