//! Cooperative async runtime for the A Mini Rust VM.
//!
//! This module provides the shared runtime state used by the `AWAIT` and
//! `SPAWN` bytecode opcodes and the `sleep` / `emit` / `receive` built-ins:
//!
//! - Named event queues (`emit` publishes a payload, `receive` consumes one).
//! - A task registry used by `spawn` (registers a finished task's result) and
//!   `await task` (looks up the result).
//!
//! All waiting is done by blocking the current thread: `sleep` sleeps, and
//! `receive` polls the queue until a message arrives. On this single-threaded
//! VM that is sufficient because spawned tasks run to completion before the
//! spawning frame continues.

use crate::value::Value;
use std::collections::{HashMap, VecDeque};

/// Shared asynchronous runtime state.
#[derive(Clone, Debug, Default)]
pub struct AsyncRt {
    /// Named event queues used by `emit` / `receive`.
    pub queues: HashMap<String, VecDeque<Value>>,
    /// Results of spawned tasks, keyed by task id.
    pub task_results: HashMap<u64, Value>,
    /// Next task id to assign.
    next_task_id: u64,
}

impl AsyncRt {
    pub fn new() -> Self {
        Self::default()
    }

    /// Register the result of a spawned task and return its id.
    pub fn spawn_task(&mut self, result: Value) -> u64 {
        let id = self.next_task_id;
        self.next_task_id += 1;
        self.task_results.insert(id, result);
        id
    }

    /// Publish `payload` onto the named event queue.
    pub fn emit(&mut self, name: String, payload: Value) {
        self.queues.entry(name).or_default().push_back(payload);
    }

    /// Look up the result of a previously spawned task.
    pub fn task_result(&self, id: u64) -> Option<Value> {
        self.task_results.get(&id).cloned()
    }
}
