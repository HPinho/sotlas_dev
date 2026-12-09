# Read-only FAT16 in the Sotlas kernel

The freestanding x86-64 kernel can mount a FAT16 volume on a VirtIO disk,
list a directory and read part of a file. It supports the fixed root
directory, cluster-chained subdirectories and fragmented file data. The
native compiler emits and links the kernel without Python, C or an
external linker.

```sh
bash scripts/build_fat16.sh ./bin/sotlas-native build/kernel-fat16 --run
```

The test boots the same kernel with legacy and modern PCI transports in
QEMU. It discovers a primary FAT16 partition from the MBR and checks an empty file, a chained
subdirectory and reads across a cluster boundary and at EOF. It rejects
malformed geometry, cyclic chains and disagreeing FAT entries. It also
checks that a device I/O error is distinct from filesystem corruption and
that stale mounts and file entries are rejected after device reopen.
The MBR cases cover an invalid signature or boot flag, overlapping
partitions, a partition extending past the disk, and empty, non-FAT16
and invalid slot selections.
The same disk has a two-entry EBR chain. The kernel reads across a cluster
boundary in the second logical partition and rejects a separate cyclic chain.
A second disk exercises GPT mounting and fragmented reads on both transports.
The test recovers from a damaged primary entry array and an injected primary
header read failure. It also verifies the statuses returned when both copies
are damaged or when neither can be used and one read failed.

## Run a Sotlas executable from disk

With `--run`, the script compiles and links `demo.sotlas` separately from
the kernel and places its ELF at `/boot/task.elf` in the GPT disk image.
The disk's `/boot/start.cfg` selects that file. It contains one absolute
ASCII 8.3 path of up to 255 bytes, optionally terminated by LF or CRLF.
`native_kernel_read_disk_program` resolves the path and copies the file
into a caller-owned buffer. The kernel closes the device and passes the
bytes to the [native user program loader](native_kernel_processes.md).
The valid program runs in ring 3, makes a system call, exits with status
42 and releases its process pages. The tests also reject multiple paths,
a missing program, and an invalid ELF that would otherwise fit the buffer.

The example uses a static x86-64 ELF with two segments and an 8 KiB image
limit. The program reads initialized static data, checks zero-filled storage
and writes to both before exit. The file spans multiple FAT clusters.

The example exposes serial console write as user call 2 and nonblocking
read as call 3. Each argument points to two little-endian `u32` values in
user memory, the buffer address and its length. The accepted range is 1 to
96 bytes within a single mapped page. Write returns the bytes sent or
`-1` on error. Read returns the bytes received, zero when the UART has no
bytes ready, or `-1` for an invalid request. Read destinations must be in
the writable data or stack page. The kernel checks the full requested
range before it consumes any serial input.

QEMU sends `ok` followed by LF after the user program prints its greeting.
The program reads and echoes the input, then exits with status 42. The test
also rejects oversized requests, ranges crossing a page boundary, addresses
in the guard page, and read destinations in the executable page.

## Read files

- Call `native_fat16_mount_mbr` with an open VirtIO handle and a zero-based
  primary partition slot. It accepts FAT16 MBR types `0x04`, `0x06` and
  `0x0E`. An empty slot or a different type returns `NATIVE_FAT_NOT_FOUND`.
  The runtime validates the partition table and bounds the FAT16 mount to
  the selected partition.
- Call `native_fat16_mount_logical` with an open VirtIO handle, the
  zero-based slot of an MBR extended partition and the zero-based index
  of an EBR in its chain. Non-FAT16 entries count toward the index.
  A missing index or a non-FAT16 entry returns `NATIVE_FAT_NOT_FOUND`.
  The runtime supports extended types `0x05`, `0x0F` and `0x85`, and
  validates the full chain before mounting. This profile accepts up to
  128 EBRs in ascending sector order, with disjoint EBR and data extents
  contained inside the extended partition.
- Call `native_fat16_mount_gpt` with an open VirtIO handle and the zero-based
  GPT entry index. It accepts EFI System and Microsoft Basic Data entries
  and verifies the actual FAT16 format within the selected extent. The
  supported layout is GPT revision 1.0 with 512-byte sectors, a protective
  MBR and 128 entries of 128 bytes each. The mount verifies header and
  entry-array CRCs, the usable range and partition overlaps. If the primary
  copy is corrupt or unreadable, it validates the backup starting at the last
  disk sector. A valid primary table remains authoritative for empty slots
  and unsupported partition types. Recovery leaves the disk unchanged.
- Call `native_fat16_mount` with an open VirtIO handle and the volume's
  starting LBA and sector span. The runtime checks the BPB and the
  reserved entries in each FAT before accepting the mount.
- Use `native_fat16_directory` with cluster zero for the root. Pass the
  starting cluster of a directory entry to open a subdirectory.
  `native_fat16_next` returns metadata and writes the 11-byte short name
  into the caller's buffer. Deleted entries, volume labels, long-name
  records and dot entries are skipped.
- Use `native_fat16_lookup` to find a directory entry by the exact,
  space-padded 8.3 name stored on disk.
- Use `native_fat16_lookup_path` for paths such as `/boot/config/dev_v1.ini`.
  Paths start at the root, can begin with one slash and use ASCII 8.3
  components. The runtime folds lowercase ASCII to uppercase and resolves
  each directory in order. The final entry can be a file or directory.
  The resolver accepts up to 255 bytes and rejects empty components, trailing
  slashes and dot segments. A missing entry or descent through a regular file
  returns `NATIVE_FAT_NOT_FOUND`.
- Pass a file entry to
  `native_fat16_read` with a byte offset, buffer and length inside the file.
  The runtime checks the allocation chain before copying any file data.
  An I/O failure during the data copy can leave an already-read prefix in
  the output.

Keep the volume unchanged while its entries and cursors are in use. This
profile uses 512-byte sectors, 1 to 64 sectors per cluster and one or two
FATs. With two FATs, traversed entries must agree. The driver allocates
no filesystem heap storage. FAT12, FAT32,
Unicode long names and filesystem mutation remain outside this profile.
The on-disk format follows the
[Microsoft FAT specification](https://www.pcjs.org/documents/papers/microsoft/MS_FAT_OVERVIEW_103-2000-12-06.pdf).
The GPT layout follows the [UEFI specification](https://uefi.org/specs/UEFI/2.9_A/05_GUID_Partition_Table_Format.html).
