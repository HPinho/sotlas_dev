#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 || ( $# -eq 3 && "${3:-}" != --run ) ]]; then
    echo 'Usage: bash scripts/build_fat16.sh NATIVE_COMPILER FRESH_DIRECTORY [--run]' >&2
    exit 1
fi
repository="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
compiler="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
[[ -x "$compiler" && ! -e "$2" ]] || { echo 'Require a native compiler and a fresh output directory.' >&2; exit 1; }
mkdir -p "$2/src/sotlas/runtime"
output="$(cd "$2" && pwd)"
cp "$repository/examples/native_kernel_fat16/main.sotlas" "$output/src/"
for name in pages kernel_x86 kernel_memory kernel_vm kernel_virtio_pci kernel_virtio_block kernel_fat16 kernel_user kernel_disk_boot; do
    cp "$repository/runtime/native/$name.sotlas" "$output/src/sotlas/runtime/"
done
environment="$(command -v env)"
native() { "$environment" PATH="$output/no-host-tools" "$compiler" "$@"; }
native --build-obj "$output/kernel.o" "$output/src" "$output/src/main.sotlas"
native --link-kernel "$output/kernel.o" "$output/kernel.elf" kernel_main
echo "FAT16 kernel image: $output/kernel.elf"
[[ $# -eq 3 ]] || exit 0
cp "$repository/examples/native_kernel_fat16/demo.sotlas" "$output/src/"
native --build-obj "$output/demo.o" "$output/src" "$output/src/demo.sotlas"
native --link-user "$output/demo.o" "$output/demo.elf"

# A volume at LBA 16, with two mirrored FATs, a chained subdirectory and a
# fragmented file. The kernel discovers all offsets from the BPB and FATs.
disk="$output/disk.raw"
truncate -s $((8436 * 512)) "$disk"
patch() { dd of="$disk" bs=1 seek="$1" conv=notrunc status=none; }
u8() { printf '%b' "$(printf '\\%03o' "$(($1 & 255))")"; }
le16() { u8 "$1"; u8 "$(($1 >> 8))"; }
le32() { le16 "$1"; le16 "$(($1 >> 16))"; }
le64() { le32 "$1"; le32 "$(($1 >> 32))"; }
mbr_entry() {
    u8 "$1"; u8 0; u8 0; u8 0
    u8 "$2"; u8 0; u8 0; u8 0
    le32 "$3"; le32 "$4"
}
{
    mbr_entry 0 131 1 15
    mbr_entry 128 14 16 4200
    mbr_entry 0 15 4216 4216
    mbr_entry 0 5 8432 4
} | patch 446
le16 43605 | patch 510
{
    printf '\353\074\220SOTLAS  '
    le16 512; u8 1; le16 1; u8 2
    le16 32; le16 4200; u8 248; le16 17
    le16 63; le16 16; le32 16; le32 0
    printf '\200\000\051'; le32 1
    printf 'SOTLAS VOL FAT16   '
} | patch $((16 * 512))
le16 43605 | patch $((17 * 512 - 2))
for fat in 17 34; do
    {
        le16 65528; le16 65535
        le16 8; le16 9; le16 0; le16 5
        if [[ $fat -eq 17 ]]; then le16 65535; else le16 65527; fi
        le16 0; le16 65535; le16 65535; le16 65535; le16 65535
    } | patch $((fat * 512))
done
entry() {
    printf '%s' "$1"
    u8 "$2"
    printf '\000\000\000\000\000\000\000\000\000\000\000\000\000\000'
    le16 "$3"; le32 "$4"
}
{
    entry 'SOTLAS VOL ' 8 0 0
    entry 'BOOT       ' 16 2 0
    entry 'EMPTY   TXT' 32 0 0
    entry 'LOOP    BIN' 32 5 700
    entry 'BROKEN  BIN' 32 6 1
    entry 'DAMAGED BIN' 32 10 1
} | patch $((51 * 512))
{
    entry '.          ' 16 2 0
    entry '..         ' 16 0 0
    for ((index=2; index<16; index++)); do entry $'\345          ' 0 0 0; done
} | patch $((53 * 512))
{
    entry 'SYSTEM  BIN' 32 3 700
    entry 'CONFIG     ' 16 11 0
} | patch $((59 * 512))
{
    entry '.          ' 16 11 0
    entry '..         ' 16 2 0
    entry 'DEV_V1  INI' 32 0 0
} | patch $((62 * 512))
head -c 512 /dev/zero | LC_ALL=C tr '\000' A | patch $((54 * 512))
head -c 188 /dev/zero | LC_ALL=C tr '\000' B | patch $((60 * 512))

# A two-link EBR chain. The first logical partition is not FAT16.
{
    mbr_entry 0 131 1 14
    mbr_entry 0 15 15 4201
} | patch $((4216 * 512 + 446))
le16 43605 | patch $((4216 * 512 + 510))
mbr_entry 0 6 1 4200 | patch $((4231 * 512 + 446))
le16 43605 | patch $((4231 * 512 + 510))
dd if="$disk" bs=512 skip=16 count=4200 status=none |
    dd of="$disk" bs=512 seek=4232 conv=notrunc status=none
le32 4232 | patch $((4232 * 512 + 28))

# A separate extended partition with a link back to its own EBR.
{
    mbr_entry 0 6 1 1
    mbr_entry 0 5 0 4
} | patch $((8432 * 512 + 446))
le16 43605 | patch $((8432 * 512 + 510))
cat > "$output/disk-errors.conf" <<'EOF'
[inject-error]
event = "read_aio"
sector = "61"
errno = "5"
once = "on"
EOF

console_input() {
    if [[ ${interactive_console:-0} != 1 ]]; then return 0; fi
    local log="$1"
    for ((attempt=0; attempt<1000; attempt++)); do
        if grep -Fxq 'Hello from Sotlas user mode' "$log"; then
            printf 'ok\n'
            return 0
        fi
        sleep 0.02
    done
}

boot() {
    local mode="$1" image="$2" status=0
    shift 2
    : > "$output/$mode.log"
    (cd "$output" && timeout 25s qemu-system-x86_64 -machine pc -accel tcg -cpu qemu64 -m 64M \
        -kernel kernel.elf -no-reboot -display none -serial stdio -monitor none -nic none \
        -device isa-debug-exit,iobase=0xf4,iosize=0x04 \
        -drive "if=none,id=disk,file=$image,format=raw,readonly=on,rerror=report" \
        -device "virtio-blk-pci,drive=disk,$mode" < <(console_input "$mode.log") > "$mode.log" 2>&1) || status=$?
    cat "$output/$mode.log"
    [[ $status -eq 85 ]] || { echo "FAT16 kernel exit $status, expected 85." >&2; exit 1; }
    for message in "$@"; do grep -Fxq "$message" "$output/$mode.log"; done
}
for mode in disable-modern=on disable-legacy=on; do
    boot "$mode" blkdebug:disk-errors.conf:disk.raw \
        'SOTLAS: FAT16 mount, directory and fragmented read OK' \
        'SOTLAS: FAT16 invalid geometry, cycle and mirror rejected' \
        'SOTLAS: FAT16 primary MBR discovery and validation OK' \
        'SOTLAS: FAT16 logical partition discovery and cyclic EBR rejection OK' \
        'SOTLAS: FAT16 short-name paths OK'
done

# Generate a GPT disk with protective MBR, primary and backup tables.
# The CRCs below cover these exact 92-byte headers and 16 KiB entry arrays.
mbr_disk="$disk"
disk="$output/gpt.raw"
truncate -s $((8436 * 512)) "$disk"
mbr_entry 0 238 1 8435 | patch 446
le16 43605 | patch 510
gpt_header() {
    printf 'EFI PART'
    le32 65536; le32 92; le32 "$4"; le32 0
    le64 "$1"; le64 "$2"; le64 34; le64 8402
    le64 1; le64 0
    le64 "$3"; le32 128; le32 128; le32 208160039
}
gpt_entry() {
    le64 0x11d2f81fc12a7328; le64 0x3bc93ec9a0004bba
    le64 2; le64 0; le64 2048; le64 6247
}
gpt_header 1 8435 2 1610570043 | patch 512
gpt_header 8435 1 8403 3261249713 | patch $((8435 * 512))
gpt_entry | patch $((2 * 512 + 128))
gpt_entry | patch $((8403 * 512 + 128))
dd if="$mbr_disk" bs=512 skip=16 count=4200 status=none |
    dd of="$disk" bs=512 seek=2048 conv=notrunc status=none
le32 2048 | patch $((2048 * 512 + 28))

# Install both files in BOOT, in the second cluster of that directory.
# The bad image has a valid FAT chain but an invalid ELF header.
app_size="$(wc -c < "$output/demo.elf")"
[[ $app_size -gt 4096 && $app_size -le 8192 ]]
app_clusters=$(((app_size + 511) / 512))
{
    entry 'TASK    ELF' 32 14 "$app_size"
    entry 'BAD     ELF' 32 13 120
} | patch $(((2048 + 43) * 512 + 64))
for fat in 2049 2066; do
    {
        le16 65535
        for ((i=1; i<app_clusters; i++)); do le16 "$((14+i))"; done
        le16 65535
    } | patch $((fat * 512 + 26))
    le16 65535 | patch $((fat * 512 + 24))
done
dd if="$output/demo.elf" of="$disk" bs=512 seek=$((2048 + 37 + 12)) conv=notrunc status=none
start_config() {
    entry 'START   CFG' 32 12 "${#1}" | patch $(((2048 + 43) * 512 + 128))
    printf '%s' "$1" | patch $(((2048 + 47) * 512))
}

for mode in disable-modern=on disable-legacy=on; do
    boot "$mode" gpt.raw 'SOTLAS: GPT FAT16 mount and fragmented read OK'
done
u8 4 | patch $((34 * 512))
start_config $'/BOOT/TASK.ELF\r\n'
interactive_console=1 boot disable-modern=on gpt.raw 'Hello from Sotlas user mode' 'ok' 'SOTLAS: disk ELF ran in ring 3 and pages were reclaimed'
start_config '/boot/task.elf'
interactive_console=1 boot disable-legacy=on gpt.raw 'Hello from Sotlas user mode' 'ok' 'SOTLAS: disk ELF ran in ring 3 and pages were reclaimed'
u8 5 | patch $((34 * 512))
start_config $'/boot/task.elf\n/boot/bad.elf\n'
boot disable-modern=on gpt.raw 'SOTLAS: disk boot selection rejected'
u8 6 | patch $((34 * 512))
start_config $'/boot/missing.elf\n'
boot disable-legacy=on gpt.raw 'SOTLAS: disk boot selection rejected'
u8 7 | patch $((34 * 512))
start_config $'/boot/bad.elf\n'
boot disable-legacy=on gpt.raw 'SOTLAS: configured invalid ELF rejected'
# Force backup recovery first from a CRC failure and then from a read error
# in the primary header. The filesystem data remains identical.
u8 2 | patch $((34 * 512))
u8 1 | patch $((3 * 512 + 56))
boot disable-modern=on gpt.raw 'SOTLAS: backup GPT mount and fragmented read OK'
u8 0 | patch $((3 * 512 + 56))
cat > "$output/gpt-errors.conf" <<'EOF'
[inject-error]
event = "read_aio"
sector = "1"
errno = "5"
EOF
boot disable-legacy=on blkdebug:gpt-errors.conf:gpt.raw 'SOTLAS: backup GPT mount and fragmented read OK'

# An unreadable primary and a damaged backup must surface a device error.
u8 3 | patch $((34 * 512))
u8 0 | patch $((8435 * 512 + 16))
boot disable-legacy=on blkdebug:gpt-errors.conf:gpt.raw 'SOTLAS: GPT read failure reported'

# Skip recovery when the backup also fails its independent checksum.
u8 1 | patch $((34 * 512))
u8 0 | patch $((512 + 16))
boot disable-modern=on gpt.raw 'SOTLAS: both GPT copies corrupt'
