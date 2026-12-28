"""Whole native source-list builds, independent compilation and artifact safety."""
import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path
import test_sotlas_native_library_targets as previous


class NativeModuleBuildTests(unittest.TestCase):
    setUpClass = classmethod(previous.NativeLibraryTargetsTests.setUpClass.__func__)
    tearDownClass = classmethod(previous.NativeLibraryTargetsTests.tearDownClass.__func__)
    run_tool = classmethod(previous.NativeLibraryTargetsTests.run_tool.__func__)
    native = previous.NativeLibraryTargetsTests.native
    object = previous.NativeLibraryTargetsTests.object
    archive = previous.NativeLibraryTargetsTests.archive
    image = previous.NativeLibraryTargetsTests.image
    verify_image = previous.NativeLibraryTargetsTests.verify_image

    def source(self, name, body):
        path = self.directory / (name + '.sotlas')
        path.write_text('module app;\n' + body, encoding='utf-8')
        return path

    def manifest(self, name, entries):
        path = self.directory / (name + '.list')
        path.write_bytes(('# modules\r\n\r\n' + '\r\n'.join(
            ' \t' + str(entry) + '\t ' for entry in entries) + '\r\n').encode('utf-8'))
        return path

    def output(self, target):
        if target == 'elf':
            return self.directory / (self._testMethodName + '.elf')
        return self.image(target)

    def build(self, target, sources, libraries=None, expected=0):
        args = ['--build-' + target + '-modules', self.output(target), 'main_entry', sources]
        if libraries is not None:
            args.append(libraries)
        return self.native(*args, expected=expected)

    def verify(self, target):
        if target != 'elf':
            self.verify_image(target)
        else:
            self.assertEqual(self.output(target).read_bytes()[:5], b'\x7fELF\x02')
            if sys.platform.startswith('linux'):
                self.run_tool([str(self.output(target))], expected=42,
                              env={'PATH': str(self.directory / 'no-host-tools')})

    def test_example_sources_build_three_formats_without_intermediate_files(self):
        example = Path(__file__).resolve().parents[1] / 'examples/separate_modules'
        root = example.parents[1]
        entries = [root / line for line in (example / 'modules.list').read_text(encoding='utf-8').splitlines()
                   if line and not line.startswith('#')]
        manifest = self.manifest('all example modules', entries)
        for target in ('elf', 'pe', 'macho'):
            before = set(self.directory.iterdir())
            self.build(target, manifest)
            self.verify(target)
            self.assertEqual(set(self.directory.iterdir()) - before, {self.output(target)})

    def test_source_library_and_application_build_use_the_same_pipeline(self):
        example = Path(__file__).resolve().parents[1] / 'examples/separate_modules'
        providers = self.manifest('provider sources', [example / 'left.sotlas', example / 'right.sotlas'])
        app = self.manifest('app source', [example / 'app.sotlas'])
        library = self.directory / 'source built library.a'
        before = set(self.directory.iterdir())
        self.native('--build-library', library, providers)
        self.assertEqual(set(self.directory.iterdir()) - before, {library})
        libraries = self.manifest('dependent libraries', [library])
        for target in ('elf', 'pe', 'macho'):
            self.build(target, app, libraries)
            self.verify(target)

    def test_archive_bytes_equal_individual_compilation(self):
        first = self.source('archive source one', 'pub fn left()->u32{return 20;}')
        second = self.source('archive source two', 'pub fn right()->u32{return 22;}')
        manifest = self.manifest('archive sources', [first, second])
        library = self.directory / 'direct source archive.a'
        self.native('--build-library', library, manifest)
        objects = []
        for source in (first, second):
            obj = source.with_suffix('.o')
            self.native(source, obj, '--object')
            objects.append(obj)
        reference = self.archive('reference archive', *objects)
        self.assertEqual(library.read_bytes(), reference.read_bytes())
        self.native('--build-library', library, manifest)
        self.assertEqual(library.read_bytes(), reference.read_bytes())

    def test_units_do_not_inherit_another_modules_symbols(self):
        provider = self.source('independent provider', 'pub fn number()->u32{return 42;}')
        caller = self.source('independent caller', 'pub fn main_entry()->u32{return number();}')
        manifest = self.manifest('independent units', [provider, caller])
        self.output('pe').write_bytes(b'previous image')
        result = self.build('pe', manifest, expected=6)
        self.assertIn(str(caller).encode(), result.stderr)
        self.assertIn(b':2:', result.stderr)
        self.assertEqual(self.output('pe').read_bytes(), b'previous image')

    def test_separate_modules_transfer_and_drop_pointer_backed_boxes(self):
        runtime = (Path(__file__).resolve().parents[1] / "runtime/native/owned_heap.sotlas")
        provider = self.directory / "box provider.sotlas"
        provider.write_text(runtime.read_text(encoding="utf-8") + '''
@box_abi pub fn make_box()->sole NativeHeapBox {
    let words:sole NativeHeapWords=native_heap_words_open(4);
    native_heap_words_write(words,3,42);
    let packed:sole NativeHeapBox=heap_pack(words,native_heap_words_close);
    return packed;
}
@box_abi pub fn read_box(box:sole NativeHeapBox)->u32 {
    using native_heap_words_close let words:sole NativeHeapWords=heap_unpack(box);
    match native_heap_words_read(words,3) {
        NativeHeapWordRead::Value(x) => { return x as u32; },
        NativeHeapWordRead::Invalid => { return 1; },
    }
}
struct Batch { pub first:sole NativeHeapWords; pub second:sole NativeHeapWords; }
@box_abi pub fn make_batch()->sole NativeHeapBox {
    let first:sole NativeHeapWords=native_heap_words_open(128);
    let second:sole NativeHeapWords=native_heap_words_open(128);
    let packed:sole NativeHeapBox=heap_pack(Batch{first:first,second:second},close);
    return packed;
}
''', encoding="utf-8")
        header = 'struct NativeHeapBox { address:usize; cleanup:usize; }\n'
        relay = self.source("box relay", header + '''
@box_abi pub fn relay_box(box:sole NativeHeapBox)->sole NativeHeapBox {
    let moved:sole NativeHeapBox=box;
    return moved;
}
@box_abi pub fn consume_box(box:sole NativeHeapBox)->void {}
''')
        app = self.source("box app", header + '''
@box_abi fn make_box()->sole NativeHeapBox;
@box_abi fn make_batch()->sole NativeHeapBox;
@box_abi fn read_box(box:sole NativeHeapBox)->u32;
@box_abi fn relay_box(box:sole NativeHeapBox)->sole NativeHeapBox;
@box_abi fn consume_box(box:sole NativeHeapBox)->void;
pub fn main_entry()->u32 {
    let mut i:u32=0;
    while i<96 {
        let words:sole NativeHeapBox=make_box();
        let roundtrip:sole NativeHeapBox=relay_box(words);
        if read_box(roundtrip)!=42 { return 1; }
        let nested:sole NativeHeapBox=make_batch();
        consume_box(nested);
        let local:sole NativeHeapBox=relay_box(make_batch());
        i=i+1;
    }
    return 42;
}
''')
        modules = self.manifest("owned box modules", [provider, relay, app])
        for target in ("elf", "pe", "macho"):
            with self.subTest(target=target):
                self.build(target, modules)
                self.verify(target)
        previous_image = self.output("elf").read_bytes()
        relay_source = relay.read_text(encoding="utf-8")
        relay.write_text(relay_source.replace("@box_abi pub fn relay_box", "pub fn relay_box"), encoding="utf-8")
        self.build("elf", modules, expected=9)
        self.assertEqual(self.output("elf").read_bytes(), previous_image)

    def test_separate_modules_open_owned_pointer_boxes_by_exact_type(self):
        runtime = Path(__file__).resolve().parents[1] / "runtime/native/owned_heap.sotlas"
        producer = self.directory / "typed box producer.sotlas"
        producer.write_text(runtime.read_text(encoding="utf-8") + '''
struct Payload { pub data:sole NativeOwnedBytes; pub marker:u32; }

@box_abi pub fn make_bytes()->sole NativeHeapBox {
    let data:sole NativeOwnedBytes=native_owned_bytes_open(32);
    native_owned_bytes_set(data,7,42);
    let result:sole NativeHeapBox=heap_pack(data,native_owned_bytes_close);
    return result;
}
@box_abi pub fn make_payload()->sole NativeHeapBox {
    let data:sole NativeOwnedBytes=native_owned_bytes_open(16);
    let result:sole NativeHeapBox=heap_pack(Payload{data:data,marker:42},close);
    return result;
}
''', encoding="utf-8")
        consumer = self.directory / "typed box consumer.sotlas"
        source = '''
module sotlas :: runtime :: owned_heap;
struct NativeHeapBox { address:usize; cleanup:usize; }
struct NativeOwnedBytes { base:*mut  u8; length:usize; }
struct Payload { pub data:sole NativeOwnedBytes; pub marker:u32; }

@box_abi fn make_bytes()->sole NativeHeapBox;
@box_abi fn make_payload()->sole NativeHeapBox;
@box_abi fn native_owned_bytes_close(owner:sole NativeOwnedBytes)->void;
@box_abi fn native_owned_bytes_get(owner:direct NativeOwnedBytes,index:usize)->u8;

pub fn main_entry()->u32 {
    let mut index:u32=0;
    while index<96 {
        let first:sole NativeHeapBox=make_bytes();
        using native_owned_bytes_close let data:sole NativeOwnedBytes=heap_unpack(first);
        if native_owned_bytes_get(data,7)!=42 { return 1; }
        let second:sole NativeHeapBox=make_payload();
        using .close let payload:sole Payload=heap_unpack(second);
        if payload.marker!=42 { return 2; }
        index=index+1;
    }
    return 42;
}
'''
        consumer.write_text(source, encoding="utf-8")
        modules = self.manifest("typed box modules", [producer, consumer])
        for target in ("elf", "pe", "macho"):
            with self.subTest(target=target):
                self.build(target, modules)
                self.verify(target)

        if sys.platform.startswith("linux"):
            for altered in (
                source.replace("marker:u32", "marker:i32"),
                source.replace("module sotlas :: runtime :: owned_heap;", "module unrelated;"),
            ):
                consumer.write_text(altered, encoding="utf-8")
                self.build("elf", modules)
                result = subprocess.run([str(self.output("elf"))], check=False,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual(result.returncode, -signal.SIGILL, result.stderr)

    def test_enum_box_identity_includes_discriminants_and_payload_layout(self):
        runtime = Path(__file__).resolve().parents[1] / "runtime/native/owned_heap.sotlas"
        declaration = '''
struct Detail { pub value:u32; }
enum Reply { Empty=4, Ready(Detail)=9, Failed([u8; 2])=11 }
'''
        provider = self.directory / "enum provider.sotlas"
        provider.write_text(runtime.read_text(encoding="utf-8") + declaration + '''
fn close_reply(value:sole Reply)->void {}
@box_abi pub fn prepare_reply()->sole NativeHeapBox {
    let result:sole Reply=Reply::Ready(Detail{value:42});
    let packed:sole NativeHeapBox=heap_pack(result,close_reply);
    return packed;
}
@box_abi pub fn prepare_raw()->sole *mut u8 {
    let raw:sole *mut u8=native_owned_record_allocate(1);
    if raw!=null { unsafe { *raw=42; } }
    return raw;
}
@box_abi pub fn read_raw(raw:direct *mut u8)->u8 {
    if raw==null { return 0; }
    return unsafe{*raw};
}
@box_abi pub fn consume_raw(raw:sole *mut u8)->void {}
''', encoding="utf-8")
        consumer = self.directory / "enum consumer.sotlas"
        source = '''
module sotlas::runtime::owned_heap;
struct NativeHeapBox { address:usize; cleanup:usize; }
''' + declaration + '''
@box_abi fn prepare_reply()->sole NativeHeapBox;
@box_abi fn prepare_raw()->sole *mut u8;
@box_abi fn read_raw(raw:direct *mut u8)->u8;
@box_abi fn consume_raw(raw:sole *mut u8)->void;
@box_abi fn native_owned_raw_release(owner:sole *mut u8)->void;
pub fn main_entry()->u32 {
    let mut iteration:u32=0;
    while iteration<96 {
        let raw:sole *mut u8=prepare_raw();
        if read_raw(raw)!=42 { return 3; }
        if iteration%2==0 { consume_raw(raw); }
        iteration=iteration+1;
    }
    let packed:sole NativeHeapBox=prepare_reply();
    let result:sole Reply=heap_unpack(packed);
    match result {
        Reply::Empty => { return 1; },
        Reply::Ready(detail) => { return detail.value as u32; },
        Reply::Failed(bytes) => { return 2; },
    }
}
'''
        consumer.write_text(source, encoding="utf-8")
        modules = self.manifest("enum box modules", [provider, consumer])
        for target in ("elf", "pe", "macho"):
            with self.subTest(target=target):
                self.build(target, modules)
                self.verify(target)
        if sys.platform.startswith("linux"):
            for altered in (
                source.replace("Ready(Detail)=9", "Ready(Detail)=10"),
                source.replace("pub value:u32", "pub value:i32"),
            ):
                consumer.write_text(altered, encoding="utf-8")
                self.build("elf", modules)
                result = subprocess.run([str(self.output("elf"))], check=False, capture_output=True)
                self.assertEqual(result.returncode, -signal.SIGILL, result.stderr)

    def test_separate_modules_close_active_enum_resources(self):
        runtime = Path(__file__).resolve().parents[1] / "runtime/native/owned_heap.sotlas"
        declaration = '''
enum Packet { Empty=1, Raw(sole *mut u64)=3, Bytes(sole NativeOwnedBytes)=5 }
'''
        provider = self.directory / "enum resource provider.sotlas"
        provider.write_text(runtime.read_text(encoding="utf-8") + declaration + '''
@box_abi pub fn make_packet(wide:bool)->sole NativeHeapBox {
    if wide {
        let value:sole *mut u64=unsafe{native_owned_record_allocate(8) as *mut u64};
        let box:sole NativeHeapBox=heap_pack(Packet::Raw(value),close);
        return box;
    }
    let value:sole NativeOwnedBytes=native_owned_bytes_open(16);
    let box:sole NativeHeapBox=heap_pack(Packet::Bytes(value),close);
    return box;
}
@box_abi pub fn make_wide()->sole *mut u64 {
    let value:sole *mut u64=unsafe{native_owned_record_allocate(8) as *mut u64};
    if value!=null { unsafe{*value=4294967338;} }
    return value;
}
@box_abi pub fn read_wide(value:direct *mut u64)->u64 {
    if value==null { return 0; }
    return unsafe{*value};
}
''', encoding="utf-8")
        consumer = self.directory / "enum resource consumer.sotlas"
        source = '''
module sotlas::runtime::owned_heap;
struct NativeHeapBox { address:usize; cleanup:usize; }
struct NativeOwnedBytes { base:*mut u8; length:usize; }
''' + declaration + '''
@box_abi fn make_packet(wide:bool)->sole NativeHeapBox;
@box_abi fn make_wide()->sole *mut u64;
@box_abi fn read_wide(value:direct *mut u64)->u64;
@box_abi fn native_owned_raw_release(owner:sole *mut u8)->void;
@box_abi fn native_owned_bytes_close(owner:sole NativeOwnedBytes)->void;
pub fn main_entry()->u32 {
    let mut iteration:u32=0;
    while iteration<96 {
        let wide:sole *mut u64=make_wide();
        if read_wide(wide)!=4294967338 { return 1; }
        let box:sole NativeHeapBox=make_packet(iteration%2==0);
        using .close let packet:sole Packet=heap_unpack(box);
        match packet {
            Packet::Empty => { return 2; },
            Packet::Raw(_) => { if iteration%2==1 { return 3; } },
            Packet::Bytes(_) => { if iteration%2==0 { return 4; } },
        }
        iteration=iteration+1;
    }
    return 42;
}
'''
        consumer.write_text(source, encoding="utf-8")
        modules = self.manifest("enum resource modules", [provider, consumer])
        for target in ("elf", "pe", "macho"):
            with self.subTest(target=target):
                self.build(target, modules)
                self.verify(target)

    def test_raw_borrow_checks_transitive_effects_in_separately_compiled_provider(self):
        runtime = Path(__file__).resolve().parents[1] / "runtime/native/owned_heap.sotlas"
        provider = self.directory / "borrow effect provider.sotlas"
        body = '''
fn offset()->u64 { return 0; }
@box_abi pub fn new_raw()->sole *mut u8 {
    let raw:sole *mut u8=native_owned_record_allocate(1);
    if raw!=null { unsafe{*raw=42;} }
    return raw;
}
@box_abi pub fn read_raw(raw:direct *mut u8)->u64 {
    let value:u8=unsafe{*raw};
    let extra:u64=offset();
    return (value as u64)+extra;
}
'''
        provider.write_text(runtime.read_text(encoding="utf-8") + body, encoding="utf-8")
        caller = self.source("borrow effect caller", '''
@box_abi fn read_raw(raw:direct *mut u8)->u64;
@box_abi fn native_owned_raw_release(owner:sole *mut u8)->void;
@box_abi fn new_raw()->sole *mut u8;
fn forward(raw:direct *mut u8)->u64 { return read_raw(raw); }
pub fn main_entry()->u32 {
    let raw:sole *mut u8=new_raw();
    if raw==null { return 1; }
    let result:u64=forward(raw);
    return result as u32;
}
''')
        provider_object = self.directory / "borrow effect provider.o"
        self.native(provider, provider_object, "--object")
        self.assertTrue(b"__sotlas_slice_v3_1208_read_raw\0" in provider_object.read_bytes(),
                        "the object must carry the verified borrow ABI version")
        modules = self.manifest("borrow effect modules", [provider, caller])
        for target in ("elf", "pe", "macho"):
            with self.subTest(target=target):
                self.build(target, modules)
                self.verify(target)
        foreign_body = body.replace(
            "fn offset()->u64 { return 0; }",
            "@extern(C) fn opaque()->u64; fn offset()->u64 { return opaque(); }",
        )
        provider.write_text(runtime.read_text(encoding="utf-8") + foreign_body, encoding="utf-8")
        result = self.native(provider, self.directory / "unchecked provider.o", "--object", expected=6)
        self.assertIn(b"borrow reaches unverified foreign effects", result.stderr)

    @unittest.skipUnless(os.name == "nt", "Windows foreign allocator execution")
    def test_native_windows_foreign_pages_release_on_scope_exit(self):
        runtime = Path(__file__).resolve().parents[1] / "runtime/native/foreign_heap_windows.sotlas"
        source = self.directory / "foreign owned pages.sotlas"
        body = '''
fn page(early:bool)->u32 {
    using native_foreign_page_release let address:sole *mut u8=native_foreign_page_allocate(4096);
    if address==null { return 1; }
    unsafe{*address=42;}
    let value:u8=unsafe{*address};
    if early { return value as u32; }
    return 42;
}
pub fn main_entry()->u32 {
    let mut i:u32=0;
    while i<96 {
        if page(i%2==0)!=42 { return 2; }
        i=i+1;
    }
    return 42;
}
'''
        source.write_text(runtime.read_text(encoding="utf-8") + body, encoding="utf-8")
        self.native(source, self.image("pe"), "--windows")
        self.verify("pe")
        source.write_text(runtime.read_text(encoding="utf-8") + body.replace(
            "using native_foreign_page_release let", "let"), encoding="utf-8")
        self.native(source, self.image("pe"), "--windows", expected=6)

    @unittest.skipUnless(os.name == "nt", "Windows foreign allocator execution")
    def test_native_windows_boxes_transfer_foreign_pages_and_keep_their_cleanup(self):
        runtime = Path(__file__).resolve().parents[1] / "runtime/native"
        foreign = (runtime / "foreign_heap_windows.sotlas").read_text(encoding="utf-8")
        heap = (runtime / "owned_heap.sotlas").read_text(encoding="utf-8").split("\n", 1)[1]
        source = self.directory / "foreign page boxes.sotlas"
        body = '''
fn make()->sole NativeHeapBox {
    let page:sole NativeForeignPage=native_foreign_owner_open(4096);
    let box:sole NativeHeapBox=heap_pack(page,native_foreign_owner_close);
    return box;
}
fn relay(box:sole NativeHeapBox)->sole NativeHeapBox { return box; }
fn consume(box:sole NativeHeapBox,open:bool)->u32 {
    if !open { return 42; }
    using native_foreign_owner_close let page:sole NativeForeignPage=heap_unpack(box);
    if !native_foreign_owner_ready(page) || native_foreign_owner_get(page,17)!=0 { return 1; }
    return 42;
}
pub fn main_entry()->u32 {
    let mut step:u32=0;
    while step<96 {
        let box:sole NativeHeapBox=relay(make());
        if consume(box,step%2==0)!=42 { return 2; }
        step=step+1;
    }
    return 42;
}
'''
        source.write_text(foreign + heap + body, encoding="utf-8")
        self.native(source, self.image("pe"), "--windows")
        self.verify("pe")
        forged = body.replace("native_foreign_owner_open(4096)", "NativeForeignPage{base:null,length:0}")
        source.write_text(foreign + heap + forged, encoding="utf-8")
        self.native(source, self.image("pe"), "--windows", expected=6)

    def test_box_abi_rejects_incompatible_ownership_or_descriptor(self):
        malformed = self.source("box wrong layout", '''
struct NativeHeapBox { address:usize; }
@box_abi pub fn consume_box(box:sole NativeHeapBox)->void {}
''')
        self.build("elf", self.manifest("box wrong layout", [malformed]), expected=6)
        borrowed = self.source("box borrowed abi", '''
struct NativeHeapBox { address:usize; cleanup:usize; }
@box_abi pub fn consume_box(box:direct NativeHeapBox)->void {}
''')
        self.build("elf", self.manifest("box borrowed abi", [borrowed]), expected=6)

    def test_separate_modules_return_a_pair_of_exclusive_slices(self):
        layout = 'struct Pair { pub head:&mut [u32]; pub tail:&mut [u32]; pub tag:u32; }'
        provider = self.source('aggregate slice provider', layout
            + '@slice_abi pub fn split(data:&mut [u32],at:usize)->Pair {'
            'let pair:Pair=Pair{head:data[..at],tail:data[at..],tag:7}; return pair; }')
        caller = self.source('aggregate slice caller', layout
            + '@slice_abi fn split(data:&mut [u32],at:usize)->Pair;'
            'pub fn main_entry()->u32 { let mut data:[u32;2]=[7,8];'
            '{ let pair:Pair=split(data,1);'
            'if pair.tag!=7 { return 1; } pair.head[0]=20; pair.tail[0]=22; }'
            'return data[0]+data[1]; }')
        manifest = self.manifest('aggregate slice modules', [caller, provider])
        for target in ('elf', 'pe', 'macho'):
            with self.subTest(target=target):
                self.build(target, manifest)
                self.verify(target)

    def test_checked_alias_boundary_executes_for_separately_compiled_slices(self):
        provider = self.source('checked alias provider',
            '@slice_abi pub fn write(left:&mut [u32],right:&mut [u32])->void {'
            'left[0]=20;right[0]=22;}')
        for start in (1, 2):
            caller = self.source(f'checked alias caller {start}',
                '@slice_abi fn write(left:&mut [u32],right:&mut [u32])->void;'
                'fn apply(data:&mut [u32],end:usize,start:usize)->void {'
                'checked_slice_call(write(data[..end],data[start..]));}'
                'pub fn main_entry()->u32 { let mut data:[u32;3]=[0,0,0];'
                f'apply(data,2,{start});return data[0]+data[{start}];}}')
            manifest = self.manifest(f'checked alias modules {start}', [caller, provider])
            for target in ('elf', 'pe', 'macho'):
                with self.subTest(target=target, start=start):
                    self.build(target, manifest)
                    if start == 2:
                        self.verify(target)
                    elif target == 'elf' and sys.platform.startswith('linux'):
                        result = subprocess.run([str(self.output(target))], cwd=self.directory,
                                                capture_output=True, timeout=15)
                        self.assertEqual(result.returncode, -signal.SIGILL, result.stderr)

    def test_checked_alias_boundary_uses_record_stride_and_skips_scalar_parameters(self):
        layout = 'struct Item { pub stamp:u64; pub value:u32; }'
        signature = 'fn write(left:&mut [Item],number:u32,right:&mut [Item])->void'
        provider = self.source('record alias provider', layout
            + '@slice_abi pub ' + signature
            + ' { left[0]=Item{stamp:0,value:number};right[0]=Item{stamp:0,value:22}; }')
        for start in (1, 2):
            caller = self.source(f'record alias caller {start}', layout + '@slice_abi ' + signature + ';'
                'fn apply(data:&mut [Item],end:usize,start:usize)->void {'
                'checked_slice_call(write(data[..end],20,data[start..]));}'
                'pub fn main_entry()->u32 { let mut data:[Item;3]=[Item{stamp:0,value:0};3];'
                f'apply(data,2,{start});return data[0].value+data[{start}].value;}}')
            manifest = self.manifest(f'record alias modules {start}', [caller, provider])
            for target in ('elf', 'pe', 'macho'):
                with self.subTest(target=target, start=start):
                    self.build(target, manifest)
                    if start == 2:
                        self.verify(target)
                    elif target == 'elf' and sys.platform.startswith('linux'):
                        result = subprocess.run([str(self.output(target))], cwd=self.directory,
                                                capture_output=True, timeout=15)
                        self.assertEqual(result.returncode, -signal.SIGILL, result.stderr)

    def test_separate_modules_preserve_both_loan_kinds_in_a_mixed_result(self):
        layout = 'struct Packet { pub read:&[u32]; pub write:&mut [u32]; }'
        provider = self.source('mixed slice provider', layout
            + '@slice_abi pub fn capture(left:&[u32],right:&mut [u32])->Packet {'
            'let packet:Packet=Packet{read:left,write:right}; return packet; }')
        caller = self.source('mixed slice caller', layout
            + '@slice_abi fn capture(left:&[u32],right:&mut [u32])->Packet;'
            'pub fn main_entry()->u32 { let mut data:[u32;2]=[20,7];'
            '{ let packet:Packet=capture(data[..1],data[1..]);'
            'packet.write[0]=42-packet.read[0]; } return data[0]+data[1]; }')
        manifest = self.manifest('mixed slice modules', [caller, provider])
        for target in ('elf', 'pe', 'macho'):
            with self.subTest(target=target):
                self.build(target, manifest)
                self.verify(target)

    def test_separate_modules_reject_incompatible_slice_carrier_layout(self):
        caller = self.source('shared aggregate caller',
            'struct Report { pub view:&[u32]; pub code:u32; }'
            '@slice_abi fn report(data:&[u32])->Report;'
            'pub fn main_entry()->u32 { let data:[u32;1]=[42];'
            'let result:Report=report(data); return result.view[0]; }')
        for fields in ('pub view:&[u32]; pub code:u32;', 'pub code:u32; pub view:&[u32];'):
            with self.subTest(fields=fields):
                provider = self.source('shared aggregate provider',
                    'struct Report { ' + fields + ' }'
                    '@slice_abi pub fn report(data:&[u32])->Report {'
                    'let result:Report=Report{view:data,code:7}; return result; }')
                manifest = self.manifest('shared aggregate modules', [caller, provider])
                for target in ('elf', 'pe', 'macho'):
                    if fields.startswith('pub view'):
                        self.build(target, manifest)
                        self.verify(target)
                    else:
                        self.output(target).write_bytes(b'previous artifact')
                        self.build(target, manifest, expected=9)
                        self.assertEqual(self.output(target).read_bytes(), b'previous artifact')

    def test_separate_slice_contracts_preserve_mutable_return_origins(self):
        provider = self.source('slice provider',
            'struct ReadFrame { pub view:&[u32]; }'
            '@slice_abi pub fn tail(data:&mut [u32], spare:&mut [u32], pick:bool)->&mut [u32] {'
            'data[0]=7; return if pick { data[1..] } else { spare }; }'
            '@slice_abi pub fn read(data:&[u32])->u32 {'
            'let frame:ReadFrame=ReadFrame{view:data}; return frame.view[0]+frame.view[1]; }')
        caller = self.source('slice caller',
            '@slice_abi fn tail(data:&mut [u32], spare:&mut [u32], pick:bool)->&mut [u32];'
            '@slice_abi fn read(data:&[u32])->u32;'
            'pub fn main_entry()->u32 { let mut data:[u32;3]=[1,2,9];'
            'let mut spare:[u32;1]=[0];'
            '{ let result:&mut [u32]=tail(data,spare,true); result[0]=26; }'
            '{ let result:&mut [u32]=tail(data,spare,false); result[0]=1; }'
            'return data[0]+read(data[1..])+spare[0]-1; }')
        sources = self.manifest('typed slice units', [caller, provider])
        for target in ('elf', 'pe', 'macho'):
            with self.subTest(target=target):
                self.build(target, sources)
                self.verify(target)

    def test_separate_slice_contract_rejects_same_width_signature_mismatch(self):
        caller = self.source('slice caller signature',
            '@slice_abi fn read(v:&[u32])->u32;'
            'pub fn main_entry()->u32 { let a:[u32;1]=[42]; return read(a); }')
        cases = (
            '@slice_abi pub fn read(v:&[i32])->u32 { return v[0] as u32; }',
            '@slice_abi pub fn read(v:&mut [u32])->u32 { return v[0]; }',
            '@slice_abi pub fn read(v:&[u32])->i32 { return v[0] as i32; }',
        )
        for case in cases:
            with self.subTest(provider=case):
                provider = self.source('slice provider signature', case)
                sources = self.manifest('incompatible slice units', [caller, provider])
                for target in ('elf', 'pe', 'macho'):
                    artifact = self.output(target)
                    artifact.write_bytes(b'previous image')
                    self.build(target, sources, expected=9)
                    self.assertEqual(artifact.read_bytes(), b'previous image')

    def test_separate_mutable_result_keeps_caller_root_exclusive(self):
        caller = self.source('slice caller with overlapping write',
            '@slice_abi fn tail(data:&mut [u32])->&mut [u32];'
            'pub fn main_entry()->u32 { let mut data:[u32;2]=[1,2];'
            'let result:&mut [u32]=tail(data); data[0]=9; return result[0]; }')
        sources = self.manifest('invalid caller unit', [caller])
        self.build('pe', sources, expected=6)

    def test_separate_record_slices_use_the_same_layout_and_write_through(self):
        record = ('struct Header { pub tag:u8; pub value:u32; }'
                  'struct Item { pub header:Header; pub count:u64; }')
        provider = self.source('record provider', record
            + '@slice_abi pub fn tail(items:&mut [Item])->&mut [Item] {'
            'items[0]=Item{header:Header{tag:1,value:7},count:1}; return items[1..]; }'
            '@slice_abi pub fn read(items:&[Item])->u32 {'
            'return items[0].header.value+items[1].header.value; }')
        caller = self.source('record caller', record
            + '@slice_abi fn tail(items:&mut [Item])->&mut [Item];'
            '@slice_abi fn read(items:&[Item])->u32;'
            'pub fn main_entry()->u32 { let mut items:[Item;2]=['
            'Item{header:Header{tag:2,value:10},count:1},'
            'Item{header:Header{tag:3,value:20},count:2}];'
            '{ let rest:&mut [Item]=tail(items);'
            'rest[0]=Item{header:Header{tag:4,value:35},count:2}; }'
            'return read(items); }')
        manifest = self.manifest('record slice units', [caller, provider])
        for target in ('elf', 'pe', 'macho'):
            with self.subTest(target=target):
                self.build(target, manifest)
                self.verify(target)

    def test_separate_record_slices_reject_incompatible_layout_before_execution(self):
        caller = self.source('record layout caller',
            'struct Header { pub tag:u8; pub value:u32; }'
            'struct Item { pub header:Header; pub count:u64; }'
            '@slice_abi fn read(items:&[Item])->u32;'
            'pub fn main_entry()->u32 { let items:[Item;1]=['
            'Item{header:Header{tag:1,value:42},count:0}]; return read(items); }')
        for fields in ('pub value:u32; pub tag:u8;', 'pub tag:u8; pub value:i32;',
                       'pub kind:u8; pub value:u32;'):
            with self.subTest(fields=fields):
                provider = self.source('record layout provider',
                    'struct Header { ' + fields + ' }'
                    'struct Item { pub header:Header; pub count:u64; }'
                    '@slice_abi pub fn read(items:&[Item])->u32 {'
                    'return items[0].header.value as u32; }')
                manifest = self.manifest('record layout mismatch', [caller, provider])
                for target in ('elf', 'pe', 'macho'):
                    artifact = self.output(target)
                    artifact.write_bytes(b'previous image')
                    self.build(target, manifest, expected=9)
                    self.assertEqual(artifact.read_bytes(), b'previous image')

    def test_slice_boundary_refuses_foreign_and_unchecked_pointer_signatures(self):
        cases = (
            ('@extern(C) @slice_abi fn read(v:&[u32])->u32;', 5),
            ('@extern(C) fn read(v:&[u32])->u32;', 6),
            ('@slice_abi fn read(v:&[u32], p:*const u32)->u32;', 6),
        )
        for signature, expected in cases:
            with self.subTest(signature=signature):
                source = self.source('invalid slice signature', signature
                                     + 'pub fn main_entry()->u32 { return 42; }')
                manifest = self.manifest('invalid signature unit', [source])
                self.build('pe', manifest, expected=expected)

    def test_slice_boundary_refuses_transitive_unverified_foreign_effects(self):
        provider = self.source('slice provider with unknown effect',
            '@extern(C) fn external_probe()->u32;'
            'fn relay()->u32 { return external_probe(); }'
            '@slice_abi pub fn inspect(view:&[u32])->u32 { return view[0]+relay(); }'
            'pub fn main_entry()->u32 { return 42; }')
        manifest = self.manifest('unchecked imported effect', [provider])
        for target in ('elf', 'pe', 'macho'):
            with self.subTest(target=target):
                output = self.output(target)
                output.write_bytes(b'previous image')
                self.build(target, manifest, expected=6)
                self.assertEqual(output.read_bytes(), b'previous image')

    def test_duplicate_public_symbols_are_not_silently_concatenated(self):
        first = self.source('duplicate unit one', 'pub fn main_entry()->u32{return 42;}')
        second = self.source('duplicate unit two', 'pub fn main_entry()->u32{return 1;}')
        manifest = self.manifest('duplicate sources', [first, second])
        for target in ('elf', 'pe', 'macho'):
            self.build(target, manifest, expected=9)
            self.assertFalse(self.output(target).exists())

    def test_late_source_failure_preserves_library_and_has_original_location(self):
        first = self.source('good source', 'pub fn good()->u32{return 42;}')
        second = self.source('bad source', 'pub fn bad()->u32{return absent();}')
        manifest = self.manifest('late failure', [first, second])
        library = self.directory / 'preserved source archive.a'
        library.write_bytes(b'keep library')
        before = set(self.directory.iterdir())
        result = self.native('--build-library', library, manifest, expected=6)
        self.assertIn(str(second).encode(), result.stderr)
        self.assertEqual(library.read_bytes(), b'keep library')
        self.assertEqual(set(self.directory.iterdir()), before)

    def test_late_parse_error_preserves_executable(self):
        first = self.source('good entry', 'pub fn main_entry()->u32{return 42;}')
        second = self.source('syntax error', 'pub fn broken( {')
        manifest = self.manifest('syntax failure', [first, second])
        self.output('pe').write_bytes(b'keep executable')
        result = self.build('pe', manifest, expected=5)
        self.assertIn(str(second).encode(), result.stderr)
        self.assertEqual(self.output('pe').read_bytes(), b'keep executable')

    def test_module_data_and_types_reset_between_units(self):
        first = self.source('isolated state one', 'struct Local{pub value:u32;}'
            'static mut counter:u32=20;'
            'pub fn left()->u32{let v:Local=Local{value:2};return unsafe{counter}+v.value;}')
        second = self.source('isolated state two', 'struct Local{pub x:u64;pub y:u64;}'
            'pub fn right()->u32{let v:Local=Local{x:8,y:12};return (v.x+v.y) as u32;}')
        app = self.source('state application', '@extern(C) fn left()->u32;'
            '@extern(C) fn right()->u32;pub fn main_entry()->u32{return unsafe{left()+right()};}')
        manifest = self.manifest('isolated source state', [first, second, app])
        for target in ('elf', 'pe', 'macho'):
            self.build(target, manifest)
            self.verify(target)

    def test_unresolved_library_dependency_can_be_packaged_then_resolved(self):
        left = self.source('source dependency left', '@extern(C) fn tail()->u32;'
                           'pub fn number()->u32{return unsafe{tail()};}')
        right = self.source('source dependency right', 'pub fn tail()->u32{return 42;}')
        libraries = []
        for name, source in (('left', left), ('right', right)):
            path = self.directory / (name + '.a')
            self.native('--build-library', path, self.manifest(name + ' source list', [source]))
            libraries.append(path)
        app = self.source('source dependent app', '@extern(C) fn number()->u32;'
                          'pub fn main_entry()->u32{return unsafe{number()};}')
        source_list = self.manifest('dependent app', [app])
        library_list = self.manifest('dependency lists', list(reversed(libraries)))
        for target in ('elf', 'pe', 'macho'):
            self.build(target, source_list, library_list)
            self.verify(target)

    def test_invalid_library_list_preserves_executable(self):
        app = self.source('valid source entry', 'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('entry sources', [app])
        bad = self.directory / 'bad library.a'
        bad.write_bytes(b'not an archive')
        libraries = self.manifest('bad library list', [bad])
        self.output('pe').write_bytes(b'keep image')
        self.build('pe', sources, libraries, expected=8)
        self.assertEqual(self.output('pe').read_bytes(), b'keep image')

    def test_invalid_and_missing_manifests_or_sources_preserve_output(self):
        source = self.source('manifest test entry', 'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('malformed source manifest', [source])
        library = self.directory / 'keep manifest failure.a'
        library.write_bytes(b'old library')
        for data, status in ((b'# no entries\n', 1), (b'bad\0source', 1),
                             (b'x' * 65536, 3), ((str(source) + '\n').encode() * 17, 1)):
            sources.write_bytes(data)
            self.native('--build-library', library, sources, expected=status)
            self.assertEqual(library.read_bytes(), b'old library')
        sources = self.manifest('missing source', [self.directory / 'absent.sotlas'])
        self.native('--build-library', library, sources, expected=2)
        self.native('--build-library', library, self.directory / 'absent.list', expected=2)
        self.assertEqual(library.read_bytes(), b'old library')

    def test_sixteen_sources_and_target_selected_limits(self):
        paths = [self.source('source limit ' + str(i), 'pub fn helper_' + str(i) + '()->u32{return 1;}')
                 for i in range(15)]
        app = self.source('source limit entry', 'pub fn main_entry()->u32{return 42;}')
        all_sources = self.manifest('sixteen sources', [app, *paths])
        self.build('elf', all_sources)
        self.verify('elf')
        self.build('macho', all_sources)
        self.verify('macho')
        self.build('pe', all_sources, expected=9)
        fifteen = self.manifest('fifteen sources', [app, *paths[:14]])
        self.build('pe', fifteen)
        self.verify('pe')

    def test_duplicate_source_paths_fail_before_writing_any_artifact(self):
        source = self.source('repeat module source', 'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('repeated source roots', [source, source])
        library = self.directory / 'preserved repeated input.a'
        library.write_bytes(b'preserve original library')
        self.native('--build-library', library, manifest, expected=1)
        self.assertEqual(library.read_bytes(), b'preserve original library')
        for target in ('elf', 'pe', 'macho'):
            self.build(target, manifest, expected=1)
            self.assertFalse(self.output(target).exists())

    def test_duplicate_library_paths_fail_without_changing_executable(self):
        source = self.source('duplicate library entry', 'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('library duplicates source list', [source])
        library = self.directory / 'same library twice.a'
        library.write_bytes(b'not a valid archive')
        libraries = self.manifest('library duplicates', [library, library])
        for target in ('elf', 'pe', 'macho'):
            self.output(target).write_bytes(b'previous executable')
            self.build(target, sources, libraries, expected=1)
            self.assertEqual(self.output(target).read_bytes(), b'previous executable')

    def test_native_module_destination_cannot_overwrite_source_or_manifest(self):
        source = self.source('protected input source', 'pub fn main_entry()->u32{return 42;}')
        original_source = source.read_bytes()
        sources = self.manifest('protected source manifest', [source])
        original_manifest = sources.read_bytes()
        self.native('--build-library', source, sources, expected=1)
        self.assertEqual(source.read_bytes(), original_source)
        self.native('--build-library', sources, sources, expected=1)
        self.assertEqual(sources.read_bytes(), original_manifest)
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules',
                        source, 'main_entry', sources, expected=1)
            self.assertEqual(source.read_bytes(), original_source)
            self.native('--build-' + target + '-modules',
                        sources, 'main_entry', sources, expected=1)
            self.assertEqual(sources.read_bytes(), original_manifest)

    def test_native_module_destination_cannot_overwrite_library_inputs(self):
        source = self.source('protected library source', 'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('protected library app sources', [source])
        library = self.directory / 'protected input library.a'
        library.write_bytes(b'original bytes')
        libraries = self.manifest('protected library manifest', [library])
        original_list = libraries.read_bytes()
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules',
                        library, 'main_entry', sources, libraries, expected=1)
            self.assertEqual(library.read_bytes(), b'original bytes')
            self.native('--build-' + target + '-modules',
                        libraries, 'main_entry', sources, libraries, expected=1)
            self.assertEqual(libraries.read_bytes(), original_list)

    def test_dot_and_repeated_separator_source_aliases_are_rejected(self):
        source = self.source('alias source', 'pub fn main_entry()->u32{return 42;}')
        alias = str(source.parent) + os.sep + '.' + os.sep + source.name
        self.assertEqual(Path(alias).read_bytes(), source.read_bytes())
        manifest = self.manifest('alias source entries', [source, alias])
        original = self.directory / 'protected alias archive.a'
        original.write_bytes(b'preserve source output')
        self.native('--build-library', original, manifest, expected=1)
        self.assertEqual(original.read_bytes(), b'preserve source output')
        for target in ('elf', 'pe', 'macho'):
            self.build(target, manifest, expected=1)
            self.assertFalse(self.output(target).exists())

    def test_parent_component_aliases_and_output_collisions(self):
        source = self.source('parent alias', 'pub fn main_entry()->u32{return 42;}')
        sibling = source.parent / 'existing alias folder'
        sibling.mkdir(exist_ok=True)
        alias = str(sibling) + os.sep + '..' + os.sep + source.name
        self.assertEqual(Path(alias).read_bytes(), source.read_bytes())
        sources = self.manifest('parent alias sources', [source])
        original_source = source.read_bytes()
        self.native('--build-library', alias, sources, expected=1)
        self.assertEqual(source.read_bytes(), original_source)
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules',
                        alias, 'main_entry', sources, expected=1)
            self.assertEqual(source.read_bytes(), original_source)
        duplicates = self.manifest('parent alias duplicates', [source, alias])
        self.native('--build-library', self.directory / 'no alias archive.a',
                    duplicates, expected=1)

    def test_manifest_and_library_lexical_alias_collisions(self):
        source = self.source('manifest alias application', 'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('source manifest aliases', [source])
        source_list_alias = str(sources.parent) + os.sep + '.' + os.sep + sources.name
        before = sources.read_bytes()
        self.native('--build-library', source_list_alias, sources, expected=1)
        self.assertEqual(sources.read_bytes(), before)
        library = self.directory / 'alias protected input.a'
        library.write_bytes(b'not a valid archive')
        library_alias = str(library.parent) + os.sep + '.' + os.sep + library.name
        lists = self.manifest('aliases for archives', [library, library_alias])
        for target in ('elf', 'pe', 'macho'):
            self.build(target, sources, lists, expected=1)
            self.assertFalse(self.output(target).exists())
            self.native('--build-' + target + '-modules',
                        library_alias, 'main_entry', sources,
                        self.manifest('one archive for alias', [library]),
                        expected=1)
            self.assertEqual(library.read_bytes(), b'not a valid archive')

    @unittest.skipUnless(os.name == 'nt', 'Windows ASCII case and separator profile')
    def test_windows_ascii_case_and_separator_alias(self):
        source = self.source('Windows Alias', 'pub fn main_entry()->u32{return 42;}')
        alias = str(source).upper().replace('\\', '/')
        manifest = self.manifest('Windows source case aliases', [source, alias])
        self.native('--build-library', self.directory / 'no windows alias.a',
                    manifest, expected=1)

    def test_strict_native_module_build_creates_once_and_preserves_output(self):
        source = self.source('strict entry', 'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('strict source list', [source])
        archive = self.directory / 'strict source library.a'
        self.native('--build-library-new', archive, sources)
        first_archive = archive.read_bytes()
        self.assertGreater(len(first_archive), 0)
        self.native('--build-library-new', archive, sources, expected=10)
        self.assertEqual(archive.read_bytes(), first_archive)
        for target in ('elf', 'pe', 'macho'):
            destination = self.output(target)
            self.native('--build-' + target + '-modules-new',
                        destination, 'main_entry', sources)
            self.verify(target)
            first_image = destination.read_bytes()
            self.native('--build-' + target + '-modules-new',
                        destination, 'main_entry', sources, expected=10)
            self.assertEqual(destination.read_bytes(), first_image)

    def test_strict_native_module_build_does_not_truncate_hardlinks(self):
        source = self.source('strict hardlink source', 'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('strict hardlink manifest', [source])
        alias = self.directory / 'different-name-hardlink.bin'
        try:
            os.link(source, alias)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('OS/filesystem cannot create hard links: ' + str(exc))
        initial = source.read_bytes()
        self.assertNotEqual(str(source), str(alias))
        self.native('--build-library-new', alias, manifest, expected=10)
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules-new', alias,
                        'main_entry', manifest, expected=10)
            self.assertEqual(source.read_bytes(), initial)
            self.assertEqual(alias.read_bytes(), initial)

    def test_strict_native_module_build_does_not_follow_symlink_output(self):
        source = self.source('strict symlink source', 'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('strict symlink manifest', [source])
        alias = self.directory / 'different-name-symlink.bin'
        try:
            alias.symlink_to(source)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('OS/filesystem cannot create symbolic links: ' + str(exc))
        original = source.read_bytes()
        self.native('--build-library-new', alias, manifest, expected=10)
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules-new', alias,
                        'main_entry', manifest, expected=10)
            self.assertEqual(source.read_bytes(), original)
            self.assertTrue(alias.is_symlink())

    @unittest.skipIf(os.name == 'nt', 'POSIX dangling symlink filesystem contract')
    def test_strict_native_module_build_rejects_dangling_symlink(self):
        source = self.source('strict dangling entry', 'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('strict dangling manifest', [source])
        alias = self.directory / 'dangling output link'
        alias.symlink_to(self.directory / 'nonexistent original')
        self.native('--build-library-new', alias, manifest, expected=10)
        self.assertTrue(alias.is_symlink())
        self.assertFalse(alias.exists())

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux inode identity contract')
    def test_linux_native_file_ids_reject_duplicate_hardlink_and_symlink_sources(self):
        source = self.source('inode source', 'pub fn main_entry()->u32{return 42;}')
        hardlink = self.directory / 'inode source hardlink.sotlas'
        link = self.directory / 'inode source symlink.sotlas'
        try:
            os.link(source, hardlink)
            link.symlink_to(source)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('link creation not supported: ' + str(exc))
        archive = self.directory / 'inode duplicate.a'
        archive.write_bytes(b'previous library')
        for alias in (hardlink, link):
            with self.subTest(alias=alias.name):
                sources = self.manifest('inode alias sources', [source, alias])
                self.native('--build-library', archive, sources, expected=1)
                self.assertEqual(archive.read_bytes(), b'previous library')

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux inode identity contract')
    def test_linux_file_id_rejects_output_hardlink_before_truncate(self):
        source = self.source('inode protected source', 'pub fn main_entry()->u32{return 42;}')
        output = self.directory / 'inode output archive.a'
        try:
            os.link(source, output)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('hard links unavailable: ' + str(exc))
        before = source.read_bytes()
        sources = self.manifest('inode protected list', [source])
        self.native('--build-library', output, sources, expected=1)
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(output.read_bytes(), before)
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules',
                        output, 'main_entry', sources, expected=1)
            self.assertEqual(source.read_bytes(), before)

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux inode identity contract')
    def test_linux_symlink_parent_alias_rejects_output_before_truncate(self):
        directory = self.directory / 'inode-real-directory'
        directory.mkdir()
        source = directory / 'protected.sotlas'
        source.write_text('module app;pub fn main_entry()->u32{return 42;}', encoding='utf-8')
        alias_root = self.directory / 'inode-linked-directory'
        try:
            alias_root.symlink_to(directory, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('directory symlink unavailable: ' + str(exc))
        output = alias_root / source.name
        before = source.read_bytes()
        sources = self.manifest('inode parent manifest', [source])
        self.native('--build-library', output, sources, expected=1)
        self.assertEqual(source.read_bytes(), before)
        self.assertTrue(alias_root.is_symlink())

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux inode identity contract')
    def test_linux_file_ids_reject_aliases_in_library_manifest(self):
        source = self.source('inode library application', 'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('inode library app list', [source])
        archive = self.directory / 'inode original library.a'
        archive.write_bytes(b'not a valid archive')
        hardlink = self.directory / 'inode duplicate library.a'
        try:
            os.link(archive, hardlink)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('hard links unavailable: ' + str(exc))
        libraries = self.manifest('inode duplicate libraries', [archive, hardlink])
        for target in ('elf', 'pe', 'macho'):
            self.build(target, sources, libraries, expected=1)
            self.assertFalse(self.output(target).exists())

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux inode identity contract')
    def test_linux_equal_content_different_inodes_are_independent(self):
        left = self.source('inode equal content left', 'pub fn one()->u32{return 42;}')
        right = self.source('inode equal content right', 'pub fn one()->u32{return 42;}')
        self.assertEqual(left.read_bytes(), right.read_bytes())
        self.assertNotEqual(left.stat().st_ino, right.stat().st_ino)
        source_list = self.manifest('inode different file identities', [left, right])
        archive = self.directory / 'inode independent sources.a'
        self.native('--build-library', archive, source_list)
        self.assertGreater(archive.stat().st_size, 0)

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin inode identity contract')
    def test_darwin_file_id_rejects_hardlink_and_symlink_sources(self):
        source = self.source('darwin identity source', 'pub fn main_entry()->u32{return 42;}')
        hardlink = self.directory / 'darwin-identity-hardlink.sotlas'
        symlink = self.directory / 'darwin-identity-symlink.sotlas'
        try:
            os.link(source, hardlink)
            symlink.symlink_to(source)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('Darwin filesystem links unavailable: ' + str(exc))
        output = self.directory / 'darwin-identity-archive.a'
        output.write_bytes(b'preserve previous library')
        for alias in (hardlink, symlink):
            with self.subTest(alias=alias.name):
                manifest = self.manifest('darwin identity duplicate sources', [source, alias])
                self.native('--build-library', output, manifest, expected=1)
                self.assertEqual(output.read_bytes(), b'preserve previous library')

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin inode identity contract')
    def test_darwin_file_id_preserves_hardlinked_outputs(self):
        source = self.source('darwin protected source', 'pub fn main_entry()->u32{return 42;}')
        output = self.directory / 'darwin-output-hardlink.a'
        try:
            os.link(source, output)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('Darwin hard links unavailable: ' + str(exc))
        original = source.read_bytes()
        manifest = self.manifest('darwin protected source list', [source])
        self.native('--build-library', output, manifest, expected=1)
        self.native('--build-library-new', output, manifest, expected=10)
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules', output,
                        'main_entry', manifest, expected=1)
            self.native('--build-' + target + '-modules-new', output,
                        'main_entry', manifest, expected=10)
            self.assertEqual(output.read_bytes(), original)
            self.assertEqual(source.read_bytes(), original)

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin inode identity contract')
    def test_darwin_file_id_rejects_duplicate_library_aliases(self):
        source = self.source('darwin library app', 'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('darwin library sources', [source])
        archive = self.directory / 'darwin-first-library.a'
        archive.write_bytes(b'intentionally invalid archive')
        duplicate = self.directory / 'darwin-library-hardlink.a'
        try:
            os.link(archive, duplicate)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('Darwin hard links unavailable: ' + str(exc))
        libraries = self.manifest('darwin library aliases', [archive, duplicate])
        for target in ('elf', 'pe', 'macho'):
            self.build(target, manifest, libraries, expected=1)
            self.assertFalse(self.output(target).exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin inode identity contract')
    def test_darwin_file_id_rejects_linked_parent_directory_output(self):
        folder = self.directory / 'darwin-file-id-real-dir'
        folder.mkdir()
        source = folder / 'protected.sotlas'
        source.write_text('module app;pub fn main_entry()->u32{return 42;}', encoding='utf-8')
        alias_root = self.directory / 'darwin-file-id-symlink-dir'
        try:
            alias_root.symlink_to(folder, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('Darwin directory links unavailable: ' + str(exc))
        manifest = self.manifest('darwin parent source', [source])
        original = source.read_bytes()
        output = alias_root / source.name
        self.native('--build-library', output, manifest, expected=1)
        self.assertEqual(source.read_bytes(), original)
        self.assertTrue(alias_root.is_symlink())

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin inode identity contract')
    def test_darwin_equal_content_different_inodes_are_independent(self):
        left = self.source('darwin distinct file left', 'pub fn one()->u32{return 42;}')
        right = self.source('darwin distinct file right', 'pub fn one()->u32{return 42;}')
        self.assertEqual(left.read_bytes(), right.read_bytes())
        self.assertNotEqual((left.stat().st_dev, left.stat().st_ino),
                            (right.stat().st_dev, right.stat().st_ino))
        manifest = self.manifest('darwin distinct files', [left, right])
        archive = self.directory / 'darwin distinct archive.a'
        self.native('--build-library', archive, manifest)
        self.assertGreater(archive.stat().st_size, 0)

    def test_preflight_exit_status_distinguishes_input_duplicates_and_strict_output(self):
        source = self.source('preflight status source',
                             'pub fn main_entry()->u32{return 42;}')
        original = source.read_bytes()
        duplicates = self.manifest('preflight status duplicated', [source, source])
        unique = self.manifest('preflight status unique', [source])
        output = self.directory / 'preflight status output.a'
        # Invalid input duplication remains a usage error even in -new mode.
        self.native('--build-library-new', output, duplicates, expected=1)
        self.assertFalse(output.exists())
        # A protected output collision is a creation error in -new mode.
        self.native('--build-library-new', source, unique, expected=10)
        self.assertEqual(source.read_bytes(), original)
        self.native('--build-library-new', unique, unique, expected=10)
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules-new',
                        source, 'main_entry', unique, expected=10)
            self.assertEqual(source.read_bytes(), original)
            self.native('--build-' + target + '-modules-new',
                        unique, 'main_entry', unique, expected=10)
        # Existing overwrite-capable commands keep their status 1 contract.
        self.native('--build-library', source, unique, expected=1)
        self.assertEqual(source.read_bytes(), original)

    def test_library_preflight_status_in_strict_mode(self):
        source = self.source('library preflight status source',
                             'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('library preflight sources', [source])
        archive = self.directory / 'library preflight original.a'
        archive.write_bytes(b'not a valid archive')
        before = archive.read_bytes()
        repeated = self.manifest('library preflight duplicates', [archive, archive])
        unique = self.manifest('library preflight unique', [archive])
        original_list = unique.read_bytes()
        for target in ('elf', 'pe', 'macho'):
            result = self.directory / ('preflight-' + target)
            self.native('--build-' + target + '-modules-new', result,
                        'main_entry', sources, repeated, expected=1)
            self.assertFalse(result.exists())
            self.native('--build-' + target + '-modules-new', archive,
                        'main_entry', sources, unique, expected=10)
            self.assertEqual(archive.read_bytes(), before)
            self.native('--build-' + target + '-modules-new', unique,
                        'main_entry', sources, unique, expected=10)
            self.assertEqual(unique.read_bytes(), original_list)

    @unittest.skipUnless(os.name == 'nt', 'Win32 file-ID implementation')
    def test_windows_file_id_detects_hardlink_and_symlink_sources(self):
        source = self.source('win id original', 'pub fn main_entry()->u32{return 42;}')
        alias = self.directory / 'win-id-hardlink.sotlas'
        try:
            os.link(source, alias)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('NTFS hard links unavailable: ' + str(exc))
        archive = self.directory / 'win-id-preexisting.a'
        archive.write_bytes(b'preserve')
        duplicates = self.manifest('windows hardlink duplicated source', [source, alias])
        self.native('--build-library', archive, duplicates, expected=1)
        self.assertEqual(archive.read_bytes(), b'preserve')
        symlink = self.directory / 'win-id-symlink.sotlas'
        try:
            symlink.symlink_to(source)
        except (OSError, NotImplementedError):
            return
        duplicates = self.manifest('windows symlink duplicated source', [source, symlink])
        self.native('--build-library', archive, duplicates, expected=1)
        self.assertEqual(archive.read_bytes(), b'preserve')

    @unittest.skipUnless(os.name == 'nt', 'Win32 file-ID implementation')
    def test_windows_file_id_preserves_hardlinked_outputs(self):
        source = self.source('win id protected', 'pub fn main_entry()->u32{return 42;}')
        output = self.directory / 'win-id-output.a'
        try:
            os.link(source, output)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('NTFS hard links unavailable: ' + str(exc))
        original = source.read_bytes()
        files = self.manifest('win id protected manifest', [source])
        self.native('--build-library', output, files, expected=1)
        self.native('--build-library-new', output, files, expected=10)
        for target in ('elf', 'pe', 'macho'):
            self.native('--build-' + target + '-modules', output,
                        'main_entry', files, expected=1)
            self.native('--build-' + target + '-modules-new', output,
                        'main_entry', files, expected=10)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(output.read_bytes(), original)

    @unittest.skipUnless(os.name == 'nt', 'Win32 file-ID implementation')
    def test_windows_file_id_aliases_in_library_lists(self):
        source = self.source('win id library main', 'pub fn main_entry()->u32{return 42;}')
        sources = self.manifest('win id library source', [source])
        archive = self.directory / 'win-id-input-library.a'
        archive.write_bytes(b'invalid but protected')
        alternate = self.directory / 'win-id-linked-library.a'
        try:
            os.link(archive, alternate)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('NTFS hard links unavailable: ' + str(exc))
        duplicated = self.manifest('win-id-duplicate-library-list', [archive, alternate])
        for target in ('elf', 'pe', 'macho'):
            dest = self.directory / ('win-id-linked-' + target)
            self.native('--build-' + target + '-modules', dest,
                        'main_entry', sources, duplicated, expected=1)
            self.assertFalse(dest.exists())

    @unittest.skipUnless(os.name == 'nt', 'Win32 file-ID implementation')
    def test_windows_file_id_parent_directory_alias_preserves_source(self):
        folder = self.directory / 'win-id-real-dir'
        folder.mkdir()
        source = folder / 'win-id-protected.sotlas'
        source.write_text('module app;pub fn main_entry()->u32{return 42;}', encoding='utf-8')
        linked_folder = self.directory / 'win-id-link-dir'
        try:
            linked_folder.symlink_to(folder, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('Windows directory symlinks unavailable: ' + str(exc))
        manifest = self.manifest('win id parent list', [source])
        alias = linked_folder / source.name
        original = source.read_bytes()
        self.native('--build-library', alias, manifest, expected=1)
        self.assertEqual(source.read_bytes(), original)
        self.assertTrue(linked_folder.is_symlink())

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux atomic rename profile')
    def test_linux_atomic_build_replaces_complete_artifacts_without_staging_leaks(self):
        first = self.source('atomic first', 'pub fn main_entry()->u32{return 42;}')
        second = self.source('atomic second', 'fn answer()->u32{return 42;} pub fn main_entry()->u32{return answer();}')
        first_list = self.manifest('atomic first sources', [first])
        second_list = self.manifest('atomic second sources', [second])
        library = self.directory / 'native atomic archive.a'
        self.native('--build-library-atomic', library, first_list)
        first_bytes = library.read_bytes()
        self.assertGreater(len(first_bytes), 0)
        self.native('--build-library-atomic', library, second_list)
        self.assertGreater(library.stat().st_size, 0)
        self.assertNotEqual(library.read_bytes(), first_bytes)
        self.assertFalse(Path(str(library) + '.sotlas-stage').exists())
        for target in ('elf', 'pe', 'macho'):
            image = self.output(target)
            option = '--build-' + target + '-modules-atomic'
            self.native(option, image, 'main_entry', first_list)
            self.verify(target)
            old_image = image.read_bytes()
            self.native(option, image, 'main_entry', second_list)
            self.verify(target)
            self.assertNotEqual(image.read_bytes(), old_image)
            self.assertFalse(Path(str(image) + '.sotlas-stage').exists())

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux atomic rename profile')
    def test_linux_atomic_build_rejects_preexisting_staging_file_and_keeps_old_output(self):
        source = self.source('atomic stage collision', 'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('atomic collision inputs', [source])
        target = self.directory / 'atomic collision archive.a'
        target.write_bytes(b'preserve published library')
        stage = Path(str(target) + '.sotlas-stage')
        stage.write_bytes(b'foreign staging bytes')
        self.native('--build-library-atomic', target, manifest, expected=10)
        self.assertEqual(target.read_bytes(), b'preserve published library')
        self.assertEqual(stage.read_bytes(), b'foreign staging bytes')
        for format in ('elf', 'pe', 'macho'):
            image = self.output(format)
            image.write_bytes(b'preserve previous image')
            stage_img = Path(str(image) + '.sotlas-stage')
            stage_img.write_bytes(b'occupied stage')
            self.native('--build-' + format + '-modules-atomic', image,
                        'main_entry', manifest, expected=10)
            self.assertEqual(image.read_bytes(), b'preserve previous image')
            self.assertEqual(stage_img.read_bytes(), b'occupied stage')

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux atomic rename profile')
    def test_linux_atomic_build_cleans_stage_on_failed_rename(self):
        source = self.source('atomic bad rename', 'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('atomic rename inputs', [source])
        for option in ('--build-library-atomic', '--build-elf-modules-atomic',
                       '--build-pe-modules-atomic', '--build-macho-modules-atomic'):
            with self.subTest(option=option):
                target = self.directory / ('atomic target dir ' + option[8:])
                target.mkdir()
                (target / 'sentinel').write_bytes(b'unchanged')
                args = (target, manifest) if option == '--build-library-atomic' else (
                    target, 'main_entry', manifest)
                self.native(option, *args, expected=11)
                self.assertEqual((target / 'sentinel').read_bytes(), b'unchanged')
                self.assertFalse(Path(str(target) + '.sotlas-stage').exists())

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux atomic rename profile')
    def test_linux_atomic_build_preserves_existing_output_on_compile_failure(self):
        bad = self.source('atomic invalid module', 'pub fn main_entry()->u32{return')
        manifest = self.manifest('atomic failed input', [bad])
        for option in ('--build-library-atomic', '--build-elf-modules-atomic',
                       '--build-pe-modules-atomic', '--build-macho-modules-atomic'):
            with self.subTest(option=option):
                target = self.directory / ('atomic previous ' + option[8:])
                target.write_bytes(b'previous successful artifact')
                args = (target, manifest) if option == '--build-library-atomic' else (
                    target, 'main_entry', manifest)
                self.native(option, *args, expected=5)
                self.assertEqual(target.read_bytes(), b'previous successful artifact')
                self.assertFalse(Path(str(target) + '.sotlas-stage').exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'Intel macOS atomic rename profile')
    def test_darwin_atomic_build_replaces_complete_artifacts(self):
        first = self.source('darwin atomic first', 'pub fn main_entry()->u32{return 42;}')
        second = self.source('darwin atomic second',
                             'fn answer()->u32{return 42;} pub fn main_entry()->u32{return answer();}')
        first_list = self.manifest('darwin atomic first list', [first])
        second_list = self.manifest('darwin atomic second list', [second])
        archive = self.directory / 'darwin atomic library.a'
        self.native('--build-library-atomic', archive, first_list)
        old_library = archive.read_bytes()
        self.assertGreater(len(old_library), 0)
        self.native('--build-library-atomic', archive, second_list)
        self.assertNotEqual(archive.read_bytes(), old_library)
        self.assertFalse(Path(str(archive) + '.sotlas-stage').exists())
        for target in ('elf', 'pe', 'macho'):
            image = self.output(target)
            option = '--build-' + target + '-modules-atomic'
            self.native(option, image, 'main_entry', first_list)
            self.verify(target)
            old_image = image.read_bytes()
            self.native(option, image, 'main_entry', second_list)
            self.verify(target)
            self.assertNotEqual(image.read_bytes(), old_image)
            self.assertFalse(Path(str(image) + '.sotlas-stage').exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'Intel macOS atomic rename profile')
    def test_darwin_atomic_build_rejects_occupied_stage_without_touching_output(self):
        source = self.source('darwin atomic stage collision',
                             'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('darwin atomic collision manifest', [source])
        commands = ('--build-library-atomic', '--build-elf-modules-atomic',
                    '--build-pe-modules-atomic', '--build-macho-modules-atomic')
        for option in commands:
            with self.subTest(option=option):
                output = self.directory / ('darwin collision ' + option[8:])
                output.write_bytes(b'previous published output')
                stage = Path(str(output) + '.sotlas-stage')
                stage.write_bytes(b'foreign stage protected')
                args = (output, manifest) if option == '--build-library-atomic' else (
                    output, 'main_entry', manifest)
                self.native(option, *args, expected=10)
                self.assertEqual(output.read_bytes(), b'previous published output')
                self.assertEqual(stage.read_bytes(), b'foreign stage protected')

    @unittest.skipUnless(sys.platform == 'darwin', 'Intel macOS atomic rename profile')
    def test_darwin_atomic_build_failed_rename_cleans_stage(self):
        source = self.source('darwin atomic rename rejected',
                             'pub fn main_entry()->u32{return 42;}')
        manifest = self.manifest('darwin atomic rename sources', [source])
        commands = ('--build-library-atomic', '--build-elf-modules-atomic',
                    '--build-pe-modules-atomic', '--build-macho-modules-atomic')
        for option in commands:
            with self.subTest(option=option):
                target = self.directory / ('darwin rename directory ' + option[8:])
                target.mkdir()
                (target / 'sentinel').write_bytes(b'untouched')
                args = (target, manifest) if option == '--build-library-atomic' else (
                    target, 'main_entry', manifest)
                self.native(option, *args, expected=11)
                self.assertEqual((target / 'sentinel').read_bytes(), b'untouched')
                self.assertFalse(Path(str(target) + '.sotlas-stage').exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'Intel macOS atomic rename profile')
    def test_darwin_atomic_build_compile_failure_preserves_published_output(self):
        source = self.source('darwin atomic malformed',
                             'pub fn main_entry()->u32{return')
        manifest = self.manifest('darwin atomic invalid sources', [source])
        commands = ('--build-library-atomic', '--build-elf-modules-atomic',
                    '--build-pe-modules-atomic', '--build-macho-modules-atomic')
        for option in commands:
            with self.subTest(option=option):
                target = self.directory / ('darwin stable artifact ' + option[8:])
                target.write_bytes(b'previous valid publication')
                args = (target, manifest) if option == '--build-library-atomic' else (
                    target, 'main_entry', manifest)
                self.native(option, *args, expected=5)
                self.assertEqual(target.read_bytes(), b'previous valid publication')
                self.assertFalse(Path(str(target) + '.sotlas-stage').exists())

    def test_import_syntax_is_not_replaced_by_hidden_concatenation(self):
        source = self.source('unresolved native import', 'import missing::*;'
                             'pub fn main_entry()->u32{return 42;}')
        self.build('elf', self.manifest('unsupported import source', [source]), expected=12)


if __name__ == '__main__':
    unittest.main()
