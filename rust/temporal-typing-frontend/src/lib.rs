//! The Rust front-end of Temporal Typing: reads specifications from source,
//! never running it, and gives every checker the same Temporal IR document
//! (docs/ir.md), or the diagnostics that refuse a model.

mod body;
pub mod ir;
mod lower;
pub mod mir;
pub mod playback;
mod program;
mod read;

use std::path::PathBuf;

/// Read the files and directories given.
pub fn load(paths: &[PathBuf]) -> ir::Document {
    let program = program::Program::read(paths);
    read::Reader::new(&program).read()
}
