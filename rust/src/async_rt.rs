//! Cooperative async runtime for the A Mini Rust VM.
//!
//! This module provides the shared runtime state used by the `AWAIT` and
//! `SPAWN` bytecode opcodes and the `sleep` / `emit` / `receive` built-ins:
//!
//! - Named event queues (`emit` publishes a payload, `receive` consumes one).
//! - A task registry used by `spawn` (registers a finished task's result) and
//!   `await task` (looks up the result).
//! - A monotonic clock used by `sleep`.
//!
//! Tasks are run to completion on the calling thread. `await sleep`,
//! `await receive` and `await task` are the cooperative yield points: they
//! block until the awaited event is ready, then the waiting frame resumes.
//! Because spawned tasks run eagerly, an `emit` that happens inside a spawned
//! task is visible to a subsequently awaited `receive` on the same queue.

use crate::value::Value;
use std::collections::{HashMap, VecDeque};
use std::time::{Duration, Instant};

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

    /// Consume the next payload from the named event queue, waiting until one
    /// is available or `timeout` elapses.
    pub fn receive(&mut self, name: &str, timeout: Duration) -> Result<Value, String> {
        let deadline = Instant::now() + timeout;
        loop {
            if let Some(value) = self.queues.get_mut(name).and_then(|q| q.pop_front()) {
                return Ok(value);
            }
            let remaining = deadline.saturating_duration_since(Instant::now());
            if remaining.is_zero() {
                return Err(format!("Event receive on '{name}' timed out"));
            }
            // Cooperative yield: sleep briefly and poll the queue again.
            let tick = remaining.min(Duration::from_millis(5));
            std::thread::sleep(tick);
        }
    }

    /// Look up the result of a previously spawned task.
    pub fn task_result(&self, id: u64) -> Option<Value> {
        self.task_results.get(&id).cloned()
    }
}
