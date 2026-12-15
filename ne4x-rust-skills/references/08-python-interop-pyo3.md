# Python Interop and Acceleration with PyO3

High-performance Rust extensions for Python using modern PyO3 (`Bound<'py, T>`), coarse FFI batching, GIL release (`py.detach` / `py.allow_threads`), Rayon parallelism, and `maturin` wheel distribution.

## Table of Contents
1. [Architecture: When Rust Beats Python (and When It Doesn't)](#1-architecture-when-rust-beats-python-and-when-it-doesnt)
2. [Modern PyO3 APIs (`Bound<'py, T>`, `#[pyfunction]`, `#[pyclass]`, Exceptions)](#2-modern-pyo3-apis-boundpy-t-pyfunction-pyclass-exceptions)
3. [Batching and GIL Release (`detach` / `allow_threads`) + Rayon](#3-batching-and-gil-release-detach--allow_threads--rayon)
4. [Buffer Protocol and NumPy Aliasing Soundness](#4-buffer-protocol-and-numpy-aliasing-soundness)
5. [Async Bridges and Packaging with `maturin` + ManyLinux](#5-async-bridges-and-packaging-with-maturin--manylinux)

---

## 1. Architecture: When Rust Beats Python (and When It Doesn't)

- **Benchmark against NumPy/Pandas/Polars first:** Operations already vectorized in C/SIMD inside NumPy often match or beat naive Rust FFI calls once Python->Rust conversion overhead is paid (especially below ~1,000-2,000 elements).
- **Where Rust + PyO3 wins 10x-100x:**
  - Tight Python `for` loops over custom structs/strings/parsing/graphs that cannot be vectorized in NumPy.
  - Multi-core CPU-bound pipelines where releasing Python's GIL unlocks all CPU cores via `rayon`.
  - Replacing stateful C/C++ extensions with memory-safe `#[pyclass]` engines.
- **Anti-pattern:** Calling a thin `#[pyfunction]` inside a Python `for item in items:` loop. Every FFI crossing acquires GIL/extraction overhead that wipes out Rust compute speedups. Move the entire loop or batch into Rust.

---

## 2. Modern PyO3 APIs (`Bound<'py, T>`, `#[pyfunction]`, `#[pyclass]`, Exceptions)

Use PyO3's smart-pointer `Bound<'py, T>` API (introduced in PyO3 0.21+, replacing deprecated `&PyAny`/`&PyList`/`&PyDict` GIL-refs). Prefer `#[pyclass(frozen)]` for immutable configs to avoid `PyCell` runtime borrow overhead and enable `Sync` sharing across GIL-detached closures.

```rust
use pyo3::create_exception;
use pyo3::exceptions::{PyException, PyValueError};
use pyo3::prelude::*;

create_exception!(fast_core, EngineError, PyException);

#[derive(Debug, thiserror::Error)]
pub enum DomainError {
    #[error("invalid parameter: {0}")]
    Invalid(&'static str),
}

impl From<DomainError> for PyErr {
    fn from(err: DomainError) -> Self {
        EngineError::new_err(err.to_string())
    }
}

#[pyclass(frozen)]
#[derive(Clone)]
pub struct ModelConfig {
    #[pyo3(get)]
    pub scale: f64,
    #[pyo3(get)]
    pub bias: f64,
}

#[pymethods]
impl ModelConfig {
    #[new]
    fn new(scale: f64, bias: f64) -> PyResult<Self> {
        if !scale.is_finite() || !bias.is_finite() {
            return Err(PyValueError::new_err("scale and bias must be finite"));
        }
        Ok(Self { scale, bias })
    }
}

#[pymodule]
fn fast_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("EngineError", m.py().get_type::<EngineError>())?;
    m.add_class::<ModelConfig>()?;
    m.add_function(wrap_pyfunction!(transform_batch, m)?)?;
    Ok(())
}
```

**Workspace / `cargo test` Gotcha:** Do NOT enable `pyo3 = { features = ["extension-module"] }` unconditionally in `[dependencies]` if you run `cargo test` on the Rust crate! `extension-module` omits linking `libpython`, causing linker failures in Rust test binaries. Put `"extension-module"` behind an opt-in feature (e.g., `extension-module = ["pyo3/extension-module"]`) enabled by `maturin` in `pyproject.toml`, or separate pure-Rust kernels into a core crate tested independently (including under Miri!).

---

## 3. Batching and GIL Release (`detach` / `allow_threads`) + Rayon

Release the GIL during pure-Rust CPU computation so other Python threads run concurrently and Rayon can saturate CPU cores.
- **API naming note:** PyO3 `0.21-0.25` uses `py.allow_threads(|| ...)`; PyO3 `0.26+` renamed it to `py.detach(|| ...)` (with `allow_threads` deprecated). Check your pinned `pyo3` version in `Cargo.toml`.
- **Token rule (Rust 1.100):** `Python<'py>` is a zero-sized capability token proving the calling thread holds the GIL. **Never** call `core::mem::conjure_zst::<Python<'_>>()` or `unsafe { Python::assume_attached() }` unless invoked directly from an active CPython callback holding the GIL.

```rust
use pyo3::prelude::*;
use rayon::prelude::*;

#[pyfunction]
pub fn transform_batch(
    py: Python<'_>,
    values: Vec<f64>,
    scale: f64,
    bias: f64,
) -> Vec<f64> {
    // Pure Rust data owned by Vec<f64>: safe to detach from GIL and run on Rayon.
    // Use `py.detach(...)` on PyO3 >= 0.26, or `py.allow_threads(...)` on 0.21-0.25.
    py.detach(move || {
        const PAR_THRESHOLD: usize = 8_192;
        if values.len() < PAR_THRESHOLD {
            values.into_iter().map(|x| x * scale + bias).collect()
        } else {
            values.into_par_iter().map(|x| x * scale + bias).collect()
        }
    })
}
```

---

## 4. Buffer Protocol and NumPy Aliasing Soundness

- For zero-copy input from `numpy.ndarray`, `array.array`, or `memoryview`, accept `PyBuffer<T>` (or `numpy::PyReadonlyArray1<T>` / `PyReadwriteArray1<T>`).
- **Aliasing hazard:** Two Python `memoryview` slices can point to overlapping memory! Creating `&mut [f64]` directly from a raw `PyBuffer` pointer while releasing the GIL violates Rust's exclusive-mutability guarantee (UB). Either:
  - Read via `PyBuffer::as_slice(py)` (`&[ReadOnlyCell<T>]`) into an owned scratch `Vec` before releasing the GIL, or
  - Use `rust-numpy` `PyReadonlyArray1<'py, f64>` (`as_slice()?`) returning a newly allocated `PyArray1::from_vec(py, out)`.

```rust
use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1};
use pyo3::prelude::*;
use rayon::prelude::*;

#[pyfunction]
pub fn scale_numpy<'py>(
    py: Python<'py>,
    arr: PyReadonlyArray1<'py, f64>,
    factor: f64,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    let slice = arr.as_slice()?;
    // Copy or compute from immutable slice while keeping Python array pinned,
    // or clone to owned Vec before detaching if Python threads could mutate views.
    let owned = slice.to_vec();
    let out: Vec<f64> = py.detach(move || owned.into_par_iter().map(|x| x * factor).collect());
    Ok(out.into_pyarray(py))
}
```

---

## 5. Async Bridges and Packaging with `maturin` + ManyLinux

### Async Interop (`asyncio` <-> Tokio)
When integrating with async Python frameworks (FastAPI / `asyncio`), prefer coarse-grained blocking PyO3 calls (`await asyncio.to_thread(fast_core.transform_batch, ...)` where Rust detaches the GIL) over fine-grained per-future bridges, or use `pyo3-async-runtimes` (`future_into_py`) when Rust owns a long-lived Tokio I/O runtime.

### `maturin` (`pyproject.toml`) & Slim Production Dockerframes
Use **`maturin`** instead of legacy `setuptools-rust` setups for greenfield projects:
```toml
[build-system]
requires = ["maturin>=1.7,<2.0"]
build-backend = "maturin"

[project]
name = "fast-core"
requires-python = ">=3.10"

[tool.maturin]
features = ["extension-module"]
```
- **Container Deployment:** Build `manylinux` / `musllinux` wheels in a builder stage (`maturin build --release --out dist`) or CI (`PyO3/maturin-action`), then `pip install dist/*.whl` inside a slim runtime stage (`python:3.12-slim`) so production Python/Flask/FastAPI images never ship `rustc`/`cargo`.
- **Testing:** Test pure-Rust kernels with `cargo test` + `cargo +nightly miri test`, and test the Python boundary (`cdylib`) with `maturin develop && pytest`.

### Mutable `#[pyclass]` vs `#[pyclass(frozen)]` and GIL-Free State
- **Prefer `#[pyclass(frozen)]`** when an object holds immutable configuration or thread-safe interior concurrency (`Arc<T>` / `Atomic*`): Python callers can pass it into `py.detach(...)` closures without taking a `PyRef`/`PyRefMut` borrow lock.
- **Mutable `#[pyclass]`:** Avoid holding `PyRefMut<'py, Self>` across `py.detach(...)` or re-entrant Python callbacks (`PyErr` / `BorrowMutError` panic if Python re-enters the object). Extract or swap owned Rust data under the GIL, drop the borrow, detach, and write back under the GIL.

### Multi-Stage Docker Build (Pre-Built ManyLinux Wheel, Zero `rustc` in Prod)
```dockerfile
# Stage 1: Build wheel with maturin
FROM ghcr.io/pyo3/maturin:latest AS builder
WORKDIR /src
COPY . .
RUN maturin build --release --locked --out /wheels

# Stage 2: Minimal Python runtime without Rust toolchain
FROM python:3.12-slim
COPY --from=builder /wheels/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm -rf /tmp/*.whl
```

### PyO3 Performance & Soundness Checklist
| Anti-Pattern | Symptom | Fix |
| --- | --- | --- |
| Calling `#[pyfunction]` inside Python `for` loop | FFI + GIL overhead erases Rust speedup | Pass entire `list`/`ndarray`/`PyBuffer` in one batched call |
| `pyo3` `extension-module` unconditionally in `[dependencies]` | `cargo test` fails to link `libpython` | Gate `extension-module = ["pyo3/extension-module"]` for `maturin` only |
| Casting `PyBuffer::buf_ptr()` to `&mut [T]` while GIL released | Data race / UB across aliased Python `memoryview` slices | Copy via `PyBuffer::as_slice(py)` (`ReadOnlyCell`) or return fresh `Vec`/`PyArray1` |
| Fabricating `Python<'py>` via `conjure_zst` or `assume_attached` | Calling CPython API without holding GIL (segfault/corruption) | Accept `py: Python<'py>` parameter from PyO3 boundary only |
| Porting small NumPy operations (< ~1,500 items) blindly | Python->Rust conversion slower than vectorized NumPy | Benchmark end-to-end against NumPy/Polars before porting |

### Complete Python `pytest` Verification Suite (`python/tests/test_fast_core.py`)
Always pair Rust unit/Miri tests with Python-side `pytest` integration tests verifying types, GIL release under Python threads, error mapping, and NumPy/buffer compatibility:

```python
import array
import threading
import numpy as np
import pytest
import fast_core

def test_config_rejects_non_finite():
    with pytest.raises(ValueError, match="finite"):
        fast_core.ModelConfig(scale=float("nan"), bias=0.0)

def test_batch_matches_numpy_reference():
    src = np.linspace(-10.0, 10.0, 20_000, dtype=np.float64)
    expected = src * 2.5 + 1.0
    got = np.asarray(fast_core.transform_batch(src.tolist(), 2.5, 1.0), dtype=np.float64)
    np.testing.assert_allclose(got, expected, rtol=1e-12, atol=1e-12)

def test_numpy_zero_copy_scale_and_gil_threads():
    results = [None, None]
    arr1 = np.ones(50_000, dtype=np.float64)
    arr2 = np.full(50_000, 3.0, dtype=np.float64)

    def run(idx: int, arr: np.ndarray, factor: float) -> None:
        results[idx] = fast_core.scale_numpy(arr, factor)

    t1 = threading.Thread(target=run, args=(0, arr1, 4.0))
    t2 = threading.Thread(target=run, args=(1, arr2, 2.0))
    t1.start(); t2.start()
    t1.join(); t2.join()
    assert results[0][0] == 4.0
    assert results[1][0] == 6.0
```

### PyO3 Build & Release Commands
```sh
# Local editable dev build + Python tests
maturin develop --release
pytest python/tests/ -v

# Portable ManyLinux wheel build for CI / Docker runtime
maturin build --release --locked --compatibility manylinux2014 --out dist
```
Verify pure-Rust kernels independently with `cargo test -p fast_core_engine` and `cargo +nightly miri test -p fast_core_engine` (without `extension-module`), keeping Python linkage decoupled from core algorithmic verification.

### Rust-Owned Shared Engine Inside FastAPI / Flask Workers
When accelerating a Python web service (Gunicorn/Uvicorn + Flask/FastAPI):
- Initialize heavy lookup tables, regex automata (`regex::RegexSet`), or model weights once at module import or via a `#[pyclass(frozen)]` singleton shared across requests rather than rebuilding per HTTP request.
- Keep FFI boundaries coarse: pass a JSON/Arrow/buffer batch or request payload once into Rust, release the GIL via `py.detach`, process in Rust/Rayon, and return a single typed Python object or `bytes` payload.
- Never compile Rust inside the runtime Flask/FastAPI container (`FROM python:3.12-slim`); install the pre-built ManyLinux `.whl` produced in CI.

### Type Stubs (`.pyi`) and Python IDE Ergonomics
Always ship PEP 561 type stubs (`python/fast_core/__init__.pyi` + `py.typed`) alongside your `maturin` wheel so Python IDEs (`pyright`/`mypy`) validate arguments and return types statically before crossing the FFI boundary:
```python
# python/fast_core/__init__.pyi
from collections.abc import Sequence
class ModelConfig:
    scale: float
    bias: float
    def __init__(self, scale: float, bias: float) -> None: ...
def transform_batch(values: Sequence[float], scale: float, bias: float) -> list[float]: ...
```
