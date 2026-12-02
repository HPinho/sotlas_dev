#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 || ( $# -eq 3 && "${3:-}" != --run ) ]]; then
    echo 'Usage: bash scripts/build_virtio.sh NATIVE_COMPILER FRESH_DIRECTORY [--run]' >&2
    exit 1
fi
repository="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
compiler="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
[[ -x "$compiler" && ! -e "$2" ]] || { echo 'Require a native compiler and a fresh output directory.' >&2; exit 1; }
mkdir -p "$2/src/sotlas/runtime"
output="$(cd "$2" && pwd)"
cp "$repository/examples/native_kernel_virtio/main.sotlas" "$output/src/"
for name in pages kernel_x86 kernel_memory kernel_vm kernel_virtio_pci kernel_virtio_block; do
    cp "$repository/runtime/native/$name.sotlas" "$output/src/sotlas/runtime/"
done
environment="$(command -v env)"
native() { "$environment" PATH="$output/no-host-tools" "$compiler" "$@"; }
native --build-obj "$output/kernel.o" "$output/src" "$output/src/main.sotlas"
native --link-kernel "$output/kernel.o" "$output/kernel.elf" kernel_main
echo "VirtIO kernel image: $output/kernel.elf"

if [[ $# -eq 3 ]]; then
    boot() {
        local log="$1" status=0
        shift
        (cd "$output" && timeout 25s qemu-system-x86_64 -machine pc -accel tcg -cpu qemu64 -m 64M \
            -kernel kernel.elf -no-reboot -display none -serial stdio -monitor none -nic none \
            -device isa-debug-exit,iobase=0xf4,iosize=0x04 "$@" > "$log" 2>&1) || status=$?
        cat "$output/$log"
        [[ $status -eq 85 ]] || { echo "VirtIO kernel exit $status, expected 85." >&2; exit 1; }
    }
    boot absent.log
    grep -Fxq 'SOTLAS: no supported VirtIO block device' "$output/absent.log"
    dd if=/dev/zero of="$output/disk.raw" bs=512 count=64 status=none
    head -c 512 /dev/zero | LC_ALL=C tr '\000' '\074' |
        dd of="$output/disk.raw" bs=512 count=1 conv=notrunc status=none
    head -c 512 /dev/zero | LC_ALL=C tr '\000' '\245' > "$output/expected-sector.bin"
    cat > "$output/disk-errors.conf" <<'EOF'
[inject-error]
event = "read_aio"
sector = "2"
errno = "5"
once = "on"

[inject-error]
event = "flush_to_disk"
errno = "5"
once = "on"
EOF
    verify_disk() {
        local name="$1" transport="$2" marker="$3"
        dd if=/dev/zero of="$output/disk.raw" bs=512 seek=4 count=1 conv=notrunc status=none
        boot "$name-readonly.log" -drive if=none,id=storage,file=disk.raw,format=raw,readonly=on \
            -device "virtio-blk-pci,drive=storage,$transport"
        grep -Fxq 'SOTLAS: read-only disk read OK; write rejected' "$output/$name-readonly.log"
        boot "$name.log" -drive if=none,id=storage,file=blkdebug:disk-errors.conf:disk.raw,format=raw,cache=writeback,rerror=report,werror=report \
            -device "virtio-blk-pci,drive=storage,$transport"
        grep -Fxq "$marker" "$output/$name.log"
        grep -Fxq 'SOTLAS: VirtIO DMA read, write and IRQ OK' "$output/$name.log"
        grep -Fxq 'SOTLAS: VirtIO queue wrapped and DMA pages reclaimed' "$output/$name.log"
        grep -Fxq 'SOTLAS: VirtIO flush, I/O error and IRQ timeout recovery OK' "$output/$name.log"
        dd if="$output/disk.raw" of="$output/written-sector.bin" bs=512 skip=4 count=1 status=none
        cmp "$output/expected-sector.bin" "$output/written-sector.bin"
    }
    verify_disk legacy disable-modern=on 'SOTLAS: legacy VirtIO port I/O OK'
    verify_disk modern disable-legacy=on 'SOTLAS: modern VirtIO MMIO and VERSION_1 OK'
    echo 'VirtIO boot verified: PCI discovery, DMA, INTx, read-only access, flush, I/O errors and reset.'
fi
