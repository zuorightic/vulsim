#pragma once

#include <algorithm>
#include <array>
#include <coroutine>
#include <cstddef>
#include <cstdint>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <new>
#include <optional>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <utility>

namespace vulstorage {

namespace detail {

#ifdef VUL_PIPELINE_FRAME_POOL
// Free blocks belong to the thread that releases them. Live frames can move
// between workers because their backing storage comes from the global allocator.
class PipelineFramePool {
    struct Block { Block* next; };
    static constexpr size_t Alignment = alignof(std::max_align_t);
    static constexpr size_t MaxSize = 1024;
    static constexpr size_t MaxBlocks = 128;
    std::array<Block*, MaxSize / Alignment + 1> heads_{};
    size_t count_ = 0;
    bool& exiting_;

    explicit PipelineFramePool(bool& exiting) : exiting_(exiting) {}
    ~PipelineFramePool() {
        exiting_ = true;
        clear();
    }

    static size_t index(size_t size) noexcept { return (size + Alignment - 1) / Alignment; }

public:
    static PipelineFramePool* current() noexcept {
        static thread_local bool exiting = false;
        if (exiting) return nullptr;
        static thread_local PipelineFramePool cache(exiting);
        return &cache;
    }

    void* acquire(size_t size) {
        const auto bin = index(size);
        auto& head = heads_[bin];
        if (!head) return allocate(size);
        auto* block = head;
        head = block->next;
        --count_;
        return block;
    }

    bool recycle(void* memory, size_t size) noexcept {
        if (count_ == MaxBlocks) return false;
        auto& head = heads_[index(size)];
        head = ::new (memory) Block{head};
        ++count_;
        return true;
    }

    void clear() noexcept {
        for (auto& head : heads_) {
            while (head) {
                auto* block = head;
                head = block->next;
                ::operator delete(block);
            }
        }
        count_ = 0;
    }

    static void* allocate(size_t size) { return ::operator new(index(size) * Alignment); }
    static bool canCache(size_t size) noexcept { return size <= MaxSize; }
};
#endif

struct PipelineFrameAllocation {
#ifdef VUL_PIPELINE_FRAME_POOL
    static void* operator new(size_t size) {
        if (PipelineFramePool::canCache(size)) {
            if (auto* cache = PipelineFramePool::current()) return cache->acquire(size);
            return PipelineFramePool::allocate(size);
        }
        return ::operator new(size);
    }

    static void operator delete(void* memory, size_t size) noexcept {
        if (PipelineFramePool::canCache(size)) {
            if (auto* cache = PipelineFramePool::current(); cache && cache->recycle(memory, size)) return;
        }
        ::operator delete(memory);
    }
#endif
};

} // namespace detail

struct PipelineExecution {
    uint64_t cycle = 0;
    uint64_t wake = 0;
    std::coroutine_handle<> active;
};

inline void pipelineTaskEvent(const char* pipeline, const char* event, uint64_t cycle,
                              uint64_t start, uint64_t wake) {
    std::fprintf(stderr, "PIPELINE_TASK %s %s cycle=%" PRIu64 " start=%" PRIu64 " wake=%" PRIu64 "\n",
                 pipeline, event, cycle, start, wake);
}

class PipelineTask {
public:
    struct promise_type;
    using Handle = std::coroutine_handle<promise_type>;

    struct promise_type : detail::PipelineFrameAllocation {
        PipelineExecution state;

        PipelineTask get_return_object() noexcept {
            auto handle = Handle::from_promise(*this);
            state.active = handle;
            return PipelineTask(handle);
        }
        PipelineExecution& execution() noexcept { return state; }
        std::suspend_always initial_suspend() noexcept { return {}; }
        std::suspend_always final_suspend() noexcept { return {}; }
        void return_void() noexcept {}
        void unhandled_exception() { throw; }
    };

    PipelineTask() = default;
    PipelineTask(const PipelineTask&) = delete;
    PipelineTask& operator=(const PipelineTask&) = delete;
    PipelineTask(PipelineTask&& other) noexcept : handle_(std::exchange(other.handle_, {})) {}
    PipelineTask& operator=(PipelineTask&& other) noexcept {
        std::swap(handle_, other.handle_);
        return *this;
    }
    ~PipelineTask() { if (handle_) handle_.destroy(); }

    bool pending() const noexcept { return bool(handle_); }
    uint64_t wakeCycle() const noexcept { return handle_.promise().state.wake; }

    bool resume(uint64_t cycle, const char* tracing, uint64_t start) {
        if (!handle_ || cycle < wakeCycle()) return false;
        auto& state = handle_.promise().state;
        state.cycle = cycle;
        if (tracing) pipelineTaskEvent(tracing, "resume", cycle, start, state.wake);
        state.active.resume();
        if (handle_.done()) {
            handle_.destroy();
            handle_ = {};
            if (tracing) pipelineTaskEvent(tracing, "release", cycle, start, cycle);
        } else if (tracing) {
            pipelineTaskEvent(tracing, "suspend", cycle, start, state.wake);
        }
        return true;
    }

private:
    explicit PipelineTask(Handle handle) noexcept : handle_(handle) {}
    Handle handle_{};
};

namespace detail {

struct PipelineSubtaskContinuation : PipelineFrameAllocation {
    PipelineExecution* state = nullptr;
    std::coroutine_handle<> parent;
    std::exception_ptr error;

    PipelineExecution& execution() noexcept { return *state; }
    std::suspend_always initial_suspend() noexcept { return {}; }
    void unhandled_exception() noexcept { error = std::current_exception(); }

    struct TransferToParent {
        bool await_ready() const noexcept { return false; }
        template<class Promise>
        std::coroutine_handle<> await_suspend(std::coroutine_handle<Promise> child) const noexcept {
            auto& promise = child.promise();
            promise.state->active = promise.parent;
            return promise.parent;
        }
        void await_resume() const noexcept {}
    };
    TransferToParent final_suspend() noexcept { return {}; }
};

template<class T>
struct PipelineSubtaskValue {
    std::optional<T> value;
    template<class U>
    void return_value(U&& result) { value.emplace(std::forward<U>(result)); }
};

template<>
struct PipelineSubtaskValue<void> {
    void return_void() noexcept {}
};

} // namespace detail

template<class T>
class PipelineSubtask {
public:
    struct promise_type : detail::PipelineSubtaskContinuation, detail::PipelineSubtaskValue<T> {
        PipelineSubtask get_return_object() noexcept {
            return PipelineSubtask(std::coroutine_handle<promise_type>::from_promise(*this));
        }
    };

    PipelineSubtask(const PipelineSubtask&) = delete;
    PipelineSubtask& operator=(const PipelineSubtask&) = delete;
    PipelineSubtask(PipelineSubtask&& other) noexcept : handle_(std::exchange(other.handle_, {})) {}
    ~PipelineSubtask() { if (handle_) handle_.destroy(); }

    bool await_ready() const noexcept { return false; }
    template<class Promise>
    std::coroutine_handle<> await_suspend(std::coroutine_handle<Promise> parent) noexcept {
        auto& promise = handle_.promise();
        promise.state = &parent.promise().execution();
        promise.parent = parent;
        promise.state->active = handle_;
        return handle_;
    }
    T await_resume() {
        auto& promise = handle_.promise();
        if (promise.error) std::rethrow_exception(promise.error);
        if constexpr (!std::is_void_v<T>) return std::move(*promise.value);
    }

private:
    using Handle = std::coroutine_handle<promise_type>;
    explicit PipelineSubtask(Handle handle) noexcept : handle_(handle) {}
    Handle handle_;
};

template<class Call>
struct PipelineRequest {
    uint64_t cycle;
    const char* location;
    Call call;

    bool await_ready() const noexcept { return false; }
    template<class Promise>
    bool await_suspend(std::coroutine_handle<Promise> handle) const {
        auto& task = handle.promise().execution();
        if (task.cycle > cycle)
            throw std::logic_error(std::string(location) + ": REQUEST reached after its fixed stage");
        task.wake = cycle;
        return task.cycle < cycle;
    }
    decltype(auto) await_resume() { return call(); }
};

struct PipelineTaskMetrics {
    uint64_t slots_checked = 0;
    uint64_t resumes = 0;
};

template<class Body, class Output, size_t Latency, bool Measure = false>
class PipelineTaskQueue {
    static_assert(Latency > 0);
    static constexpr bool Bucketed = Latency > 8;
    static constexpr size_t Empty = Latency;

    struct Instance {
        std::optional<Body> body;
        Output output{};
        PipelineTask task;
        uint64_t start = 0;
    };

    std::array<Instance, Latency> instances_{};
    std::array<size_t, Bucketed ? Latency : 0> wake_heads_{};
    std::array<size_t, Bucketed ? Latency : 0> next_{};
    uint64_t cycle_ = 0;
    size_t head_ = 0;
    bool executed_ = false;
    const char* tracing_;
    struct NoMetrics {};
    [[no_unique_address]] std::conditional_t<Measure, PipelineTaskMetrics, NoMetrics> metrics_{};

    void resumeInstance(size_t slot) {
        auto& instance = instances_[slot];
        const bool resumed = instance.task.resume(cycle_, tracing_, instance.start);
        if constexpr (Measure) {
            ++metrics_.slots_checked;
            metrics_.resumes += resumed;
        }
        if constexpr (Bucketed) {
            if (!instance.task.pending()) return;
            const auto deadline = instance.start + Latency - 1;
            // Retain the existing deadline diagnostic even when an awaiter requests a later cycle.
            const auto wake = std::min(instance.task.wakeCycle(), deadline);
            if (wake <= cycle_) return;
            auto* link = &wake_heads_[wake % Latency];
            while (*link != Empty && instances_[*link].start < instance.start)
                link = &next_[*link];
            next_[slot] = *link;
            *link = slot;
        }
    }

public:
    explicit PipelineTaskQueue(const char* name)
        : tracing_(std::getenv("VUL_PIPELINE_TASK_TRACE") ? name : nullptr) {
        if constexpr (Bucketed) wake_heads_.fill(Empty);
    }

    const PipelineTaskMetrics& metrics() const requires Measure { return metrics_; }

    void execute(bool valid, auto&& start, auto&& publish) {
        if (executed_) return;
        executed_ = true;
        if (valid) {
            auto& instance = instances_[head_];
            instance.output = {};
            instance.task = start(instance.body.emplace(), instance.output, cycle_);
            instance.start = cycle_;
            if (tracing_) pipelineTaskEvent(tracing_, "start", cycle_, cycle_, cycle_);
        }
        if constexpr (Bucketed) {
            auto slot = std::exchange(wake_heads_[head_], Empty);
            while (slot != Empty) {
                const auto following = next_[slot];
                resumeInstance(slot);
                slot = following;
            }
            if (valid) resumeInstance(head_);
        } else {
            // Short pipelines can visit all slots cheaply, in launch order.
            for (size_t offset = 1; offset <= Latency; ++offset)
                resumeInstance((head_ + offset) % Latency);
        }

        const auto& due = instances_[(head_ + 1) % Latency];
        if (due.task.pending()) throw std::logic_error("PIPELINE exceeded its declared latency");
        publish(due.body ? &due.output : nullptr);
    }

    void commit() {
        if (!executed_) return;
        head_ = (head_ + 1) % Latency;
        instances_[head_].body.reset();
        ++cycle_;
        executed_ = false;
    }

    void reset() {
        for (auto& instance : instances_) {
            if (tracing_ && instance.task.pending())
                pipelineTaskEvent(tracing_, "cancel", cycle_, instance.start, cycle_);
            instance.task = {};
            instance.body.reset();
        }
        cycle_ = 0;
        head_ = 0;
        executed_ = false;
        if constexpr (Bucketed) wake_heads_.fill(Empty);
        if constexpr (Measure) metrics_ = {};
    }
};

template<class Body, class Output, size_t Latency>
class PipelineFlowQueue {
    PipelineTaskQueue<Body, Output, Latency> queue_;
    const size_t interval_;
    const size_t capacity_;
    std::array<bool, Latency> launches_{};
    uint64_t cycle_ = 0;
    uint64_t next_launch_ = 0;
    size_t head_ = 0;
    size_t in_flight_ = 0;
    bool executed_ = false;
    bool advancing_ = false;
    bool canceling_ = false;
    bool launched_ = false;

    void clear() {
        queue_.reset();
        launches_.fill(false);
        cycle_ = 0;
        next_launch_ = 0;
        head_ = 0;
        in_flight_ = 0;
    }

public:
    PipelineFlowQueue(const char* name, size_t interval, size_t capacity)
        : queue_(name), interval_(interval), capacity_(capacity) {
        if (!interval || !capacity || capacity > Latency)
            throw std::invalid_argument("Invalid PIPELINE flow interval or capacity");
    }

    bool ready(bool stall, bool cancel) const noexcept {
        return !stall && !cancel && cycle_ >= next_launch_ && in_flight_ < capacity_;
    }

    void execute(bool valid, bool stall, bool cancel, auto&& start, auto&& publish) {
        if (executed_) return;
        executed_ = true;
        canceling_ = cancel;
        advancing_ = !cancel && !stall;
        if (advancing_) {
            launched_ = valid && ready(stall, cancel);
            queue_.execute(launched_, start, publish);
        } else {
            publish(static_cast<const Output*>(nullptr));
        }
    }

    void commit() {
        if (canceling_) clear();
        if (advancing_) {
            queue_.commit();
            launches_[head_] = launched_;
            if (launched_) {
                ++in_flight_;
                next_launch_ = cycle_ + interval_;
            }
            head_ = (head_ + 1) % Latency;
            if (launches_[head_]) {
                --in_flight_;
                launches_[head_] = false;
            }
            ++cycle_;
        }
        executed_ = advancing_ = canceling_ = launched_ = false;
    }

    void reset() {
        clear();
        executed_ = advancing_ = canceling_ = launched_ = false;
    }
};

} // namespace vulstorage
