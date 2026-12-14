use std::ops::{Deref, DerefMut};
use std::sync::MutexGuard;

use pyo3::prelude::*;
use pyo3::types::slice::PySliceIndices;
use pyo3::types::{PyDict, PySlice, PyTuple};

pub(crate) struct MutexFieldMut<'a, T, U> {
    owner: MutexGuard<'a, T>,
    field_ref: fn(&T) -> &U,
    field_mut: fn(&mut T) -> &mut U,
}

impl<'a, T, U> MutexFieldMut<'a, T, U> {
    pub(crate) fn new(
        owner: MutexGuard<'a, T>,
        field_ref: fn(&T) -> &U,
        field_mut: fn(&mut T) -> &mut U,
    ) -> Self {
        Self {
            owner,
            field_ref,
            field_mut,
        }
    }
}

impl<T, U> Deref for MutexFieldMut<'_, T, U> {
    type Target = U;

    fn deref(&self) -> &Self::Target {
        (self.field_ref)(&self.owner)
    }
}

impl<T, U> DerefMut for MutexFieldMut<'_, T, U> {
    fn deref_mut(&mut self) -> &mut Self::Target {
        (self.field_mut)(&mut self.owner)
    }
}

// Shared borrowing

macro_rules! rc_ref {
    ($rc:expr) => {
        ($rc).borrow()
    };
}

macro_rules! rc_mut {
    ($rc:expr) => {
        ($rc).borrow_mut()
    };
}

macro_rules! audio_ref {
    ($audio:expr) => {
        ($audio)
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    };
}

macro_rules! audio_mut {
    ($audio:expr) => {
        ($audio)
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    };
}

// Error helpers

macro_rules! deprecation_warning {
    ($name:ident, $msg:expr) => {
        static $name: std::sync::Once = std::sync::Once::new();
        $name.call_once(|| println!($msg));
    };
}

macro_rules! invalid_index_error {
    ($parameter:literal, $resource:literal) => {
        pyo3::exceptions::PyValueError::new_err(concat!(
            $parameter,
            " must be a valid ",
            $resource,
            " index"
        ))
    };
    ($parameter:literal, $resource:literal, list) => {
        pyo3::exceptions::PyValueError::new_err(concat!(
            $parameter,
            " must contain only valid ",
            $resource,
            " indices"
        ))
    };
}

macro_rules! validate_index {
    ($index:expr, $len:expr, $parameter:literal, $resource:literal) => {
        if ($index as usize) >= $len {
            return Err(invalid_index_error!($parameter, $resource));
        }
    };
    ($index:expr, $len:expr, $parameter:literal, $resource:literal, list) => {
        if ($index as usize) >= $len {
            return Err(invalid_index_error!($parameter, $resource, list));
        }
    };
}

macro_rules! python_type_error {
    ($msg:expr) => {
        return Err(pyo3::exceptions::PyTypeError::new_err($msg))
    };
}

// Type conversion

pub(crate) fn from_list_arg<'py>(
    args: &Bound<'py, PyTuple>,
    kwargs: Option<&Bound<'py, PyDict>>,
    keyword: &str,
) -> PyResult<Bound<'py, PyAny>> {
    if let Some(kwargs) = kwargs.filter(|kwargs| !kwargs.is_empty()) {
        if args.is_empty() && kwargs.len() == 1 {
            for name in ["lst", keyword] {
                if let Some(value) = kwargs.get_item(name)? {
                    return Ok(value);
                }
            }
        }
    } else if args.len() == 1 {
        return args.get_item(0);
    }
    python_type_error!(format!(
        "from_list() requires one argument, passed positionally or as 'lst' or '{keyword}'"
    ));
}

// Avoid creating and discarding a TypeError for every draw with an image or
// tilemap. Keep the index protocol first, including for user-defined objects.
pub(crate) fn extract_index(value: &Bound<'_, PyAny>) -> Option<u32> {
    // The bound reference keeps the object alive while checking its type slot.
    if unsafe { pyo3::ffi::PyIndex_Check(value.as_ptr()) } == 0 {
        return None;
    }
    value.extract().ok()
}

// Extraction may invoke Python code; matched branches must revalidate
// resource indices that conversion could invalidate.
macro_rules! cast_pyany {
    ($value:ident, $expected:literal, (u32, $index:block), $(($type:ty, $block:block)),+) => {
        {
            loop {
                if let Some($value) = $crate::utils::extract_index($value.as_any()) {
                    break $index;
                }
                $(
                    if let Ok($value) = $value.extract::<$type>() {
                        break $block;
                    }
                )+
                python_type_error!($expected);
            }
        }
    };
}

macro_rules! value_to_py_any {
    ($py:expr, $value:expr) => {
        $value.into_pyobject($py).unwrap().into()
    };
}

macro_rules! instance_to_py_any {
    ($py:expr, $instance:expr) => {{
        let instance = $instance;
        instance.into_pyobject($py).unwrap().into_any().unbind()
    }};
}

pub(crate) fn ctypes_array_from_address(
    py: Python<'_>,
    element_type: &str,
    length: usize,
    address: usize,
    owner: &Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    let ctypes = py.import("ctypes")?;
    let array_type = ctypes
        .getattr(element_type)?
        .call_method1("__mul__", (length,))?;
    let array = array_type.call_method1("from_address", (address,))?;
    // ctypes.from_address does not retain the native allocation's owner.
    array.setattr("_pyxel_owner", owner)?;
    Ok(array.unbind())
}

// Index / slice helpers

macro_rules! resolve_index {
    ($index:expr, $len:expr, $message:literal) => {{
        let index: isize = $index;
        let len: usize = $len;
        let resolved = if index < 0 {
            index + len as isize
        } else {
            index
        };
        if resolved < 0 || resolved as usize >= len {
            Err(pyo3::exceptions::PyIndexError::new_err($message))
        } else {
            Ok(resolved as usize)
        }
    }};
}

pub(crate) struct SliceBounds {
    start: isize,
    stop: isize,
    step: isize,
}

impl SliceBounds {
    pub(crate) fn new(slice: &Bound<'_, PySlice>) -> PyResult<Self> {
        let mut bounds = Self {
            start: 0,
            stop: 0,
            step: 0,
        };
        // Unpack before borrowing the sequence: __index__ can resize it.
        let result = unsafe {
            pyo3::ffi::PySlice_Unpack(
                slice.as_ptr(),
                &raw mut bounds.start,
                &raw mut bounds.stop,
                &raw mut bounds.step,
            )
        };
        if result < 0 {
            return Err(PyErr::fetch(slice.py()));
        }
        Ok(bounds)
    }

    pub(crate) fn indices(mut self, len: usize) -> PySliceIndices {
        // AdjustIndices does not call Python code.
        let slicelength = unsafe {
            pyo3::ffi::PySlice_AdjustIndices(
                len as isize,
                &raw mut self.start,
                &raw mut self.stop,
                self.step,
            )
        };
        PySliceIndices {
            start: self.start,
            stop: self.stop,
            step: self.step,
            slicelength: slicelength as usize,
        }
    }

    pub(crate) fn delete<T>(self, values: &mut Vec<T>) {
        let indices = self.indices(values.len());
        if indices.slicelength == 0 {
            return;
        }

        // Compact the affected range once, in storage order for either step direction.
        let start = indices.start as usize;
        let last = (indices.start + indices.step * (indices.slicelength - 1) as isize) as usize;
        let range = start.min(last)..=start.max(last);
        let step = indices.step.unsigned_abs();
        if step == 1 {
            values.drain(range);
        } else {
            let mut offset = 0_usize;
            values
                .extract_if(range, |_| {
                    let remove = offset.is_multiple_of(step);
                    offset += 1;
                    remove
                })
                .for_each(drop);
        }
    }
}

pub(crate) struct SliceIndices {
    next: isize,
    step: isize,
    remaining: usize,
}

impl Iterator for SliceIndices {
    type Item = usize;

    fn next(&mut self) -> Option<Self::Item> {
        if self.remaining == 0 {
            return None;
        }
        let index = self.next as usize;
        self.remaining -= 1;
        if self.remaining > 0 {
            self.next += self.step;
        }
        Some(index)
    }

    fn size_hint(&self) -> (usize, Option<usize>) {
        (self.remaining, Some(self.remaining))
    }
}

impl ExactSizeIterator for SliceIndices {}

pub(crate) fn slice_indices(start: isize, step: isize, len: usize) -> SliceIndices {
    SliceIndices {
        next: start,
        step,
        remaining: len,
    }
}

macro_rules! items_to_pyiter {
    ($py:expr, $items:expr) => {{
        let list = pyo3::types::PyList::new($py, $items)?;
        Ok(list.call_method0("__iter__")?.unbind())
    }};
}

// Sequence impl blocks

// Resolve Python inputs before validation or native borrows.
// Snapshot result values before Python allocation can trigger reentrant mutation.
macro_rules! impl_python_sequence_read {
    ($wrapper_name:ident, $inner_type:ty, $len:expr, $get_type:ty, $get:expr) => {
        #[pymethods]
        impl $wrapper_name {
            fn __len__(&self) -> PyResult<usize> {
                self.validate()?;
                Ok($len(&self.inner))
            }

            fn __getitem__<'py>(
                &self,
                py: Python<'py>,
                key: &Bound<'py, PyAny>,
            ) -> PyResult<Py<PyAny>> {
                use pyo3::types::PySlice;

                if let Ok(slice) = key.cast::<PySlice>() {
                    let bounds = $crate::utils::SliceBounds::new(slice)?;
                    self.validate()?;
                    let indices = bounds.indices($len(&self.inner));
                    let items = $crate::utils::slice_indices(
                        indices.start,
                        indices.step,
                        indices.slicelength,
                    )
                    .map(|i| $get(&self.inner, i))
                    .collect::<Vec<_>>();
                    let list = pyo3::types::PyList::new(py, items)?;
                    Ok(list.into_any().unbind())
                } else {
                    let idx: isize = key.extract()?;
                    self.validate()?;
                    let i = resolve_index!(idx, $len(&self.inner), "list index out of range")?;
                    let value = $get(&self.inner, i);
                    let obj = pyo3::IntoPyObject::into_pyobject(value, py)
                        .map_err(Into::<PyErr>::into)?;
                    Ok(obj.into_any().unbind())
                }
            }

            fn __iter__(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
                self.validate()?;
                let items = (0..$len(&self.inner))
                    .map(|i| $get(&self.inner, i))
                    .collect::<Vec<_>>();
                items_to_pyiter!(py, items)
            }

            fn __reversed__(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
                self.validate()?;
                let items = (0..$len(&self.inner))
                    .rev()
                    .map(|i| $get(&self.inner, i))
                    .collect::<Vec<_>>();
                items_to_pyiter!(py, items)
            }

            fn __repr__(&self, py: Python) -> PyResult<String> {
                self.validate()?;
                let len = $len(&self.inner);
                let items = (0..len).map(|i| $get(&self.inner, i)).collect::<Vec<_>>();
                let list = pyo3::types::PyList::new(py, items)?;
                Ok(format!(
                    "{}{}",
                    stringify!($wrapper_name),
                    list.repr()?.to_string_lossy()
                ))
            }

            fn __bool__(&self) -> PyResult<bool> {
                self.validate()?;
                Ok($len(&self.inner) > 0)
            }
        }
    };
}

macro_rules! impl_python_sequence_operators {
    ($wrapper_name:ident, $inner_type:ty, $len:expr, $get_type:ty, $get:expr) => {
        #[pymethods]
        impl $wrapper_name {
            fn __contains__(&self, value: $get_type) -> PyResult<bool> {
                self.validate()?;
                Ok((0..$len(&self.inner)).any(|i| $get(&self.inner, i) == value))
            }

            fn __eq__<'py>(&self, _py: Python<'py>, other: &Bound<'py, PyAny>) -> PyResult<bool> {
                if let Ok(other_list) = other.extract::<Vec<$get_type>>() {
                    self.validate()?;
                    let len = $len(&self.inner);
                    if len != other_list.len() {
                        return Ok(false);
                    }
                    Ok((0..len).all(|i| $get(&self.inner, i) == other_list[i]))
                } else if let Ok(other_self) = other.extract::<$wrapper_name>() {
                    self.validate()?;
                    other_self.validate()?;
                    let len = $len(&self.inner);
                    if len != $len(&other_self.inner) {
                        return Ok(false);
                    }
                    Ok((0..len).all(|i| $get(&self.inner, i) == $get(&other_self.inner, i)))
                } else {
                    self.validate()?;
                    Ok(false)
                }
            }

            fn __add__<'py>(
                &self,
                py: Python<'py>,
                other: &Bound<'py, PyAny>,
            ) -> PyResult<Py<PyAny>> {
                let other_items: Vec<$get_type> = other.extract()?;
                self.validate()?;
                let len = $len(&self.inner);
                let items = (0..len)
                    .map(|i| $get(&self.inner, i))
                    .chain(other_items)
                    .collect::<Vec<_>>();
                let list = pyo3::types::PyList::new(py, items)?;
                Ok(list.into_any().unbind())
            }

            fn __mul__(&self, py: Python<'_>, n: isize) -> PyResult<Py<PyAny>> {
                self.validate()?;
                let len = $len(&self.inner);
                let items = (0..len).map(|i| $get(&self.inner, i)).collect::<Vec<_>>();
                let list = pyo3::types::PyList::new(py, items)?;
                Ok(list.call_method1("__mul__", (n,))?.unbind())
            }
        }
    };
}

// $to_raw / $from_raw bridge Python wrappers and stored values.
macro_rules! impl_python_sequence_write {
    (
        $wrapper_name:ident, $inner_type:ty, $len:expr,
        $get_type:ty, $set_type:ty, $set:expr,
        $raw_item:ty, $list_mut:expr, $to_raw:expr, $from_raw:expr,
        $list_type:ty, $from_list:expr, $to_list:expr
    ) => {
        #[pymethods]
        impl $wrapper_name {
            fn __setitem__<'py>(
                &self,
                _py: Python<'py>,
                key: &Bound<'py, PyAny>,
                value: &Bound<'py, PyAny>,
            ) -> PyResult<()> {
                use pyo3::types::PySlice;

                if let Ok(slice) = key.cast::<PySlice>() {
                    let bounds = $crate::utils::SliceBounds::new(slice)?;
                    let new_values: Vec<$set_type> = value.extract()?;
                    self.validate()?;
                    let indices = bounds.indices($len(&self.inner));

                    if indices.step == 1 {
                        let start = indices.start as usize;
                        let end = indices.stop.max(indices.start) as usize;
                        let mut vec = $list_mut(&self.inner);
                        std::ops::DerefMut::deref_mut(&mut vec)
                            .splice(start..end, new_values.into_iter().map($to_raw));
                    } else {
                        if new_values.len() != indices.slicelength {
                            return Err(pyo3::exceptions::PyValueError::new_err(format!(
                                "attempt to assign sequence of size {} to extended slice of size {}",
                                new_values.len(),
                                indices.slicelength
                            )));
                        }

                        let positions = $crate::utils::slice_indices(
                            indices.start,
                            indices.step,
                            indices.slicelength,
                        );
                        let mut vec = $list_mut(&self.inner);
                        let vec = std::ops::DerefMut::deref_mut(&mut vec);
                        for (pos, val) in positions.zip(new_values) {
                            vec[pos] = $to_raw(val);
                        }
                    }
                    Ok(())
                } else {
                    let idx: isize = key.extract()?;
                    let val: $set_type = value.extract()?;
                    self.validate()?;
                    let i = resolve_index!(
                        idx,
                        $len(&self.inner),
                        "list assignment index out of range"
                    )?;
                    $set(&self.inner, i, val);
                    Ok(())
                }
            }

            fn __delitem__<'py>(
                &self,
                _py: Python<'py>,
                key: &Bound<'py, PyAny>,
            ) -> PyResult<()> {
                use pyo3::types::PySlice;

                if let Ok(slice) = key.cast::<PySlice>() {
                    let bounds = $crate::utils::SliceBounds::new(slice)?;
                    self.validate()?;
                    bounds.delete(&mut $list_mut(&self.inner));
                    Ok(())
                } else {
                    let idx: isize = key.extract()?;
                    self.validate()?;
                    let i = resolve_index!(
                        idx,
                        $len(&self.inner),
                        "list assignment index out of range"
                    )?;
                    $list_mut(&self.inner).remove(i);
                    Ok(())
                }
            }

            fn __iadd__(&self, values: Vec<$set_type>) -> PyResult<()> {
                self.validate()?;
                $list_mut(&self.inner).extend(values.into_iter().map($to_raw));
                Ok(())
            }

            fn append(&self, value: $set_type) -> PyResult<()> {
                self.validate()?;
                $list_mut(&self.inner).push($to_raw(value));
                Ok(())
            }

            fn extend(&self, values: Vec<$set_type>) -> PyResult<()> {
                self.validate()?;
                $list_mut(&self.inner).extend(values.into_iter().map($to_raw));
                Ok(())
            }

            #[pyo3(signature = (index, value))]
            fn insert(&self, index: isize, value: $set_type) -> PyResult<()> {
                self.validate()?;
                let mut vec = $list_mut(&self.inner);
                let len = vec.len();
                let i = if index < 0 {
                    let resolved = index + len as isize;
                    if resolved < 0 { 0 } else { resolved as usize }
                } else if index as usize > len {
                    len
                } else {
                    index as usize
                };
                std::ops::DerefMut::deref_mut(&mut vec).insert(i, $to_raw(value));
                Ok(())
            }

            #[pyo3(signature = (index=None))]
            fn pop(&self, index: Option<isize>) -> PyResult<$get_type> {
                self.validate()?;
                let mut vec = $list_mut(&self.inner);
                let len = vec.len();
                if len == 0 {
                    return Err(pyo3::exceptions::PyIndexError::new_err(
                        "pop from empty list",
                    ));
                }

                let idx = index.unwrap_or(-1);
                let i = resolve_index!(idx, len, "pop index out of range")?;
                let raw: $raw_item = std::ops::DerefMut::deref_mut(&mut vec).remove(i);
                Ok($from_raw(raw))
            }

            fn clear(&self) -> PyResult<()> {
                self.validate()?;
                $list_mut(&self.inner).clear();
                Ok(())
            }

            #[pyo3(signature = (*args, **kwargs), text_signature = "($self, /, vec)")]
            fn from_list(
                &self,
                args: &Bound<'_, pyo3::types::PyTuple>,
                kwargs: Option<&Bound<'_, pyo3::types::PyDict>>,
            ) -> PyResult<()> {
                let vec: $list_type = $crate::utils::from_list_arg(args, kwargs, "vec")?.extract()?;
                deprecation_warning!(
                    FROM_LIST_ONCE,
                    concat!(stringify!($wrapper_name), ".from_list() is deprecated. Use slice assignment instead.")
                );
                self.validate()?;
                $from_list(&self.inner, vec);
                Ok(())
            }

            fn to_list(&self, py: Python) -> PyResult<Py<PyAny>> {
                deprecation_warning!(
                    TO_LIST_ONCE,
                    concat!(stringify!($wrapper_name), ".to_list() is deprecated. Use list(seq) instead.")
                );
                self.validate()?;
                let vec = $to_list(&self.inner);
                let list = pyo3::types::PyList::new(py, vec)?;
                Ok(list.unbind().into_any().into())
            }
        }
    };
}

// Sequence wrappers

macro_rules! wrap_as_python_primitive_sequence {
    (
        $wrapper_name:ident, $inner_type:ty, $len:expr,
        $get_type:ty, $get:expr,
        $set_type:ty, $set:expr,
        $list_mut:expr,
        $list_type:ty, $from_list:expr, $to_list:expr
        $(, module = $module:literal)?
        $(, name = $name:literal)?
        $(, validate = $validate:expr)?
    ) => {
        #[pyclass(
            sequence,
            unsendable,
            from_py_object
            $(, module = $module)?
            $(, name = $name)?
        )]
        #[derive(Clone)]
        pub struct $wrapper_name {
            inner: $inner_type,
        }

        impl $wrapper_name {
            pub const fn wrap(inner: $inner_type) -> Self {
                Self { inner }
            }

            fn validate(&self) -> PyResult<()> {
                $(($validate)(&self.inner)?;)?
                Ok(())
            }
        }

        impl_python_sequence_read!($wrapper_name, $inner_type, $len, $get_type, $get);
        impl_python_sequence_operators!($wrapper_name, $inner_type, $len, $get_type, $get);
        impl_python_sequence_write!(
            $wrapper_name,
            $inner_type,
            $len,
            $get_type,
            $set_type,
            $set,
            $set_type,
            $list_mut,
            (|v: $set_type| v),
            (|v: $set_type| v),
            $list_type,
            $from_list,
            $to_list
        );
    };
}

macro_rules! wrap_as_python_object_sequence {
    (
        $wrapper_name:ident, $inner_type:ty, $len:expr,
        $get_type:ty, $get:expr,
        $set_type:ty, $set:expr,
        $raw_item:ty, $list_mut:expr, $to_raw:expr, $from_raw:expr,
        $list_type:ty, $from_list:expr, $to_list:expr
    ) => {
        #[pyclass(sequence, unsendable)]
        #[derive(Clone)]
        pub struct $wrapper_name {
            inner: $inner_type,
        }

        impl $wrapper_name {
            pub const fn wrap(inner: $inner_type) -> Self {
                Self { inner }
            }

            fn validate(&self) -> PyResult<()> {
                Ok(())
            }
        }

        impl_python_sequence_read!($wrapper_name, $inner_type, $len, $get_type, $get);
        impl_python_sequence_write!(
            $wrapper_name,
            $inner_type,
            $len,
            $get_type,
            $set_type,
            $set,
            $raw_item,
            $list_mut,
            $to_raw,
            $from_raw,
            $list_type,
            $from_list,
            $to_list
        );
    };
}

// Class wrapper

macro_rules! define_wrapper {
    ($wrapper_name:ident, $inner_type:ty $(, module = $module:literal)?) => {
        #[pyclass(unsendable, from_py_object $(, module = $module)?)]
        #[derive(Clone)]
        pub struct $wrapper_name {
            pub(crate) inner: std::rc::Rc<std::cell::RefCell<$inner_type>>,
        }

        impl $wrapper_name {
            pub fn wrap(inner: std::rc::Rc<std::cell::RefCell<$inner_type>>) -> Self {
                Self { inner }
            }

            // Some wrappers need only one accessor, but keeping both keeps the macro uniform.
            #[allow(dead_code)]
            pub(crate) fn inner_ref(&self) -> std::cell::Ref<'_, $inner_type> {
                rc_ref!(self.inner)
            }

            // Python methods mutate shared engine resources through PyO3 &self receivers.
            #[allow(dead_code)]
            pub(crate) fn inner_mut(&self) -> std::cell::RefMut<'_, $inner_type> {
                rc_mut!(self.inner)
            }
        }
    };
}

macro_rules! define_audio_wrapper {
    ($wrapper_name:ident, $inner_type:ty, $shared_type:ty) => {
        #[pyclass(unsendable, from_py_object)]
        #[derive(Clone)]
        pub struct $wrapper_name {
            pub(crate) inner: $shared_type,
        }

        impl $wrapper_name {
            pub fn wrap(inner: $shared_type) -> Self {
                Self { inner }
            }

            pub(crate) fn inner_ref(&self) -> std::sync::MutexGuard<'_, $inner_type> {
                audio_ref!(self.inner)
            }

            pub(crate) fn inner_mut(&self) -> std::sync::MutexGuard<'_, $inner_type> {
                audio_mut!(self.inner)
            }
        }
    };
}

// Frozen types let PyO3 return &T without runtime borrow tracking.
macro_rules! define_frozen_wrapper {
    ($wrapper_name:ident, $inner_type:ty $(, module = $module:literal)?) => {
        #[pyclass(unsendable, from_py_object, frozen $(, module = $module)?)]
        #[derive(Clone)]
        pub struct $wrapper_name {
            pub(crate) inner: std::rc::Rc<std::cell::RefCell<$inner_type>>,
        }

        impl $wrapper_name {
            pub fn wrap(inner: std::rc::Rc<std::cell::RefCell<$inner_type>>) -> Self {
                Self { inner }
            }

            pub(crate) fn inner_ref(&self) -> std::cell::Ref<'_, $inner_type> {
                rc_ref!(self.inner)
            }
        }
    };
}
