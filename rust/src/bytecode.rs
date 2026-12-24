use crate::value::Value;
use serde_json::Value as JsonValue;
use std::collections::HashMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum UnaryOp {
    Negate,
    Not,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BinaryOp {
    Add,
    Subtract,
    Multiply,
    Divide,
    Equal,
    NotEqual,
    Less,
    LessEqual,
    Greater,
    GreaterEqual,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BranchKind {
    If,
    While,
    And,
    Or,
}

impl BranchKind {
    pub fn error_message(self) -> &'static str {
        match self {
            BranchKind::If => "If condition must be a boolean",
            BranchKind::While => "While condition must be a boolean",
            BranchKind::And => "'and' requires booleans",
            BranchKind::Or => "'or' requires booleans",
        }
    }
}

#[derive(Clone, Debug)]
pub enum Op {
    Tick,
    Nop,
    ExprEnter,
    ExprExit,
    Const(Value),
    Load(String),
    Store(String),
    StoreIndex(String),
    StoreIndexValue,
    CheckCollection(usize),
    List(usize),
    Map(usize),
    MapNew,
    MapSet,
    Get,
    Unary(UnaryOp),
    Binary(BinaryOp),
    AssertBool,
    AssertLogical(String),
    DefineFunction { name: String, fn_id: String },
    PrepareUser(String),
    PrepareModule { module: String, name: String },
    Import { path: String, alias: String },
    TryBegin { target: usize, error_name: String },
    TryEnd,
    Call { name: String, argc: usize },
    CallUser { name: String, argc: usize },
    CallPrepared { name: String, argc: usize },
    CallModule { module: String, name: String, argc: usize },
    CallModulePrepared { name: String, argc: usize },
    Print,
    Pop,
    Jump(usize),
    JumpFalse(usize),
    JumpTrue(usize),
    Branch { kind: BranchKind, target: usize },
    Halt,
    Return,
    Throw,
    Await,
    Spawn,
}

#[derive(Clone, Debug)]
pub struct Instr {
    pub op: Op,
    pub line: u32,
    pub col: u32,
}

#[derive(Clone, Debug)]
pub struct FunctionDef {
    pub id: String,
    pub name: String,
    pub parameters: Vec<String>,
    pub is_async: bool,
    pub code: Vec<Instr>,
    pub line: u32,
    pub col: u32,
}

#[derive(Clone, Debug)]
pub struct BytecodeProgram {
    pub uses_ticks: bool,
    pub code: Vec<Instr>,
    pub functions: HashMap<String, FunctionDef>,
}

pub fn decode_bytecode(json_text: &str) -> Result<BytecodeProgram, String> {
    let root: JsonValue =
        serde_json::from_str(json_text).map_err(|e| format!("Invalid bytecode JSON: {e}"))?;
    decode_bytecode_value(&root)
}

pub fn decode_bytecode_value(root: &JsonValue) -> Result<BytecodeProgram, String> {
    let obj = root
        .as_object()
        .ok_or_else(|| "Bytecode root must be an object".to_string())?;
    let format = obj.get("format").and_then(|v| v.as_str()).unwrap_or("");
    if format != "amini-bytecode" {
        return Err(format!("Unsupported bytecode format: {format:?}"));
    }
    let uses_ticks = obj
        .get("step_metering")
        .and_then(|v| v.as_str())
        .map(|s| s == "statements")
        .unwrap_or(false);

    let code_arr = obj
        .get("code")
        .and_then(|v| v.as_array())
        .ok_or_else(|| "Bytecode 'code' must be an array".to_string())?;
    let mut code = Vec::with_capacity(code_arr.len());
    for raw in code_arr {
        code.push(decode_instr(raw)?);
    }

    let mut functions = HashMap::new();
    if let Some(fns_obj) = obj.get("functions").and_then(|v| v.as_object()) {
        for (id, fval) in fns_obj {
            let fobj = fval
                .as_object()
                .ok_or_else(|| format!("Function '{id}' must be an object"))?;
            let name = fobj
                .get("name")
                .and_then(|v| v.as_str())
                .unwrap_or(id)
                .to_string();
            let parameters = fobj
                .get("parameters")
                .and_then(|v| v.as_array())
                .map(|arr| {
                    arr.iter()
                        .filter_map(|p| p.as_str().map(|s| s.to_string()))
                        .collect()
                })
                .unwrap_or_default();
            let is_async = fobj
                .get("is_async")
                .and_then(|v| v.as_bool())
                .unwrap_or(false);
            let loc = fobj.get("location").and_then(|v| v.as_array());
            let line = loc
                .and_then(|a| a.first())
                .and_then(|v| v.as_u64())
                .unwrap_or(1) as u32;
            let col = loc
                .and_then(|a| a.get(1))
                .and_then(|v| v.as_u64())
                .unwrap_or(1) as u32;
            let fcode_arr = fobj
                .get("code")
                .and_then(|v| v.as_array())
                .ok_or_else(|| format!("Function '{id}' missing code"))?;
            let mut fcode = Vec::with_capacity(fcode_arr.len());
            for raw in fcode_arr {
                fcode.push(decode_instr(raw)?);
            }
            functions.insert(
                id.clone(),
                FunctionDef {
                    id: id.clone(),
                    name,
                    parameters,
                    is_async,
                    code: fcode,
                    line,
                    col,
                },
            );
        }
    }

    Ok(BytecodeProgram {
        uses_ticks,
        code,
        functions,
    })
}

fn decode_instr(raw: &JsonValue) -> Result<Instr, String> {
    let arr = raw
        .as_array()
        .ok_or_else(|| "Instruction must be an array".to_string())?;
    if arr.len() < 3 {
        return Err(format!("Instruction too short: {raw}"));
    }
    let opcode = arr[0]
        .as_str()
        .ok_or_else(|| "Opcode must be a string".to_string())?;
    let line = arr[arr.len() - 2].as_u64().unwrap_or(0) as u32;
    let col = arr[arr.len() - 1].as_u64().unwrap_or(0) as u32;
    let args = &arr[1..arr.len() - 2];

    let op = match opcode {
        "TICK" => Op::Tick,
        "NOP" => Op::Nop,
        "EXPR_ENTER" => Op::ExprEnter,
        "EXPR_EXIT" => Op::ExprExit,
        "CONST" => Op::Const(Value::from_json(args.first().unwrap_or(&JsonValue::Null))),
        "LOAD" => Op::Load(req_str(args, 0, opcode)?),
        "STORE" => Op::Store(req_str(args, 0, opcode)?),
        "STORE_INDEX" => Op::StoreIndex(req_str(args, 0, opcode)?),
        "STORE_INDEX_VALUE" => Op::StoreIndexValue,
        "CHECK_COLLECTION" => Op::CheckCollection(req_usize(args, 0, opcode)?),
        "LIST" => Op::List(req_usize(args, 0, opcode)?),
        "MAP" => Op::Map(req_usize(args, 0, opcode)?),
        "MAP_NEW" => Op::MapNew,
        "MAP_SET" => Op::MapSet,
        "GET" => Op::Get,
        "UNARY" => {
            let s = req_str(args, 0, opcode)?;
            Op::Unary(match s.as_str() {
                "NEGATE" => UnaryOp::Negate,
                "NOT" => UnaryOp::Not,
                other => return Err(format!("Unknown unary op: {other}")),
            })
        }
        "BINARY" => {
            let s = req_str(args, 0, opcode)?;
            Op::Binary(match s.as_str() {
                "ADD" => BinaryOp::Add,
                "SUBTRACT" => BinaryOp::Subtract,
                "MULTIPLY" => BinaryOp::Multiply,
                "DIVIDE" => BinaryOp::Divide,
                "EQUAL" => BinaryOp::Equal,
                "NOT_EQUAL" => BinaryOp::NotEqual,
                "LESS" => BinaryOp::Less,
                "LESS_EQUAL" => BinaryOp::LessEqual,
                "GREATER" => BinaryOp::Greater,
                "GREATER_EQUAL" => BinaryOp::GreaterEqual,
                other => return Err(format!("Unknown binary op: {other}")),
            })
        }
        "ASSERT_BOOL" => Op::AssertBool,
        "ASSERT_LOGICAL" => Op::AssertLogical(req_str(args, 0, opcode)?),
        "DEFINE_FUNCTION" => Op::DefineFunction {
            name: req_str(args, 0, opcode)?,
            fn_id: req_str(args, 1, opcode)?,
        },
        "PREPARE_USER" => Op::PrepareUser(req_str(args, 0, opcode)?),
        "PREPARE_MODULE" => Op::PrepareModule {
            module: req_str(args, 0, opcode)?,
            name: req_str(args, 1, opcode)?,
        },
        "IMPORT" => Op::Import {
            path: req_str(args, 0, opcode)?,
            alias: req_str(args, 1, opcode)?,
        },
        "TRY_BEGIN" => Op::TryBegin {
            target: req_usize(args, 0, opcode)?,
            error_name: req_str(args, 1, opcode)?,
        },
        "TRY_END" => Op::TryEnd,
        "CALL" => Op::Call {
            name: req_str(args, 0, opcode)?,
            argc: req_usize(args, 1, opcode)?,
        },
        "CALL_USER" => Op::CallUser {
            name: req_str(args, 0, opcode)?,
            argc: req_usize(args, 1, opcode)?,
        },
        "CALL_PREPARED" => Op::CallPrepared {
            name: req_str(args, 0, opcode)?,
            argc: req_usize(args, 1, opcode)?,
        },
        "CALL_MODULE" => Op::CallModule {
            module: req_str(args, 0, opcode)?,
            name: req_str(args, 1, opcode)?,
            argc: req_usize(args, 2, opcode)?,
        },
        "CALL_MODULE_PREPARED" => Op::CallModulePrepared {
            name: req_str(args, 0, opcode)?,
            argc: req_usize(args, 1, opcode)?,
        },
        "PRINT" => Op::Print,
        "POP" => Op::Pop,
        "JUMP" => Op::Jump(req_usize(args, 0, opcode)?),
        "JUMP_FALSE" => Op::JumpFalse(req_usize(args, 0, opcode)?),
        "JUMP_TRUE" => Op::JumpTrue(req_usize(args, 0, opcode)?),
        "BRANCH" => {
            let kind = match req_str(args, 0, opcode)?.as_str() {
                "if" => BranchKind::If,
                "while" => BranchKind::While,
                "and" => BranchKind::And,
                "or" => BranchKind::Or,
                other => return Err(format!("Unknown branch kind: {other}")),
            };
            Op::Branch {
                kind,
                target: req_usize(args, 1, opcode)?,
            }
        }
        "HALT" => Op::Halt,
        "RETURN" => Op::Return,
        "THROW" => Op::Throw,
        "AWAIT" => Op::Await,
        "SPAWN" => Op::Spawn,
        other => return Err(format!("Unsupported opcode: {other}")),
    };

    Ok(Instr { op, line, col })
}

fn req_str(args: &[JsonValue], idx: usize, opcode: &str) -> Result<String, String> {
    args.get(idx)
        .and_then(|v| v.as_str())
        .map(|s| s.to_string())
        .ok_or_else(|| format!("{opcode} missing string arg {idx}"))
}

fn req_usize(args: &[JsonValue], idx: usize, opcode: &str) -> Result<usize, String> {
    args.get(idx)
        .and_then(|v| v.as_u64())
        .map(|n| n as usize)
        .ok_or_else(|| format!("{opcode} missing integer arg {idx}"))
}
