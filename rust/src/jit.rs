//! Cranelift JIT compiler for hot A Mini numeric loops and functions.
//!
//! Features:
//! - Hot `i64` `while` loops with exact signed overflow bailout (`-1`).
//! - Hot `f64` `while` loops including floating-point division (div-by-zero bailout `-1`).
//! - Hot `i64` functions (including direct recursion like `fib(n)`) compiled
//!   to native register-to-register calls with step-limit and call-depth metering.

use crate::bytecode::{BinaryOp, BranchKind, FunctionDef, Instr, Op, UnaryOp};
use crate::value::Value;
use cranelift_codegen::ir::condcodes::{FloatCC, IntCC};
use cranelift_codegen::ir::{types, AbiParam, InstBuilder, MemFlags, UserFuncName};
use cranelift_codegen::settings::{self, Configurable};
use cranelift_frontend::{FunctionBuilder, FunctionBuilderContext, Variable};
use cranelift_jit::{JITBuilder, JITModule};
use cranelift_module::{Linkage, Module};
use std::collections::{BTreeSet, HashMap};

/// Status codes returned by JITted code.
pub const JIT_OK: i64 = 0;
pub const JIT_BAILOUT: i64 = -1;
pub const JIT_OUT_OF_STEPS: i64 = -2;
pub const JIT_CALL_DEPTH: i64 = -3;

/// Native signature for `i64` loops: `fn(vars: *mut i64, max_steps: u64) -> i64`
/// Returns steps executed (`>= 0`), `-1` on bailout/overflow, or `-2` on step limit.
pub type JitIntLoopFn = unsafe extern "C" fn(*mut i64, u64) -> i64;

/// Native signature for `f64` loops: `fn(vars: *mut f64, max_steps: u64) -> i64`
/// Returns steps executed (`>= 0`), `-1` on div-by-zero/bailout, or `-2` on step limit.
pub type JitFloatLoopFn = unsafe extern "C" fn(*mut f64, u64) -> i64;

/// Native signature for `i64` function trampoline:
/// `fn(args: *const i64, steps_ptr: *mut i64, max_steps: i64, depth_ptr: *mut i64, max_depth: i64, status_ptr: *mut i64) -> i64`
pub type JitIntFnEntry =
    unsafe extern "C" fn(*const i64, *mut i64, i64, *mut i64, i64, *mut i64) -> i64;

pub enum CompiledLoop {
    Int {
        func: JitIntLoopFn,
        var_names: Vec<String>,
        exit_pc: usize,
    },
    Float {
        func: JitFloatLoopFn,
        var_names: Vec<String>,
        exit_pc: usize,
    },
}

pub struct CompiledIntFn {
    pub entry: JitIntFnEntry,
    pub param_count: usize,
}

pub struct JitEngine {
    module: JITModule,
    counter: usize,
}

impl JitEngine {
    pub fn new() -> Result<Self, String> {
        let mut flag_builder = settings::builder();
        flag_builder
            .set("opt_level", "speed")
            .map_err(|e| format!("Cranelift flag error: {e}"))?;
        let isa_builder = cranelift_native::builder()
            .map_err(|e| format!("Unsupported host architecture: {e}"))?;
        let isa = isa_builder
            .finish(settings::Flags::new(flag_builder))
            .map_err(|e| format!("Cranelift ISA error: {e}"))?;
        let builder = JITBuilder::with_isa(isa, cranelift_module::default_libcall_names());
        let module = JITModule::new(builder);
        Ok(Self { module, counter: 0 })
    }

    /// Compile `code[loop_start..=loop_end]` as an `i64` loop with overflow bailout.
    pub fn compile_numeric_loop(
        &mut self,
        code: &[Instr],
        loop_start: usize,
        loop_end: usize,
        uses_ticks: bool,
    ) -> Option<CompiledLoop> {
        if loop_start >= loop_end || loop_end >= code.len() {
            return None;
        }
        let exit_pc = loop_end + 1;

        let mut var_names: Vec<String> = Vec::new();
        let mut var_index: HashMap<String, usize> = HashMap::new();
        let mut max_stack: usize = 0;

        let mut ensure_var = |name: &str| -> usize {
            if let Some(&idx) = var_index.get(name) {
                idx
            } else {
                let idx = var_names.len();
                var_names.push(name.to_string());
                var_index.insert(name.to_string(), idx);
                idx
            }
        };

        let mut stack_depth: usize = 0;
        for pc in loop_start..=loop_end {
            match &code[pc].op {
                Op::Tick | Op::Nop | Op::ExprEnter | Op::ExprExit => {}
                Op::Const(Value::Int(_)) | Op::Const(Value::Bool(_)) => stack_depth += 1,
                Op::Load(name) => {
                    ensure_var(name);
                    stack_depth += 1;
                }
                Op::Store(name) => {
                    ensure_var(name);
                    stack_depth = stack_depth.checked_sub(1)?;
                }
                Op::Unary(UnaryOp::Negate) | Op::Unary(UnaryOp::Not) => {
                    if stack_depth < 1 {
                        return None;
                    }
                }
                Op::Binary(op) => match op {
                    BinaryOp::Add
                    | BinaryOp::Subtract
                    | BinaryOp::Multiply
                    | BinaryOp::Equal
                    | BinaryOp::NotEqual
                    | BinaryOp::Less
                    | BinaryOp::LessEqual
                    | BinaryOp::Greater
                    | BinaryOp::GreaterEqual => {
                        stack_depth = stack_depth.checked_sub(1)?;
                    }
                    BinaryOp::Divide => return None, // Handled by compile_float_loop
                },
                Op::Branch { target, .. } | Op::JumpFalse(target) | Op::JumpTrue(target) => {
                    stack_depth = stack_depth.checked_sub(1)?;
                    if *target < loop_start || *target > exit_pc {
                        return None;
                    }
                }
                Op::Jump(target) => {
                    if *target < loop_start || *target > exit_pc {
                        return None;
                    }
                }
                _ => return None,
            }
            if stack_depth > max_stack {
                max_stack = stack_depth;
            }
        }

        if var_names.is_empty() || max_stack > 32 {
            return None;
        }

        let block_pcs = collect_block_pcs(code, loop_start, loop_end, exit_pc);

        let mut ctx = self.module.make_context();
        let ptr_type = self.module.target_config().pointer_type();
        ctx.func.signature.params.push(AbiParam::new(ptr_type)); // vars: *mut i64
        ctx.func.signature.params.push(AbiParam::new(types::I64)); // max_steps: i64
        ctx.func.signature.returns.push(AbiParam::new(types::I64)); // steps or <0

        self.counter += 1;
        let func_name = format!("amini_jit_iloop_{}", self.counter);
        let func_id = self
            .module
            .declare_function(&func_name, Linkage::Local, &ctx.func.signature)
            .ok()?;
        ctx.func.name = UserFuncName::user(0, func_id.as_u32());

        let mut fb_ctx = FunctionBuilderContext::new();
        {
            let mut builder = FunctionBuilder::new(&mut ctx.func, &mut fb_ctx);
            let entry_block = builder.create_block();
            builder.append_block_params_for_function_params(entry_block);

            let exit_block = builder.create_block();
            let oos_block = builder.create_block();
            let bail_block = builder.create_block();

            let mut blocks: HashMap<usize, cranelift_codegen::ir::Block> = HashMap::new();
            for &pc in &block_pcs {
                blocks.insert(
                    pc,
                    if pc == exit_pc {
                        exit_block
                    } else {
                        builder.create_block()
                    },
                );
            }

            let mut cranelift_vars = Vec::with_capacity(var_names.len());
            for i in 0..var_names.len() {
                let v = Variable::from_u32(i as u32);
                builder.declare_var(v, types::I64);
                cranelift_vars.push(v);
            }
            let steps_var = Variable::from_u32(var_names.len() as u32);
            builder.declare_var(steps_var, types::I64);

            let mut stack_vars = Vec::with_capacity(max_stack);
            for i in 0..max_stack {
                let v = Variable::from_u32((var_names.len() + 1 + i) as u32);
                builder.declare_var(v, types::I64);
                stack_vars.push(v);
            }

            builder.switch_to_block(entry_block);
            let vars_ptr = builder.block_params(entry_block)[0];
            let max_steps = builder.block_params(entry_block)[1];
            for (i, &cv) in cranelift_vars.iter().enumerate() {
                let val = builder.ins().load(
                    types::I64,
                    MemFlags::trusted(),
                    vars_ptr,
                    (i * 8) as i32,
                );
                builder.def_var(cv, val);
            }
            let zero = builder.ins().iconst(types::I64, 0);
            builder.def_var(steps_var, zero);
            builder.ins().jump(blocks[&loop_start], &[]);

            let mut sp: usize = 0;
            let mut block_sp: HashMap<usize, usize> = HashMap::new();
            block_sp.insert(loop_start, 0);
            let mut block_open = false;

            for pc in loop_start..=loop_end {
                if let Some(&blk) = blocks.get(&pc) {
                    if block_open {
                        block_sp.entry(pc).or_insert(sp);
                        builder.ins().jump(blk, &[]);
                    }
                    builder.switch_to_block(blk);
                    if let Some(&saved) = block_sp.get(&pc) {
                        sp = saved;
                    }
                    block_open = true;
                }
                if !block_open {
                    continue;
                }

                if matches!(code[pc].op, Op::Tick) || !uses_ticks {
                    let cur = builder.use_var(steps_var);
                    let next = builder.ins().iadd_imm(cur, 1);
                    builder.def_var(steps_var, next);
                    let over = builder.ins().icmp(IntCC::SignedGreaterThan, next, max_steps);
                    let cont_blk = builder.create_block();
                    builder.ins().brif(over, oos_block, &[], cont_blk, &[]);
                    builder.switch_to_block(cont_blk);
                }

                match &code[pc].op {
                    Op::Tick | Op::Nop | Op::ExprEnter | Op::ExprExit => {}
                    Op::Const(Value::Int(i)) => {
                        let v = builder.ins().iconst(types::I64, *i);
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Const(Value::Bool(b)) => {
                        let v = builder.ins().iconst(types::I64, if *b { 1 } else { 0 });
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Load(name) => {
                        let idx = var_index[name];
                        let v = builder.use_var(cranelift_vars[idx]);
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Store(name) => {
                        sp -= 1;
                        let v = builder.use_var(stack_vars[sp]);
                        let idx = var_index[name];
                        builder.def_var(cranelift_vars[idx], v);
                    }
                    Op::Unary(UnaryOp::Negate) => {
                        let v = builder.use_var(stack_vars[sp - 1]);
                        let min_val = builder.ins().iconst(types::I64, i64::MIN);
                        let is_min = builder.ins().icmp(IntCC::Equal, v, min_val);
                        let ok_blk = builder.create_block();
                        builder.ins().brif(is_min, bail_block, &[], ok_blk, &[]);
                        builder.switch_to_block(ok_blk);
                        let r = builder.ins().ineg(v);
                        builder.def_var(stack_vars[sp - 1], r);
                    }
                    Op::Unary(UnaryOp::Not) => {
                        let v = builder.use_var(stack_vars[sp - 1]);
                        let r = builder.ins().bxor_imm(v, 1);
                        builder.def_var(stack_vars[sp - 1], r);
                    }
                    Op::Binary(op) => {
                        sp -= 1;
                        let rhs = builder.use_var(stack_vars[sp]);
                        let lhs = builder.use_var(stack_vars[sp - 1]);
                        let res = emit_checked_i64_binary(&mut builder, *op, lhs, rhs, bail_block)?;
                        builder.def_var(stack_vars[sp - 1], res);
                    }
                    Op::Jump(target) => {
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().jump(blocks[target], &[]);
                        block_open = false;
                    }
                    Op::Branch { kind, target } => {
                        sp -= 1;
                        let cond = builder.use_var(stack_vars[sp]);
                        let fall = blocks[&(pc + 1)];
                        let tgt = blocks[target];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        match kind {
                            BranchKind::If | BranchKind::While | BranchKind::And => {
                                builder.ins().brif(cond, fall, &[], tgt, &[]);
                            }
                            BranchKind::Or => {
                                builder.ins().brif(cond, tgt, &[], fall, &[]);
                            }
                        }
                        block_open = false;
                    }
                    Op::JumpFalse(target) => {
                        sp -= 1;
                        let cond = builder.use_var(stack_vars[sp]);
                        let fall = blocks[&(pc + 1)];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().brif(cond, fall, &[], blocks[target], &[]);
                        block_open = false;
                    }
                    Op::JumpTrue(target) => {
                        sp -= 1;
                        let cond = builder.use_var(stack_vars[sp]);
                        let fall = blocks[&(pc + 1)];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().brif(cond, blocks[target], &[], fall, &[]);
                        block_open = false;
                    }
                    _ => return None,
                }
            }

            if block_open {
                builder.ins().jump(exit_block, &[]);
            }

            // Normal exit: write back variables and return steps executed.
            builder.switch_to_block(exit_block);
            for (i, &cv) in cranelift_vars.iter().enumerate() {
                let val = builder.use_var(cv);
                builder
                    .ins()
                    .store(MemFlags::trusted(), val, vars_ptr, (i * 8) as i32);
            }
            let total_steps = builder.use_var(steps_var);
            builder.ins().return_(&[total_steps]);

            // Out-of-steps exit: write back variables and return -2.
            builder.switch_to_block(oos_block);
            for (i, &cv) in cranelift_vars.iter().enumerate() {
                let val = builder.use_var(cv);
                builder
                    .ins()
                    .store(MemFlags::trusted(), val, vars_ptr, (i * 8) as i32);
            }
            let neg2 = builder.ins().iconst(types::I64, JIT_OUT_OF_STEPS);
            builder.ins().return_(&[neg2]);

            // Overflow/bailout exit: leave `vars_ptr` untouched so VM falls back cleanly.
            builder.switch_to_block(bail_block);
            let neg1 = builder.ins().iconst(types::I64, JIT_BAILOUT);
            builder.ins().return_(&[neg1]);

            builder.seal_all_blocks();
            builder.finalize();
        }

        self.module.define_function(func_id, &mut ctx).ok()?;
        self.module.clear_context(&mut ctx);
        self.module.finalize_definitions().ok()?;

        let code_ptr = self.module.get_finalized_function(func_id);
        let func: JitIntLoopFn = unsafe { std::mem::transmute(code_ptr) };

        Some(CompiledLoop::Int {
            func,
            var_names,
            exit_pc,
        })
    }

    /// Compile `code[loop_start..=loop_end]` as an `f64` loop (supports floats & division).
    pub fn compile_float_loop(
        &mut self,
        code: &[Instr],
        loop_start: usize,
        loop_end: usize,
        uses_ticks: bool,
    ) -> Option<CompiledLoop> {
        if loop_start >= loop_end || loop_end >= code.len() {
            return None;
        }
        let exit_pc = loop_end + 1;

        let mut var_names: Vec<String> = Vec::new();
        let mut var_index: HashMap<String, usize> = HashMap::new();
        let mut max_stack: usize = 0;

        let mut ensure_var = |name: &str| -> usize {
            if let Some(&idx) = var_index.get(name) {
                idx
            } else {
                let idx = var_names.len();
                var_names.push(name.to_string());
                var_index.insert(name.to_string(), idx);
                idx
            }
        };

        let mut stack_depth: usize = 0;
        let mut has_float_or_div = false;
        for pc in loop_start..=loop_end {
            match &code[pc].op {
                Op::Tick | Op::Nop | Op::ExprEnter | Op::ExprExit => {}
                Op::Const(Value::Float(_)) => {
                    has_float_or_div = true;
                    stack_depth += 1;
                }
                Op::Const(Value::Int(_)) | Op::Const(Value::Bool(_)) => {
                    stack_depth += 1;
                }
                Op::Load(name) => {
                    ensure_var(name);
                    stack_depth += 1;
                }
                Op::Store(name) => {
                    ensure_var(name);
                    stack_depth = stack_depth.checked_sub(1)?;
                }
                Op::Unary(UnaryOp::Negate) | Op::Unary(UnaryOp::Not) => {
                    if stack_depth < 1 {
                        return None;
                    }
                }
                Op::Binary(op) => {
                    if *op == BinaryOp::Divide {
                        has_float_or_div = true;
                    }
                    stack_depth = stack_depth.checked_sub(1)?;
                }
                Op::Branch { target, .. } | Op::JumpFalse(target) | Op::JumpTrue(target) => {
                    stack_depth = stack_depth.checked_sub(1)?;
                    if *target < loop_start || *target > exit_pc {
                        return None;
                    }
                }
                Op::Jump(target) => {
                    if *target < loop_start || *target > exit_pc {
                        return None;
                    }
                }
                _ => return None,
            }
            if stack_depth > max_stack {
                max_stack = stack_depth;
            }
        }

        if !has_float_or_div || var_names.is_empty() || max_stack > 32 {
            return None;
        }

        let block_pcs = collect_block_pcs(code, loop_start, loop_end, exit_pc);

        let mut ctx = self.module.make_context();
        let ptr_type = self.module.target_config().pointer_type();
        ctx.func.signature.params.push(AbiParam::new(ptr_type)); // vars: *mut f64
        ctx.func.signature.params.push(AbiParam::new(types::I64)); // max_steps: i64
        ctx.func.signature.returns.push(AbiParam::new(types::I64)); // steps or <0

        self.counter += 1;
        let func_name = format!("amini_jit_floop_{}", self.counter);
        let func_id = self
            .module
            .declare_function(&func_name, Linkage::Local, &ctx.func.signature)
            .ok()?;
        ctx.func.name = UserFuncName::user(0, func_id.as_u32());

        let mut fb_ctx = FunctionBuilderContext::new();
        {
            let mut builder = FunctionBuilder::new(&mut ctx.func, &mut fb_ctx);
            let entry_block = builder.create_block();
            builder.append_block_params_for_function_params(entry_block);

            let exit_block = builder.create_block();
            let oos_block = builder.create_block();
            let bail_block = builder.create_block();

            let mut blocks: HashMap<usize, cranelift_codegen::ir::Block> = HashMap::new();
            for &pc in &block_pcs {
                blocks.insert(
                    pc,
                    if pc == exit_pc {
                        exit_block
                    } else {
                        builder.create_block()
                    },
                );
            }

            let mut cranelift_vars = Vec::with_capacity(var_names.len());
            for i in 0..var_names.len() {
                let v = Variable::from_u32(i as u32);
                builder.declare_var(v, types::F64);
                cranelift_vars.push(v);
            }
            let steps_var = Variable::from_u32(var_names.len() as u32);
            builder.declare_var(steps_var, types::I64);

            // Operand stack slots hold f64 (booleans encoded as 0.0 / 1.0).
            let mut stack_vars = Vec::with_capacity(max_stack);
            for i in 0..max_stack {
                let v = Variable::from_u32((var_names.len() + 1 + i) as u32);
                builder.declare_var(v, types::F64);
                stack_vars.push(v);
            }

            builder.switch_to_block(entry_block);
            let vars_ptr = builder.block_params(entry_block)[0];
            let max_steps = builder.block_params(entry_block)[1];
            for (i, &cv) in cranelift_vars.iter().enumerate() {
                let val = builder.ins().load(
                    types::F64,
                    MemFlags::trusted(),
                    vars_ptr,
                    (i * 8) as i32,
                );
                builder.def_var(cv, val);
            }
            let zero_i = builder.ins().iconst(types::I64, 0);
            builder.def_var(steps_var, zero_i);
            builder.ins().jump(blocks[&loop_start], &[]);

            let mut sp: usize = 0;
            let mut block_sp: HashMap<usize, usize> = HashMap::new();
            block_sp.insert(loop_start, 0);
            let mut block_open = false;

            for pc in loop_start..=loop_end {
                if let Some(&blk) = blocks.get(&pc) {
                    if block_open {
                        block_sp.entry(pc).or_insert(sp);
                        builder.ins().jump(blk, &[]);
                    }
                    builder.switch_to_block(blk);
                    if let Some(&saved) = block_sp.get(&pc) {
                        sp = saved;
                    }
                    block_open = true;
                }
                if !block_open {
                    continue;
                }

                if matches!(code[pc].op, Op::Tick) || !uses_ticks {
                    let cur = builder.use_var(steps_var);
                    let next = builder.ins().iadd_imm(cur, 1);
                    builder.def_var(steps_var, next);
                    let over = builder.ins().icmp(IntCC::SignedGreaterThan, next, max_steps);
                    let cont_blk = builder.create_block();
                    builder.ins().brif(over, oos_block, &[], cont_blk, &[]);
                    builder.switch_to_block(cont_blk);
                }

                match &code[pc].op {
                    Op::Tick | Op::Nop | Op::ExprEnter | Op::ExprExit => {}
                    Op::Const(Value::Float(f)) => {
                        let v = builder.ins().f64const(*f);
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Const(Value::Int(i)) => {
                        let v = builder.ins().f64const(*i as f64);
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Const(Value::Bool(b)) => {
                        let v = builder.ins().f64const(if *b { 1.0 } else { 0.0 });
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Load(name) => {
                        let idx = var_index[name];
                        let v = builder.use_var(cranelift_vars[idx]);
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Store(name) => {
                        sp -= 1;
                        let v = builder.use_var(stack_vars[sp]);
                        let idx = var_index[name];
                        builder.def_var(cranelift_vars[idx], v);
                    }
                    Op::Unary(UnaryOp::Negate) => {
                        let v = builder.use_var(stack_vars[sp - 1]);
                        let r = builder.ins().fneg(v);
                        builder.def_var(stack_vars[sp - 1], r);
                    }
                    Op::Unary(UnaryOp::Not) => {
                        let v = builder.use_var(stack_vars[sp - 1]);
                        let z = builder.ins().f64const(0.0);
                        let is_zero = builder.ins().fcmp(FloatCC::Equal, v, z);
                        let one_f = builder.ins().f64const(1.0);
                        let r = builder.ins().select(is_zero, one_f, z);
                        builder.def_var(stack_vars[sp - 1], r);
                    }
                    Op::Binary(op) => {
                        sp -= 1;
                        let rhs = builder.use_var(stack_vars[sp]);
                        let lhs = builder.use_var(stack_vars[sp - 1]);
                        let res = emit_f64_binary(&mut builder, *op, lhs, rhs, bail_block);
                        builder.def_var(stack_vars[sp - 1], res);
                    }
                    Op::Jump(target) => {
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().jump(blocks[target], &[]);
                        block_open = false;
                    }
                    Op::Branch { kind, target } => {
                        sp -= 1;
                        let cond_f = builder.use_var(stack_vars[sp]);
                        let z = builder.ins().f64const(0.0);
                        let cond = builder.ins().fcmp(FloatCC::NotEqual, cond_f, z);
                        let fall = blocks[&(pc + 1)];
                        let tgt = blocks[target];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        match kind {
                            BranchKind::If | BranchKind::While | BranchKind::And => {
                                builder.ins().brif(cond, fall, &[], tgt, &[]);
                            }
                            BranchKind::Or => {
                                builder.ins().brif(cond, tgt, &[], fall, &[]);
                            }
                        }
                        block_open = false;
                    }
                    Op::JumpFalse(target) => {
                        sp -= 1;
                        let cond_f = builder.use_var(stack_vars[sp]);
                        let z = builder.ins().f64const(0.0);
                        let cond = builder.ins().fcmp(FloatCC::NotEqual, cond_f, z);
                        let fall = blocks[&(pc + 1)];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().brif(cond, fall, &[], blocks[target], &[]);
                        block_open = false;
                    }
                    Op::JumpTrue(target) => {
                        sp -= 1;
                        let cond_f = builder.use_var(stack_vars[sp]);
                        let z = builder.ins().f64const(0.0);
                        let cond = builder.ins().fcmp(FloatCC::NotEqual, cond_f, z);
                        let fall = blocks[&(pc + 1)];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().brif(cond, blocks[target], &[], fall, &[]);
                        block_open = false;
                    }
                    _ => return None,
                }
            }

            if block_open {
                builder.ins().jump(exit_block, &[]);
            }

            builder.switch_to_block(exit_block);
            for (i, &cv) in cranelift_vars.iter().enumerate() {
                let val = builder.use_var(cv);
                builder
                    .ins()
                    .store(MemFlags::trusted(), val, vars_ptr, (i * 8) as i32);
            }
            let total_steps = builder.use_var(steps_var);
            builder.ins().return_(&[total_steps]);

            builder.switch_to_block(oos_block);
            for (i, &cv) in cranelift_vars.iter().enumerate() {
                let val = builder.use_var(cv);
                builder
                    .ins()
                    .store(MemFlags::trusted(), val, vars_ptr, (i * 8) as i32);
            }
            let neg2 = builder.ins().iconst(types::I64, JIT_OUT_OF_STEPS);
            builder.ins().return_(&[neg2]);

            builder.switch_to_block(bail_block);
            let neg1 = builder.ins().iconst(types::I64, JIT_BAILOUT);
            builder.ins().return_(&[neg1]);

            builder.seal_all_blocks();
            builder.finalize();
        }

        self.module.define_function(func_id, &mut ctx).ok()?;
        self.module.clear_context(&mut ctx);
        self.module.finalize_definitions().ok()?;

        let code_ptr = self.module.get_finalized_function(func_id);
        let func: JitFloatLoopFn = unsafe { std::mem::transmute(code_ptr) };

        Some(CompiledLoop::Float {
            func,
            var_names,
            exit_pc,
        })
    }

    /// Compile a pure `i64` A Mini function (including direct self-recursion like `fib(n)`).
    pub fn compile_numeric_fn(
        &mut self,
        fdef: &FunctionDef,
        uses_ticks: bool,
    ) -> Option<CompiledIntFn> {
        let param_count = fdef.parameters.len();
        if param_count > 8 || fdef.is_async || fdef.code.is_empty() {
            return None;
        }

        let code = &fdef.code;
        let mut var_names: Vec<String> = fdef.parameters.clone();
        let mut var_index: HashMap<String, usize> = HashMap::new();
        for (i, p) in fdef.parameters.iter().enumerate() {
            var_index.insert(p.clone(), i);
        }

        let mut max_stack: usize = 0;
        let mut stack_depth: usize = 0;

        for (pc, instr) in code.iter().enumerate() {
            match &instr.op {
                Op::Tick | Op::Nop | Op::ExprEnter | Op::ExprExit => {}
                Op::Const(Value::Int(_)) | Op::Const(Value::Bool(_)) => stack_depth += 1,
                Op::Const(Value::Null) => {
                    // Allow implicit trailing `CONST null; RETURN` emitted by compiler.
                    if pc + 1 < code.len() && matches!(code[pc + 1].op, Op::Return) {
                        stack_depth += 1;
                    } else {
                        return None;
                    }
                }
                Op::Load(name) => {
                    // Function must only read its own params/locals (no global capture).
                    if !var_index.contains_key(name) {
                        return None;
                    }
                    stack_depth += 1;
                }
                Op::Store(name) => {
                    if !var_index.contains_key(name) {
                        let idx = var_names.len();
                        var_names.push(name.clone());
                        var_index.insert(name.clone(), idx);
                    }
                    stack_depth = stack_depth.checked_sub(1)?;
                }
                Op::Unary(UnaryOp::Negate) | Op::Unary(UnaryOp::Not) => {
                    if stack_depth < 1 {
                        return None;
                    }
                }
                Op::Binary(op) => {
                    if *op == BinaryOp::Divide {
                        return None;
                    }
                    stack_depth = stack_depth.checked_sub(1)?;
                }
                Op::PrepareUser(name) => {
                    if name != &fdef.name {
                        return None;
                    }
                }
                Op::CallPrepared { name, argc } | Op::CallUser { name, argc } => {
                    if name != &fdef.name || *argc != param_count {
                        return None;
                    }
                    stack_depth = stack_depth.checked_sub(*argc)?;
                    stack_depth += 1;
                }
                Op::Branch { target, .. } | Op::JumpFalse(target) | Op::JumpTrue(target) => {
                    stack_depth = stack_depth.checked_sub(1)?;
                    if *target >= code.len() {
                        return None;
                    }
                }
                Op::Jump(target) => {
                    if *target >= code.len() {
                        return None;
                    }
                }
                Op::Return => {
                    stack_depth = stack_depth.checked_sub(1)?;
                }
                _ => return None,
            }
            if stack_depth > max_stack {
                max_stack = stack_depth;
            }
        }

        if max_stack > 32 {
            return None;
        }

        let ptr_type = self.module.target_config().pointer_type();

        // 1. Declare inner native function:
        //    fn(p0..pN, steps_ptr, max_steps, depth_ptr, max_depth, status_ptr) -> i64
        let mut inner_sig = self.module.make_signature();
        for _ in 0..param_count {
            inner_sig.params.push(AbiParam::new(types::I64));
        }
        inner_sig.params.push(AbiParam::new(ptr_type)); // steps_ptr
        inner_sig.params.push(AbiParam::new(types::I64)); // max_steps
        inner_sig.params.push(AbiParam::new(ptr_type)); // depth_ptr
        inner_sig.params.push(AbiParam::new(types::I64)); // max_depth
        inner_sig.params.push(AbiParam::new(ptr_type)); // status_ptr
        inner_sig.returns.push(AbiParam::new(types::I64));

        self.counter += 1;
        let inner_name = format!("amini_jit_fn_{}", self.counter);
        let inner_id = self
            .module
            .declare_function(&inner_name, Linkage::Local, &inner_sig)
            .ok()?;

        // 2. Declare trampoline entry:
        //    fn(args_ptr, steps_ptr, max_steps, depth_ptr, max_depth, status_ptr) -> i64
        let mut entry_sig = self.module.make_signature();
        entry_sig.params.push(AbiParam::new(ptr_type)); // args_ptr
        entry_sig.params.push(AbiParam::new(ptr_type)); // steps_ptr
        entry_sig.params.push(AbiParam::new(types::I64)); // max_steps
        entry_sig.params.push(AbiParam::new(ptr_type)); // depth_ptr
        entry_sig.params.push(AbiParam::new(types::I64)); // max_depth
        entry_sig.params.push(AbiParam::new(ptr_type)); // status_ptr
        entry_sig.returns.push(AbiParam::new(types::I64));

        let entry_name = format!("amini_jit_fn_entry_{}", self.counter);
        let entry_id = self
            .module
            .declare_function(&entry_name, Linkage::Local, &entry_sig)
            .ok()?;

        // Compile inner function.
        let mut ctx = self.module.make_context();
        ctx.func.signature = inner_sig.clone();
        ctx.func.name = UserFuncName::user(0, inner_id.as_u32());
        let self_ref = self.module.declare_func_in_func(inner_id, &mut ctx.func);

        let block_pcs = collect_block_pcs(code, 0, code.len() - 1, code.len());
        let mut fb_ctx = FunctionBuilderContext::new();
        {
            let mut builder = FunctionBuilder::new(&mut ctx.func, &mut fb_ctx);
            let entry_block = builder.create_block();
            builder.append_block_params_for_function_params(entry_block);

            let oos_block = builder.create_block();
            let bail_block = builder.create_block();
            let depth_block = builder.create_block();
            let propagate_block = builder.create_block();

            let mut blocks: HashMap<usize, cranelift_codegen::ir::Block> = HashMap::new();
            for &pc in &block_pcs {
                blocks.insert(pc, builder.create_block());
            }

            let mut cranelift_vars = Vec::with_capacity(var_names.len());
            for i in 0..var_names.len() {
                let v = Variable::from_u32(i as u32);
                builder.declare_var(v, types::I64);
                cranelift_vars.push(v);
            }
            let mut stack_vars = Vec::with_capacity(max_stack);
            for i in 0..max_stack {
                let v = Variable::from_u32((var_names.len() + i) as u32);
                builder.declare_var(v, types::I64);
                stack_vars.push(v);
            }

            builder.switch_to_block(entry_block);
            let params = builder.block_params(entry_block).to_vec();
            let steps_ptr = params[param_count];
            let max_steps = params[param_count + 1];
            let depth_ptr = params[param_count + 2];
            let max_depth = params[param_count + 3];
            let status_ptr = params[param_count + 4];

            let zero = builder.ins().iconst(types::I64, 0);
            for (i, &cv) in cranelift_vars.iter().enumerate() {
                let init_val = if i < param_count { params[i] } else { zero };
                builder.def_var(cv, init_val);
            }

            // Increment & check recursion depth.
            let cur_depth = builder.ins().load(types::I64, MemFlags::trusted(), depth_ptr, 0);
            let next_depth = builder.ins().iadd_imm(cur_depth, 1);
            let over_depth = builder.ins().icmp(IntCC::SignedGreaterThan, next_depth, max_depth);
            let start_blk = builder.create_block();
            builder.ins().brif(over_depth, depth_block, &[], start_blk, &[]);
            builder.switch_to_block(start_blk);
            builder.ins().store(MemFlags::trusted(), next_depth, depth_ptr, 0);
            builder.ins().jump(blocks[&0], &[]);

            let mut sp: usize = 0;
            let mut block_sp: HashMap<usize, usize> = HashMap::new();
            block_sp.insert(0, 0);
            let mut block_open = false;

            for pc in 0..code.len() {
                if let Some(&blk) = blocks.get(&pc) {
                    if block_open {
                        block_sp.entry(pc).or_insert(sp);
                        builder.ins().jump(blk, &[]);
                    }
                    builder.switch_to_block(blk);
                    if let Some(&saved) = block_sp.get(&pc) {
                        sp = saved;
                    }
                    block_open = true;
                }
                if !block_open {
                    continue;
                }

                if matches!(code[pc].op, Op::Tick) || !uses_ticks {
                    let cur = builder.ins().load(types::I64, MemFlags::trusted(), steps_ptr, 0);
                    let next = builder.ins().iadd_imm(cur, 1);
                    builder.ins().store(MemFlags::trusted(), next, steps_ptr, 0);
                    let over = builder.ins().icmp(IntCC::SignedGreaterThan, next, max_steps);
                    let cont_blk = builder.create_block();
                    builder.ins().brif(over, oos_block, &[], cont_blk, &[]);
                    builder.switch_to_block(cont_blk);
                }

                match &code[pc].op {
                    Op::Tick | Op::Nop | Op::ExprEnter | Op::ExprExit | Op::PrepareUser(_) => {}
                    Op::Const(Value::Int(i)) => {
                        let v = builder.ins().iconst(types::I64, *i);
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Const(Value::Bool(b)) => {
                        let v = builder.ins().iconst(types::I64, if *b { 1 } else { 0 });
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Const(Value::Null) => {
                        let v = builder.ins().iconst(types::I64, 0);
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Load(name) => {
                        let idx = var_index[name];
                        let v = builder.use_var(cranelift_vars[idx]);
                        builder.def_var(stack_vars[sp], v);
                        sp += 1;
                    }
                    Op::Store(name) => {
                        sp -= 1;
                        let v = builder.use_var(stack_vars[sp]);
                        let idx = var_index[name];
                        builder.def_var(cranelift_vars[idx], v);
                    }
                    Op::Unary(UnaryOp::Negate) => {
                        let v = builder.use_var(stack_vars[sp - 1]);
                        let min_val = builder.ins().iconst(types::I64, i64::MIN);
                        let is_min = builder.ins().icmp(IntCC::Equal, v, min_val);
                        let ok_blk = builder.create_block();
                        builder.ins().brif(is_min, bail_block, &[], ok_blk, &[]);
                        builder.switch_to_block(ok_blk);
                        let r = builder.ins().ineg(v);
                        builder.def_var(stack_vars[sp - 1], r);
                    }
                    Op::Unary(UnaryOp::Not) => {
                        let v = builder.use_var(stack_vars[sp - 1]);
                        let r = builder.ins().bxor_imm(v, 1);
                        builder.def_var(stack_vars[sp - 1], r);
                    }
                    Op::Binary(op) => {
                        sp -= 1;
                        let rhs = builder.use_var(stack_vars[sp]);
                        let lhs = builder.use_var(stack_vars[sp - 1]);
                        let res = emit_checked_i64_binary(&mut builder, *op, lhs, rhs, bail_block)?;
                        builder.def_var(stack_vars[sp - 1], res);
                    }
                    Op::CallPrepared { argc, .. } | Op::CallUser { argc, .. } => {
                        let base = sp - argc;
                        let mut call_args = Vec::with_capacity(argc + 5);
                        for i in 0..*argc {
                            call_args.push(builder.use_var(stack_vars[base + i]));
                        }
                        call_args.push(steps_ptr);
                        call_args.push(max_steps);
                        call_args.push(depth_ptr);
                        call_args.push(max_depth);
                        call_args.push(status_ptr);
                        let inst = builder.ins().call(self_ref, &call_args);
                        let ret_val = builder.inst_results(inst)[0];
                        let status =
                            builder.ins().load(types::I64, MemFlags::trusted(), status_ptr, 0);
                        let has_err = builder.ins().icmp_imm(IntCC::NotEqual, status, JIT_OK);
                        let ok_blk = builder.create_block();
                        builder.ins().brif(has_err, propagate_block, &[], ok_blk, &[]);
                        builder.switch_to_block(ok_blk);
                        sp = base;
                        builder.def_var(stack_vars[sp], ret_val);
                        sp += 1;
                    }
                    Op::Jump(target) => {
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().jump(blocks[target], &[]);
                        block_open = false;
                    }
                    Op::Branch { kind, target } => {
                        sp -= 1;
                        let cond = builder.use_var(stack_vars[sp]);
                        let fall = blocks[&(pc + 1)];
                        let tgt = blocks[target];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        match kind {
                            BranchKind::If | BranchKind::While | BranchKind::And => {
                                builder.ins().brif(cond, fall, &[], tgt, &[]);
                            }
                            BranchKind::Or => {
                                builder.ins().brif(cond, tgt, &[], fall, &[]);
                            }
                        }
                        block_open = false;
                    }
                    Op::JumpFalse(target) => {
                        sp -= 1;
                        let cond = builder.use_var(stack_vars[sp]);
                        let fall = blocks[&(pc + 1)];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().brif(cond, fall, &[], blocks[target], &[]);
                        block_open = false;
                    }
                    Op::JumpTrue(target) => {
                        sp -= 1;
                        let cond = builder.use_var(stack_vars[sp]);
                        let fall = blocks[&(pc + 1)];
                        block_sp.entry(pc + 1).or_insert(sp);
                        block_sp.entry(*target).or_insert(sp);
                        builder.ins().brif(cond, blocks[target], &[], fall, &[]);
                        block_open = false;
                    }
                    Op::Return => {
                        sp -= 1;
                        let ret_val = builder.use_var(stack_vars[sp]);
                        let cur_d =
                            builder.ins().load(types::I64, MemFlags::trusted(), depth_ptr, 0);
                        let new_d = builder.ins().iadd_imm(cur_d, -1);
                        builder.ins().store(MemFlags::trusted(), new_d, depth_ptr, 0);
                        builder.ins().return_(&[ret_val]);
                        block_open = false;
                    }
                    _ => return None,
                }
            }

            if block_open {
                let cur_d = builder.ins().load(types::I64, MemFlags::trusted(), depth_ptr, 0);
                let new_d = builder.ins().iadd_imm(cur_d, -1);
                builder.ins().store(MemFlags::trusted(), new_d, depth_ptr, 0);
                let z = builder.ins().iconst(types::I64, 0);
                builder.ins().return_(&[z]);
            }

            // OOS exit
            builder.switch_to_block(oos_block);
            let s_oos = builder.ins().iconst(types::I64, JIT_OUT_OF_STEPS);
            builder.ins().store(MemFlags::trusted(), s_oos, status_ptr, 0);
            let d_oos = builder.ins().load(types::I64, MemFlags::trusted(), depth_ptr, 0);
            let nd_oos = builder.ins().iadd_imm(d_oos, -1);
            builder.ins().store(MemFlags::trusted(), nd_oos, depth_ptr, 0);
            let z1 = builder.ins().iconst(types::I64, 0);
            builder.ins().return_(&[z1]);

            // Overflow/bailout exit
            builder.switch_to_block(bail_block);
            let s_bail = builder.ins().iconst(types::I64, JIT_BAILOUT);
            builder.ins().store(MemFlags::trusted(), s_bail, status_ptr, 0);
            let d_bail = builder.ins().load(types::I64, MemFlags::trusted(), depth_ptr, 0);
            let nd_bail = builder.ins().iadd_imm(d_bail, -1);
            builder.ins().store(MemFlags::trusted(), nd_bail, depth_ptr, 0);
            let z2 = builder.ins().iconst(types::I64, 0);
            builder.ins().return_(&[z2]);

            // Call-depth exceeded exit (did not increment depth)
            builder.switch_to_block(depth_block);
            let s_dep = builder.ins().iconst(types::I64, JIT_CALL_DEPTH);
            builder.ins().store(MemFlags::trusted(), s_dep, status_ptr, 0);
            let z3 = builder.ins().iconst(types::I64, 0);
            builder.ins().return_(&[z3]);

            // Propagate callee error/status up the stack
            builder.switch_to_block(propagate_block);
            let d_prop = builder.ins().load(types::I64, MemFlags::trusted(), depth_ptr, 0);
            let nd_prop = builder.ins().iadd_imm(d_prop, -1);
            builder.ins().store(MemFlags::trusted(), nd_prop, depth_ptr, 0);
            let z4 = builder.ins().iconst(types::I64, 0);
            builder.ins().return_(&[z4]);

            builder.seal_all_blocks();
            builder.finalize();
        }

        self.module.define_function(inner_id, &mut ctx).ok()?;
        self.module.clear_context(&mut ctx);

        // Compile trampoline entry.
        let mut ectx = self.module.make_context();
        ectx.func.signature = entry_sig;
        ectx.func.name = UserFuncName::user(0, entry_id.as_u32());
        let inner_ref = self.module.declare_func_in_func(inner_id, &mut ectx.func);
        let mut efb_ctx = FunctionBuilderContext::new();
        {
            let mut builder = FunctionBuilder::new(&mut ectx.func, &mut efb_ctx);
            let blk = builder.create_block();
            builder.append_block_params_for_function_params(blk);
            builder.switch_to_block(blk);
            let p = builder.block_params(blk).to_vec();
            let args_ptr = p[0];
            let mut call_args = Vec::with_capacity(param_count + 5);
            for i in 0..param_count {
                let v = builder.ins().load(
                    types::I64,
                    MemFlags::trusted(),
                    args_ptr,
                    (i * 8) as i32,
                );
                call_args.push(v);
            }
            call_args.extend_from_slice(&p[1..6]);
            let inst = builder.ins().call(inner_ref, &call_args);
            let res = builder.inst_results(inst)[0];
            builder.ins().return_(&[res]);
            builder.seal_all_blocks();
            builder.finalize();
        }

        self.module.define_function(entry_id, &mut ectx).ok()?;
        self.module.clear_context(&mut ectx);
        self.module.finalize_definitions().ok()?;

        let code_ptr = self.module.get_finalized_function(entry_id);
        let entry: JitIntFnEntry = unsafe { std::mem::transmute(code_ptr) };

        Some(CompiledIntFn { entry, param_count })
    }
}

fn collect_block_pcs(
    code: &[Instr],
    start: usize,
    end: usize,
    exit_pc: usize,
) -> BTreeSet<usize> {
    let mut pcs = BTreeSet::new();
    pcs.insert(start);
    pcs.insert(exit_pc);
    for pc in start..=end {
        match &code[pc].op {
            Op::Branch { target, .. } | Op::JumpFalse(target) | Op::JumpTrue(target) => {
                pcs.insert(*target);
                if pc + 1 <= exit_pc {
                    pcs.insert(pc + 1);
                }
            }
            Op::Jump(target) => {
                pcs.insert(*target);
            }
            Op::Return => {
                if pc + 1 < exit_pc {
                    pcs.insert(pc + 1);
                }
            }
            _ => {}
        }
    }
    pcs
}

fn emit_checked_i64_binary(
    builder: &mut FunctionBuilder<'_>,
    op: BinaryOp,
    lhs: cranelift_codegen::ir::Value,
    rhs: cranelift_codegen::ir::Value,
    bail_block: cranelift_codegen::ir::Block,
) -> Option<cranelift_codegen::ir::Value> {
    let res = match op {
        BinaryOp::Add => {
            let (val, of) = builder.ins().sadd_overflow(lhs, rhs);
            let ok = builder.create_block();
            builder.ins().brif(of, bail_block, &[], ok, &[]);
            builder.switch_to_block(ok);
            val
        }
        BinaryOp::Subtract => {
            let (val, of) = builder.ins().ssub_overflow(lhs, rhs);
            let ok = builder.create_block();
            builder.ins().brif(of, bail_block, &[], ok, &[]);
            builder.switch_to_block(ok);
            val
        }
        BinaryOp::Multiply => {
            let (val, of) = builder.ins().smul_overflow(lhs, rhs);
            let ok = builder.create_block();
            builder.ins().brif(of, bail_block, &[], ok, &[]);
            builder.switch_to_block(ok);
            val
        }
        BinaryOp::Equal => {
            let c = builder.ins().icmp(IntCC::Equal, lhs, rhs);
            builder.ins().uextend(types::I64, c)
        }
        BinaryOp::NotEqual => {
            let c = builder.ins().icmp(IntCC::NotEqual, lhs, rhs);
            builder.ins().uextend(types::I64, c)
        }
        BinaryOp::Less => {
            let c = builder.ins().icmp(IntCC::SignedLessThan, lhs, rhs);
            builder.ins().uextend(types::I64, c)
        }
        BinaryOp::LessEqual => {
            let c = builder.ins().icmp(IntCC::SignedLessThanOrEqual, lhs, rhs);
            builder.ins().uextend(types::I64, c)
        }
        BinaryOp::Greater => {
            let c = builder.ins().icmp(IntCC::SignedGreaterThan, lhs, rhs);
            builder.ins().uextend(types::I64, c)
        }
        BinaryOp::GreaterEqual => {
            let c = builder.ins().icmp(IntCC::SignedGreaterThanOrEqual, lhs, rhs);
            builder.ins().uextend(types::I64, c)
        }
        BinaryOp::Divide => return None,
    };
    Some(res)
}

fn emit_f64_binary(
    builder: &mut FunctionBuilder<'_>,
    op: BinaryOp,
    lhs: cranelift_codegen::ir::Value,
    rhs: cranelift_codegen::ir::Value,
    bail_block: cranelift_codegen::ir::Block,
) -> cranelift_codegen::ir::Value {
    match op {
        BinaryOp::Add => builder.ins().fadd(lhs, rhs),
        BinaryOp::Subtract => builder.ins().fsub(lhs, rhs),
        BinaryOp::Multiply => builder.ins().fmul(lhs, rhs),
        BinaryOp::Divide => {
            let zero = builder.ins().f64const(0.0);
            let is_zero = builder.ins().fcmp(FloatCC::Equal, rhs, zero);
            let ok = builder.create_block();
            builder.ins().brif(is_zero, bail_block, &[], ok, &[]);
            builder.switch_to_block(ok);
            builder.ins().fdiv(lhs, rhs)
        }
        BinaryOp::Equal => fcmp_to_f64(builder, FloatCC::Equal, lhs, rhs),
        BinaryOp::NotEqual => fcmp_to_f64(builder, FloatCC::NotEqual, lhs, rhs),
        BinaryOp::Less => fcmp_to_f64(builder, FloatCC::LessThan, lhs, rhs),
        BinaryOp::LessEqual => fcmp_to_f64(builder, FloatCC::LessThanOrEqual, lhs, rhs),
        BinaryOp::Greater => fcmp_to_f64(builder, FloatCC::GreaterThan, lhs, rhs),
        BinaryOp::GreaterEqual => fcmp_to_f64(builder, FloatCC::GreaterThanOrEqual, lhs, rhs),
    }
}

fn fcmp_to_f64(
    builder: &mut FunctionBuilder<'_>,
    cc: FloatCC,
    lhs: cranelift_codegen::ir::Value,
    rhs: cranelift_codegen::ir::Value,
) -> cranelift_codegen::ir::Value {
    let c = builder.ins().fcmp(cc, lhs, rhs);
    let one = builder.ins().f64const(1.0);
    let zero = builder.ins().f64const(0.0);
    builder.ins().select(c, one, zero)
}
