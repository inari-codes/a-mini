use crate::async_rt::AsyncRt;
use crate::builtins::call_builtin;
use crate::bytecode::{BinaryOp, BytecodeProgram, Instr, Op, UnaryOp};
#[cfg(feature = "jit")]
use crate::jit::{
    CompiledIntFn, CompiledLoop, JitEngine, JIT_BAILOUT, JIT_CALL_DEPTH, JIT_OK, JIT_OUT_OF_STEPS,
};
use crate::value::Value;
use indexmap::IndexMap;
use std::collections::HashMap;
use std::fmt;
use std::rc::Rc;
use std::time::{Duration, Instant};

/// Host services abstraction (mirrors Python/Kotlin host boundary).
pub trait Host {
    fn output(&mut self, value: &Value);
    fn utc_now(&mut self) -> String {
        "1970-01-01T00:00:00Z".to_string()
    }
    fn load_module(&mut self, path: &str) -> Result<BytecodeProgram, String> {
        Err(format!("Module loading not available for '{path}'"))
    }
}

#[derive(Clone, Debug)]
pub struct RuntimeLimits {
    pub max_steps: u64,
    pub max_call_depth: usize,
    pub max_expression_depth: usize,
    pub max_collection_items: usize,
    pub max_string_bytes: usize,
    pub enable_jit: bool,
    pub jit_threshold: u32,
}

impl Default for RuntimeLimits {
    fn default() -> Self {
        Self {
            max_steps: 100_000,
            max_call_depth: 64,
            max_expression_depth: 128,
            max_collection_items: 100_000,
            max_string_bytes: 1_048_576,
            enable_jit: true,
            jit_threshold: 3,
        }
    }
}

#[derive(Clone, Debug)]
pub struct VmError {
    pub message: String,
    pub line: u32,
    pub col: u32,
}

impl VmError {
    pub fn new(message: impl Into<String>, line: u32, col: u32) -> Self {
        Self {
            message: message.into(),
            line,
            col,
        }
    }
}

impl fmt::Display for VmError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.line > 0 {
            write!(f, "{} (line {}, col {})", self.message, self.line, self.col)
        } else {
            f.write_str(&self.message)
        }
    }
}

impl std::error::Error for VmError {}

/// Result of executing a frame: either it completed with a value, or it
/// yielded control to the driver to wait for an async event.
#[derive(Debug)]
enum ExecResult {
    Halt(Value),
    Yielded { pc: usize, stack: Vec<Value> },
}

/// Reason the VM yielded control to the async driver.
#[derive(Debug, Clone)]
pub enum YieldReason {
    /// Waiting for a sleep deadline to pass.
    Sleep(Instant),
    /// Waiting for a message on the named event queue.
    Receive(String),
    /// Waiting for a spawned task result.
    Task(u64),
}

/// Outcome of an async builtin call.
enum AsyncBuiltinOut {
    /// Ready: return this value to the caller.
    Value(Value),
    /// Needs to wait: `yield_reason` is set, the frame should yield.
    Yielded,
}

struct TryHandler {
    target: usize,
    error_name: String,
    stack_depth: usize,
    expression_depth: usize,
}

struct ModuleState {
    program: Rc<BytecodeProgram>,
    variables: HashMap<String, Value>,
    active_functions: HashMap<String, String>,
}

enum PreparedTarget {
    User { fn_id: String },
    Module { module: String, fn_id: String },
}

pub struct Vm<'a> {
    host: &'a mut dyn Host,
    limits: RuntimeLimits,
    steps: u64,
    call_depth: usize,
    expression_depth: usize,
    modules: HashMap<String, ModuleState>,
    /// Cooperative async runtime state (`sleep`, `emit`, `receive`, `spawn`,
    /// `await`). Always present; sync programs never touch it.
    async_rt: AsyncRt,
    /// Why the VM last yielded control to the async driver, if any.
    yield_reason: Option<YieldReason>,
    #[cfg(feature = "jit")]
    jit: Option<JitEngine>,
    #[cfg(feature = "jit")]
    loop_hits: HashMap<(u64, usize), u32>,
    #[cfg(feature = "jit")]
    compiled_loops: HashMap<(u64, usize), Option<CompiledLoop>>,
    #[cfg(feature = "jit")]
    fn_hits: HashMap<u64, u32>,
    #[cfg(feature = "jit")]
    compiled_fns: HashMap<u64, Option<CompiledIntFn>>,
    #[cfg(feature = "jit")]
    pub jit_compiled_count: usize,
    #[cfg(feature = "jit")]
    pub jit_invocations: usize,
}

impl<'a> Vm<'a> {
    pub fn new(host: &'a mut dyn Host, limits: RuntimeLimits) -> Self {
        #[cfg(feature = "jit")]
        let jit = if limits.enable_jit {
            JitEngine::new().ok()
        } else {
            None
        };
        Self {
            host,
            limits,
            steps: 0,
            call_depth: 0,
            expression_depth: 0,
            modules: HashMap::new(),
            async_rt: AsyncRt::new(),
            yield_reason: None,
            #[cfg(feature = "jit")]
            jit,
            #[cfg(feature = "jit")]
            loop_hits: HashMap::new(),
            #[cfg(feature = "jit")]
            compiled_loops: HashMap::new(),
            #[cfg(feature = "jit")]
            fn_hits: HashMap::new(),
            #[cfg(feature = "jit")]
            compiled_fns: HashMap::new(),
            #[cfg(feature = "jit")]
            jit_compiled_count: 0,
            #[cfg(feature = "jit")]
            jit_invocations: 0,
        }
    }

    pub fn steps(&self) -> u64 {
        self.steps
    }

    pub fn reset_steps(&mut self) {
        self.steps = 0;
        self.call_depth = 0;
        self.expression_depth = 0;
        self.modules.clear();
    }

    pub fn run(&mut self, program: &BytecodeProgram) -> Result<Value, VmError> {
        let prog = Rc::new(program.clone());
        let mut globals = HashMap::new();
        let mut active_functions = HashMap::new();

        // Saved execution state across yields (pc and operand stack).
        let mut saved_pc: Option<usize> = None;
        let mut saved_stack: Option<Vec<Value>> = None;

        loop {
            match self.exec_frame(
                &prog,
                &prog.code,
                &mut globals,
                &mut None,
                &mut active_functions,
                false,
                0,
                saved_pc,
                saved_stack,
            )? {
                ExecResult::Halt(value) => return Ok(value),
                ExecResult::Yielded { pc, mut stack } => {
                    let value = self.handle_yield_cooperative()?;
                    if let Some(value) = value {
                        stack.push(value);
                    }
                    saved_pc = Some(pc);
                    saved_stack = Some(stack);
                }
            }
        }
    }

    /// Resume execution after a yield by waiting for the async event that
    /// caused it. Returns the value (if any) that should be pushed onto the
    /// operand stack when the frame resumes.
    fn handle_yield_cooperative(&mut self) -> Result<Option<Value>, VmError> {
        match self.yield_reason.take() {
            Some(YieldReason::Sleep(_deadline)) => {
                // Sleep cooperatively: poll in short increments so the driver
                // can check for receive events between sleeps.
                while !self.async_rt.sleep_ready() {
                    let remaining = self
                        .async_rt
                        .sleep_remaining()
                        .unwrap_or(Duration::from_secs(30));
                    let tick = remaining.min(Duration::from_millis(5));
                    std::thread::sleep(tick);
                }
                self.async_rt.clear_sleep();
                Ok(None)
            }
            Some(YieldReason::Receive(queue)) => {
                // Poll the queue in short increments until a message arrives.
                loop {
                    if let Some(value) = self.async_rt.complete_receive(&queue) {
                        return Ok(Some(value));
                    }
                    std::thread::sleep(Duration::from_millis(5));
                }
            }
            Some(YieldReason::Task(id)) => {
                // Poll for the task result.
                loop {
                    if let Some(result) = self.async_rt.task_result(id) {
                        return Ok(Some(result));
                    }
                    std::thread::sleep(Duration::from_millis(5));
                }
            }
            None => Ok(None),
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn exec_frame(
        &mut self,
        program: &Rc<BytecodeProgram>,
        code: &[Instr],
        globals: &mut HashMap<String, Value>,
        locals: &mut Option<HashMap<String, Value>>,
        active_functions: &mut HashMap<String, String>,
        is_function: bool,
        frame_key: u64,
        saved_pc: Option<usize>,
        saved_stack: Option<Vec<Value>>,
    ) -> Result<ExecResult, VmError> {
        let mut stack = saved_stack.unwrap_or_default();
        let mut prepared: Vec<PreparedTarget> = Vec::new();
        let mut handlers: Vec<TryHandler> = Vec::new();
        let mut pc = saved_pc.unwrap_or(0);
        let uses_ticks = program.uses_ticks;

        while pc < code.len() {
            let instr = &code[pc];
            let line = instr.line;
            let col = instr.col;
            let cur_pc = pc;
            pc += 1;

            let result: Result<Option<Value>, VmError> = (|| {
                if matches!(instr.op, Op::Tick) || !uses_ticks {
                    self.steps += 1;
                    if self.steps > self.limits.max_steps {
                        return Err(VmError::new(
                            format!("Execution step limit of {} exceeded", self.limits.max_steps),
                            line,
                            col,
                        ));
                    }
                }

                match &instr.op {
                    Op::Tick | Op::Nop => {}
                    Op::ExprEnter => {
                        self.expression_depth += 1;
                        if self.expression_depth > self.limits.max_expression_depth {
                            self.expression_depth -= 1;
                            return Err(VmError::new(
                                format!(
                                    "Expression depth limit of {} exceeded",
                                    self.limits.max_expression_depth
                                ),
                                line,
                                col,
                            ));
                        }
                    }
                    Op::ExprExit => {
                        if self.expression_depth > 0 {
                            self.expression_depth -= 1;
                        }
                    }
                    Op::Const(v) => {
                        if let Value::Str(s) = v {
                            if s.len() > self.limits.max_string_bytes {
                                return Err(VmError::new(
                                    format!(
                                        "String byte limit of {} exceeded",
                                        self.limits.max_string_bytes
                                    ),
                                    line,
                                    col,
                                ));
                            }
                        }
                        stack.push(v.clone());
                    }
                    Op::Load(name) => {
                        let val = lookup_var(name, globals, locals)
                            .ok_or_else(|| VmError::new(format!("Undefined variable '{name}'"), line, col))?;
                        stack.push(val);
                    }
                    Op::Store(name) => {
                        let val = pop(&mut stack, line, col)?;
                        if let Some(loc) = locals.as_mut() {
                            loc.insert(name.clone(), val);
                        } else {
                            globals.insert(name.clone(), val);
                        }
                    }
                    Op::StoreIndex(name) => {
                        let key = pop(&mut stack, line, col)?;
                        let val = pop(&mut stack, line, col)?;
                        let coll = lookup_var(name, globals, locals)
                            .ok_or_else(|| VmError::new(format!("Undefined variable '{name}'"), line, col))?;
                        store_index(&coll, &key, val, self.limits.max_collection_items, line, col)?;
                    }
                    Op::StoreIndexValue => {
                        let key = pop(&mut stack, line, col)?;
                        let coll = pop(&mut stack, line, col)?;
                        let val = pop(&mut stack, line, col)?;
                        store_index(&coll, &key, val, self.limits.max_collection_items, line, col)?;
                    }
                    Op::CheckCollection(count) => {
                        if *count > self.limits.max_collection_items {
                            return Err(VmError::new(
                                format!(
                                    "Collection item limit of {} exceeded",
                                    self.limits.max_collection_items
                                ),
                                line,
                                col,
                            ));
                        }
                    }
                    Op::List(count) => {
                        let items = take(&mut stack, *count, line, col)?;
                        stack.push(Value::List(Rc::new(std::cell::RefCell::new(items))));
                    }
                    Op::Map(count) => {
                        let values = take(&mut stack, count * 2, line, col)?;
                        let mut map = IndexMap::new();
                        for pair in values.chunks_exact(2) {
                            let k = pair[0].key_string().map_err(|e| VmError::new(e, line, col))?;
                            map.insert(k, pair[1].clone());
                        }
                        stack.push(Value::Map(Rc::new(std::cell::RefCell::new(map))));
                    }
                    Op::MapNew => {
                        stack.push(Value::Map(Rc::new(std::cell::RefCell::new(IndexMap::new()))));
                    }
                    Op::MapSet => {
                        let val = pop(&mut stack, line, col)?;
                        let key = pop(&mut stack, line, col)?;
                        let mapping = pop(&mut stack, line, col)?;
                        let k = key.key_string().map_err(|e| VmError::new(e, line, col))?;
                        match mapping {
                            Value::Map(ref m) => {
                                m.borrow_mut().insert(k, val);
                                stack.push(mapping);
                            }
                            _ => return Err(VmError::new("MAP_SET requires a map", line, col)),
                        }
                    }
                    Op::Get => {
                        let key = pop(&mut stack, line, col)?;
                        let coll = pop(&mut stack, line, col)?;
                        let val = match (&coll, &key) {
                            (Value::List(list), Value::Int(i)) => {
                                let items = list.borrow();
                                let idx = if *i < 0 {
                                    items.len() as i64 + *i
                                } else {
                                    *i
                                };
                                if idx < 0 || idx as usize >= items.len() {
                                    return Err(VmError::new("List index out of range", line, col));
                                }
                                items[idx as usize].clone()
                            }
                            (Value::Str(s), Value::Int(i)) => {
                                let len = s.chars().count() as i64;
                                let idx = if *i < 0 { len + *i } else { *i };
                                if idx < 0 || idx >= len {
                                    return Err(VmError::new("String index out of range", line, col));
                                }
                                let ch = s.chars().nth(idx as usize).unwrap();
                                Value::Str(ch.to_string())
                            }
                            (Value::Map(map), Value::Str(k)) => map
                                .borrow()
                                .get(k)
                                .cloned()
                                .ok_or_else(|| VmError::new(format!("Missing key '{k}'"), line, col))?,
                            _ => {
                                return Err(VmError::new(
                                    format!(
                                        "Invalid collection index ({} with {})",
                                        coll.type_name(),
                                        key.type_name()
                                    ),
                                    line,
                                    col,
                                ))
                            }
                        };
                        stack.push(val);
                    }
                    Op::Unary(op) => {
                        let val = pop(&mut stack, line, col)?;
                        let out = match (op, val) {
                            (UnaryOp::Negate, Value::Int(i)) => Value::Int(-i),
                            (UnaryOp::Negate, Value::Float(f)) => Value::Float(-f),
                            (UnaryOp::Negate, _) => {
                                return Err(VmError::new("Unary minus requires a number", line, col))
                            }
                            (UnaryOp::Not, Value::Bool(b)) => Value::Bool(!b),
                            (UnaryOp::Not, _) => {
                                return Err(VmError::new("'not' requires a boolean", line, col))
                            }
                        };
                        stack.push(out);
                    }
                    Op::Binary(op) => {
                        let right = pop(&mut stack, line, col)?;
                        let left = pop(&mut stack, line, col)?;
                        let out = eval_binary(*op, left, right, self.limits.max_string_bytes, line, col)?;
                        stack.push(out);
                    }
                    Op::AssertBool => {
                        let val = pop(&mut stack, line, col)?;
                        if !matches!(val, Value::Bool(_)) {
                            return Err(VmError::new("Logical operators require booleans", line, col));
                        }
                        stack.push(val);
                    }
                    Op::AssertLogical(op_name) => {
                        let val = pop(&mut stack, line, col)?;
                        if !matches!(val, Value::Bool(_)) {
                            return Err(VmError::new(
                                format!("'{}' requires booleans", op_name.to_lowercase()),
                                line,
                                col,
                            ));
                        }
                        stack.push(val);
                    }
                    Op::DefineFunction { name, fn_id } => {
                        active_functions.insert(name.clone(), fn_id.clone());
                    }
                    Op::PrepareUser(name) => {
                        let fn_id = active_functions
                            .get(name)
                            .cloned()
                            .ok_or_else(|| VmError::new(format!("Undefined function '{name}'"), line, col))?;
                        prepared.push(PreparedTarget::User { fn_id });
                    }
                    Op::PrepareModule { module, name } => {
                        let m = self
                            .modules
                            .get(module)
                            .ok_or_else(|| VmError::new(format!("Unknown module '{module}'"), line, col))?;
                        let fn_id = m
                            .active_functions
                            .get(name)
                            .cloned()
                            .ok_or_else(|| VmError::new(format!("Undefined function '{name}'"), line, col))?;
                        prepared.push(PreparedTarget::Module {
                            module: module.clone(),
                            fn_id,
                        });
                    }
                    Op::Import { path, alias } => {
                        let mod_prog = self
                            .host
                            .load_module(path)
                            .map_err(|e| VmError::new(e, line, col))?;
                        let mod_rc = Rc::new(mod_prog);
                        let mut mod_vars = HashMap::new();
                        let mut mod_fns = HashMap::new();
                        match self.exec_frame(
                            &mod_rc,
                            &mod_rc.code,
                            &mut mod_vars,
                            &mut None,
                            &mut mod_fns,
                            false,
                            0x1000_0000 + self.modules.len() as u64,
                            None,
                            None,
                        )? {
                            ExecResult::Halt(_) => {}
                            ExecResult::Yielded { .. } => {
                                // The yield_reason is already set by the nested
                                // frame; propagate it by returning Ok(None).
                            }
                        }
                        self.modules.insert(
                            alias.clone(),
                            ModuleState {
                                program: mod_rc,
                                variables: mod_vars,
                                active_functions: mod_fns,
                            },
                        );
                    }
                    Op::TryBegin { target, error_name } => {
                        handlers.push(TryHandler {
                            target: *target,
                            error_name: error_name.clone(),
                            stack_depth: stack.len(),
                            expression_depth: self.expression_depth,
                        });
                    }
                    Op::TryEnd => {
                        if handlers.pop().is_none() {
                            return Err(VmError::new("Invalid bytecode exception stack", line, col));
                        }
                    }
                    Op::Call { name, argc } => {
                        if matches!(name.as_str(), "sleep" | "emit" | "receive") {
                            let args = take(&mut stack, *argc, line, col)?;
                            match self.call_async_builtin(name, &args, line, col)? {
                                AsyncBuiltinOut::Value(out) => stack.push(out),
                                AsyncBuiltinOut::Yielded => {
                                    // Put args back on the stack for when we resume.
                                    for arg in args.into_iter().rev() {
                                        stack.push(arg);
                                    }
                                }
                            }
                        } else {
                            let args = take(&mut stack, *argc, line, col)?;
                            let out = call_builtin(name, args, self.host)
                                .map_err(|e| VmError::new(e, line, col))?;
                            stack.push(out);
                        }
                    }
                    Op::CallUser { name, argc } => {
                        let args = take(&mut stack, *argc, line, col)?;
                        let fn_id = active_functions
                            .get(name)
                            .cloned()
                            .ok_or_else(|| VmError::new(format!("Undefined function '{name}'"), line, col))?;
                        let val = self.call_function(
                            program,
                            &fn_id,
                            args,
                            globals,
                            active_functions,
                            line,
                            col,
                        )?;
                        stack.push(val);
                    }
                    Op::CallPrepared { name, argc } => {
                        let args = take(&mut stack, *argc, line, col)?;
                        let target = prepared
                            .pop()
                            .ok_or_else(|| VmError::new(format!("Missing prepared target for '{name}'"), line, col))?;
                        match target {
                            PreparedTarget::User { fn_id } => {
                                let val = self.call_function(
                                    program,
                                    &fn_id,
                                    args,
                                    globals,
                                    active_functions,
                                    line,
                                    col,
                                )?;
                                stack.push(val);
                            }
                            PreparedTarget::Module { .. } => {
                                return Err(VmError::new("Invalid prepared user call", line, col));
                            }
                        }
                    }
                    Op::CallModule { module, name, argc } => {
                        let args = take(&mut stack, *argc, line, col)?;
                        let fn_id = {
                            let m = self
                                .modules
                                .get(module)
                                .ok_or_else(|| VmError::new(format!("Unknown module '{module}'"), line, col))?;
                            m.active_functions
                                .get(name)
                                .cloned()
                                .ok_or_else(|| VmError::new(format!("Undefined function '{name}'"), line, col))?
                        };
                        let val = self.call_module_function(module, &fn_id, args, line, col)?;
                        stack.push(val);
                    }
                    Op::CallModulePrepared { name, argc } => {
                        let args = take(&mut stack, *argc, line, col)?;
                        let target = prepared
                            .pop()
                            .ok_or_else(|| VmError::new(format!("Missing prepared target for '{name}'"), line, col))?;
                        match target {
                            PreparedTarget::Module { module, fn_id } => {
                                let val = self
                                    .call_module_function(&module, &fn_id, args, line, col)?;
                                stack.push(val);
                            }
                            PreparedTarget::User { .. } => {
                                return Err(VmError::new("Invalid prepared module call", line, col));
                            }
                        }
                    }
                    Op::Print => {
                        let val = pop(&mut stack, line, col)?;
                        self.host.output(&val);
                    }
                    Op::Pop => {
                        pop(&mut stack, line, col)?;
                    }
                    Op::Jump(target) => {
                        // Hot back-edge: try Cranelift JIT for tight numeric loops!
                        #[cfg(feature = "jit")]
                        if *target < cur_pc && self.limits.enable_jit && stack.is_empty() {
                            if let Some(new_pc) = self.try_run_jit_loop(
                                frame_key,
                                code,
                                *target,
                                cur_pc,
                                globals,
                                locals,
                                uses_ticks,
                                line,
                                col,
                            )? {
                                pc = new_pc;
                                return Ok(None);
                            }
                        }
                        pc = *target;
                    }
                    Op::JumpFalse(target) => {
                        let val = pop(&mut stack, line, col)?;
                        match val {
                            Value::Bool(b) => {
                                if !b {
                                    pc = *target;
                                }
                            }
                            _ => return Err(VmError::new("Branch condition must be a boolean", line, col)),
                        }
                    }
                    Op::JumpTrue(target) => {
                        let val = pop(&mut stack, line, col)?;
                        match val {
                            Value::Bool(b) => {
                                if b {
                                    pc = *target;
                                }
                            }
                            _ => return Err(VmError::new("Branch condition must be a boolean", line, col)),
                        }
                    }
                    Op::Branch { kind, target } => {
                        let val = pop(&mut stack, line, col)?;
                        match val {
                            Value::Bool(b) => {
                                let should_jump = match kind {
                                    crate::bytecode::BranchKind::If
                                    | crate::bytecode::BranchKind::While
                                    | crate::bytecode::BranchKind::And => !b,
                                    crate::bytecode::BranchKind::Or => b,
                                };
                                if should_jump {
                                    pc = *target;
                                }
                            }
                            _ => return Err(VmError::new(kind.error_message(), line, col)),
                        }
                    }
                    Op::Halt => return Ok(Some(Value::Null)),
                    Op::Return => {
                        if !is_function {
                            return Err(VmError::new(
                                "'return' can only be used inside a function",
                                line,
                                col,
                            ));
                        }
                        let val = pop(&mut stack, line, col)?;
                        return Ok(Some(val));
                    }
                    Op::Throw => {
                        let val = pop(&mut stack, line, col)?;
                        let msg = match val {
                            Value::Str(s) => s,
                            Value::Int(i) => i.to_string(),
                            Value::Float(f) => f.to_string(),
                            Value::Bool(b) => b.to_string(),
                            _ => {
                                return Err(VmError::new(
                                    "throw requires a string, number, or boolean",
                                    line,
                                    col,
                                ))
                            }
                        };
                        return Err(VmError::new(msg, line, col));
                    }
                    Op::Await => {
                        let val = pop(&mut stack, line, col)?;
                        if let Value::Int(id) = val {
                            if let Some(result) = self.async_rt.task_result(id as u64) {
                                stack.push(result);
                            } else {
                                // Task not ready yet: push the id back and yield.
                                stack.push(val);
                                self.yield_reason = Some(YieldReason::Task(id as u64));
                            }
                        } else {
                            stack.push(val);
                        }
                    }
                    Op::Spawn => {
                        let val = pop(&mut stack, line, col)?;
                        let id = self.async_rt.spawn_task(val.clone());
                        stack.push(Value::Int(id as i64));
                    }
                }

                Ok(None)
            })();

            match result {
                Ok(Some(ret)) => return Ok(ExecResult::Halt(ret)),
                Ok(None) => {
                    if self.yield_reason.is_some() {
                        return Ok(ExecResult::Yielded { pc, stack });
                    }
                }
                Err(err) => {
                    if let Some(handler) = handlers.pop() {
                        stack.truncate(handler.stack_depth);
                        self.expression_depth = handler.expression_depth;
                        let formatted = if err.line > 0 {
                            format!("{} at line {}, column {}", err.message, err.line, err.col)
                        } else {
                            err.message
                        };
                        let err_val = Value::Str(formatted);
                        if let Some(loc) = locals.as_mut() {
                            loc.insert(handler.error_name, err_val);
                        } else {
                            globals.insert(handler.error_name, err_val);
                        }
                        pc = handler.target;
                    } else {
                        return Err(err);
                    }
                }
            }
        }

        Ok(ExecResult::Halt(Value::Null))
    }

    #[cfg(feature = "jit")]
    #[allow(clippy::too_many_arguments)]
    fn try_run_jit_loop(
        &mut self,
        frame_key: u64,
        code: &[Instr],
        loop_start: usize,
        loop_end: usize,
        globals: &mut HashMap<String, Value>,
        locals: &mut Option<HashMap<String, Value>>,
        uses_ticks: bool,
        line: u32,
        col: u32,
    ) -> Result<Option<usize>, VmError> {
        let key = (frame_key, loop_start);
        if !self.compiled_loops.contains_key(&key) {
            let hits = self.loop_hits.entry(key).or_insert(0);
            *hits += 1;
            if *hits < self.limits.jit_threshold {
                return Ok(None);
            }
            let compiled = if let Some(engine) = self.jit.as_mut() {
                engine
                    .compile_numeric_loop(code, loop_start, loop_end, uses_ticks)
                    .or_else(|| engine.compile_float_loop(code, loop_start, loop_end, uses_ticks))
            } else {
                None
            };
            if compiled.is_some() {
                self.jit_compiled_count += 1;
            }
            self.compiled_loops.insert(key, compiled);
        }

        let Some(Some(loop_fn)) = self.compiled_loops.get(&key) else {
            return Ok(None);
        };

        let remaining = self.limits.max_steps.saturating_sub(self.steps);
        match loop_fn {
            CompiledLoop::Int {
                func,
                var_names,
                exit_pc,
            } => {
                let mut slots = vec![0i64; var_names.len()];
                for (idx, name) in var_names.iter().enumerate() {
                    match lookup_var(name, globals, locals) {
                        Some(Value::Int(i)) => slots[idx] = i,
                        _ => return Ok(None),
                    }
                }
                self.jit_invocations += 1;
                let used = unsafe { func(slots.as_mut_ptr(), remaining) };
                if used < 0 {
                    if used == JIT_OUT_OF_STEPS {
                        self.steps = self.limits.max_steps + 1;
                        return Err(VmError::new(
                            format!("Execution step limit of {} exceeded", self.limits.max_steps),
                            line,
                            col,
                        ));
                    }
                    return Ok(None);
                }
                self.steps += used as u64;
                for (idx, name) in var_names.iter().enumerate() {
                    let val = Value::Int(slots[idx]);
                    if let Some(loc) = locals.as_mut() {
                        loc.insert(name.clone(), val);
                    } else {
                        globals.insert(name.clone(), val);
                    }
                }
                Ok(Some(*exit_pc))
            }
            CompiledLoop::Float {
                func,
                var_names,
                exit_pc,
            } => {
                let mut slots = vec![0.0f64; var_names.len()];
                for (idx, name) in var_names.iter().enumerate() {
                    match lookup_var(name, globals, locals) {
                        Some(Value::Float(f)) => slots[idx] = f,
                        Some(Value::Int(i)) => slots[idx] = i as f64,
                        _ => return Ok(None),
                    }
                }
                self.jit_invocations += 1;
                let used = unsafe { func(slots.as_mut_ptr(), remaining) };
                if used < 0 {
                    if used == JIT_OUT_OF_STEPS {
                        self.steps = self.limits.max_steps + 1;
                        return Err(VmError::new(
                            format!("Execution step limit of {} exceeded", self.limits.max_steps),
                            line,
                            col,
                        ));
                    }
                    return Ok(None);
                }
                self.steps += used as u64;
                for (idx, name) in var_names.iter().enumerate() {
                    let val = Value::Float(slots[idx]);
                    if let Some(loc) = locals.as_mut() {
                        loc.insert(name.clone(), val);
                    } else {
                        globals.insert(name.clone(), val);
                    }
                }
                Ok(Some(*exit_pc))
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn call_function(
        &mut self,
        program: &Rc<BytecodeProgram>,
        fn_id: &str,
        args: Vec<Value>,
        globals: &mut HashMap<String, Value>,
        active_functions: &mut HashMap<String, String>,
        line: u32,
        col: u32,
    ) -> Result<Value, VmError> {
        let fdef = program
            .functions
            .get(fn_id)
            .ok_or_else(|| VmError::new(format!("Undefined function '{fn_id}'"), line, col))?;
        if args.len() != fdef.parameters.len() {
            return Err(VmError::new(
                format!(
                    "Function '{}' expects {} arguments, got {}",
                    fdef.name,
                    fdef.parameters.len(),
                    args.len()
                ),
                line,
                col,
            ));
        }
        if self.call_depth >= self.limits.max_call_depth {
            return Err(VmError::new(
                format!("Function call depth limit of {} exceeded", self.limits.max_call_depth),
                line,
                col,
            ));
        }
        let frame_key = crate::vm::hash_str(fn_id);

        // Try Cranelift function-level JIT (supports direct self-recursion like fib(n)).
        #[cfg(feature = "jit")]
        if self.limits.enable_jit && args.iter().all(|a| matches!(a, Value::Int(_))) {
            let is_recursive = fdef.code.iter().any(|i| {
                matches!(
                    &i.op,
                    Op::CallPrepared { name, .. } | Op::CallUser { name, .. } if name == &fdef.name
                )
            });
            if !self.compiled_fns.contains_key(&frame_key) {
                let hits = self.fn_hits.entry(frame_key).or_insert(0);
                *hits += 1;
                if is_recursive || *hits >= self.limits.jit_threshold {
                    let compiled = if let Some(engine) = self.jit.as_mut() {
                        engine.compile_numeric_fn(fdef, program.uses_ticks)
                    } else {
                        None
                    };
                    if compiled.is_some() {
                        self.jit_compiled_count += 1;
                    }
                    self.compiled_fns.insert(frame_key, compiled);
                }
            }
            if let Some(Some(jfn)) = self.compiled_fns.get(&frame_key) {
                let raw_args: Vec<i64> = args
                    .iter()
                    .map(|v| match v {
                        Value::Int(i) => *i,
                        _ => unreachable!(),
                    })
                    .collect();
                let mut steps_buf: i64 = self.steps as i64;
                let mut depth_buf: i64 = self.call_depth as i64;
                let mut status: i64 = JIT_OK;
                self.jit_invocations += 1;
                let result = unsafe {
                    (jfn.entry)(
                        raw_args.as_ptr(),
                        &mut steps_buf,
                        self.limits.max_steps as i64,
                        &mut depth_buf,
                        self.limits.max_call_depth as i64,
                        &mut status,
                    )
                };
                match status {
                    JIT_OK => {
                        self.steps = steps_buf as u64;
                        return Ok(Value::Int(result));
                    }
                    JIT_OUT_OF_STEPS => {
                        self.steps = steps_buf as u64;
                        return Err(VmError::new(
                            format!("Execution step limit of {} exceeded", self.limits.max_steps),
                            line,
                            col,
                        ));
                    }
                    JIT_CALL_DEPTH => {
                        return Err(VmError::new(
                            format!(
                                "Function call depth limit of {} exceeded",
                                self.limits.max_call_depth
                            ),
                            line,
                            col,
                        ));
                    }
                    JIT_BAILOUT | _ => {
                        // Overflow or other bailout: fall through to interpreter cleanly!
                    }
                }
            }
        }

        let mut frame_locals = HashMap::with_capacity(fdef.parameters.len());
        for (param, val) in fdef.parameters.iter().zip(args.into_iter()) {
            frame_locals.insert(param.clone(), val);
        }
        let mut locals_opt = Some(frame_locals);
        let fcode = fdef.code.clone();
        self.call_depth += 1;

        // Nested function calls handle yields by blocking (thread::sleep for
        // sleep, queue wait for receive). This keeps the call stack simple:
        // only the top-level `run()` loop yields cooperatively.
        let mut saved_pc: Option<usize> = None;
        let mut saved_stack: Option<Vec<Value>> = None;
        loop {
            match self.exec_frame(
                program,
                &fcode,
                globals,
                &mut locals_opt,
                active_functions,
                true,
                frame_key,
                saved_pc,
                saved_stack,
            )? {
                ExecResult::Halt(val) => {
                    self.call_depth -= 1;
                    return Ok(val);
                }
                ExecResult::Yielded { pc, mut stack } => {
                    saved_pc = Some(pc);
                    let _value = self.handle_yield_blocking_cooperative(&mut stack)?;
                    saved_stack = Some(stack);
                }
            }
        }
    }

    /// Handle a yield from a nested function call by blocking until the event
    /// is ready. `stack` is the operand stack; any value produced by the event
    /// is pushed onto it.
    fn handle_yield_blocking_cooperative(
        &mut self,
        stack: &mut Vec<Value>,
    ) -> Result<(), VmError> {
        match self.yield_reason.take() {
            Some(YieldReason::Sleep(_deadline)) => {
                while !self.async_rt.sleep_ready() {
                    let remaining = self
                        .async_rt
                        .sleep_remaining()
                        .unwrap_or(Duration::from_secs(30));
                    let tick = remaining.min(Duration::from_millis(5));
                    std::thread::sleep(tick);
                }
                self.async_rt.clear_sleep();
            }
            Some(YieldReason::Receive(queue)) => {
                loop {
                    if let Some(value) = self.async_rt.complete_receive(&queue) {
                        stack.push(value);
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(5));
                }
            }
            Some(YieldReason::Task(id)) => {
                loop {
                    if let Some(result) = self.async_rt.task_result(id) {
                        stack.push(result);
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(5));
                }
            }
            None => {}
        }
        Ok(())
    }

    fn call_module_function(
        &mut self,
        module: &str,
        fn_id: &str,
        args: Vec<Value>,
        line: u32,
        col: u32,
    ) -> Result<Value, VmError> {
        let (mod_prog, mut mod_vars, mut mod_fns) = {
            let m = self
                .modules
                .get_mut(module)
                .ok_or_else(|| VmError::new(format!("Unknown module '{module}'"), line, col))?;
            (
                m.program.clone(),
                std::mem::take(&mut m.variables),
                std::mem::take(&mut m.active_functions),
            )
        };
        let res = self.call_function(&mod_prog, fn_id, args, &mut mod_vars, &mut mod_fns, line, col);
        if let Some(m) = self.modules.get_mut(module) {
            m.variables = mod_vars;
            m.active_functions = mod_fns;
        }
        res
    }

    fn call_async_builtin(
        &mut self,
        name: &str,
        args: &[Value],
        line: u32,
        col: u32,
    ) -> Result<AsyncBuiltinOut, VmError> {
        match name {
            "sleep" => {
                if args.len() != 1 {
                    return Err(VmError::new(
                        "'sleep' expects 1 argument, got {}".to_string(),
                        line,
                        col,
                    ));
                }
                let seconds = match &args[0] {
                    Value::Int(i) => *i as f64,
                    Value::Float(f) => *f,
                    _ => {
                        return Err(VmError::new("'sleep' requires a number", line, col))
                    }
                };
                if seconds < 0.0 {
                    return Err(VmError::new("'sleep' requires a non-negative number", line, col));
                }
                let already_past = self.async_rt.schedule_sleep(seconds);
                if already_past {
                    return Ok(AsyncBuiltinOut::Value(Value::Null));
                }
                self.yield_reason = Some(YieldReason::Sleep(
                    self.async_rt.sleep_deadline.unwrap(),
                ));
                Ok(AsyncBuiltinOut::Yielded)
            }
            "emit" => {
                if args.len() != 2 {
                    return Err(VmError::new(
                        "'emit' expects 2 arguments, got {}".to_string(),
                        line,
                        col,
                    ));
                }
                let event_name = match &args[0] {
                    Value::Str(s) => s.clone(),
                    _ => return Err(VmError::new("'emit' requires a string event name", line, col)),
                };
                self.async_rt.emit(event_name, args[1].clone());
                Ok(AsyncBuiltinOut::Value(Value::Null))
            }
            "receive" => {
                if args.len() != 1 {
                    return Err(VmError::new(
                        "'receive' expects 1 argument, got {}".to_string(),
                        line,
                        col,
                    ));
                }
                let event_name = match &args[0] {
                    Value::Str(s) => s.clone(),
                    _ => return Err(VmError::new("'receive' requires a string event name", line, col)),
                };
                match self.async_rt.begin_receive(event_name.clone()) {
                    Ok(value) => Ok(AsyncBuiltinOut::Value(value)),
                    Err(_) => {
                        self.yield_reason = Some(YieldReason::Receive(event_name));
                        Ok(AsyncBuiltinOut::Yielded)
                    }
                }
            }
            _ => Err(VmError::new(
                format!("Unknown async bytecode built-in '{name}'"),
                line,
                col,
            )),
        }
    }
}

fn lookup_var(
    name: &str,
    globals: &HashMap<String, Value>,
    locals: &Option<HashMap<String, Value>>,
) -> Option<Value> {
    if let Some(loc) = locals {
        if let Some(v) = loc.get(name) {
            return Some(v.clone());
        }
    }
    globals.get(name).cloned()
}

fn pop(stack: &mut Vec<Value>, line: u32, col: u32) -> Result<Value, VmError> {
    stack
        .pop()
        .ok_or_else(|| VmError::new("Bytecode stack underflow", line, col))
}

fn take(stack: &mut Vec<Value>, count: usize, line: u32, col: u32) -> Result<Vec<Value>, VmError> {
    if count > stack.len() {
        return Err(VmError::new("Bytecode stack underflow", line, col));
    }
    let start = stack.len() - count;
    Ok(stack.split_off(start))
}

fn store_index(
    coll: &Value,
    key: &Value,
    val: Value,
    max_items: usize,
    line: u32,
    col: u32,
) -> Result<(), VmError> {
    match (coll, key) {
        (Value::List(list), Value::Int(i)) => {
            let mut items = list.borrow_mut();
            let idx = if *i < 0 {
                items.len() as i64 + *i
            } else {
                *i
            };
            if idx < 0 || idx as usize >= items.len() {
                return Err(VmError::new("List assignment index out of range", line, col));
            }
            items[idx as usize] = val;
            Ok(())
        }
        (Value::Map(map), Value::Str(k)) => {
            let mut m = map.borrow_mut();
            if !m.contains_key(k) && m.len() >= max_items {
                return Err(VmError::new(
                    format!("Collection item limit of {max_items} exceeded"),
                    line,
                    col,
                ));
            }
            m.insert(k.clone(), val);
            Ok(())
        }
        _ => Err(VmError::new("Invalid collection assignment", line, col)),
    }
}

fn eval_binary(
    op: BinaryOp,
    left: Value,
    right: Value,
    max_string_bytes: usize,
    line: u32,
    col: u32,
) -> Result<Value, VmError> {
    match op {
        BinaryOp::Add => match (left, right) {
            (Value::Int(a), Value::Int(b)) => Ok(Value::Int(a.wrapping_add(b))),
            (Value::Int(a), Value::Float(b)) => Ok(Value::Float(a as f64 + b)),
            (Value::Float(a), Value::Int(b)) => Ok(Value::Float(a + b as f64)),
            (Value::Float(a), Value::Float(b)) => Ok(Value::Float(a + b)),
            (Value::Str(mut a), Value::Str(b)) => {
                if a.len() + b.len() > max_string_bytes {
                    return Err(VmError::new(
                        format!("String byte limit of {max_string_bytes} exceeded"),
                        line,
                        col,
                    ));
                }
                a.push_str(&b);
                Ok(Value::Str(a))
            }
            _ => Err(VmError::new("'+' requires two numbers or two strings", line, col)),
        },
        BinaryOp::Subtract => num_bin(left, right, |a, b| a - b, |a, b| a - b, line, col),
        BinaryOp::Multiply => num_bin(left, right, |a, b| a * b, |a, b| a * b, line, col),
        BinaryOp::Divide => match (left, right) {
            (Value::Int(_), Value::Int(0)) | (Value::Float(_), Value::Int(0)) => {
                Err(VmError::new("Division by zero", line, col))
            }
            (Value::Int(_), Value::Float(b)) | (Value::Float(_), Value::Float(b)) if b == 0.0 => {
                Err(VmError::new("Division by zero", line, col))
            }
            (Value::Int(a), Value::Int(b)) => Ok(Value::Float(a as f64 / b as f64)),
            (Value::Int(a), Value::Float(b)) => Ok(Value::Float(a as f64 / b)),
            (Value::Float(a), Value::Int(b)) => Ok(Value::Float(a / b as f64)),
            (Value::Float(a), Value::Float(b)) => Ok(Value::Float(a / b)),
            _ => Err(VmError::new("Arithmetic operators require numbers", line, col)),
        },
        BinaryOp::Equal => Ok(Value::Bool(left.equals(&right))),
        BinaryOp::NotEqual => Ok(Value::Bool(!left.equals(&right))),
        BinaryOp::Less => cmp_bin(left, right, |o| o == std::cmp::Ordering::Less, line, col),
        BinaryOp::LessEqual => cmp_bin(left, right, |o| o != std::cmp::Ordering::Greater, line, col),
        BinaryOp::Greater => cmp_bin(left, right, |o| o == std::cmp::Ordering::Greater, line, col),
        BinaryOp::GreaterEqual => cmp_bin(left, right, |o| o != std::cmp::Ordering::Less, line, col),
    }
}

fn num_bin(
    left: Value,
    right: Value,
    int_op: fn(i64, i64) -> i64,
    float_op: fn(f64, f64) -> f64,
    line: u32,
    col: u32,
) -> Result<Value, VmError> {
    match (left, right) {
        (Value::Int(a), Value::Int(b)) => Ok(Value::Int(int_op(a, b))),
        (Value::Int(a), Value::Float(b)) => Ok(Value::Float(float_op(a as f64, b))),
        (Value::Float(a), Value::Int(b)) => Ok(Value::Float(float_op(a, b as f64))),
        (Value::Float(a), Value::Float(b)) => Ok(Value::Float(float_op(a, b))),
        _ => Err(VmError::new("Arithmetic operators require numbers", line, col)),
    }
}

fn cmp_bin(
    left: Value,
    right: Value,
    pred: fn(std::cmp::Ordering) -> bool,
    line: u32,
    col: u32,
) -> Result<Value, VmError> {
    let ord = match (left, right) {
        (Value::Int(a), Value::Int(b)) => a.cmp(&b),
        (Value::Float(a), Value::Float(b)) => a.partial_cmp(&b).unwrap_or(std::cmp::Ordering::Equal),
        (Value::Str(a), Value::Str(b)) => a.cmp(&b),
        _ => {
            return Err(VmError::new(
                "Comparison requires two numbers or two strings of the same type",
                line,
                col,
            ))
        }
    };
    Ok(Value::Bool(pred(ord)))
}

fn hash_str(s: &str) -> u64 {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in s.as_bytes() {
        h ^= *b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    h
}
