#pragma once

#include <array>
#include <coroutine>
#include <cstddef>
#include <cstdint>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>

namespace vulstorage {

inline void pipelineTaskEvent(const char* pipeline, const char* event, uint64_t cycle,
                              uint64_t start, uint64_t wake) {
    std::fprintf(stderr, "PIPELINE_TASK %s %s cycle=%" PRIu64 " start=%" PRIu64 " wake=%" PRIu64 "\n",
                 pipeline, event, cycle, start, wake);
}

class PipelineTask {
public:
    struct promise_type;
    using Handle = std::coroutine_handle<promise_type>;

    struct promise_type {
        uint64_t cycle = 0;
        uint64_t wake = 0;

        PipelineTask get_return_object() noexcept { return PipelineTask(Handle::from_promise(*this)); }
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

    void resume(uint64_t cycle, const char* tracing, uint64_t start) {
        if (!handle_ || cycle < handle_.promise().wake) return;
        handle_.promise().cycle = cycle;
        if (tracing) pipelineTaskEvent(tracing, "resume", cycle, start, handle_.promise().wake);
        handle_.resume();
        if (handle_.done()) {
            handle_.destroy();
            handle_ = {};
            if (tracing) pipelineTaskEvent(tracing, "release", cycle, start, cycle);
        } else if (tracing) {
            pipelineTaskEvent(tracing, "suspend", cycle, start, handle_.promise().wake);
        }
    }

private:
    explicit PipelineTask(Handle handle) noexcept : handle_(handle) {}
    Handle handle_{};
};

template<class Call>
struct PipelineRequest {
    uint64_t cycle;
    const char* location;
    Call call;

    bool await_ready() const noexcept { return false; }
    bool await_suspend(PipelineTask::Handle handle) const {
        auto& task = handle.promise();
        if (task.cycle > cycle)
            throw std::logic_error(std::string(location) + ": REQUEST reached after its fixed stage");
        task.wake = cycle;
        return task.cycle < cycle;
    }
    decltype(auto) await_resume() { return call(); }
};

template<class Body, class Output, size_t Latency>
class PipelineTaskQueue {
    static_assert(Latency > 0);

    struct Instance {
        std::optional<Body> body;
        Output output{};
        PipelineTask task;
        uint64_t start = 0;
    };

    std::array<Instance, Latency> instances_{};
    uint64_t cycle_ = 0;
    size_t head_ = 0;
    bool executed_ = false;
    const char* tracing_;

public:
    explicit PipelineTaskQueue(const char* name)
        : tracing_(std::getenv("VUL_PIPELINE_TASK_TRACE") ? name : nullptr) {}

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
        // Run older instances first, using the same Execute cycle for every stage.
        for (size_t offset = 1; offset <= Latency; ++offset) {
            auto& instance = instances_[(head_ + offset) % Latency];
            instance.task.resume(cycle_, tracing_, instance.start);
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
    }
};

} // namespace vulstorage
