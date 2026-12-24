use crate::value::Value;
use crate::vm::Host;
use std::cmp::Ordering;

pub fn call_builtin(name: &str, args: Vec<Value>, host: &mut dyn Host) -> Result<Value, String> {
    match name {
        "append" => {
            expect_argc(name, &args, 2)?;
            match &args[0] {
                Value::List(list) => {
                    list.borrow_mut().push(args[1].clone());
                    Ok(args[0].clone())
                }
                _ => Err("'append' requires a list".to_string()),
            }
        }
        "push" => {
            expect_argc(name, &args, 2)?;
            match &args[0] {
                Value::List(list) => {
                    list.borrow_mut().push(args[1].clone());
                    Ok(Value::Null)
                }
                _ => Err("'push' requires a list".to_string()),
            }
        }
        "pop" => {
            expect_argc(name, &args, 1)?;
            match &args[0] {
                Value::List(list) => list
                    .borrow_mut()
                    .pop()
                    .ok_or_else(|| "Cannot pop from empty list".to_string()),
                _ => Err("'pop' requires a list".to_string()),
            }
        }
        "length" => {
            expect_argc(name, &args, 1)?;
            match &args[0] {
                Value::Str(s) => Ok(Value::Int(s.chars().count() as i64)),
                Value::List(l) => Ok(Value::Int(l.borrow().len() as i64)),
                Value::Map(m) => Ok(Value::Int(m.borrow().len() as i64)),
                _ => Err("'length' requires a string, list, or map".to_string()),
            }
        }
        "join" => {
            expect_argc(name, &args, 2)?;
            let list = match &args[0] {
                Value::List(l) => l,
                _ => return Err("'join' requires a list of strings".to_string()),
            };
            let sep = match &args[1] {
                Value::Str(s) => s,
                _ => return Err("'join' separator must be a string".to_string()),
            };
            let items = list.borrow();
            let mut out = String::new();
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push_str(sep);
                }
                match item {
                    Value::Str(s) => out.push_str(s),
                    _ => return Err("'join' requires a list of strings".to_string()),
                }
            }
            Ok(Value::Str(out))
        }
        "split" => {
            expect_argc(name, &args, 2)?;
            let text = req_str(name, &args[0])?;
            let sep = req_str(name, &args[1])?;
            let parts = if sep.is_empty() {
                text.chars().map(|c| Value::Str(c.to_string())).collect()
            } else {
                text.split(sep).map(|p| Value::Str(p.to_string())).collect()
            };
            Ok(Value::List(std::rc::Rc::new(std::cell::RefCell::new(parts))))
        }
        "upper" => {
            expect_argc(name, &args, 1)?;
            Ok(Value::Str(req_str(name, &args[0])?.to_uppercase()))
        }
        "lower" => {
            expect_argc(name, &args, 1)?;
            Ok(Value::Str(req_str(name, &args[0])?.to_lowercase()))
        }
        "trim" => {
            expect_argc(name, &args, 1)?;
            Ok(Value::Str(req_str(name, &args[0])?.trim().to_string()))
        }
        "replace" => {
            if args.len() != 3 && args.len() != 4 {
                return Err(format!("'replace' expects 3 or 4 arguments, got {}", args.len()));
            }
            let text = req_str(name, &args[0])?;
            let old = req_str(name, &args[1])?;
            let new = req_str(name, &args[2])?;
            if args.len() == 4 {
                let count = match &args[3] {
                    Value::Int(i) if *i >= 0 => *i as usize,
                    _ => return Err("'replace' count must be a non-negative integer".to_string()),
                };
                Ok(Value::Str(text.replacen(old, new, count)))
            } else {
                Ok(Value::Str(text.replace(old, new)))
            }
        }
        "slice" => {
            expect_argc(name, &args, 3)?;
            let start = match &args[1] {
                Value::Int(i) => *i,
                _ => return Err("'slice' start must be an integer".to_string()),
            };
            let end = match &args[2] {
                Value::Int(i) => *i,
                _ => return Err("'slice' end must be an integer".to_string()),
            };
            match &args[0] {
                Value::Str(s) => {
                    let chars: Vec<char> = s.chars().collect();
                    let len = chars.len() as i64;
                    let a = clamp_idx(start, len) as usize;
                    let b = clamp_idx(end, len) as usize;
                    if a >= b {
                        Ok(Value::Str(String::new()))
                    } else {
                        Ok(Value::Str(chars[a..b].iter().collect()))
                    }
                }
                Value::List(l) => {
                    let items = l.borrow();
                    let len = items.len() as i64;
                    let a = clamp_idx(start, len) as usize;
                    let b = clamp_idx(end, len) as usize;
                    let slice = if a >= b {
                        Vec::new()
                    } else {
                        items[a..b].to_vec()
                    };
                    Ok(Value::List(std::rc::Rc::new(std::cell::RefCell::new(slice))))
                }
                _ => Err("'slice' requires a string or list".to_string()),
            }
        }
        "sort" => {
            expect_argc(name, &args, 1)?;
            let list = match &args[0] {
                Value::List(l) => l,
                _ => return Err("'sort' requires a list".to_string()),
            };
            let mut sorted = list.borrow().clone();
            let mut err: Option<String> = None;
            sorted.sort_by(|a, b| match (a, b) {
                (Value::Int(x), Value::Int(y)) => x.cmp(y),
                (Value::Float(x), Value::Float(y)) => x.partial_cmp(y).unwrap_or(Ordering::Equal),
                (Value::Int(x), Value::Float(y)) => {
                    (*x as f64).partial_cmp(y).unwrap_or(Ordering::Equal)
                }
                (Value::Float(x), Value::Int(y)) => {
                    x.partial_cmp(&(*y as f64)).unwrap_or(Ordering::Equal)
                }
                (Value::Str(x), Value::Str(y)) => x.cmp(y),
                _ => {
                    err = Some("'sort' requires comparable values of the same type".to_string());
                    Ordering::Equal
                }
            });
            if let Some(e) = err {
                return Err(e);
            }
            Ok(Value::List(std::rc::Rc::new(std::cell::RefCell::new(sorted))))
        }
        "parse_int" => {
            expect_argc(name, &args, 1)?;
            let s = req_str(name, &args[0])?;
            s.trim()
                .parse::<i64>()
                .map(Value::Int)
                .map_err(|_| format!("Cannot parse integer from '{s}'"))
        }
        "parse_float" => {
            expect_argc(name, &args, 1)?;
            let s = req_str(name, &args[0])?;
            s.trim()
                .parse::<f64>()
                .map(Value::Float)
                .map_err(|_| format!("Cannot parse float from '{s}'"))
        }
        "json_encode" => {
            expect_argc(name, &args, 1)?;
            Ok(Value::Str(args[0].to_json_string()))
        }
        "json_decode" => {
            expect_argc(name, &args, 1)?;
            let s = req_str(name, &args[0])?;
            let v: serde_json::Value =
                serde_json::from_str(s).map_err(|e| format!("JSON decode error: {e}"))?;
            Ok(Value::from_json(&v))
        }
        "utc_now" => {
            expect_argc(name, &args, 0)?;
            Ok(Value::Str(host.utc_now()))
        }
        "str" | "text" => {
            expect_argc(name, &args, 1)?;
            Ok(Value::Str(args[0].to_output_string()))
        }
        "abs" => {
            expect_argc(name, &args, 1)?;
            match &args[0] {
                Value::Int(i) => Ok(Value::Int(i.abs())),
                Value::Float(f) => Ok(Value::Float(f.abs())),
                _ => Err("'abs' requires a number".to_string()),
            }
        }
        other => Err(format!("Unknown bytecode built-in '{other}'")),
    }
}

fn expect_argc(name: &str, args: &[Value], expected: usize) -> Result<(), String> {
    if args.len() != expected {
        Err(format!("'{name}' expects {expected} arguments, got {}", args.len()))
    } else {
        Ok(())
    }
}

fn req_str<'a>(name: &str, val: &'a Value) -> Result<&'a str, String> {
    match val {
        Value::Str(s) => Ok(s.as_str()),
        _ => Err(format!("'{name}' requires a string")),
    }
}

fn clamp_idx(idx: i64, len: i64) -> i64 {
    let i = if idx < 0 { len + idx } else { idx };
    i.clamp(0, len)
}
