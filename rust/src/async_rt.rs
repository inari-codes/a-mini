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
//! All waiting is cooperative: `sleep` registers a wake-up deadline instead of
//! blocking the thread, and `receive` registers a waiter instead of polling
//! in a loop. The VM driver (in `main.rs`) is responsible for checking
//! deadlines and queues between steps and resuming waiting frames.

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
    /// Wake-up deadline for the currently sleeping frame, if any.
    pub sleep_deadline: Option<Instant>,
    /// Queue name the current frame is waiting on via `receive`, if any.
    pub receive_wait: Option<String>,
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

    /// Publish `payload` onto the named event queue. If a frame is waiting on
    /// this queue via `receive`, the wait is satisfied immediately.
    pub fn emit(&mut self, name: String, payload: Value) {
        self.queues.entry(name.clone()).or_default().push_back(payload);
        // If a frame is waiting on this queue, clear the wait so it resumes.
        if self.receive_wait.as_deref() == Some(&name) {
            self.receive_wait = None;
        }
    }

    /// Register a sleep deadline. Returns `true` if the sleep is already done
    /// (deadline passed or already sleeping), `false` if the frame should yield.
    /// If a deadline is already set (resuming after a yield), it is preserved
    /// rather than reset so the sleep doesn't restart.
    pub fn schedule_sleep(&mut self, seconds: f64) -> bool {
        match self.sleep_deadline {
            Some(deadline) if deadline <= Instant::now() => {
                // Deadline already passed: sleep is done.
                self.sleep_deadline = None;
                true
            }
            Some(_) => {
                // Already sleeping: keep waiting.
                false
            }
            None => {
                let deadline = Instant::now() + Duration::from_secs_f64(seconds);
                if deadline <= Instant::now() {
                    return true;
                }
                self.sleep_deadline = Some(deadline);
                false
            }
        }
    }

    /// Check whether the current sleep deadline has passed.
    pub fn sleep_ready(&self) -> bool {
        self.sleep_deadline
            .map(|d| d <= Instant::now())
            .unwrap_or(false)
    }

    /// Register a wait on the named event queue. Returns `Ok(value)` if an
    /// item is already available, or registers the wait and returns `Err` to
    /// signal that the frame should yield.
    pub fn begin_receive(&mut self, name: String) -> Result<Value, String> {
        if let Some(value) = self.queues.get_mut(&name).and_then(|q| q.pop_front()) {
            return Ok(value);
        }
        self.receive_wait = Some(name);
        Err("receive pending".to_string())
    }

    /// Check whether the current receive wait can be satisfied.
    pub fn receive_ready(&self) -> Option<Value> {
        self.receive_wait.as_ref().and_then(|name| {
            self.queues
                .get(name)
                .and_then(|q| q.front())
                .cloned()
        })
    }

    /// Complete a receive: remove the item from the queue and clear the wait.
    pub fn complete_receive(&mut self, name: &str) -> Option<Value> {
        self.receive_wait = None;
        self.queues.get_mut(name).and_then(|q| q.pop_front())
    }

    /// Look up the result of a previously spawned task.
    pub fn task_result(&self, id: u64) -> Option<Value> {
        self.task_results.get(&id).cloned()
    }

    /// How long until the current sleep deadline, if any.
    pub fn sleep_remaining(&self) -> Option<Duration> {
        self.sleep_deadline
            .map(|d| d.saturating_duration_since(Instant::now()))
    }
}
