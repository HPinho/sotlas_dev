"""Native Linux file compiler and real native generation-chain gates."""
from pathlib import Path
import hashlib
import os
import platform
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compiler"))
sys.path.insert(0, str(ROOT / "tools"))
from sotlas.bootstrap_pipeline import build_stage1_native_compiler

LINUX_X64 = sys.platform.startswith("linux") and platform.machine().lower() in ("x86_64", "amd64")


def merged_native_driver_source() -> bytes:
    directory = ROOT / "bootstrap/sotlas/native_compiler"
    names = ("token", "ast", "lexer", "parser", "sema", "backend/target_ir", "backend/lower_scalar", "backend/x86_64_scalar")
    data = b"".join((directory / (name + ".sotlas")).read_bytes() + b"\n" for name in names)
    data += (ROOT / "bootstrap/sotlas/native_driver/linux.sotlas").read_bytes() + b"\n"
    # All imports are represented exactly once above. Avoid a host resolver
    # loading a second copy when validating this self-build input.
    return re.sub(rb"^import [^\r\n]+;\r?\n", b"", data, flags=re.M)


class NativeLinuxDriverTests(unittest.TestCase):

    @unittest.skipUnless(LINUX_X64, "requires native platform execution")
    def test_native_sv849c_loop_exit_states_and_cleanup(self):
        source = self.directory / 'loop_edge_states.sotlas'
        output = self.directory / 'loop_edge_states_image'
        source.write_text('module probe;struct Token{pub value:u32;}static mut trace:u32=0;\nfn observe(value:direct Token)->void{unsafe{trace=trace*10+value.value;}}\nfn consume(value:sole Token)->void{return;}\npub fn main_entry()->u32{let owner:sole Token=Token{value:42};let witness:sole Token=Token{value:2};\nlet mut count:u32=0;while count<3{count=count+1;match count{\n1=>{defer observe(witness);continue;},_=>{defer observe(witness);consume(owner);break;}}}\nif unsafe{trace}!=22{return 1;}return 42;}', encoding='utf-8')
        environment = {'PATH': str(self.directory / 'no-host-tools')}
        if os.name == 'nt':
            environment['SystemRoot'] = os.environ.get('SystemRoot', 'C:\\Windows')
        self.run_tool([str(self.seed), '--check', str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        original = output.read_bytes()
        source.write_text('module probe;struct Token{pub value:u32;}static mut trace:u32=0;\nfn observe(value:direct Token)->void{unsafe{trace=trace*10+value.value;}}\nfn consume(value:sole Token)->void{return;}\npub fn main_entry()->u32{let owner:sole Token=Token{value:42};let witness:sole Token=Token{value:2};\nlet mut count:u32=0;while count<3{count=count+1;match count{\n1=>{defer observe(witness);continue;},_=>{defer observe(witness);consume(owner);break;}}}\nif unsafe{trace}!=22{return 1;}return owner.value;}', encoding='utf-8')
        for arguments in ([str(self.seed), '--check', str(source)], [str(self.seed), str(source), str(output)]):
            result = self.run_tool(arguments, expected=6, env=environment)
            self.assertIn(b'moved or maybe-moved', result.stderr)
            self.assertEqual(output.read_bytes(), original)

    @unittest.skipUnless(LINUX_X64, "requires native platform execution")
    def test_sv847_native_deferred_effect_specific_diagnostic(self):
        source = self.directory / "sv847_effect_diagnostic.sotlas"
        output = self.directory / "sv847_preserved_image"
        source.write_text(
            "module probe;struct Packet{pub value:u32;}static mut hits:u32=0;"
            "fn observe(v:direct Packet,x:u32)->void{return;}"
            "fn impure()->u32{unsafe{hits=hits+1;}return 2;}"
            "pub fn main_entry()->u32{let owner:sole Packet=Packet{value:42};"
            "defer observe(owner,impure());return 42;}", encoding="utf-8")
        output.write_bytes(b"keep existing output")
        env = {"PATH": str(self.directory / "no-host-tools")}
        if os.name == "nt":
            env["SystemRoot"] = os.environ.get("SystemRoot", "C:\\Windows")
        for args in ([str(self.seed), "--check", str(source)],
                     [str(self.seed), str(source), str(output)]):
            result = self.run_tool(args, expected=6, env=env)
            self.assertIn(b"deferred argument has unproven effects", result.stderr)
            self.assertEqual(output.read_bytes(), b"keep existing output")

    @unittest.skipUnless(LINUX_X64, "requires native platform execution")
    def test_native_frontend_ownership_eight_advances_and_diagnostics(self):
        source = self.directory / 'native_owned_arrays.sotlas'
        output = self.directory / 'native_owned_arrays_image'
        source.write_text('module probe;struct Token{pub values:[u16;3];}\nstatic mut total:u32=0;\nimpl Token{fn read(self:direct Self)->u32{return (self.values[0] as u32)+(self.values[1] as u32)+(self.values[2] as u32);}}\nfn identity(value:u32)->u32{return value;}\nfn observe(value:whisper Token)->void{unsafe{total=value.read();}}\nfn consume(value:sole Token)->u32{return value.read();}\nfn consume_bool(value:sole Token)->bool{return true;}\npub fn main_entry()->u32{let input:[u16;3]=[10,12,20];let value:sole Token=Token{values:input};\n{defer observe(value);}let skipped:bool=false&&consume_bool(value);\nif skipped || unsafe{total}!=42{return 1;}if identity(value.read())!=42{return 2;}return consume(value);}', encoding='utf-8')
        environment = {'PATH': str(self.directory / 'no-host-tools')}
        if os.name == 'nt':
            environment['SystemRoot'] = os.environ.get('SystemRoot', 'C:\\Windows')
        self.run_tool([str(self.seed), '--check', str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        original = output.read_bytes()
        cases = [('module probe;struct Token{pub value:u32;}fn consume(value:sole Token)->u32{return value.value;}pub fn main_entry()->u32{let value:sole Token=Token{value:42};consume(value);return value.value;}', 'use of moved or maybe-moved value'), ('module probe;struct Token{pub value:u32;}fn wrong(mut value:direct Token)->u32{value.value=42;return 42;}pub fn main_entry()->u32{return 42;}', 'borrowed value cannot be mutated'), ('module probe;struct Token{pub value:u32;}fn wrong(value:whisper Token)->*const Token{return unsafe{value as *const Token};}pub fn main_entry()->u32{return 42;}', 'borrowed value cannot escape'), ('module probe;struct Token{pub value:u32;}fn observe(value:direct Token)->void{return;}fn consume(value:sole Token)->u32{return value.value;}pub fn main_entry()->u32{let value:sole Token=Token{value:42};defer observe(value);return consume(value);}', 'deferred borrow prevents ownership transfer')]
        for invalid, message in cases:
            source.write_text(invalid, encoding='utf-8')
            for arguments in ([str(self.seed), '--check', str(source)], [str(self.seed), str(source), str(output)]):
                result = self.run_tool(arguments, expected=6, env=environment)
                self.assertIn(message.encode(), result.stderr)
                self.assertEqual(output.read_bytes(), original)

    @unittest.skipUnless(LINUX_X64, "requires native platform execution")
    def test_native_owned_array_records_check_compile_run_without_host_tools(self):
        source = self.directory / 'native_owned_arrays.sotlas'
        output = self.directory / 'native_owned_arrays_image'
        source.write_text('module probe;struct Packet{pub values:[u32;3];}\nfn read(value:direct Packet)->u32{return value.values[0]+value.values[1]+value.values[2];}\npub fn main_entry()->u32{let value:sole Packet=Packet{values:[10,12,20]};return read(value);}', encoding='utf-8')
        environment = {'PATH': str(self.directory / 'no-host-tools')}
        if os.name == 'nt':
            environment['SystemRoot'] = os.environ.get('SystemRoot', 'C:\\Windows')
        self.run_tool([str(self.seed), '--check', str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        original = output.read_bytes()
        source.write_text('module probe;struct Packet{pub values:[u32;3];}\npub fn main_entry()->u32{let value:sole Packet=Packet{values:[1,2]};return 42;}', encoding='utf-8')
        for arguments in ([str(self.seed), '--check', str(source)], [str(self.seed), str(source), str(output)]):
            self.run_tool(arguments, expected=7, env=environment)
            self.assertEqual(output.read_bytes(), original)

    @unittest.skipUnless(LINUX_X64, "requires native platform execution")
    def test_native_direct_check_compile_run_without_host_tools(self):
        source = self.directory / 'native_direct.sotlas'
        output = self.directory / 'native_direct_image'
        source.write_text('module probe;struct Token{pub value:u32;}\nfn read(value:direct Token)->u32{return value.value;}\nfn forward(value:direct Token)->u32{return read(value);}\nfn consume(value:sole Token)->u32{return value.value;}\npub fn main_entry()->u32{let value:sole Token=Token{value:21};return forward(value)+consume(value);}', encoding='utf-8')
        environment = {'PATH': str(self.directory / 'no-host-tools')}
        if os.name == 'nt':
            environment['SystemRoot'] = os.environ.get('SystemRoot', 'C:\\Windows')
        profile = self.run_tool([str(self.seed), '--capabilities'], env=environment)
        self.assertIn(b'direct-internal', profile.stdout)
        self.run_tool([str(self.seed), '--check', str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        original = output.read_bytes()
        source.write_text('module probe;struct Token{pub value:u32;}\nfn read(mut value:direct Token)->u32{value.value=0;return 42;}\npub fn main_entry()->u32{return 42;}', encoding='utf-8')
        for arguments in ([str(self.seed), '--check', str(source)], [str(self.seed), str(source), str(output)]):
            self.run_tool(arguments, expected=6, env=environment)
            self.assertEqual(output.read_bytes(), original)


    @unittest.skipUnless(LINUX_X64, "requires native platform execution")
    def test_native_match_check_compile_run_without_host_tools(self):
        source = self.directory / 'native_match.sotlas'
        output = self.directory / 'native_match_image'
        source.write_text('module probe;enum Code{First=1,Last=9}static mut trace:u32=0;\nfn append(value:u32)->void{unsafe{trace=trace*10+value;}}\nfn boolean(value:bool)->bool{match value{true=>return true;false=>return false;}}\nfn choose(value:Code)->u32{defer append(9);match value{\nCode::First=>{defer append(4);return 42;} Code::Last=>return 1;}}\npub fn main_entry()->u32{let value:u32=choose(Code::First);if !boolean(true) || unsafe{trace}!=49{return 2;}return value;}', encoding='utf-8')
        environment = {'PATH': str(self.directory / 'no-host-tools')}
        if os.name == 'nt':
            environment['SystemRoot'] = os.environ.get('SystemRoot', 'C:\\Windows')
        self.run_tool([str(self.seed), '--check', str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        original = output.read_bytes()
        source.write_text('module probe;pub fn main_entry()->u32{match 0{0=>return 42;}}', encoding='utf-8')
        for arguments in ([str(self.seed), '--check', str(source)], [str(self.seed), str(source), str(output)]):
            self.run_tool(arguments, expected=7, env=environment)
            self.assertEqual(output.read_bytes(), original)

    @unittest.skipUnless(LINUX_X64, "requires Linux x86-64 syscall execution")
    def test_native_linux_rename_unlink_syscalls_are_typed_and_execute(self):
        first = self.directory / 'syscall-original-rename.txt'
        second = self.directory / 'syscall-published-rename.txt'
        first.write_bytes(b'native rename content')
        second.write_bytes(b'prior output')
        source = self.directory / 'syscall_rename_unlink.sotlas'
        output = self.directory / 'syscall_rename_unlink'
        program = """
module syscall_probe;
@extern(C) fn sotlas_linux_rename(src:*const u8,dst:*const u8)->i64;
@extern(C) fn sotlas_linux_unlink(path:*const u8)->i64;
@system pub fn main_entry()->u32{
    let renamed:i64=sotlas_linux_rename(SRC,DST);
    if renamed!=0{return 1;}
    let removed:i64=sotlas_linux_unlink(DST);
    if removed!=0{return 2;}
    let absent:i64=sotlas_linux_unlink(DST);
    if absent>=0{return 3;}
    return 42;
}
""".replace('SRC', repr(str(first)).replace("'", '"')).replace(
            'DST', repr(str(second)).replace("'", '"'))
        source.write_text(program, encoding='utf-8')
        env = {'PATH': str(self.directory / 'no-host-tools')}
        self.run_tool([str(self.seed), source, output], env=env)
        self.run_tool([str(output)], expected=42, env=env)
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())
        invalid = (
            "@extern(C) fn sotlas_linux_rename(src:u64,dst:*const u8)->i64;"
            "@system pub fn main_entry()->u32{return sotlas_linux_rename(1,null) as u32;}",
            "@extern(C) fn sotlas_linux_unlink(path:*const u8)->u32;"
            '@system pub fn main_entry()->u32{return sotlas_linux_unlink("file");}',
        )
        for index, bad in enumerate(invalid):
            with self.subTest(index=index):
                source.write_text('module syscall_probe;' + bad, encoding='utf-8')
                target = self.directory / ('invalid_atomic_adapter_' + str(index))
                self.run_tool([str(self.seed), source, target], expected=7, env=env)
                self.assertFalse(target.exists())

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="sotlas-native-linux-")
        cls.directory = Path(cls.temp.name)
        cls.producer = cls.directory / ("producer.exe" if os.name == "nt" else "producer")
        build_stage1_native_compiler(cls.producer, verbose=False)
        cls.seed = cls.directory / "sotlas-native"
        obj = cls.directory / "driver.o"
        cls.run_tool([str(cls.producer), "--compile-obj", str(ROOT / "bootstrap/sotlas/native_driver/linux.sotlas"), str(obj)], 180)
        cls.run_tool([str(cls.producer), "--link-exe", str(obj), str(cls.seed), "sotlas_linux_main"], 60)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @classmethod
    def run_tool(cls, args, timeout=60, expected=0, env=None):
        result = subprocess.run(args, capture_output=True, timeout=timeout, cwd=ROOT, env=env)
        if result.returncode != expected:
            raise AssertionError(f"{args}: exit {result.returncode}, expected {expected}: {result.stderr!r}")
        return result

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_diagnostics_preserve_path_position_phase_and_context(self):
        environment={"PATH":str(self.directory/"no-tools")}
        source=self.directory/'diagnostic file.sotlas'
        output=self.directory/'diagnostic.exe'
        cases=(
            ('module gate;\nfn probe()->u32{return 42;}\n',5,2,4,b'syntax error; expected identifier',b'fn probe'),
            ('module gate;\npub fn main_entry()->u32{let target:u32=0;return 42;}\n',5,2,30,b'syntax error; expected identifier',b'let target'),
            ('module gate;\n# invalid\n',4,2,1,b'lexical error',b'# invalid'),
        )
        for text,code,line,column,message,context in cases:
            with self.subTest(message=message,text=text):
                source.write_text(text,encoding='utf-8');output.write_bytes(b'preserve')
                checked=self.run_tool([str(self.seed),'--check',str(source)],expected=code,env=environment)
                compiled=self.run_tool([str(self.seed),str(source),str(output)],expected=code,env=environment)
                location=f'{source.name}:{line}:{column}: '.encode()
                self.assertIn(location,checked.stderr)
                self.assertIn(message,checked.stderr)
                self.assertIn(context,checked.stderr)
                self.assertIn(b'^',checked.stderr)
                self.assertEqual(checked.stderr,compiled.stderr)
                self.assertEqual(output.read_bytes(),b'preserve')

    def test_driver_image_is_static_elf_without_c_interpreter(self):
        import struct
        data = self.seed.read_bytes()
        self.assertEqual(data[:6], b"\x7fELF\x02\x01")
        offset = struct.unpack_from("<Q", data, 32)[0]
        size, count = struct.unpack_from("<HH", data, 54)
        self.assertNotIn(3, [struct.unpack_from("<I", data, offset + i * size)[0] for i in range(count)])
        self.assertNotIn(2, [struct.unpack_from("<I", data, offset + i * size)[0] for i in range(count)])

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_compiles_files_without_python_clang_or_c_runtime(self):
        source = self.directory / "sample.sotlas"
        source.write_text("module gate; fn twice(x: u32) -> u32 { return x * 2; } pub fn main_entry() -> u32 { return twice(21); }")
        binary = self.directory / "sample"
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool([str(self.seed), str(source), str(binary)], env=environment)
        self.run_tool([str(binary)], expected=42, env=environment)
        reference = self.directory / "sample_reference.o"
        actual = self.directory / "sample_native.o"
        self.run_tool([str(self.producer), "--compile-obj", str(source), str(reference)])
        self.run_tool([str(self.seed), str(source), str(actual), "--object"], env=environment)
        self.assertEqual(reference.read_bytes(), actual.read_bytes())

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_profile_help_and_float_workload(self):
        environment = {"PATH": str(self.directory / "no-tools")}
        help_result = self.run_tool([str(self.seed), "--help"], env=environment)
        self.assertIn(b"Usage: sotlas-native", help_result.stdout)
        profile = self.run_tool([str(self.seed), "--capabilities"], env=environment)
        self.assertIn(b"floats=f32,f64", profile.stdout)
        self.assertIn(b"float_abi=internal-bits", profile.stdout)
        self.assertIn(b"ownership_runtime=unsupported", profile.stdout)
        self.assertIn(b"flow_execution=unsupported", profile.stdout)
        self.assertEqual(profile.stderr, b"")
        source = ROOT / "examples/native_float_profile.sotlas"
        output = self.directory / "float_profile"
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_check_compile_reject_ownership_and_flow_consistently(self):
        environment = {"PATH": str(self.directory / "no-tools")}
        source = self.directory / "exclusive.sotlas"
        output = self.directory / "exclusive"
        source.write_text("module gate;struct Token{pub value:u32;}fn read(x:whisper Token)->u32{return x.value;}fn consume(x:sole Token)->u32{return x.value;}pub fn main_entry()->u32{let first:sole Token=Token{value:42};if read(first)!=42{return 1;}let second:exclusive Token=first;return consume(second);}",encoding="utf-8")
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        record = "module gate;pub struct Token{pub value:u32;}"
        entry = "pub fn main_entry()->u32{return 42;}"
        unsupported = [
            (domain, record + f"fn use(x:{domain} Token)->u32{{return 42;}}" + entry, 6)
            for domain in ("shared", "region", "device", "external", "island")
        ]
        unsupported.append((
            "whisper pointer", record + "fn use(x:whisper *mut Token)->u32{return 42;}" + entry, 6,
        ))
        # Aggregate raw pointers are local. Their layouts are not part of the object ABI.
        unsupported.extend(
            (f"{domain} aggregate pointer ABI",
             record + f"@box_abi pub fn use(x:{domain} *mut Token)->u32{{return 42;}}" + entry, 6)
            for domain in ("sole", "direct")
        )
        unsupported.append(("Flow", "module gate;fn load()->u32{return 42;}flow Compute{stage seed=load;}", 5))
        for index, (name, text, code) in enumerate(unsupported):
            with self.subTest(case=name):
                source = self.directory / ("unsupported_"+str(index)+".sotlas")
                source.write_text(text, encoding="utf-8")
                output = self.directory / ("unsupported_"+str(index)+"")
                output.write_bytes(b"preserve")
                self.run_tool([str(self.seed), "--check", str(source)], expected=code, env=environment)
                self.run_tool([str(self.seed), str(source), str(output)], expected=code, env=environment)
                self.assertEqual(output.read_bytes(), b"preserve")

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_bit_operations_workload_executes_without_host_tools(self):
        source = ROOT / "examples/native_bit_operations.sotlas"
        output = self.directory / "bit_operations"
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_signed_integer_family_executes_without_host_tools(self):
        source = self.directory / "signed_family.sotlas"
        source.write_text("module gate;fn wide(a:i8,b:i16)->i64{let x:i64=a as i64;let y:i64=b as i64;return x/y;}pub fn main_entry()->u32{let n:i8=-17;let q:i8=n/5;let r:i8=n%5;let s:i16=-257;if wide(-127,5)==-25 && q==-3 && r==-2 && (s>>8)==-2{return 42;}return 1;}")
        output = self.directory / "signed_family"
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_signed_i32_program_compiles_and_runs_without_host_tools(self):
        source = self.directory / "signed_program.sotlas"
        source.write_text("module gate;fn score(a:i32,b:i32)->i32{return a/b+a%b;}pub fn main_entry()->u32{let n:i32=score(-17,5);let wide:i64=n as i64;if wide==-5 && (n>>1)==-3{return 42;}return 1;}")
        output = self.directory / "signed_program"
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_cross_builds_complete_darwin_compiler_without_host_tools(self):
        root = self.directory / "darwin-source-tree"
        namespace = root / "sotlas/compiler"
        core = ROOT / "bootstrap/sotlas/native_compiler"
        names = ("token", "ast", "lexer", "parser", "sema", "backend/target_ir", "backend/lower_scalar", "backend/x86_64_scalar")
        for name in names:
            destination = namespace / (name + ".sotlas")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes((core / (name + ".sotlas")).read_bytes())
        entry = namespace / "darwin_driver.sotlas"
        entry.write_bytes((ROOT / "bootstrap/sotlas/native_driver/darwin.sotlas").read_bytes())
        actual = self.directory / "darwin-compiler"
        obj = actual.with_suffix(".o")
        reference = self.directory / "darwin-reference"
        # The hosted oracle's fallback search mixes repository and copied
        # roots. Compile the identical original sources for this reference;
        # the native compiler must resolve the independent namespace tree.
        original = ROOT / "bootstrap/sotlas/native_driver/darwin.sotlas"
        self.run_tool([str(self.producer), "--compile-obj", str(original), str(obj)], timeout=180)
        self.run_tool([str(self.producer), "--link-macho", str(obj), str(reference), "sotlas_darwin_main"])
        environment = {"PATH": str(self.directory / "no-tools")}
        # This compiles the whole compiler; use the self-hosting workload budget.
        self.run_tool([str(self.seed), "--build-mac-cc", str(actual), str(root), str(entry)], env=environment, timeout=900)
        self.assertEqual(actual.read_bytes(), reference.read_bytes())
        self.assertEqual(actual.read_bytes()[:4], b"\xcf\xfa\xed\xfe")
        self.run_tool([str(self.seed), "--build-mac-cc-extra", str(actual), str(root), str(entry)], expected=1, env=environment)
        self.assertEqual(actual.read_bytes(), reference.read_bytes())

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_windows_compiler_cross_build_uses_compiler_source_limit(self):
        entry = self.directory / "windows-large-source.sotlas"
        entry.write_bytes(b"module gate; pub fn main_entry()->u32{return 42;}" + b" " * 2097152)
        output = self.directory / "windows-large-source.exe"
        marker = b"existing output"
        output.write_bytes(marker)
        environment = {"PATH": str(self.directory / "no-tools")}

        self.run_tool([str(self.seed), "--build-win", str(output), str(self.directory), str(entry)],
                      expected=3, env=environment)
        self.assertEqual(output.read_bytes(), marker)
        self.run_tool([str(self.seed), "--build-win-cc", str(output), str(self.directory), str(entry)],
                      env=environment)
        self.assertEqual(output.read_bytes()[:2], b"MZ")

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_single_file_compiler_object_uses_compiler_source_limit(self):
        entry = self.directory / "large-compiler-input.sotlas"
        entry.write_bytes(b"module gate; pub fn main_entry()->u32{return 42;}" + b" " * 2097152)
        output = self.directory / "large-compiler-input.o"
        marker = b"existing object"
        output.write_bytes(marker)
        environment = {"PATH": str(self.directory / "no-tools")}

        self.run_tool([str(self.seed), str(entry), str(output), "--object"], expected=3, env=environment)
        self.assertEqual(output.read_bytes(), marker)
        self.run_tool([str(self.seed), str(entry), str(output), "--compiler-object"], env=environment)
        self.assertEqual(output.read_bytes()[:4], b"\x7fELF")

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_cross_compiles_macho_without_host_tools(self):
        source = self.directory / "mac_sample.sotlas"
        source.write_text("module gate; fn twice(x:u32)->u32{return x*2;} pub fn main_entry()->u32{return twice(21);}")
        obj = source.with_suffix(".o")
        expected = self.directory / "mac_reference"
        actual = self.directory / "mac_actual"
        self.run_tool([str(self.producer), "--compile-obj", str(source), str(obj)])
        self.run_tool([str(self.producer), "--link-macho", str(obj), str(expected), "main_entry"])
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool([str(self.seed), "--build-mac", str(actual), str(self.directory), str(source)], env=environment)
        self.assertEqual(actual.read_bytes(), expected.read_bytes())
        self.assertEqual(actual.read_bytes()[:4], b"\xcf\xfa\xed\xfe")
        source.write_text("module gate; @extern(C) fn sotlas_darwin_close(fd:u64)->i64; @system pub fn main_entry()->u32{let n:i64=sotlas_darwin_close(18446744073709551615);if n<0{return 42;}return 1;}")
        self.run_tool([str(self.producer), "--compile-obj", str(source), str(obj)])
        self.run_tool([str(self.producer), "--link-macho", str(obj), str(expected), "main_entry"])
        self.run_tool([str(self.seed), "--build-mac", str(actual), str(self.directory), str(source)], env=environment)
        self.assertEqual(actual.read_bytes(), expected.read_bytes())
        source.write_text("module gate; @extern(C) fn sotlas_linux_close(fd:u64)->i64; @system pub fn main_entry()->u32{return sotlas_linux_close(0) as u32;}")
        previous = actual.read_bytes()
        self.run_tool([str(self.seed), "--build-mac", str(actual), str(self.directory), str(source)], expected=9, env=environment)
        self.assertEqual(actual.read_bytes(), previous)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_cross_compiles_windows_pe_without_host_tools(self):
        source = self.directory / "windows_sample.sotlas"
        source.write_text("module gate; fn twice(x:u32)->u32{return x*2;} pub fn main_entry()->u32{return twice(21);}")
        obj = self.directory / "windows_sample.o"
        expected = self.directory / "windows_reference.exe"
        actual = self.directory / "windows_actual.exe"
        self.run_tool([str(self.producer), "--compile-obj", str(source), str(obj)])
        self.run_tool([str(self.producer), "--link-pe", str(obj), str(expected), "main_entry"])
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool([str(self.seed), str(source), str(actual), "--windows"], env=environment)
        self.assertEqual(actual.read_bytes(), expected.read_bytes())
        self.assertEqual(actual.read_bytes()[:2], b"MZ")
        self.run_tool([str(self.seed), "--build-win", str(actual), str(self.directory), str(source)], env=environment)
        self.assertEqual(actual.read_bytes(), expected.read_bytes())
        source.write_text("module gate; @extern(C) fn sotlas_linux_close(fd:u64)->i64; @system pub fn main_entry()->u32{return sotlas_linux_close(0) as u32;}")
        previous = actual.read_bytes()
        self.run_tool([str(self.seed), str(source), str(actual), "--windows"], expected=9, env=environment)
        self.assertEqual(actual.read_bytes(), previous)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_check_matches_object_validation_without_files(self):
        environment = {"PATH": str(self.directory / "no-tools")}
        source = self.directory / "check_input.sotlas"
        output = self.directory / "check_reference.o"
        sentinel = b"object output must be preserved by a failed check"
        cases = (
            ("module gate; fn square(x: u32) -> u32 { return x * x; }", 0),
            ("module gate; pub fn broken(", 5),
            ("module gate; import absent::*; fn value() -> u32 { return 42; }", 12),
            ("module gate; fn value() -> u32 { return missing(); }", 6),
            ("module gate; pub struct Oversized { pub data: [u8; 257]; } fn value() -> u32 { return 42; }", 7),
        )
        for body, code in cases:
            with self.subTest(code=code):
                source.write_text(body)
                output.write_bytes(sentinel)
                before = {path.name: path.read_bytes() for path in self.directory.iterdir() if path.is_file()}
                result = self.run_tool([str(self.seed), "--check", str(source)], expected=code, env=environment)
                self.assertEqual(result.stdout, b"")
                after = {path.name: path.read_bytes() for path in self.directory.iterdir() if path.is_file()}
                self.assertEqual(before, after)
                self.run_tool([str(self.seed), str(source), str(output), "--object"], expected=code, env=environment)
        self.run_tool([str(self.seed), "--check", str(self.directory / "absent.sotlas")], expected=2)
        source.write_bytes(b"")
        self.run_tool([str(self.seed), "--check", str(source)], expected=3)
        for arguments in (("--check",), ("--check", str(source), str(output))):
            self.run_tool([str(self.seed), *arguments], expected=1)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_check_build_discovers_dependencies_without_artifacts(self):
        root = self.directory / "check_tree"
        namespace = root / "gate"
        namespace.mkdir(parents=True)
        leaf = namespace / "math.sotlas"
        entry = namespace / "app.sotlas"
        leaf.write_text("module gate::math; fn square(x: u32) -> u32 { return x * x; }")
        entry.write_text("module gate::app; import gate::math::*; fn value() -> u32 { return square(7); }")
        before = {str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool([str(self.seed), "--check-build", str(root), str(entry)], env=environment)
        after = {str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()}
        self.assertEqual(before, after)
        leaf.write_text("module gate::math; import gate::app::*; fn square(x: u32) -> u32 { return x * x; }")
        self.run_tool([str(self.seed), "--check-build", str(root), str(entry)], expected=12, env=environment)
        self.run_tool([str(self.seed), "--check-build", str(root)], expected=1, env=environment)
        self.run_tool([str(self.seed), "--check-build", str(root), str(entry), "unexpected"], expected=1, env=environment)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_capacity_report_matches_emitted_literal_boundaries(self):
        """The executable, not the test constants, reports its profile."""
        environment = {"PATH": str(self.directory / "no-host-tools")}
        limits = self.run_tool([str(self.seed), "--limits"], env=environment)
        for line in (b"functions<=1024", b"string_symbols<=2048",
                     b"string_bytes<=65536"):
            self.assertIn(line, limits.stdout)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_string_symbols_beyond_256_execute_and_overflow_preserves_output(self):
        """Probe 512, 513, 2048 and *2049* symbols with no hosted tool PATH.

        SV8.64 expanded the accepted literal count from 256 to 2048. An
        earlier test mistakenly expected a failure at 513; this independent
        native compiler check must track the actual accepted/rejected limit.
        """
        functions = []
        for group in range(8):
            bindings = "\n".join(
                f'let p{index}: *const u8 = "v{group * 64 + index:03d}";'
                for index in range(64)
            )
            functions.append(f"fn group{group}() -> u32 {{ {bindings} "
                             "return unsafe { *(p63 + 1) } as u32; }")
        body = "module gate;\n" + "\n".join(functions)
        body += "\npub fn main_entry() -> u32 { return group7(); }"
        source = self.directory / "all_string_symbols.sotlas"
        output = self.directory / "all_string_symbols"
        environment = {"PATH": str(self.directory / "no-tools")}

        # The established 512-symbol program remains accepted.
        self.assertEqual(body.count('= "v'), 512)
        source.write_text(body, encoding="utf-8")
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=ord("5"), env=environment)

        # 513 symbols are valid after SV8.64, not an overflow. Compile, run,
        # and verify the result before probing the actual upper boundary.
        accepted = body.replace("return group7();",
                                'let extra: *const u8 = "overflow"; return group7();')
        self.assertEqual(accepted.count('= "v') + accepted.count('= "overflow"'), 513)
        source.write_text(accepted, encoding="utf-8")
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=ord("5"), env=environment)

        # Exercise all 2048 literal relocations, without sharing a source
        # literal pool and without relying on the standalone shell fixture.
        large = ['module gate; fn digit(data:*const u8)->u32{'
                 'return unsafe{*(data+4)} as u32;}']
        for chunk in range(32):
            parts = ['let mut total:u32=0;']
            for index in range(64):
                parts.append(f'total += digit("s{chunk * 64 + index:04d}");')
            parts.append('return total;')
            large.append(f'fn chunk{chunk}()->u32{{' + ''.join(parts) + '}')
        calls = ''.join(f'total += chunk{chunk}();' for chunk in range(32))
        large.append('pub fn main_entry()->u32{let mut total:u32=0;'
                     + calls + 'if total!=107512{return 1;}return 42;}')
        boundary = "\n".join(large)
        self.assertEqual(boundary.count('digit("s'), 2048)
        source.write_text(boundary, encoding="utf-8")
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        previous = output.read_bytes()

        # One additional distinct, live reference must fail *lowering*.
        # Neither --check nor compilation may touch the previous image.
        over_limit = boundary.replace('if total!=107512{return 1;}',
                                      'total += digit("s2048");'
                                      'if total!=107512{return 1;}')
        self.assertEqual(over_limit.count('digit("s'), 2049)
        source.write_text(over_limit, encoding="utf-8")
        for args in ([str(self.seed), "--check", str(source)],
                     [str(self.seed), str(source), str(output)]):
            self.run_tool(args, expected=7, env=environment)
            self.assertEqual(output.read_bytes(), previous)

        # The decoded byte pool remains independently limited to 65536
        # including NUL; a symbol-capacity increase cannot bypass it.
        byte_program = ('module gate;pub fn main_entry()->u32{'
                        'let data:*const u8="' + 'a' * 65535 + '";'
                        'if unsafe{*data}!=97{return 1;}return 42;}')
        source.write_text(byte_program, encoding="utf-8")
        self.run_tool([str(self.seed), "--check", str(source)], env=environment)
        self.run_tool([str(self.seed), str(source), str(output)], env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        previous = output.read_bytes()
        source.write_text(byte_program.replace('a' * 65535, 'a' * 65536),
                          encoding="utf-8")
        for args in ([str(self.seed), "--check", str(source)],
                     [str(self.seed), str(source), str(output)]):
            self.run_tool(args, expected=7, env=environment)
            self.assertEqual(output.read_bytes(), previous)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_explicit_multifile_project_object_and_executable_match_producer(self):
        """Native source assembly has identical object bytes and invokes no host tools."""
        first = self.directory / "project_math.sotlas"
        second = self.directory / "project_app.sotlas"
        first.write_text(
            "module gate::math; fn project_answer() -> u32 { return 6 * 7; }",
            encoding="utf-8",
        )
        second.write_text(
            "module gate::app; pub fn main_entry() -> u32 { return project_answer(); }",
            encoding="utf-8",
        )
        environment = {"PATH": str(self.directory / "no-tools")}
        output = self.directory / "project_sample"
        self.run_tool(
            [str(self.seed), "--project", str(output), str(first), str(second)],
            env=environment,
        )
        self.run_tool([str(output)], expected=42, env=environment)

        native_object = self.directory / "project_native.o"
        hosted_object = self.directory / "project_hosted.o"
        merged = self.directory / "project_merged.sotlas"
        merged.write_bytes(first.read_bytes() + b"\n" + second.read_bytes() + b"\n")
        self.run_tool(
            [str(self.seed), "--project-object", str(native_object), str(first), str(second)],
            env=environment,
        )
        self.run_tool([str(self.producer), "--compile-obj", str(merged), str(hosted_object)])
        self.assertEqual(native_object.read_bytes(), hosted_object.read_bytes())

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_explicit_project_failures_preserve_previous_artifact(self):
        """A missing source, unresolved import or oversized input cannot truncate output."""
        first = self.directory / "project_valid.sotlas"
        first.write_text(
            "module gate::math; fn project_answer() -> u32 { return 42; }",
            encoding="utf-8",
        )
        second = self.directory / "project_invalid.sotlas"
        second.write_text(
            "module gate::app; import gate::missing::*; "
            "pub fn main_entry() -> u32 { return project_answer(); }",
            encoding="utf-8",
        )
        output = self.directory / "project_preserved"
        sentinel = b"preexisting native binary must not be touched"
        output.write_bytes(sentinel)
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool(
            [str(self.seed), "--project", str(output), str(first),
             str(self.directory / "missing_file.sotlas")],
            expected=2, env=environment,
        )
        self.assertEqual(output.read_bytes(), sentinel)
        self.run_tool(
            [str(self.seed), "--project", str(output), str(first), str(second)],
            expected=12, env=environment,
        )
        self.assertEqual(output.read_bytes(), sentinel)
        second.write_bytes(b"module gate::app; " + b" " * 2097152)
        self.run_tool(
            [str(self.seed), "--project", str(output), str(first), str(second)],
            expected=3, env=environment,
        )
        self.assertEqual(output.read_bytes(), sentinel)
        self.run_tool(
            [str(self.seed), "--project", str(output), str(first)],
            expected=1, env=environment,
        )
        self.assertEqual(output.read_bytes(), sentinel)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_project_rejects_invalid_arity_and_empty_source_without_output(self):
        """Every project mode validates its full argv and inputs before output I/O."""
        valid = self.directory / "bounded_valid.sotlas"
        valid.write_text("module gate; pub fn main_entry() -> u32 { return 42; }")
        empty = self.directory / "bounded_empty.sotlas"
        empty.write_bytes(b"")
        output = self.directory / "bounded_preserved"
        sentinel = b"preserve existing artifact on invalid project invocation"
        output.write_bytes(sentinel)
        environment = {"PATH": str(self.directory / "no-tools")}
        for mode in ("--project", "--project-object", "--project-compiler"):
            with self.subTest(mode=mode):
                self.run_tool([str(self.seed), mode, str(output)], expected=1, env=environment)
                self.run_tool([str(self.seed), mode, str(output), str(valid)],
                              expected=1, env=environment)
                self.run_tool([str(self.seed), mode, str(output), str(valid), str(empty)],
                              expected=3, env=environment)
                self.assertEqual(output.read_bytes(), sentinel)
        self.run_tool([str(self.seed), "--project", str(output)] + [str(valid)] * 65,
                      expected=1, env=environment)
        self.assertEqual(output.read_bytes(), sentinel)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_resolved_mode_rejects_unknown_suffixes_before_output(self):
        """Every resolved option requires an exact terminator after the suffix."""
        first = self.directory / "resolved_arg_first.sotlas"
        second = self.directory / "resolved_arg_second.sotlas"
        first.write_text("module gate::first; fn source_fn() -> u32 { return 42; }")
        second.write_text(
            "module gate::second; pub fn main_entry() -> u32 { return source_fn(); }"
        )
        output = self.directory / "resolved_arg_preserve"
        sentinel = b"original output is never truncated on bad CLI spelling"
        output.write_bytes(sentinel)
        environment = {"PATH": str(self.directory / "no-tools")}
        for option in ("--project-resolv", "--project-resolve-other",
                       "--project-resolve-object-extra",
                       "--project-resolve-compiler-extra"):
            with self.subTest(option=option):
                self.run_tool([str(self.seed), option, str(output),
                               str(first), str(second)], expected=1, env=environment)
                self.assertEqual(output.read_bytes(), sentinel)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_cli_legacy_paths_survive_resolved_dispatch(self):
        """Certified flat project/executable/object modes remain fully functional."""
        first = self.directory / "cli_math.sotlas"
        second = self.directory / "cli_app.sotlas"
        first.write_text("module gate::math; fn cli_answer() -> u32 { return 42; }")
        second.write_text(
            "module gate::app; pub fn main_entry() -> u32 { return cli_answer(); }"
        )
        env = {"PATH": str(self.directory / "no-tools")}
        exe = self.directory / "cli_legacy_exe"
        self.run_tool([str(self.seed), "--project", str(exe),
                       str(first), str(second)], env=env)
        self.run_tool([str(exe)], expected=42, env=env)
        obj = self.directory / "cli_legacy.o"
        self.run_tool([str(self.seed), "--project-object", str(obj),
                       str(first), str(second)], env=env)
        self.assertEqual(obj.read_bytes()[:4], b"\x7fELF")
        output = self.directory / "cli_preserved"
        output.write_bytes(b"keep artifact")
        self.run_tool([str(self.seed), "--project", str(output),
                       str(first), str(self.directory / "missing.sotlas")],
                      expected=2, env=env)
        self.assertEqual(output.read_bytes(), b"keep artifact")

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_resolved_project_topological_sort_and_exact_native_object(self):
        """Native resolver orders forward references and strips only real import tokens."""
        math = self.directory / "resolve_math.sotlas"
        bridge = self.directory / "resolve_bridge.sotlas"
        app = self.directory / "resolve_app.sotlas"
        math.write_text("module gate::math;\nfn base_answer() -> u32 { return 40; }\n")
        bridge.write_text(
            "module gate::bridge;\nimport gate::math::*;\n"
            "fn add_two() -> u32 { return base_answer() + 2; }\n"
        )
        app.write_text(
            "module gate::app;\nimport gate::bridge::*;\n"
            'pub fn main_entry() -> u32 { return add_two(); }\n'
        )
        environment = {"PATH": str(self.directory / "no-tools")}
        sources = [app, bridge, math]  # deliberately reversed dependencies
        executable = self.directory / "resolved_executable"
        self.run_tool([str(self.seed), "--project-resolve", str(executable),
                       *map(str, sources)], 180, env=environment)
        self.run_tool([str(executable)], expected=42, env=environment)
        native = self.directory / "resolved_native.o"
        hosted = self.directory / "resolved_hosted.o"
        merged = self.directory / "resolved_reference.sotlas"
        merged.write_bytes(b"".join(
            src.read_bytes().replace(b"import gate::math::*;", b"").replace(
                b"import gate::bridge::*;", b"") + b"\n"
            for src in (math, bridge, app)
        ))
        self.run_tool([str(self.seed), "--project-resolve-object", str(native),
                       *map(str, sources)], 180, env=environment)
        self.run_tool([str(self.producer), "--compile-obj", str(merged), str(hosted)], 180)
        self.assertEqual(native.read_bytes(), hosted.read_bytes())

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_discovers_module_files_from_entry_and_root(self):
        root = self.directory / "discovered"
        (root / "gate").mkdir(parents=True)
        dependency = root / "gate/math.sotlas"
        bridge = root / "gate/bridge.sotlas"
        entry = root / "gate/app.sotlas"
        dependency.write_text("module gate::math; fn base() -> u32 { return 40; }")
        bridge.write_text("module gate::bridge; import gate::math::*; fn add() -> u32 { return base() + 2; }")
        entry.write_text("module gate::app; import gate::bridge::*; pub fn main_entry() -> u32 { return add(); }")
        environment = {"PATH": str(self.directory / "no-tools")}
        executable = self.directory / "discovered_app"
        self.run_tool([str(self.seed), "--build", str(executable), str(root), str(entry)], 180, env=environment)
        self.run_tool([str(executable)], expected=42, env=environment)
        discovered = self.directory / "discovered.o"
        explicit = self.directory / "explicit.o"
        self.run_tool([str(self.seed), "--build-obj", str(discovered), str(root), str(entry)], 180, env=environment)
        self.run_tool([str(self.seed), "--project-resolve-object", str(explicit), str(entry), str(bridge), str(dependency)], 180, env=environment)
        self.assertEqual(discovered.read_bytes(), explicit.read_bytes())
        preserved = self.directory / "discovery_preserved"
        preserved.write_bytes(b"keep output")
        dependency.unlink()
        self.run_tool([str(self.seed), "--build", str(preserved), str(root), str(entry)], expected=2, env=environment)
        self.assertEqual(preserved.read_bytes(), b"keep output")
        dependency.write_text("module gate::math; import gate::app::*; fn base() -> u32 { return 40; }")
        self.run_tool([str(self.seed), "--build", str(preserved), str(root), str(entry)], expected=12, env=environment)
        self.assertEqual(preserved.read_bytes(), b"keep output")

    def test_native_bundle_reproducibility_and_static_seed_contract(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("native_packager", ROOT / "packaging/native_linux.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        first = self.directory / "bundle_a/native"
        second = self.directory / "bundle_b/native"
        archive_a = module.assemble(self.seed, first, "1.0.0rc1")
        archive_b = module.assemble(self.seed, second, "1.0.0rc1")
        self.assertEqual(archive_a.read_bytes(), archive_b.read_bytes())
        self.assertEqual((first / "bin/sotlas-native").read_bytes(), self.seed.read_bytes())
        self.assertFalse(list(first.rglob("*.py")))
        fake = self.directory / "invalid_seed"
        fake.write_bytes(b"not an ELF compiler")
        with self.assertRaises(ValueError):
            module.assemble(fake, self.directory / "bad_bundle", "1.0.0rc1")

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_installs_native_bundle_without_host_language_tools(self):
        import importlib.util
        import shutil
        spec = importlib.util.spec_from_file_location("native_packager", ROOT / "packaging/native_linux.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        bundle = self.directory / "install_bundle"
        module.assemble(self.seed, bundle, "1.0.0rc1")
        utilities = self.directory / "system_utilities"
        utilities.mkdir()
        for name in ("uname", "find", "sha256sum", "cut", "grep", "mkdir", "cp", "chmod"):
            (utilities / name).symlink_to(shutil.which(name))
        environment = {"PATH": str(utilities)}
        installed = self.directory / "installed_native"
        self.run_tool(["/bin/bash", str(bundle / "install-native.sh"), str(bundle), str(installed)], env=environment)
        source = self.directory / "installed_sample.sotlas"
        source.write_text("module gate; pub fn main_entry() -> u32 { return 42; }")
        output = self.directory / "installed_sample"
        self.run_tool([str(installed / "bin/sotlas-native"), str(source), str(output)], env={"PATH": str(self.directory / "no-tools")})
        self.run_tool([str(output)], expected=42, env={"PATH": str(self.directory / "no-tools")})
        (bundle / "bin/sotlas-native").write_bytes(b"tampered compiler")
        rejected = self.directory / "rejected_install"
        result = subprocess.run(["/bin/bash", str(bundle / "install-native.sh"), str(bundle), str(rejected)], env=environment, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(rejected.exists())

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_resolved_project_accepts_contextual_keyword_segments(self):
        """Keywords remain namespace identifiers; comments and strings are not imports."""
        dependency = self.directory / "keyword_dependency.sotlas"
        entry = self.directory / "keyword_entry.sotlas"
        dependency.write_text(
            "module system::gate;\n"
            "// import missing::comment::*;\n"
            'fn keyword_answer() -> u32 { let text: *const u8 = "import missing::string::*;"; return 42; }\n',
            encoding="utf-8",
        )
        entry.write_text(
            "module gate::system;\nimport system::gate::*;\n"
            "pub fn main_entry() -> u32 { return keyword_answer(); }\n",
            encoding="utf-8",
        )
        output = self.directory / "keyword_project"
        environment = {"PATH": str(self.directory / "no-tools")}
        self.run_tool([str(self.seed), "--project-resolve", str(output),
                       str(entry), str(dependency)], 180, env=environment)
        self.run_tool([str(output)], expected=42, env=environment)
        dependency.write_text("module system::42; fn keyword_answer() -> u32 { return 42; }")
        output.write_bytes(b"preserve invalid-path output")
        self.run_tool([str(self.seed), "--project-resolve", str(output),
                       str(entry), str(dependency)], expected=12, env=environment)
        self.assertEqual(output.read_bytes(), b"preserve invalid-path output")

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_resolved_project_rejects_broken_dependency_graph_without_writing(self):
        """Duplicate, missing, cyclic and unsupported imports are fail-closed."""
        output = self.directory / "resolved_preserved"
        sentinel = b"native dependency validation must not touch this file"
        output.write_bytes(sentinel)
        environment = {"PATH": str(self.directory / "no-tools")}
        a = self.directory / "resolve_graph_a.sotlas"
        b = self.directory / "resolve_graph_b.sotlas"
        cases = (
            ("missing", "module gate::a; import gate::absent::*; fn fa() -> u32 { return 1; }",
             "module gate::b; fn fb() -> u32 { return 2; }"),
            ("duplicate", "module gate::a; fn fa() -> u32 { return 1; }",
             "module gate::a; fn fb() -> u32 { return 2; }"),
            ("cycle", "module gate::a; import gate::b::*; fn fa() -> u32 { return 1; }",
             "module gate::b; import gate::a::*; fn fb() -> u32 { return 2; }"),
            ("self_import", "module gate::a; import gate::a::*; fn fa() -> u32 { return 1; }",
             "module gate::b; fn fb() -> u32 { return 2; }"),
            ("duplicate_import", "module gate::a; import gate::b::*; import gate::b::*; fn fa() -> u32 { return 1; }",
             "module gate::b; fn fb() -> u32 { return 2; }"),
            ("alias_unsupported", "module gate::a; import gate::b as weird; fn fa() -> u32 { return 1; }",
             "module gate::b; fn fb() -> u32 { return 2; }"),
        )
        for description, first, second in cases:
            with self.subTest(case=description):
                a.write_text(first)
                b.write_text(second)
                self.run_tool([str(self.seed), "--project-resolve", str(output),
                               str(a), str(b)], 120, expected=12, env=environment)
                self.assertEqual(output.read_bytes(), sentinel)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_resolved_original_modules_rebuild_identical_native_compiler(self):
        """No host-side source merge is used by either native compiler generation."""
        module_root = ROOT / "bootstrap/sotlas/native_compiler"
        names = ("token", "ast", "lexer", "parser", "sema", "backend/target_ir",
                 "backend/lower_scalar", "backend/x86_64_scalar")
        sources = [module_root / (name + ".sotlas") for name in names]
        sources.append(ROOT / "bootstrap/sotlas/native_driver/linux.sotlas")
        environment = {"PATH": str(self.directory / "no-tools")}
        native_stage2 = self.directory / "resolved_stage2"
        native_stage3 = self.directory / "resolved_stage3"
        self.run_tool([str(self.seed), "--project-resolve-compiler",
                       str(native_stage2), *map(str, sources)], 600, env=environment)
        self.run_tool([str(native_stage2), "--project-resolve-compiler",
                       str(native_stage3), *map(str, sources)], 600, env=environment)
        self.assertEqual(native_stage2.read_bytes(), native_stage3.read_bytes())
        self.assertEqual(self.run_tool([str(native_stage3), "--compare", str(native_stage2), str(native_stage3)], env=environment).stdout, b"byte-identical\n")
        self.assertEqual(self.run_tool([str(native_stage2), "--fingerprint", str(native_stage2)], env=environment).stdout,
                         self.run_tool([str(native_stage3), "--fingerprint", str(native_stage3)], env=environment).stdout)
        self.run_tool([str(native_stage3), "--verify-seed", str(native_stage3)], env=environment)
        self.run_tool([str(native_stage3), "--self-test"], env=environment)
        self.run_tool(["/bin/bash", str(ROOT / "tests/native/match_ranges/verify.sh"),
                       str(native_stage3), str(self.directory / "match range cases")], 120)
        self.run_tool(["/bin/bash", str(ROOT / "tests/native/large_modules/verify.sh"),
                       str(native_stage3), str(self.directory / "large module cases")], 120)
        from native_calculator_gate import verify_calculator
        verify_calculator(native_stage3, self.directory / "calculator cases")
        from native_numeric_gate import verify_numeric_pipeline
        verify_numeric_pipeline(native_stage3, self.directory / "numeric pipeline cases")
        from native_numeric_gate import verify_text_pipeline
        verify_text_pipeline(native_stage3, self.directory / "text pipeline cases")
        from native_numeric_gate import verify_text_buffer
        verify_text_buffer(native_stage3, self.directory / "text buffer cases")
        from native_numeric_gate import verify_arena_text
        verify_arena_text(native_stage3, self.directory / "arena text cases")
        from native_numeric_gate import verify_pool_text
        verify_pool_text(native_stage3, self.directory / "pool text cases")
        from native_numeric_gate import verify_config_map
        verify_config_map(native_stage3, self.directory / "config map cases")
        from native_numeric_gate import verify_record_storage
        verify_record_storage(native_stage3, self.directory / "record storage cases")
        from native_numeric_gate import verify_projected_storage
        verify_projected_storage(native_stage3, self.directory / "projected storage cases")
        from native_numeric_gate import verify_layout_queries
        verify_layout_queries(native_stage3, self.directory / "layout query cases")
        from native_numeric_gate import verify_packed_records
        verify_packed_records(native_stage3, self.directory / "packed record cases")
        from native_numeric_gate import verify_array_dimensions
        verify_array_dimensions(native_stage3, self.directory / "array dimension cases")
        from native_numeric_gate import verify_named_dimensions
        verify_named_dimensions(native_stage3, self.directory / "named dimension cases")
        from native_numeric_gate import verify_tagged_results
        verify_tagged_results(native_stage3, self.directory / "tagged result cases")
        from native_numeric_gate import verify_payload_tags
        verify_payload_tags(native_stage3, self.directory / "payload tag cases")
        from native_numeric_gate import verify_array_iteration
        verify_array_iteration(native_stage3, self.directory / "array iteration cases")
        from native_numeric_gate import verify_optional
        verify_optional(native_stage3, self.directory / "optional value cases")
        from native_numeric_gate import verify_pattern_control
        verify_pattern_control(native_stage3, self.directory / "pattern control cases")
        from native_numeric_gate import verify_error_composition
        verify_error_composition(native_stage3, self.directory / "error composition cases")
        from native_numeric_gate import verify_pattern_values
        verify_pattern_values(native_stage3, self.directory / "pattern value cases")
        from native_numeric_gate import verify_aggregate_constants
        verify_aggregate_constants(native_stage3, self.directory / "aggregate constant cases")
        from native_numeric_gate import verify_numeric_projection
        verify_numeric_projection(native_stage3, self.directory / "numeric projection cases")
        from native_kernel_gate import verify_kernel_image
        verify_kernel_image(native_stage3,self.directory / "kernel boot cases",
                            run_qemu=os.environ.get('SOTLAS_REQUIRE_KERNEL_BOOT')=='1')
        verify_kernel_image(native_stage3,self.directory / "kernel interrupt cases",
                            run_qemu=os.environ.get('SOTLAS_REQUIRE_KERNEL_BOOT')=='1',interrupts=True)
        # Preserve spaces: QEMU's Multiboot module parser must receive a safe
        # basename from the build directory, not a whitespace-delimited path.
        verify_kernel_image(native_stage3,self.directory / "kernel memory cases",
                            run_qemu=os.environ.get('SOTLAS_REQUIRE_KERNEL_BOOT')=='1',memory=True)
        verify_kernel_image(native_stage3,self.directory / "kernel heap cases",
                            run_qemu=os.environ.get('SOTLAS_REQUIRE_KERNEL_BOOT')=='1',heap=True)
        verify_kernel_image(native_stage3,self.directory / "kernel collection cases",
                            run_qemu=os.environ.get('SOTLAS_REQUIRE_KERNEL_BOOT')=='1',collections=True)
        verify_kernel_image(native_stage3,self.directory / "kernel virtual memory cases",
                            run_qemu=os.environ.get('SOTLAS_REQUIRE_KERNEL_BOOT')=='1',vm=True)
        verify_kernel_image(native_stage3,self.directory / "kernel foundation cases",
                            run_qemu=os.environ.get('SOTLAS_REQUIRE_KERNEL_BOOT')=='1',foundation=True)
        from native_numeric_gate import verify_heap_text
        verify_heap_text(native_stage3,self.directory / "heap text cases")
        from native_numeric_gate import verify_word_map
        verify_word_map(native_stage3,self.directory / "word map cases")
        from native_ui_gate import verify_ui
        verify_ui(native_stage3, self.directory / "ui cases")
        source = self.directory / "resolved_stage3_example.sotlas"
        source.write_bytes((ROOT / "examples/native_float_profile.sotlas").read_bytes())
        output = self.directory / "resolved_stage3_example"
        self.run_tool([str(native_stage3), "--check", str(source)], env=environment)
        self.run_tool([str(native_stage3), "--check-build", str(self.directory), str(source)], env=environment)
        windows = self.directory / "resolved_stage3_windows.exe"
        self.run_tool([str(native_stage3), str(source), str(windows), "--windows"], env=environment)
        reference_obj = self.directory / "resolved_stage3_windows.o"
        reference_pe = self.directory / "resolved_stage3_windows_reference.exe"
        self.run_tool([str(self.producer), "--compile-obj", str(source), str(reference_obj)])
        self.run_tool([str(self.producer), "--link-pe", str(reference_obj), str(reference_pe), "main_entry"])
        self.assertEqual(windows.read_bytes(), reference_pe.read_bytes())
        self.run_tool([str(native_stage3), str(source), str(output)], 120, env=environment)
        self.run_tool([str(output)], expected=42, env=environment)

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_invalid_input_does_not_truncate_existing_output(self):
        source = self.directory / "invalid.sotlas"
        source.write_text("module gate; pub fn main_entry() -> u32 { return 4294967296; }")
        output = self.directory / "preserved"
        output.write_bytes(b"preserve this artifact")
        self.run_tool([str(self.seed), str(source), str(output)], expected=6)
        self.assertEqual(output.read_bytes(), b"preserve this artifact")
        self.run_tool([str(self.seed)], expected=1)
        self.run_tool([str(self.seed), str(source), str(output), "--unknown"], expected=1)
        self.run_tool([str(self.seed), str(self.directory / "missing.sotlas"), str(output)], expected=2)
        source.write_text("module gate; import missing::*; pub fn main_entry() -> u32 { return 42; }")
        self.run_tool([str(self.seed), str(source), str(output)], expected=12)
        self.assertEqual(output.read_bytes(), b"preserve this artifact")

    @unittest.skipUnless(LINUX_X64, "execution requires Linux x86-64")
    def test_native_stage2_stage3_fixed_point_and_self_object_equivalence(self):
        merged = self.directory / "compiler_merged.sotlas"
        merged.write_bytes(merged_native_driver_source())
        environment = {"PATH": str(self.directory / "no-tools")}
        reference = self.directory / "reference.o"
        native = self.directory / "native.o"
        self.run_tool([str(self.producer), "--compile-obj", str(merged), str(reference)], 180)
        self.run_tool([str(self.seed), str(merged), str(native), "--compiler-object"], 600, env=environment)
        self.assertEqual(reference.read_bytes(), native.read_bytes())
        stage2, stage3 = self.directory / "stage2", self.directory / "stage3"
        self.run_tool([str(self.seed), str(merged), str(stage2), "--compiler"], 600, env=environment)
        self.run_tool([str(stage2), str(merged), str(stage3), "--compiler"], 600, env=environment)
        self.assertEqual(stage2.read_bytes(), stage3.read_bytes())
        print("Native Linux fixed point:", hashlib.sha256(stage2.read_bytes()).hexdigest())
        source = self.directory / "stage3_sample.sotlas"
        source.write_text("module gate; pub fn main_entry() -> u32 { return 42; }")
        binary = self.directory / "stage3_sample"
        self.run_tool([str(stage3), str(source), str(binary)], env=environment)
        self.run_tool([str(binary)], expected=42, env=environment)

    def test_binary_string_escape_payload_and_malformed_hex_rejection(self):
        import struct
        source = self.directory / "hex.sotlas"
        source.write_text(r'module gate; pub fn main_entry() -> u32 { let data: *const u8 = "\x00\x01\x7f\xFF\xab"; return 0; }')
        output = source.with_suffix(".o")
        self.run_tool([str(self.producer), "--compile-obj", str(source), str(output)])
        data = output.read_bytes()
        headers = struct.unpack_from("<Q", data, 40)[0]
        payloads = []
        for index in range(struct.unpack_from("<H", data, 60)[0]):
            header = headers + index * 64
            section_type = struct.unpack_from("<I", data, header + 4)[0]
            flags = struct.unpack_from("<Q", data, header + 8)[0]
            if section_type == 1 and flags == 2:
                start, length = struct.unpack_from("<QQ", data, header + 24)
                payloads.append(data[start:start + length])
        self.assertIn(b"\x00\x01\x7f\xff\xab\x00", payloads)
        for literal in (r'"\xQ0"', r'"\x4"'):
            bad = self.directory / ("bad_hex_" + str(len(literal)) + ".sotlas")
            bad.write_text("module gate; pub fn main_entry() -> u32 { let data: *const u8 = " + literal + "; return 0; }")
            result = self.run_tool([str(self.producer), "--compile-obj", str(bad), str(bad.with_suffix('.o'))], expected=10)
            self.assertFalse(bad.with_suffix('.o').exists(), result.stderr)

    def test_malformed_kernel_adapter_and_process_entry_signatures_fail(self):
        for name, body in (
            ("syscall", "@extern(C) fn sotlas_linux_write(fd: u64, data: u64, n: u64) -> i64; "
             "pub fn main_entry() -> u32 { let r: i64 = sotlas_linux_write(1, 0, 0); return r as u32; }"),
            ("entry", "pub fn sotlas_linux_main(argc: u32) -> u32 { return argc; }"),
        ):
            with self.subTest(name=name):
                source = self.directory / (name + ".sotlas")
                output = source.with_suffix(".o")
                source.write_text("module gate; " + body)
                self.run_tool([str(self.producer), "--compile-obj", str(source), str(output)], expected=10)
                self.assertFalse(output.exists())




    @unittest.skipUnless(LINUX_X64, "requires native platform execution")
    def test_project_diagnostics_map_original_files_after_import_removal(self):
        environment={"PATH":str(self.directory/"no-tools")}
        root=self.directory/'project diagnostics';namespace=root/'app';namespace.mkdir(parents=True)
        entry=namespace/'main.sotlas';dependency=namespace/'base.sotlas';output=root/'preserved output'
        good_dependency='module app::base;\nfn number()->u32{return 21;}\n'
        good_entry='module app::main;\nimport app::base::*;\n\npub fn main_entry()->u32{\n    return number()*2;\n}\n'
        cases=(('let target:u32=0;',5,5,9,b'expected identifier'),('return absent;',6,5,12,b'semantic error'))
        for statement,code,line,column,message in cases:
            dependency.write_text(good_dependency,encoding='utf-8')
            text='module app::main;\nimport app::base::*;\n\npub fn main_entry()->u32{\n    '+statement+'\n}\n'
            entry.write_text(text,encoding='utf-8')
            commands=(['--check-build',str(root),str(entry)],['--build',str(output),str(root),str(entry)],
                      ['--project-resolve-object',str(output),str(entry),str(dependency)])
            for arguments in commands:
                with self.subTest(statement=statement,mode=arguments[0]):
                    output.write_bytes(b'preserve')
                    result=self.run_tool([str(self.seed),*arguments],expected=code,env=environment)
                    self.assertIn(f'{entry}:{line}:{column}: '.encode(),result.stderr)
                    self.assertIn(message,result.stderr);self.assertIn(statement.encode(),result.stderr)
                    self.assertNotIn(b'<native-project>',result.stderr);self.assertEqual(output.read_bytes(),b'preserve')
            entry.write_text(text.replace('import app::base::*;',''),encoding='utf-8')
            output.write_bytes(b'preserve')
            result=self.run_tool([str(self.seed),'--project-object',str(output),str(dependency),str(entry)],expected=code,env=environment)
            self.assertIn(f'{entry}:{line}:{column}: '.encode(),result.stderr)
            self.assertEqual(output.read_bytes(),b'preserve')
        entry.write_text(good_entry,encoding='utf-8')
        dependency.write_text('module app::base;\nfn number()->u32{\n    return absent;\n}\n',encoding='utf-8')
        output.write_bytes(b'preserve')
        result=self.run_tool([str(self.seed),'--build',str(output),str(root),str(entry)],expected=6,env=environment)
        self.assertIn(f'{dependency}:3:12: '.encode().replace(bytes([92]),b'/'),result.stderr.replace(bytes([92]),b'/'))
        self.assertIn(b'return absent;',result.stderr);self.assertEqual(output.read_bytes(),b'preserve')


if __name__ == "__main__":
    unittest.main()
