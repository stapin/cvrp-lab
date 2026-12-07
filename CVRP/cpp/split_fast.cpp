#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <algorithm>
#include <limits>
#include <memory>
#include <vector>

namespace {
constexpr char capsule_name[] = "CVRP.Split";

struct Split {
    explicit Split(int n)
        : n(n), distances(static_cast<std::size_t>(n) * n), depot(n),
          demands(n), order(n), seen(n), cost(n + 1), key(n), queue(n),
          previous(n + 1) {}

    int n;
    double capacity;
    std::vector<double> distances, depot, demands;
    std::vector<int> order;
    std::vector<unsigned char> seen;
    std::vector<double> cost, key;
    std::vector<int> queue, previous;

    double run(bool trace) {
        double prefix = 0.0;
        double demand = 0.0;
        int left = 0, head = 0, tail = 0;
        cost[0] = 0.0;

        for (int end = 0; end < n; ++end) {
            const int node = order[end];
            if (end > 0) {
                prefix += distances[static_cast<std::size_t>(order[end - 1]) * n + node];
            }
            demand += demands[node];
            while (demand > capacity) {
                demand -= demands[order[left++]];
            }
            while (head < tail && queue[head] < left) {
                ++head;
            }

            // Monotone queue over feasible starts. A tie favors the latest
            // start, as in the reference decoder's backwards scan.
            key[end] = cost[end] + depot[node] - prefix;
            while (head < tail && key[queue[tail - 1]] >= key[end]) {
                --tail;
            }
            queue[tail++] = end;
            const int best_start = queue[head];
            cost[end + 1] = prefix + depot[node] + key[best_start];
            if (trace) {
                previous[end + 1] = best_start;
            }
        }
        return cost[n];
    }
};

bool read_numbers(PyObject *object, double *destination, int n) {
    if (!PyTuple_Check(object) || PyTuple_GET_SIZE(object) != n) {
        PyErr_SetString(PyExc_ValueError, "Distance or demand dimensions do not match");
        return false;
    }
    for (int i = 0; i < n; ++i) {
        destination[i] = PyFloat_AsDouble(PyTuple_GET_ITEM(object, i));
        if (PyErr_Occurred()) {
            return false;
        }
    }
    return true;
}

void release(PyObject *capsule) {
    delete static_cast<Split *>(PyCapsule_GetPointer(capsule, capsule_name));
}

PyObject *create(PyObject *, PyObject *args) {
    PyObject *depot, *distances, *demands;
    double capacity;
    if (!PyArg_ParseTuple(args, "OOOd", &depot, &distances, &demands, &capacity)) {
        return nullptr;
    }
    const auto size = PyTuple_Check(demands) ? PyTuple_GET_SIZE(demands) : 0;
    if (size <= 0 || size >= std::numeric_limits<int>::max() ||
        !PyTuple_Check(distances) || PyTuple_GET_SIZE(distances) != size) {
        PyErr_SetString(PyExc_ValueError, "Invalid instance dimensions");
        return nullptr;
    }
    const int n = static_cast<int>(size);
    try {
        auto split = std::make_unique<Split>(n);
        split->capacity = capacity;
        if (!read_numbers(depot, split->depot.data(), n) ||
            !read_numbers(demands, split->demands.data(), n)) {
            return nullptr;
        }
        for (int i = 0; i < n; ++i) {
            auto *row = split->distances.data() + static_cast<std::size_t>(i) * n;
            if (!read_numbers(PyTuple_GET_ITEM(distances, i), row, n)) {
                return nullptr;
            }
        }
        auto *result = PyCapsule_New(split.get(), capsule_name, release);
        if (result != nullptr) {
            split.release();
        }
        return result;
    } catch (const std::bad_alloc &) {
        return PyErr_NoMemory();
    }
}

bool read_order(Split &split, PyObject *object) {
    if (!PySequence_Check(object)) {
        PyErr_SetString(PyExc_ValueError, "Expected a permutation of customer indices");
        return false;
    }
    auto *sequence = PySequence_Fast(object, "Expected a permutation of customer indices");
    if (sequence == nullptr) {
        return false;
    }
    if (PySequence_Fast_GET_SIZE(sequence) != split.n) {
        Py_DECREF(sequence);
        PyErr_SetString(PyExc_ValueError, "Permutation length does not match the instance");
        return false;
    }

    std::fill(split.seen.begin(), split.seen.end(), 0);
    for (int i = 0; i < split.n; ++i) {
        auto *item = PySequence_Fast_GET_ITEM(sequence, i);
        if (!PyLong_CheckExact(item) && !PyBool_Check(item)) {
            Py_DECREF(sequence);
            PyErr_SetString(PyExc_TypeError, "Use reference validation for non-native integers");
            return false;
        }
        const long index = PyBool_Check(item) ? -1 : PyLong_AsLong(item);
        if (index < 0 || index >= split.n || split.seen[index] || PyErr_Occurred()) {
            Py_DECREF(sequence);
            PyErr_Clear();
            PyErr_SetString(PyExc_ValueError, "Invalid or duplicate customer index");
            return false;
        }
        split.order[i] = static_cast<int>(index);
        split.seen[index] = 1;
    }
    Py_DECREF(sequence);
    return true;
}

Split *read_query(PyObject *args) {
    PyObject *handle, *order;
    if (!PyArg_ParseTuple(args, "OO", &handle, &order)) {
        return nullptr;
    }
    auto *split = static_cast<Split *>(PyCapsule_GetPointer(handle, capsule_name));
    return split != nullptr && read_order(*split, order) ? split : nullptr;
}

PyObject *fitness(PyObject *, PyObject *args) {
    auto *split = read_query(args);
    return split == nullptr ? nullptr : PyFloat_FromDouble(split->run(false));
}

PyObject *starts(PyObject *, PyObject *args) {
    auto *split = read_query(args);
    if (split == nullptr) {
        return nullptr;
    }
    split->run(true);
    int count = 0;
    for (int end = split->n; end > 0; end = split->previous[end]) {
        ++count;
    }
    auto *result = PyTuple_New(count);
    if (result == nullptr) {
        return nullptr;
    }
    for (int end = split->n; end > 0; end = split->previous[end]) {
        auto *start = PyLong_FromLong(split->previous[end]);
        if (start == nullptr) {
            Py_DECREF(result);
            return nullptr;
        }
        PyTuple_SET_ITEM(result, --count, start);
    }
    return result;
}

PyMethodDef methods[] = {
    {"create", create, METH_VARARGS, "Set up an exact integer split instance."},
    {"fitness", fitness, METH_VARARGS, "Compute the optimal split cost."},
    {"starts", starts, METH_VARARGS, "Recover the optimal route starts."},
    {nullptr, nullptr, 0, nullptr},
};
PyModuleDef module = {PyModuleDef_HEAD_INIT, "_split_fast", nullptr, -1, methods};
} // namespace

PyMODINIT_FUNC PyInit__split_fast() {
    return PyModule_Create(&module);
}
