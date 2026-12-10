#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 4 ]]; then
    echo 'Usage: bash scripts/build_kernel.sh NATIVE_COMPILER [FRESH_OUTPUT_DIRECTORY] [--run] [--interrupts|--memory|--heap|--collections|--vm|--foundation|--processes]' >&2
    exit 1
fi
run=false
interrupts=false
memory=false
heap=false
collections=false
vm=false
foundation=false
processes=false
for option in "${@:3}"; do
    case "$option" in
        --run) [[ $run == false ]] || exit 1; run=true ;;
        --interrupts) [[ $interrupts == false ]] || exit 1; interrupts=true ;;
        --memory) [[ $memory == false ]] || exit 1; memory=true ;;
        --heap) [[ $heap == false ]] || exit 1; heap=true ;;
        --collections) [[ $collections == false ]] || exit 1; collections=true ;;
        --vm) [[ $vm == false ]] || exit 1; vm=true ;;
        --foundation) [[ $foundation == false ]] || exit 1; foundation=true ;;
        --processes) [[ $processes == false ]] || exit 1; processes=true ;;
        *) echo "Unknown kernel option: $option" >&2; exit 1 ;;
    esac
done
[[ $memory == false || $interrupts == false ]] || { echo 'Choose one kernel profile.' >&2; exit 1; }
[[ $heap == false || ( $memory == false && $interrupts == false ) ]] || { echo 'Choose one kernel profile.' >&2; exit 1; }
[[ $collections == false || ( $heap == false && $memory == false && $interrupts == false ) ]] || { echo 'Choose one kernel profile.' >&2; exit 1; }
[[ $vm == false || ( $collections == false && $heap == false && $memory == false && $interrupts == false ) ]] || { echo 'Choose one kernel profile.' >&2; exit 1; }
[[ $foundation == false || ( $memory == false && $heap == false && $collections == false && $vm == false && $interrupts == false ) ]] || { echo 'Choose one kernel profile.' >&2; exit 1; }
[[ $processes == false || ( $foundation == false && $collections == false && $heap == false && $memory == false && $vm == false && $interrupts == false ) ]] || { echo 'Choose one kernel profile.' >&2; exit 1; }
if [[ $collections == true ]]; then heap=true; fi
repository="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
compiler="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
[[ -x "$compiler" ]] || { echo 'An executable native compiler is required.' >&2; exit 1; }
output="${2:-$repository/build/kernel-boot}"
[[ ! -e "$output" ]] || { echo 'Choose a fresh output directory; existing builds are preserved.' >&2; exit 1; }
qemu=''
if [[ $run == true ]]; then
    qemu="$(command -v qemu-system-x86_64)"
    timeout_tool="$(command -v timeout)"
    [[ -n "$qemu" && -n "$timeout_tool" ]] || { echo 'QEMU x86-64 and timeout are required for --run.' >&2; exit 1; }
fi
mkdir -p "$output/src/sotlas/runtime"
output="$(cd "$output" && pwd)"
example=native_kernel_boot
if [[ $interrupts == true ]]; then example=native_kernel_interrupts; fi
if [[ $memory == true ]]; then example=native_kernel_memory; fi
if [[ $heap == true ]]; then example=native_kernel_heap; fi
if [[ $collections == true ]]; then example=native_kernel_collections; fi
if [[ $vm == true ]]; then example=native_kernel_vm; fi
if [[ $foundation == true ]]; then example=native_kernel_foundation; fi
if [[ $processes == true ]]; then example=native_kernel_processes; fi
cp "$repository/examples/$example/main.sotlas" "$output/src/main.sotlas"
cp "$repository/runtime/native/kernel_x86.sotlas" "$output/src/sotlas/runtime/kernel_x86.sotlas"
if [[ $memory == true || $heap == true || $vm == true || $foundation == true || $processes == true ]]; then
    cp "$repository/runtime/native/pages.sotlas" "$output/src/sotlas/runtime/pages.sotlas"
    cp "$repository/runtime/native/kernel_memory.sotlas" "$output/src/sotlas/runtime/kernel_memory.sotlas"
fi
if [[ $processes == true ]]; then
    cp "$repository/runtime/native/kernel_user.sotlas" "$output/src/sotlas/runtime/kernel_user.sotlas"
fi
if [[ $vm == true || $foundation == true ]]; then
    cp "$repository/runtime/native/kernel_vm.sotlas" "$output/src/sotlas/runtime/kernel_vm.sotlas"
fi
if [[ $heap == true || $foundation == true ]]; then
    for module in managed heap kernel_heap; do
        cp "$repository/runtime/native/$module.sotlas" "$output/src/sotlas/runtime/$module.sotlas"
    done
fi
if [[ $foundation == true ]]; then
    cp "$repository/runtime/native/kernel_owned_heap.sotlas" "$output/src/sotlas/runtime/kernel_owned_heap.sotlas"
fi
if [[ $collections == true || $foundation == true ]]; then
    for module in vector results text unicode utf8_buffer heap_text word_map; do
        cp "$repository/runtime/native/$module.sotlas" "$output/src/sotlas/runtime/$module.sotlas"
    done
fi
if [[ $memory == true || $foundation == true ]]; then
    cp "$repository/runtime/native/initramfs.sotlas" "$output/src/sotlas/runtime/initramfs.sotlas"
    newc_member() {
        local name="$1" mode="$2" content="$3" inode="$4"
        local namesize=$(( ${#name} + 1 ))
        local size=${#content}
        local padding
        printf '070701'
        printf '%08x' "$inode" "$mode" 0 0 1 0 "$size" 0 0 0 0 "$namesize" 0
        printf '%s\0' "$name"
        for ((padding=(4-(110+namesize)%4)%4; padding>0; padding--)); do printf '\0'; done
        printf '%s' "$content"
        for ((padding=(4-size%4)%4; padding>0; padding--)); do printf '\0'; done
    }
    {
        newc_member etc 16877 '' 1
        newc_member etc/boot.cfg 33188 $'SOTLAS-MODULE-RESERVED\n42' 2
        newc_member empty 33188 '' 3
        newc_member 'TRAILER!!!' 0 '' 0
    } > "$output/boot-module.bin"
fi
environment="$(command -v env)"
native() { "$environment" PATH="$output/no-host-tools" "$@"; }
native "$compiler" --check-build "$output/src" "$output/src/main.sotlas"
native "$compiler" --build-obj "$output/kernel.o" "$output/src" "$output/src/main.sotlas"
native "$compiler" --link-kernel "$output/kernel.o" "$output/kernel.elf" kernel_main
echo "Kernel image: $output/kernel.elf"
if [[ $processes == true ]]; then
    for app in faulting survivor; do
        cp "$repository/examples/$example/$app.sotlas" "$output/src/$app.sotlas"
        native "$compiler" --build-obj "$output/$app.o" "$output/src" "$output/src/$app.sotlas"
        native "$compiler" --link-user "$output/$app.o" "$output/$app.elf"
    done
    cp "$output/faulting.elf" "$output/rejected.elf"
    status=0
    native "$compiler" --link-user "$output/kernel.o" "$output/rejected.elf" > "$output/user-link-rejection.log" 2>&1 || status=$?
    [[ $status -eq 9 ]] || { echo "Expected user linker rejection, got $status." >&2; exit 1; }
    cmp "$output/faulting.elf" "$output/rejected.elf"
    head -c 120 "$output/faulting.elf" > "$output/truncated.elf"
fi
if [[ -n "$qemu" ]]; then
    module_args=()
    # QEMU parses Multiboot -initrd values as module command lines, including
    # whitespace/comma separators. Shell quoting does not protect filenames
    # inside that parser. Use a fixed relative basename from the build directory.
    if [[ $memory == true || $foundation == true ]]; then module_args=(-initrd boot-module.bin); fi
    # Do not use -no-shutdown: QEMU 10.2 implements debug-exit as shutdown.
    boot_kernel() {
        local log="$1" status=0
        shift
        (cd "$output" && "$timeout_tool" 15s "$qemu" -machine pc -accel tcg -cpu qemu64 -m 64M \
            -kernel "$output/kernel.elf" "$@" -display none -serial stdio -monitor none \
            -no-reboot -device isa-debug-exit,iobase=0xf4,iosize=0x04 \
            > "$log" 2>&1) || status=$?
        cat "$output/$log"
        [[ $status -eq 85 ]] || { echo "Kernel boot failed: QEMU exit $status, expected 85." >&2; exit 1; }
    }
    boot_kernel serial.log "${module_args[@]}"
    if [[ $processes == true ]]; then
        grep -Fxq 'SOTLAS: ring3 calls and timer switching OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: kernel page fault isolated and both tasks reclaimed' "$output/serial.log"
        grep -Fxq 'SOTLAS: failed process reclaimed before survivor resumed' "$output/serial.log"
        boot_kernel user-programs.log -initrd faulting.elf,survivor.elf,truncated.elf
        grep -Fxq 'SOTLAS: independently linked user programs OK' "$output/user-programs.log"
        grep -Fxq 'SOTLAS: user yield and kernel clock OK' "$output/user-programs.log"
        grep -Fxq 'SOTLAS: timer sleep and idle wake OK' "$output/user-programs.log"
        grep -Fxq 'SOTLAS: process messages and FIFO verified' "$output/user-programs.log"
        grep -Fxq 'SOTLAS: timed message receive verified' "$output/user-programs.log"
        grep -Fxq 'SOTLAS: failed process reclaimed before survivor resumed' "$output/user-programs.log"
        echo 'Kernel processes verified: separate user roots, preemption, INT 0x80, fault isolation and page reclamation.'
    elif [[ $foundation == true ]]; then
        grep -Fxq 'SOTLAS: foundation initramfs and VM OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: foundation IRQ and data OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: foundation reclaim and ownership OK' "$output/serial.log"
        echo 'Kernel foundation verified: VM, boot module, IRQ, heap collections and page reclamation.'
    elif [[ $vm == true ]]; then
        grep -Fxq 'SOTLAS: read-only and NX faults verified' "$output/serial.log"
        grep -Fxq 'SOTLAS: unmap and remap verified' "$output/serial.log"
    elif [[ $collections == true ]]; then
        grep -Fxq 'SOTLAS: dynamic words and checked views OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: growing UTF-8 report OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: dynamic map histogram OK' "$output/serial.log"
        grep -Fxq 'Sotlas: é events=2000 min=-9223372036854775808' "$output/serial.log"
        grep -Fxq 'SOTLAS: collections IRQ and heap reclamation OK' "$output/serial.log"
        echo 'Kernel collections verified: growing POD vector, checked views, interrupt serialization and reclamation.'
    elif [[ $heap == true ]]; then
        grep -Fxq 'SOTLAS: heap resize and failure preservation OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: heap IRQ allocation and exhaustion OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: heap pages returned and stale handles rejected' "$output/serial.log"
        echo 'Kernel heap verified: variable buffers, resize, interrupt allocation and page reclamation.'
    elif [[ $memory == true ]]; then
        grep -Fxq 'SOTLAS: page allocation and reuse OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: memory map and exhaustion OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: boot module preserved' "$output/serial.log"
        grep -Fxq 'SOTLAS: IRQ-safe page metadata OK' "$output/serial.log"
        echo 'Kernel memory verified: aligned spans, zeroing, stale handles, exhaustion and boot module preservation.'
    elif [[ $interrupts == true ]]; then
        grep -Fxq 'SOTLAS: breakpoint and error frame OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: timer and SSE preservation OK' "$output/serial.log"
        echo 'Kernel interrupts verified: trap/error frames, PIC/PIT timer, IRETQ and SSE preservation.'
    else
        grep -Fxq 'SOTLAS: kernel entered' "$output/serial.log"
        grep -Fxq 'SOTLAS: memory, stack, data, SSE OK' "$output/serial.log"
        grep -Fxq 'SOTLAS: VGA OK' "$output/serial.log"
        echo 'Kernel boot verified: Multiboot handoff, native x86-64, BSS/data, stack, SSE and VGA.'
    fi
fi
