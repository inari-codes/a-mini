use amini_vm::bytecode::decode_bytecode_value;
use amini_vm::{decode_bytecode, BytecodeProgram, Host, RuntimeLimits, Value, Vm};
use serde_json::Value as JsonValue;
use std::collections::HashMap;
use std::env;
use std::fs;
use std::process::ExitCode;
use std::time::Instant;

struct StdoutHost;

impl Host for StdoutHost {
    fn output(&mut self, value: &Value) {
        println!("{value}");
    }
}

struct FixtureHost {
    output: Vec<JsonValue>,
    modules: HashMap<String, JsonValue>,
}

impl Host for FixtureHost {
    fn output(&mut self, value: &Value) {
        self.output.push(value.to_json());
    }

    fn utc_now(&mut self) -> String {
        "2024-01-01T00:00:00Z".to_string()
    }

    fn load_module(&mut self, path: &str) -> Result<BytecodeProgram, String> {
        let raw = self
            .modules
            .get(path)
            .ok_or_else(|| format!("Missing module '{path}'"))?;
        decode_bytecode_value(raw)
    }
}

struct BenchHost {
    last: Option<Value>,
}

impl Host for BenchHost {
    fn output(&mut self, value: &Value) {
        self.last = Some(value.clone());
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        eprintln!("Usage:");
        eprintln!("  amini-rs run [--no-jit] [--max-steps N] <file.amb>");
        eprintln!("  amini-rs parity [--no-jit] <fixtures.json>");
        eprintln!("  amini-rs bench [--no-jit] [--iters N] <file.amb>");
        return ExitCode::FAILURE;
    }

    let cmd = args[1].as_str();
    let rest = &args[2..];

    let mut enable_jit = true;
    let mut max_steps: u64 = 100_000;
    let mut iters: usize = 10;
    let mut positional = Vec::new();
    let mut i = 0;
    while i < rest.len() {
        match rest[i].as_str() {
            "--no-jit" => enable_jit = false,
            "--max-steps" => {
                i += 1;
                if let Some(v) = rest.get(i).and_then(|s| s.parse().ok()) {
                    max_steps = v;
                }
            }
            "--iters" => {
                i += 1;
                if let Some(v) = rest.get(i).and_then(|s| s.parse().ok()) {
                    iters = v;
                }
            }
            other => positional.push(other.to_string()),
        }
        i += 1;
    }

    match cmd {
        "run" => {
            let Some(path) = positional.first() else {
                eprintln!("Missing bytecode file");
                return ExitCode::FAILURE;
            };
            let text = match fs::read_to_string(path) {
                Ok(t) => t,
                Err(e) => {
                    eprintln!("Failed to read {path}: {e}");
                    return ExitCode::FAILURE;
                }
            };
            let prog = match decode_bytecode(&text) {
                Ok(p) => p,
                Err(e) => {
                    eprintln!("Invalid bytecode: {e}");
                    return ExitCode::FAILURE;
                }
            };
            let mut host = StdoutHost;
            let mut limits = RuntimeLimits::default();
            limits.enable_jit = enable_jit;
            limits.max_steps = max_steps;
            let mut vm = Vm::new(&mut host, limits);
            if let Err(e) = vm.run(&prog) {
                eprintln!("Runtime error: {e}");
                return ExitCode::FAILURE;
            }
            ExitCode::SUCCESS
        }
        "parity" => {
            let Some(path) = positional.first() else {
                eprintln!("Missing fixtures JSON file");
                return ExitCode::FAILURE;
            };
            run_parity(path, enable_jit)
        }
        "bench" => {
            let Some(path) = positional.first() else {
                eprintln!("Missing bytecode file");
                return ExitCode::FAILURE;
            };
            run_bench(path, enable_jit, iters)
        }
        other => {
            eprintln!("Unknown command: {other}");
            ExitCode::FAILURE
        }
    }
}

fn run_parity(path: &str, enable_jit: bool) -> ExitCode {
    let text = match fs::read_to_string(path) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("Failed to read {path}: {e}");
            return ExitCode::FAILURE;
        }
    };
    let cases: Vec<JsonValue> = match serde_json::from_str(&text) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("Invalid fixtures JSON: {e}");
            return ExitCode::FAILURE;
        }
    };

    let mut passed = 0usize;
    let skipped = 0usize;
    let mut failed = 0usize;

    for case in cases {
        let name = case.get("name").and_then(|v| v.as_str()).unwrap_or("?");
        let expected = case.get("output").cloned().unwrap_or(JsonValue::Array(vec![]));
        let mut modules = HashMap::new();
        if let Some(mobj) = case.get("modules").and_then(|v| v.as_object()) {
            for (k, v) in mobj {
                modules.insert(k.clone(), v.clone());
            }
        }
        let prog = match case.get("bytecode").map(decode_bytecode_value) {
            Some(Ok(p)) => p,
            Some(Err(e)) => {
                eprintln!("FAIL {name}: decode error: {e}");
                failed += 1;
                continue;
            }
            None => {
                eprintln!("FAIL {name}: missing bytecode");
                failed += 1;
                continue;
            }
        };

        let mut host = FixtureHost {
            output: Vec::new(),
            modules,
        };
        let mut limits = RuntimeLimits::default();
        limits.enable_jit = enable_jit;
        let mut vm = Vm::new(&mut host, limits);
        match vm.run(&prog) {
            Ok(_) => {
                let got = JsonValue::Array(host.output);
                if got == expected {
                    println!("PASS {name}");
                    passed += 1;
                } else {
                    eprintln!("FAIL {name}: expected {expected}, got {got}");
                    failed += 1;
                }
            }
            Err(e) => {
                eprintln!("FAIL {name}: {e}");
                failed += 1;
            }
        }
    }

    println!("\nParity summary: {passed} passed, {skipped} skipped, {failed} failed");
    if failed == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}

fn run_bench(path: &str, enable_jit: bool, iters: usize) -> ExitCode {
    let text = match fs::read_to_string(path) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("Failed to read {path}: {e}");
            return ExitCode::FAILURE;
        }
    };
    let prog = match decode_bytecode(&text) {
        Ok(p) => p,
        Err(e) => {
            eprintln!("Invalid bytecode: {e}");
            return ExitCode::FAILURE;
        }
    };

    let mut host = BenchHost { last: None };
    let mut limits = RuntimeLimits::default();
    limits.enable_jit = enable_jit;
    limits.max_steps = 50_000_000;

    // Warmup & keep VM alive so steady-state benchmark reuses JIT-compiled loops.
    let mut vm = Vm::new(&mut host, limits.clone());
    if let Err(e) = vm.run(&prog) {
        eprintln!("Warmup error: {e}");
        return ExitCode::FAILURE;
    }

    let start = Instant::now();
    let mut total_steps = 0u64;
    for _ in 0..iters {
        vm.reset_steps();
        if let Err(e) = vm.run(&prog) {
            eprintln!("Bench error: {e}");
            return ExitCode::FAILURE;
        }
        total_steps += vm.steps();
    }
    let elapsed = start.elapsed();
    #[cfg(feature = "jit")]
    let (compiled, invocations) = (vm.jit_compiled_count, vm.jit_invocations);
    let per_iter_us = elapsed.as_secs_f64() * 1e6 / iters as f64;
    let out = host
        .last
        .as_ref()
        .map(|v| v.to_output_string())
        .unwrap_or_default();
    print!(
        "mode={} iters={iters} avg={per_iter_us:.2} µs/iter avg_steps={} result={}",
        if enable_jit { "jit" } else { "vm" },
        total_steps / iters as u64,
        out
    );
    #[cfg(feature = "jit")]
    print!(" jit_compiled={compiled} jit_invocations={invocations}");
    println!();
    ExitCode::SUCCESS
}
